"""Research-only shared AllSports quota core; no route, collector, or network import.
An account slot is a verified PROVIDER subscription, not a local key alias.
Every physical attempt requires exactly one durable reservation.
"""
from __future__ import annotations

import copy
import hmac
import hashlib
import json
import re
import uuid

HOST = "allsportsapi2.p.rapidapi.com"
PARTITION = "allsportsapi2-v1"
LIMIT = 100
KEEP = 5
RESET_MARGIN = 120
MAX_CAS_CONFLICTS = 4
REPOS = {"TTBT2", "HBT2", "tbt"}
SLOT = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")
NONCE = re.compile(r"[0-9a-f]{32}\Z")


class Denied(RuntimeError):
    """Fixed safe reason only; never credentials or provider response."""


def fingerprint(key, pepper):
    if not isinstance(key, str) or not key or not isinstance(pepper, bytes) or len(pepper) < 32:
        raise Denied("invalid_credential_binding")
    return hmac.new(pepper, (HOST + "\0" + key).encode(), hashlib.sha256).hexdigest()


def account(registry, repo, alias, proof):
    # Registry is centrally provisioned from explicit provider-account evidence.
    # Same credential cannot map to distinct subscriptions; distinct credentials
    # sharing a provider subscription explicitly map to the same slot.
    if repo not in REPOS or not isinstance(alias, str) or not HEX.fullmatch(proof or ""):
        raise Denied("unapproved_binding")
    if not isinstance(registry, dict) or not registry:
        raise Denied("invalid_registry")
    by_fingerprint = {}
    slots = set()
    for binding, item in registry.items():
        if (not isinstance(binding, tuple) or len(binding) != 2 or binding[0] not in REPOS
                or not isinstance(binding[1], str) or not isinstance(item, tuple) or len(item) != 2):
            raise Denied("invalid_registry")
        slot, fp = item
        if not isinstance(slot, str) or not SLOT.fullmatch(slot) or not isinstance(fp, str) or not HEX.fullmatch(fp):
            raise Denied("invalid_registry")
        if fp in by_fingerprint and by_fingerprint[fp] != slot:
            raise Denied("duplicate_credential_budget")
        by_fingerprint[fp] = slot
        slots.add(slot)
    if len(slots) > 9:
        raise Denied("too_many_accounts")
    item = registry.get((repo, alias))
    if item is None or not hmac.compare_digest(item[1], proof):
        raise Denied("unapproved_binding")
    return item[0]


def valid_observation(record):
    return (isinstance(record, dict) and record.get("schema") == 1
            and record.get("status") == "observed" and record.get("limit") == LIMIT
            and type(record.get("remaining")) is int and 0 <= record["remaining"] <= LIMIT
            and type(record.get("reset_at")) is int and record["reset_at"] > 0)


def plan_reserve(record, now, nonce, repo):
    if not valid_observation(record):
        raise Denied("unverified_or_pending")
    if type(now) is not int or now <= 0 or not NONCE.fullmatch(nonce or "") or repo not in REPOS:
        raise Denied("invalid_attempt")
    reset = record["reset_at"]
    if reset > now and reset - now <= RESET_MARGIN:
        raise Denied("reset_guard")
    rollover = now >= reset
    if not rollover and record["remaining"] <= KEEP:
        raise Denied("provider_reserve")
    # Old balance remains evidence only. Pending is pessimistic permanently,
    # including rollover, until exact receipt or separate audited reconciliation.
    return {"schema": 1, "status": "pending", "nonce": nonce, "repo": repo,
            "reserved_at": now, "rollover": rollover, "before": copy.deepcopy(record)}


def parse_headers(headers, now):
    vals = []
    for field in ("limit", "remaining", "reset"):
        raw = headers.get("x-ratelimit-requests-" + field)
        if not isinstance(raw, str) or not raw.isascii() or not raw.isdecimal() or len(raw) > 10:
            raise Denied("invalid_quota_header")
        vals.append(int(raw))
    limit, remaining, reset = vals
    if limit != LIMIT or not 0 <= remaining < limit or not 1 <= reset <= 86400:
        raise Denied("invalid_quota_header")
    return {"schema": 1, "status": "observed", "limit": limit,
            "remaining": remaining, "reset_at": now + reset + 1}


