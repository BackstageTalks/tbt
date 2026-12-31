"""Optional coverage + point-by-point pilot; all responses discarded after aggregate counting."""
from collections import Counter
from datetime import datetime, timezone
import json
import os
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from scripts import sap_v2_coverage_probe as base

DAY = "2026-12-29"
MAX_DATA = 12
APPROVAL = "SAP V6 PBP 12 DATA"
SPORT_IDS = {"tennis": 3, "handball": 7, "table-tennis": 11}
HOST = "https://api.sportsapipro.com"
STATUS = "/v2/tennis/status"
V2_PATHS = {s: f"/v2/{s}/api/schedule/{DAY}?timezoneName=UTC" for s in base.SPORTS}
V6_PATHS = {s: f"/v6/{s}/date/{DAY}?tz=00:00" for s in base.SPORTS}
V6_STATUS = {0: "unspecified", 1: "notstarted", 2: "inprogress", 3: "finished",
             4: "delayed", 5: "not_completed", 6: "abandoned", 7: "cancelled", 8: "tbd"}
TT_BUCKETS = tuple(base.TT_NAMES.values())

def pbp_path(sport, uid):
    if sport not in ("tennis", "table-tennis") or not base.native(uid):
        raise base.Stop("pbp_route_denied")
    return f"/v2/{sport}/api/match/{uid}/point-by-point"

def fetch(key, path, permitted_points=frozenset()):
    if path not in {STATUS, *V2_PATHS.values(), *V6_PATHS.values()} and path not in permitted_points:
        raise base.Stop("route_denied")
    try:
        req = Request(HOST + path, headers={"x-api-key": key, "Accept": "application/json", "User-Agent": base.USER_AGENT})
        with build_opener(ProxyHandler({}), base.NoRedirect()).open(req, timeout=30) as resp:
            if resp.status != 200:
                raise base.Stop("unexpected_http_status")
            headers = dict((k.lower(), v) for k, v in resp.headers.items())
            data = resp.read(base.MAX_BYTES + 1)
        if len(data) > base.MAX_BYTES:
            raise base.Stop("response_too_large")
        payload = json.loads(data)
    except HTTPError as exc:
        # Even 404 may cost a request. Stop and never replace the case.
        raise base.Stop("http_" + str(exc.code) if exc.code in (401, 403, 404, 429) else "http_error") from None
    except (URLError, OSError, UnicodeError, ValueError):
        raise base.Stop("network_or_json_error") from None
    if not isinstance(payload, dict) or payload.get("success") is False:
        raise base.Stop("unexpected_response")
    return payload, headers

def date_matches(value):
    if not base.native(value):
        return False
    try:
        return datetime.fromtimestamp(value, timezone.utc).date().isoformat() == DAY
    except (ValueError, OverflowError, OSError):
        return False

def norm(value):
    return " ".join(value.casefold().split()) if isinstance(value, str) else ""

def identity(event, time_field):
    # No fuzzy aliases, side reversal or timestamp tolerance. Not canonical.
    ts = event.get(time_field)
    h = norm(base.obj(event.get("homeTeam")).get("name"))
    a = norm(base.obj(event.get("awayTeam")).get("name"))
    return (ts, h, a) if date_matches(ts) and h and a and h != a else None

