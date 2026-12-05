"""Authenticated HTTP adapter for private Azure raw cache across GitHub jobs."""
from __future__ import annotations

import os
import time
import uuid
from urllib.parse import urlsplit

import httpx

from .tennis_response_cache import RawCacheUnavailable, cache_identity, MAX_AGE


class HttpRawResponseCache:
    def __init__(self, endpoint, token):
        uri = urlsplit(str(endpoint))
        budget_uri = urlsplit(os.getenv("BLINQ_SHARED_API_BUDGET_URL", ""))
        if (uri.scheme != "https" or not uri.netloc
                or uri.path != "/api/v1/internal/tennis-raw-cache"
                or uri.query or uri.fragment or not token
                or (budget_uri.netloc and
                    (uri.scheme, uri.netloc) != (budget_uri.scheme, budget_uri.netloc))):
            raise RawCacheUnavailable("Remote raw cache must use the verified budget origin")
        self.url = endpoint
        self.token = token
        self.client = httpx.Client(timeout=7.0)
        self.metrics = {"cache_hits": 0, "upstream_loads": 0,
                        "inflight_wait_polls": 0, "negative_not_cached": 0,
                        "oversized_not_cached": 0}

    def close(self):
        self.client.close()

    def _request(self, method, *, params=None, body=None):
        try:
            resp = self.client.request(
                method, self.url, params=params, json=body,
                headers={"X-Blinq-Worker-Token": self.token},
            )
            if resp.status_code != 200:
                raise RawCacheUnavailable("Private remote cache service unavailable")
            data = resp.json()
            if not isinstance(data, dict) or data.get("ok") is not True:
                raise RawCacheUnavailable("Unverified remote cache response")
            status = data.get("status")
            if status not in {"hit", "miss", "busy", "claimed", "stored", "aborted", "oversize"}:
                raise RawCacheUnavailable("Unknown remote cache state")
            return data
        except RawCacheUnavailable:
            raise
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            raise RawCacheUnavailable("Private raw cache coordination failed") from exc

    def get_or_load(self, *, provider, host, endpoint, params=None,
                    kind="finished_statistics", parser_version="unknown",
                    loader, max_age=None, wait_seconds=15):
        if kind not in MAX_AGE:
            raise ValueError("Unknown cache freshness class")
        ttl = MAX_AGE[kind] if max_age is None else min(MAX_AGE[kind], max_age)
        if ttl <= 0:
            self.metrics["upstream_loads"] += 1
            return loader()
        key, _ = cache_identity(provider, host, endpoint, params)
        owner = uuid.uuid4().hex
        remote = self._request("GET", params={"key": key, "max_age": ttl})
        if remote["status"] == "hit":
            self.metrics["cache_hits"] += 1
            return remote["payload"]
        if remote["status"] == "miss":
            remote = self._request("POST", body={
                "action": "claim", "key": key, "owner": owner,
                "max_age": ttl,
            })
        if remote["status"] == "hit":
            self.metrics["cache_hits"] += 1
            return remote["payload"]
        if remote["status"] == "busy":
            deadline = time.monotonic() + max(0.0, wait_seconds)
            while time.monotonic() < deadline:
                time.sleep(0.3)
                self.metrics["inflight_wait_polls"] += 1
                current = self._request("GET", params={"key": key, "max_age": ttl})
                if current["status"] == "hit":
                    self.metrics["cache_hits"] += 1
                    return current["payload"]
            raise RawCacheUnavailable("Remote raw request already in progress")
        if remote["status"] != "claimed":
            raise RawCacheUnavailable("Private raw cache lease not granted")
        try:
            self.metrics["upstream_loads"] += 1
            payload = loader()
            if not isinstance(payload, (dict, list)):
                raise RawCacheUnavailable("Non-JSON provider response")
            event = (payload.get("event", payload) if isinstance(payload, dict) else {})
            if kind == "finished_detail" and (
                    not isinstance(event, dict)
                    or not isinstance(event.get("status"), dict)
                    or event["status"].get("type") != "finished"):
                self.metrics["negative_not_cached"] += 1
                self._request("POST", body={"action": "abort", "key": key, "owner": owner})
                return payload
            if kind == "finished_statistics" and (
                    not isinstance(payload, dict) or not payload.get("statistics")):
                self.metrics["negative_not_cached"] += 1
                self._request("POST", body={"action": "abort", "key": key, "owner": owner})
                return payload
            saved = self._request("POST", body={
                "action": "publish", "key": key, "owner": owner,
                "parser_version": str(parser_version), "payload": payload,
            })
            if saved["status"] == "oversize":
                self.metrics["oversized_not_cached"] += 1
                self._request("POST", body={"action": "abort", "key": key, "owner": owner})
            elif saved["status"] != "stored":
                raise RawCacheUnavailable("Unverified remote raw persistence")
            return payload
        except BaseException:
            try:
                self._request("POST", body={"action": "abort", "key": key, "owner": owner})
            except RawCacheUnavailable:
                pass  # Lease expiry is deliberately conservative.
            raise

    def get_or_load_verified(self, *, provider, host, endpoint, params=None,
                             kind, loader, parser_version, final_detail=None,
                             required_fields=(), max_age=None, wait_seconds=15, now=time.time):
        """Get immutable v2 eligible data with its original provider receipt.

        The guarded loader returns (payload, fetched_at). Keep this path
        separate from the legacy API until the v2 capability is verified.
        """
        import re

        from .tennis_verified_cache_policy import (
            STATISTICS_KINDS, TTL, final_detail_identity, normalize_required_fields, parse_cache_age,
            prematch_context, recorded_time, statistics_receipt_mature, verified_cache_identity, verified_envelope,
        )

        if kind not in TTL:
            raise ValueError("Unknown verified cache kind")
        required = normalize_required_fields(required_fields)
        authority = None
        cutoff = None
        if kind in STATISTICS_KINDS:
            match = re.fullmatch(r"/api/tennis/event/([0-9]{1,32})/statistics", endpoint)
            authority = final_detail_identity(final_detail, match[1]) if match else None
            if authority is None or not required:
                raise ValueError("Verified statistics cache needs final identity and coverage")
            if kind == "verified_final_statistics_v2" and not statistics_receipt_mature(
                    final_detail, authority.event, as_of=now()):
                # Separate keys make it impossible to promote a short-lived
                # receipt by reading it after the 6h settlement window.
                kind = "recent_final_statistics_v2"
        elif kind == "prematch_odds_v2":
            match = re.fullmatch(r"/api/tennis/event/([0-9]{1,32})/odds/([1-9][0-9]*)/all", endpoint)
            proof = prematch_context(final_detail, match[1], now=now()) if match else None
            if proof is None:
                raise ValueError("Verified odds cache needs fresh not-started authority")
            authority, cutoff = proof
        elif final_detail is not None:
            raise ValueError("Unexpected verified detail context")
        ttl = parse_cache_age(kind, max_age)
        key, _ = verified_cache_identity(provider, host, endpoint, params, kind=kind,
                                         final_identity=authority, required_fields=required, scheduled_at=cutoff)
        lookup = {"key": key, "kind": kind, "max_age": ttl}
        owner = uuid.uuid4().hex
        deadline = time.monotonic() + max(0, wait_seconds)
        while True:
            remote = self._request("GET", params=lookup)
            if remote["status"] == "miss":
                remote = self._request("POST", body={**lookup, "action": "claim", "owner": owner})
            if remote["status"] == "hit":
                envelope = remote.get("payload")
                try:
                    fetched = verified_envelope(kind, key, envelope, now=now(), max_receipt_age=ttl)
                    if fetched != remote.get("fetched_at"):
                        raise ValueError("Receipt clock mismatch")
                except ValueError as exc:
                    raise RawCacheUnavailable("Unverified stored provider receipt") from exc
                self.metrics["cache_hits"] += 1
                return envelope["payload"], fetched
            if remote["status"] == "claimed":
                break
            if remote["status"] != "busy" or time.monotonic() >= deadline:
                raise RawCacheUnavailable("Verified raw cache lease not granted")
            self.metrics["inflight_wait_polls"] += 1
            time.sleep(0.3)

        def abort():
            self._request("POST", body={"action": "abort", "key": key, "owner": owner})

        try:
            self.metrics["upstream_loads"] += 1
            payload, fetched = loader()
            if recorded_time(fetched, now=now(), age=900) is None:
                raise RawCacheUnavailable("Provider receipt clock missing or invalid")
            envelope = {"schema": 2, "provider": provider, "host": host, "endpoint": endpoint,
                        "params": dict(params or {}), "fetched_at": fetched, "payload": payload,
                        "final_detail": final_detail, "required_fields": required}
            try:
                verified_envelope(kind, key, envelope, now=now())
            except ValueError:
                self.metrics["negative_not_cached"] += 1
                abort()
                return payload, fetched
            saved = self._request("POST", body={"action": "publish", "key": key,
                                               "owner": owner, "kind": kind,
                                               "parser_version": str(parser_version), "payload": envelope})
            if saved["status"] == "oversize":
                self.metrics["oversized_not_cached"] += 1
                abort()
            elif saved["status"] != "stored":
                raise RawCacheUnavailable("Unverified remote raw persistence")
            return payload, fetched
        except BaseException:
            try:
                abort()
            except RawCacheUnavailable:
                pass
            raise

    def read_verified_final_detail(self, *, provider, host, endpoint, now=time.time):
        """Obtain retained exact final identity without any paid loader or lease."""
        from .tennis_verified_cache_policy import PERMANENT, verified_cache_identity, verified_envelope

        kind = "verified_final_detail_v2"
        key, _ = verified_cache_identity(provider, host, endpoint, kind=kind)
        remote = self._request("GET", params={"key": key, "kind": kind, "max_age": PERMANENT})
        if remote["status"] in ("miss", "busy"):
            return None
        if remote["status"] != "hit":
            raise RawCacheUnavailable("Unverified remote raw cache read result")
        envelope = remote.get("payload")
        try:
            stamp = verified_envelope(kind, key, envelope, now=now(), max_receipt_age=PERMANENT)
            if stamp != remote.get("fetched_at"):
                raise ValueError("Receipt clock mismatch")
        except ValueError as exc:
            raise RawCacheUnavailable("Unverified stored provider receipt") from exc
        self.metrics["cache_hits"] += 1
        return envelope["payload"]