def plan_finish(record, now, nonce, repo, status, headers):
    if (not isinstance(record, dict) or record.get("status") != "pending"
            or record.get("nonce") != nonce or record.get("repo") != repo
            or type(record.get("reserved_at")) is not int or now < record["reserved_at"]):
        raise Denied("receipt_mismatch")
    before = record.get("before")
    if not valid_observation(before) or type(record.get("rollover")) is not bool:
        raise Denied("invalid_pending")
    if status not in (200, 204):
        return {"schema": 1, "status": "held", "reason": "provider_or_transport_failure"}
    try:
        observed = parse_headers(headers, now)
    except (Denied, AttributeError, TypeError):
        return {"schema": 1, "status": "held", "reason": "invalid_quota_header"}
    if record["rollover"]:
        if observed["reset_at"] <= before["reset_at"] + RESET_MARGIN:
            return {"schema": 1, "status": "held", "reason": "reset_unproven"}
    elif (observed["remaining"] >= before["remaining"] or
          abs(observed["reset_at"] - before["reset_at"]) > RESET_MARGIN or
          now >= before["reset_at"]):
        return {"schema": 1, "status": "held", "reason": "contradictory_window"}
    return observed


class AzureAccountStore:
    """One exact ETag row per provider subscription; no implicit create/repair.
    Caller injects one shared table and Azure IfNotModified MatchConditions.
    Production must NOT supply a local or repo-specific alternative.
    """
    def __init__(self, table, if_not_modified):
        self.table = table
        self.condition = if_not_modified

    def read(self, slot):
        entity = self.table.get_entity(partition_key=PARTITION, row_key=slot)
        etag = getattr(entity, "metadata", {}).get("etag")
        if not isinstance(etag, str) or not etag:
            raise Denied("missing_etag")
        return etag, json.loads(entity["payload"])

    def cas(self, slot, etag, record):
        try:
            self.table.update_entity(
                {"PartitionKey": PARTITION, "RowKey": slot,
                 "payload": json.dumps(record, sort_keys=True, separators=(",", ":"))},
                mode="replace", etag=etag, match_condition=self.condition,
            )
        except Exception as exc:
            # Only exact HTTP optimistic conflict can safely retry. Timeout,
            # missing row, unknown status, etc. must not be replayed.
            if getattr(exc, "status_code", None) in (409, 412):
                return False
            raise Denied("storage_write_uncertain") from None
        return True


def transact(store, slot, transition):
    for _ in range(MAX_CAS_CONFLICTS):
        try:
            etag, current = store.read(slot)
        except Exception:
            raise Denied("storage_read_unavailable") from None
        candidate = transition(current)
        try:
            changed = store.cas(slot, etag, candidate)
        except Exception:
            raise Denied("storage_write_uncertain") from None
        if changed is True:
            return candidate
        if changed is not False:
            raise Denied("storage_write_uncertain")
    raise Denied("storage_conflict")


class ResearchQuota:
    def __init__(self, registry, store, *, enabled=False, clock=None, nonce_factory=None):
        self.registry = registry
        self.store = store
        self.enabled = enabled is True
        self.clock = clock
        self.nonce_factory = nonce_factory or (lambda: uuid.uuid4().hex)

    def reserve(self, repo, alias, proof):
        if not self.enabled or self.clock is None:
            raise Denied("disabled")
        slot = account(self.registry, repo, alias, proof)
        nonce = self.nonce_factory()
        transact(self.store, slot, lambda record:
                 plan_reserve(record, self.clock(), nonce, repo))
        return nonce

    def finish(self, repo, alias, proof, nonce, status, headers):
        if not self.enabled or self.clock is None:
            raise Denied("disabled")
        slot = account(self.registry, repo, alias, proof)
        return transact(self.store, slot, lambda record:
                        plan_finish(record, self.clock(), nonce, repo, status, headers))