def v6_id(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", value))

def v6_summary(payload, sport, v2_events):
    rows = payload.get("matches")
    total = payload.get("count")
    if (payload.get("success") is not True or payload.get("sport") != sport
            or not isinstance(rows, list) or not base.count(total) or total != len(rows)):
        raise base.Stop("v6_count_or_sport_mismatch")
    c = Counter(rows=len(rows))
    groups = {}
    seen = set()
    index = {}
    for e in v2_events:
        if isinstance(e, dict):
            k = identity(e, "startTimestamp")
            if k is not None:
                index.setdefault(k, []).append(e)
    v6_keys = Counter(identity(e, "matchTime") for e in rows if isinstance(e, dict))
    for e in rows:
        if not isinstance(e, dict) or e.get("sportId") != SPORT_IDS[sport]:
            c["malformed_or_wrong_sport"] += 1
            continue
        if not date_matches(e.get("matchTime")):
            c["outside_or_invalid_utc_day"] += 1
            continue
        uid = e.get("id")
        if v6_id(uid):
            if uid in seen:
                c["duplicate_event_id"] += 1
                continue
            seen.add(uid)
        c["in_utc_day_unique_or_missing_id"] += 1
        comp = base.obj(e.get("competition"))
        g = groups.setdefault(base.label(sport, comp), Counter())
        g["rows"] += 1
        home, away = base.obj(e.get("homeTeam")), base.obj(e.get("awayTeam"))
        if all(v6_id(v) for v in (uid, home.get("id"), away.get("id"), comp.get("id"))) and home["id"] != away["id"]:
            g["all_native_v6_ids"] += 1
        state = V6_STATUS.get(e.get("matchStatus"), "unknown") if type(e.get("matchStatus")) is int else "unknown"
        g["status_" + state] += 1
        h, a = e.get("homeScores"), e.get("awayScores")
        paired = (isinstance(h, list) and isinstance(a, list) and len(h) == len(a)
                  and bool(h) and all(base.count(x) for x in h+a))
        if state == "finished":
            g["paired_score_arrays"] += int(paired)
        k = identity(e, "matchTime")
        matches = index.get(k, []) if k else []
        if len(matches) != 1 or v6_keys[k] != 1:
            g["unmatched_or_ambiguous_v2"] += 1
            continue
        v2 = matches[0]
        g["exact_name_side_time_v2_candidate"] += 1
        if state != "finished" or base.obj(v2.get("status")).get("type") != "finished" or not paired:
            continue
        hs, ass = base.obj(v2.get("homeScore")), base.obj(v2.get("awayScore"))
        if (h[0], a[0]) != (hs.get("current"), ass.get("current")):
            g["v6_v2_final_slot0_disagrees"] += 1
            continue
        g["v6_v2_final_slot0_agrees"] += 1
        # The array mapping for racquet sports is not documented. Compare
        # candidate slots only to coherent V2 periods; never infer importability.
        if not base.score_facts(v2, sport)[2]:
            continue
        pairs = [(hs[f"period{i}"], ass[f"period{i}"]) for i in range(1, 8)
                 if f"period{i}" in hs and f"period{i}" in ass
                 and base.count(hs[f"period{i}"]) and base.count(ass[f"period{i}"])]
        if len(h) >= len(pairs) + 1 and list(zip(h[1:], a[1:]))[:len(pairs)] == pairs:
            g["candidate_period_slots_match_coherent_v2"] += 1
        else:
            g["candidate_period_slots_disagree"] += 1
    page, pages = payload.get("page"), payload.get("totalPages")
    more = payload.get("hasMore") is True or bool(payload.get("nextCursor")) or bool(payload.get("nextPage")) or (base.count(pages) and pages > 1)
    return {"sport": sport, "utc_date": DAY, "shape": dict(c),
            "reported_count_equals_rows": True,
            "page_state": "continuation_required" if more else (
                 "single_page_reported" if base.count(pages) and pages == 1 else "not_reported"),
            "absolute_coverage_proven": False, "leagues": {k: dict(v) for k, v in sorted(groups.items())}}

def eligible(events, sport):
    # Use final, UTC, coherent V2 candidates only. Reject every duplicate ID.
    counts = Counter(e.get("id") for e in events if isinstance(e, dict) and base.native(e.get("id")))
    candidates = [e for e in events if isinstance(e, dict) and base.native(e.get("id"))
                  and counts[e["id"]] == 1 and date_matches(e.get("startTimestamp"))
                  and base.obj(e.get("status")).get("type") == "finished"
                  and base.score_facts(e, sport)[2]]
    return sorted(candidates, key=lambda e: (e["startTimestamp"], e["id"]))

def samples(events, sport):
    rows = eligible(events, sport)
    if sport == "tennis":
        return [(f"sample_{i+1}", e) for i, e in enumerate(rows[:2])]
    picks = {}
    for e in rows:
        tag = base.label(sport, base.obj(e.get("tournament")))
        if tag in TT_BUCKETS and tag not in picks:
            picks[tag] = e
    return list(picks.items())

def numeric(value):
    if base.count(value):
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,3}", value):
        return int(value)
    return None

def pbp_summary(payload, sport, event):
    sets = payload.get("pointByPoint")
    if not isinstance(sets, list):
        return {"shape": "unrecognized_or_absent", "usable_points": 0}
    c = Counter(sets=len(sets))
    complete_tt = True
    expected_sets = base.obj(event.get("homeScore"))["current"] + base.obj(event.get("awayScore"))["current"]
    set_numbers = []
    for s in sets:
        if not isinstance(s, dict):
            complete_tt = False
            c["malformed_set"] += 1
            continue
        number = s.get("set")
        set_numbers.append(number if base.native(number) else None)
        groups = [s] if sport == "table-tennis" else s.get("games")
        if not isinstance(groups, list) or not groups:
            c["missing_groups"] += 1
            complete_tt = False
            continue
        final_tt = (0, 0)
        for group in groups:
            if not isinstance(group, dict) or not isinstance(group.get("points"), list) or not group["points"]:
                c["empty_or_malformed_group"] += 1
                complete_tt = False
                continue
            c["groups_with_points"] += 1
            if base.obj(group.get("score")).get("serving") in (1, 2):
                c["groups_with_serving_side"] += 1
            for point in group["points"]:
                if not isinstance(point, dict) or "homePoint" not in point or "awayPoint" not in point:
                    c["malformed_points"] += 1
                    complete_tt = False
                    continue
                c["usable_points"] += 1
                if point.get("server") in (1, 2) or point.get("serving") in (1, 2):
                    c["points_with_explicit_serving_side"] += 1
                if sport == "table-tennis":
                    pair = (numeric(point["homePoint"]), numeric(point["awayPoint"]))
                    if None in pair or (pair[0]-final_tt[0], pair[1]-final_tt[1]) not in ((1, 0), (0, 1)):
                        complete_tt = False
                    if None not in pair:
                        final_tt = pair
        if sport == "table-tennis" and base.native(number):
            hs, ass = base.obj(event.get("homeScore")), base.obj(event.get("awayScore"))
            if final_tt != (hs.get(f"period{number}"), ass.get(f"period{number}")):
                complete_tt = False
        elif sport == "table-tennis":
            complete_tt = False
    return {"shape": "pointByPoint", **dict(c),
            "tt_sequence_reconciles_every_final_set": sport == "table-tennis" and complete_tt
                and set_numbers == list(range(1, expected_sets+1)),
            "tennis_full_point_sequence_proven": False,
            "server_for_every_point_proven": False}

