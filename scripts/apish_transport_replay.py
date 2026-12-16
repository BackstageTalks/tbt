#!/usr/bin/env python3
"""Read-only, manually invoked Tennis Abstract parity probe; never writes CDB."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener


MATCH_PATH = "/tennisabstract/v1/matches"
DIRECT = "https://api.api.sh"
RAPID_HOST = "tennis-abstract-api-by-api-sh.p.rapidapi.com"
MAX_BYTES = 12_000_000
REQUEST_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
FIELDS = (
    "aces", "double_faults", "serve_points", "first_serves_in",
    "first_serve_points_won", "second_serve_points_won", "service_games",
    "break_points_saved", "break_points_faced",
)


class ProbeError(Exception):
    """Only fixed labels or HTTP status codes must reach a public log."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def load_small_json(stream, limit=MAX_BYTES):
    raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ProbeError("payload_too_large")
    return json.loads(raw)


def validate_receipt(receipt):
    """Use a private receipt selected from the account log, not a guessed query."""
    if not isinstance(receipt, dict) or set(receipt) != {
        "request_id", "route", "http_status", "params", "player_slug"
    }:
        raise ProbeError("incomplete_private_receipt")
    request_id, params = receipt["request_id"], receipt["params"]
    if (not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id)
            or receipt["route"] != MATCH_PATH or receipt["http_status"] != 200
            or not isinstance(params, dict)
            or not isinstance(receipt["player_slug"], str)
            or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,120}", receipt["player_slug"])):
        raise ProbeError("unverified_replay_identity")
    required = {"player", "tour", "limit", "raw"}
    allowed = required | {"career", "year", "offset"}
    player, tour = params.get("player"), params.get("tour")
    if (not required <= params.keys() or params.keys() - allowed
            or not isinstance(player, str) or not player.strip() or len(player) > 160
            or any(ord(c) < 32 or ord(c) == 127 for c in player)
            or tour not in ("atp", "wta")
            or type(params["limit"]) is not int or params["limit"] != 500
            or type(params["raw"]) is not int or params["raw"] != 0
            or ("career" in params and params["career"] not in ("true", "false"))
            or (tour == "wta" and params.get("career") != "true")
            or (tour == "atp" and "career" in params)
            or ("offset" in params and (type(params["offset"]) is not int or params["offset"] != 0))
            or ("year" in params and (not isinstance(params["year"], str)
                                     or not re.fullmatch(r"\d{4}", params["year"])))):
        raise ProbeError("query_not_bound_to_supported_pilot")
    return request_id, params.copy(), receipt["player_slug"]


def free_replay(request_id, key):
    # This constructor is independent of the billable data endpoint.
    req = Request(
        DIRECT + "/v1/results/" + request_id, method="GET",
        headers={"x-api-key": key, "Accept": "application/json"},
    )
    try:
        with build_opener(NoRedirect()).open(req, timeout=120) as res:
            return load_small_json(res)
    except HTTPError as exc:
        raise ProbeError("replay_http_" + str(exc.code)) from None
    except (OSError, ValueError):
        raise ProbeError("replay_unavailable") from None


def validate_page(payload, params, slug):
    if not isinstance(payload, dict) or payload.get("success") is False:
        raise ProbeError("unexpected_page")
    player, matches, filters = (payload.get(k) for k in ("player", "matches", "applied_filters"))
    if (not isinstance(player, dict) or player.get("slug") != slug
            or player.get("tour") != params["tour"]
            or not isinstance(matches, list) or not 1 <= len(matches) <= 500
            or type(payload.get("count")) is not int or payload["count"] != len(matches)
            or not isinstance(filters, dict) or "year" not in filters
            or any(value is not None for key, value in filters.items() if key != "year")
            or (str(filters["year"]) if filters["year"] is not None else None) != params.get("year")
            or (params["tour"] == "wta" and payload.get("includes_full_career") is not True)
            or "raw" in payload):
        raise ProbeError("page_does_not_confirm_expected_query")
    return matches


def stable_rows(matches):
    unique, collisions = {}, set()
    invalid = 0
    for row in matches:
        if not isinstance(row, dict):
            invalid += 1
            continue
        mid = row.get("match_id")
        opponent = row.get("opponent")
        other = opponent.get("slug") if isinstance(opponent, dict) else None
        identity = tuple(row.get(k) for k in ("date", "tournament", "level", "round", "score", "result"))
        if (not isinstance(mid, str) or not mid or not isinstance(other, str) or not other
                or not all(isinstance(s, str) and s for s in identity)):
            invalid += 1
            continue
        if mid in unique or mid in collisions:
            collisions.add(mid)
            unique.pop(mid, None)
        else:
            unique[mid] = (identity + (other,), row)
    return unique, invalid, len(collisions)


def cell(stats, key):
    if stats is None or isinstance(stats, dict) and stats.get(key) is None:
        return "missing", None
    value = stats.get(key) if isinstance(stats, dict) else None
    if type(value) is int and value >= 0:
        return "valid", value
    return "invalid", None