def run(env=None, request=fetch, now=None):
    env = os.environ if env is None else env
    report = {"http_attempts": 0, "data_attempts": 0, "data_completed": 0,
              "status_may_consume_one_request": True, "receipts": [], "daily": [], "pbp": []}
    allowed_points = set()
    try:
        if (env.get("GITHUB_EVENT_NAME") != "workflow_dispatch" or env.get("GITHUB_REF") != "refs/heads/main"
                or env.get("SAP_EXTENDED_APPROVAL") != APPROVAL or env.get("SAP_FREE_NO_TOPUP_CONFIRMED") != "true"):
            raise base.Stop("not_approved_manual_main")
        key = env.get("SAP")
        if not isinstance(key, str) or not key or key.strip() != key or any(c in key for c in "\r\n"):
            raise base.Stop("sap_secret_missing_or_invalid")
        now = now or datetime.now(timezone.utc)
        report["http_attempts"] += 1
        status, _ = request(key, STATUS, frozenset())
        remaining, reset = base.status_quota(status, now)
        if remaining < MAX_DATA:
            raise base.Stop("quota_insufficient_extended")
        if (reset - now).total_seconds() <= 600:
            raise base.Stop("reset_too_near_extended")
        report["remaining_after_status_reported"] = remaining
        report["free_plan_verified"] = True

        def get(path, sport, kind):
            nonlocal remaining
            if report["data_attempts"] >= MAX_DATA or remaining <= 0:
                raise base.Stop("hard_cap")
            # Pace the documented 10 requests/minute free-plan fair-use limit.
            if request is fetch:
                time.sleep(7)
            report["data_attempts"] += 1
            report["http_attempts"] += 1
            payload, hdr = request(key, path, frozenset(allowed_points))
            left = base.header_quota(hdr, remaining, reset, first=report["data_attempts"] == 1)
            report["receipts"].append({"sport": sport, "kind": kind, "remaining": left, "observed_delta": remaining-left})
            remaining = left
            return payload

        # Do the V2 and V6 paired daily comparison first, before optional details.
        catalogs = {}
        for sport in base.SPORTS:
            v2 = get(V2_PATHS[sport], sport, "v2_daily")
            v2agg = base.summarize(v2, sport, DAY, set())
            catalogs[sport] = v2["events"]
            report["data_completed"] += 1
            report["daily"].append({"version": "V2", **v2agg})
            v6 = get(V6_PATHS[sport], sport, "v6_daily")
            report["daily"].append({"version": "V6", **v6_summary(v6, sport, catalogs[sport])})
            report["data_completed"] += 1
        for sport in ("table-tennis", "tennis"):
            picked = samples(catalogs[sport], sport)
            report["pbp"].append({"sport": sport, "candidate_count": len(picked), "target_count": 4 if sport == "table-tennis" else 2})
            for tag, e in picked:
                path = pbp_path(sport, e["id"])
                allowed_points.add(path)
                p = get(path, sport, "point_by_point")
                report["pbp"].append({"sport": sport, "sample_label": tag, **pbp_summary(p, sport, e)})
                report["data_completed"] += 1
        report["outcome"] = "COMPLETE_AGGREGATE_ONLY"
    except base.Stop as exc:
        report["outcome"] = "STOPPED"
        report["reason"] = str(exc)
    except Exception:
        report["outcome"] = "STOPPED"
        report["reason"] = "unexpected_internal_error"
    return report

def main():
    report = run()
    print(json.dumps(report, sort_keys=True))
    return 0 if report["outcome"] == "COMPLETE_AGGREGATE_ONLY" else 1

if __name__ == "__main__":
    sys.exit(main())