def summarize(left, right):
    a, bad_a, dupe_a = stable_rows(left)
    b, bad_b, dupe_b = stable_rows(right)
    common = a.keys() & b.keys()
    good = [k for k in common if a[k][0] == b[k][0]]
    cells = {key: Counter() for key in FIELDS}
    for k in good:
        for side in ("stats", "opponent_stats"):
            for key, n in cells.items():
                a_kind, x = cell(a[k][1].get(side), key)
                b_kind, y = cell(b[k][1].get(side), key)
                if "invalid" in (a_kind, b_kind):
                    n["invalid"] += 1
                elif a_kind == b_kind == "missing":
                    n["both_missing"] += 1
                elif a_kind == "missing":
                    n["only_rapid"] += 1
                elif b_kind == "missing":
                    n["only_direct"] += 1
                else:
                    n["same" if x == y else "value_conflict"] += 1
    return {
        "direct_rows": len(left), "rapid_rows": len(right), "matched": len(good),
        "only_direct_rows": len(a.keys() - b.keys()), "only_rapid_rows": len(b.keys() - a.keys()),
        "identity_conflicts": len(common) - len(good),
        "direct_rows_missing_identity": bad_a, "rapid_rows_missing_identity": bad_b,
        "direct_duplicate_ids": dupe_a, "rapid_duplicate_ids": dupe_b,
        "cells": {key: dict(n) for key, n in cells.items()},
    }


def rapid_once(params):
    """Use the existing provider adapter and the production shared reservation."""
    from dataclasses import replace
    from tbt.config import settings
    from tbt.providers.rapidapi import RapidTennisClient

    client = RapidTennisClient(replace(
        settings, rapidapi_host=RAPID_HOST, rapidapi_base_url="https://" + RAPID_HOST,
    ))
    quota = {}

    def inspect_headers(response):
        for suffix in ("limit", "remaining"):
            value = response.headers.get("x-ratelimit-credits-" + suffix, "")
            if re.fullmatch(r"\d{1,4}", value):
                quota[suffix] = int(value)

    try:
        if client.request_budget is None or client.client.follow_redirects:
            raise ProbeError("missing_shared_reservation_or_redirect_guard")
        client.request_limit = client.retry_attempts = 1
        client.client.event_hooks["response"].append(inspect_headers)
        page = client._get(MATCH_PATH, params=params)
        if (client.request_count != 1 or quota.get("limit") != 50
                or not 0 <= quota.get("remaining", -1) < 50
                or not isinstance(page, dict) or type(page.get("credits_used")) is not int
                or page["credits_used"] != 1):
            raise ProbeError("unexpected_rapid_quota_receipt")
        return page, quota
    finally:
        client.close()


def comparable_fetch_lag(direct, rapid):
    """Report separation, not the underlying request timestamps or IDs."""
    def source_time(payload):
        stamp = payload.get("fetched_at")
        if not isinstance(stamp, str):
            return None
        try:
            t = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        except ValueError:
            return None
        return t if t.tzinfo is not None else None
    a, b = source_time(direct), source_time(rapid)
    return int(abs((b - a).total_seconds())) if a is not None and b is not None else None


def run(receipt, ash_key, marketplace_allowed=False, *, replay=free_replay, rapid=rapid_once):
    request_id, params, slug = validate_receipt(receipt)
    if not ash_key:
        raise ProbeError("missing_ash_key")
    direct_page = replay(request_id, ash_key)
    direct_rows = validate_page(direct_page, params, slug)
    if not marketplace_allowed:
        return {
            "mode": "replay_only", "direct_rows": len(direct_rows),
            "direct_credits_spent_by_probe": 0, "marketplace_requests": 0, "cdb_writes": 0,
        }
    a, _, _ = stable_rows(direct_rows)
    if not a:
        raise ProbeError("no_comparable_direct_rows")
    page, quota = rapid(params)
    aggregate = summarize(direct_rows, validate_page(page, params, slug))
    aggregate.update({
        "mode": "comparison", "direct_credits_spent_by_probe": 0,
        "marketplace_requests": 1, "marketplace_credit_receipt": quota, "cdb_writes": 0,
        "provider_fetch_separation_seconds": comparable_fetch_lag(direct_page, page),
        "source_timing_caveat": "Results from different or unknown fetch times do not isolate transport.",
    })
    return aggregate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-receipt", type=Path, required=True,
                        help="Private JSON file generated from one successful API.SH account-log query")
    parser.add_argument("--compare-confirm-basic-credit", action="store_true",
                        help="After confirming Basic hard limit, live remaining credit and permission")
    args = parser.parse_args()
    try:
        with args.private_receipt.open("rb") as stream:
            receipt = load_small_json(stream, 8_192)
        report = run(receipt, os.getenv("APISH_KEY"), args.compare_confirm_basic_credit)
    except ProbeError as exc:
        print("ABSTRACT_REPLAY_STOP", str(exc))
        return 2
    except Exception as exc:
        # Never echo exception messages, which may contain a provider payload.
        print("ABSTRACT_REPLAY_STOP", type(exc).__name__)
        return 2
    print("ABSTRACT_REPLAY_AGGREGATE", json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
