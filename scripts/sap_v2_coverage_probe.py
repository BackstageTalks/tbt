"""Manual SportsAPI Pro V2 coverage probe. No raw-data persistence or other providers."""
from collections import Counter
from datetime import datetime, timezone
import json
import os
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

BASE = "https://api.sportsapipro.com/v2"
# Identify the application honestly, as the provider documents for urllib clients.
USER_AGENT = "BlinQ-Research-Pilot/1.0"
SPORTS = ("table-tennis", "handball", "tennis")
DATES = ("2026-07-01", "2026-11-10", "2026-12-29")
REQUESTS = tuple((sport, day) for day in DATES for sport in SPORTS)
MAX_DATA = 9
MAX_BYTES = 25_000_000
STATUS_PATH = "/tennis/status"
APPROVAL = "SAP V2 9 DATA"
STATUSES = {
    "finished", "notstarted", "inprogress", "canceled", "postponed",
    "interrupted", "suspended", "abandoned", "walkover", "retired",
}
TT_NAMES = {
    "tt elite series": "TT Elite Series",
    "czech liga pro": "Czech Liga Pro",
    "tt cup": "TT Cup",
    "setka cup": "Setka Cup",
}
# Archived accepted rows, UTC dates; source observations, not completeness truth.
TT_REFERENCE = {
    "2026-07-01": {"Czech Liga Pro": 158, "TT Cup": 84, "Setka Cup": 362},
    "2026-11-10": {"Czech Liga Pro": 24, "TT Cup": 165, "Setka Cup": 367},
}
TT_REFERENCE_NATIVE = {
    "2026-07-01": {"Czech Liga Pro": 0, "TT Cup": 0, "Setka Cup": 0},
    "2026-11-10": TT_REFERENCE["2026-11-10"],
}

class Stop(Exception):
    """Fixed diagnostic codes only."""

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def obj(value):
    return value if isinstance(value, dict) else {}

def count(value):
    return type(value) is int and value >= 0

def native(value):
    # The V2 documented native IDs are positive integers.
    return type(value) is int and value > 0

def utc_time(value):
    if not isinstance(value, str):
        raise Stop("invalid_reset")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None or dt.utcoffset().total_seconds() != 0:
            raise ValueError
        return dt
    except (ValueError, OverflowError):
        raise Stop("invalid_reset") from None

def fetch(key, path):
    allowed = {STATUS_PATH} | {
        f"/{sport}/api/schedule/{day}?timezoneName=UTC" for sport, day in REQUESTS
    }
    if path not in allowed:
        raise Stop("route_denied")
    try:
        req = Request(BASE + path, headers={"x-api-key": key, "Accept": "application/json", "User-Agent": USER_AGENT})
        # No proxy inherited from environment and no redirect/retry.
        with build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=30) as resp:
            if resp.status != 200:
                raise Stop("unexpected_http_status")
            headers = dict((k.lower(), v) for k, v in resp.headers.items())
            data = resp.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise Stop("response_too_large")
        payload = json.loads(data)
    except HTTPError as exc:
        # Never log URL, headers, body or exception text.
        raise Stop("http_" + str(exc.code) if exc.code in (401, 403, 429) else "http_error") from None
    except (URLError, OSError, UnicodeError, ValueError):
        raise Stop("network_or_json_error") from None
    if not isinstance(payload, dict) or payload.get("success") is False:
        raise Stop("unexpected_response")
    return payload, headers

def status_quota(payload, now):
    if payload.get("success") is not True:
        raise Stop("status_unverified")
    plan = obj(payload.get("account")).get("plan")
    if not isinstance(plan, str) or plan.strip().lower() != "free":
        raise Stop("not_free_plan")
    usage = obj(payload.get("usage"))
    limit, remaining = usage.get("daily_limit"), usage.get("remaining")
    used = usage.get("requests_today")
    if limit != 100 or not count(remaining) or not count(used) or used + remaining != limit:
        raise Stop("status_quota_invalid")
    if remaining < MAX_DATA:
        raise Stop("quota_insufficient")
    reset = utc_time(usage.get("reset_at"))
    seconds = (reset - now).total_seconds()
    # Do not start near a reset: nine calls could straddle a daily boundary.
    if not 360 < seconds <= 86400 or (reset.hour, reset.minute, reset.second) != (0, 0, 0):
        raise Stop("status_reset_unsafe")
    return remaining, reset

def header_quota(headers, previous, reset, first=False):
    vals = [headers.get("x-ratelimit-" + field) for field in ("limit", "remaining", "reset")]
    if not all(isinstance(v, str) for v in vals):
        raise Stop("quota_headers_missing")
    limit, left, reset_value = vals
    if limit != "100" or not re.fullmatch(r"[0-9]{1,3}", left):
        raise Stop("quota_headers_invalid")
    remaining = int(left)
    # The status call may be counted only after it reported the balance.
    if previous - remaining not in ((1, 2) if first else (1,)) or utc_time(reset_value) != reset:
        raise Stop("quota_delta_mismatch")
    return remaining

def label(sport, tournament):
    unique = obj(tournament.get("uniqueTournament"))
    category = obj(tournament.get("category"))
    upper_category = obj(unique.get("category"))
    names = [unique.get("name"), tournament.get("name")]
    names = [s.lower().strip() for s in names if isinstance(s, str)]
    categories = [category.get("name"), upper_category.get("name")]
    cats = " ".join(s.lower() for s in categories if isinstance(s, str))
    if sport == "table-tennis":
        for name in names:
            if name in TT_NAMES:
                return TT_NAMES[name]
        # Generic Liga Pro only if explicit Czech category.
        if "liga pro" in names and ("czech" in cats or "czechia" in cats):
            return "Czech Liga Pro"
        return "other_or_unknown"
    if sport == "handball":
        known = (
            ("bundesliga", "germany", "Germany Bundesliga"),
            ("starligue", "france", "France Starligue"),
            ("liga asobal", "spain", "Spain ASOBAL"),
            ("handbollsligan", "sweden", "Sweden Handbollsligan"),
            ("rema 1000", "norway", "Norway REMA 1000"),
            ("handboldligaen", "denmark", "Denmark Handboldligaen"),
            ("hth", "denmark", "Denmark Handboldligaen"),
        )
        for phrase, country, tag in known:
            if country in cats and any(phrase in name for name in names):
                return tag
        return "other_or_unknown"
    combined = " ".join(names) + " " + cats
    if "challenger" in combined:
        return "Challenger"
    if "itf" in combined:
        return "ITF"
    if "wta" in combined:
        return "WTA"
    if "atp" in combined:
        return "ATP"
    return "other_or_unknown"

def score_facts(event, sport):
    home, away = obj(event.get("homeScore")), obj(event.get("awayScore"))
    h, a = home.get("current"), away.get("current")
    final = count(h) and count(a)
    if not final:
        return False, False, False
    # Structural pairing: accept no holes, one-sided cells, or trailing zero placeholders.
    nmax = 7 if sport == "table-tennis" else 5
    pairs = []
    holes = False
    for i in range(1, nmax + 1):
        field = f"period{i}"
        x, y = home.get(field), away.get(field)
        if x is None and y is None:
            holes = True
            continue
        if holes or not count(x) or not count(y):
            return True, False, False
        pairs.append((x, y))
    if sport == "handball":
        halves = len(pairs) >= 2
        coherent = halves and sum(x for x, _ in pairs) == h and sum(y for _, y in pairs) == a
        return True, halves, coherent
    structural = bool(pairs) and len(pairs) == h + a and max(h, a) > min(h, a)
    if not structural:
        return True, False, False
    wins = (sum(x > y for x, y in pairs), sum(y > x for x, y in pairs))
    if sport == "table-tennis":
        valid = all(max(x, y) >= 11 and abs(x - y) >= 2 and
                    (max(x, y) == 11 or abs(x - y) == 2) for x, y in pairs)
    else:
        # Set games only; match tiebreaks are allowed; no partial set.
        valid = all((max(x, y) == 6 and abs(x-y) >= 2)
                    or (max(x, y) == 7 and min(x, y) in (5, 6))
                    or (max(x, y) >= 8 and abs(x-y) == 2)
                    or (max(x, y) == 10 and abs(x-y) >= 2) for x, y in pairs)
    return True, structural, valid and wins == (h, a)

def summarize(payload, sport, day, global_ids):
    events = payload.get("events")
    if not isinstance(events, list):
        raise Stop("events_missing")
    # Never fetch continuation pages. Documented tennis schedule may be paginated.
    page, pages = payload.get("page"), payload.get("totalPages")
    further = (payload.get("hasMore") is True or bool(payload.get("nextCursor"))
               or bool(payload.get("nextPage")) or (count(pages) and pages > 1))
    page_state = "continuation_required" if further else (
        "single_page_reported" if count(pages) and pages <= 1 else "not_reported")
    result = Counter(rows=len(events))
    buckets = {}
    seen = set()
    for event in events:
        if not isinstance(event, dict):
            result["malformed"] += 1
            continue
        event_id = event.get("id")
        home, away = obj(event.get("homeTeam")), obj(event.get("awayTeam"))
        tournament = obj(event.get("tournament"))
        tournament_id = obj(tournament.get("uniqueTournament")).get("id")
        if not native(tournament_id):
            tournament_id = tournament.get("id")
        timestamp = event.get("startTimestamp")
        if not native(timestamp):
            result["utc_missing"] += 1
            continue
        try:
            actual_day = datetime.fromtimestamp(timestamp, timezone.utc).date().isoformat()
        except (OverflowError, OSError, ValueError):
            result["utc_missing"] += 1
            continue
        if actual_day != day:
            result["outside_utc_day"] += 1
            continue
        result["in_utc_day"] += 1
        if native(event_id):
            if event_id in seen:
                result["duplicate_event_id"] += 1
                continue
            seen.add(event_id)
            if event_id in global_ids:
                result["repeat_id_across_dates"] += 1
            global_ids.add(event_id)
        else:
            result["event_id_missing"] += 1
        group = label(sport, tournament)
        c = buckets.setdefault(group, Counter())
        c["events"] += 1
        if native(event_id):
            c["native_event_id"] += 1
        if native(tournament_id):
            c["native_tournament_id"] += 1
        h_id, a_id = home.get("id"), away.get("id")
        if native(h_id) and native(a_id) and h_id != a_id:
            c["both_native_participant_ids"] += 1
            if native(event_id) and native(tournament_id):
                c["all_native_ids"] += 1
        if all(isinstance(x.get("name"), str) and x["name"].strip() for x in (home, away)):
            c["both_participant_names_present"] += 1
        kind = obj(event.get("status")).get("type")
        kind = kind if isinstance(kind, str) and kind in STATUSES else "unknown"
        c["status_" + kind] += 1
        if kind == "finished":
            final, periods, consistent = score_facts(event, sport)
            c["final_score_present"] += int(final)
            c["periods_structurally_complete"] += int(periods)
            c["periods_score_consistent"] += int(consistent)
    # No provider-controlled names or IDs are returned. Counts are not cross-source joins.
    summary = {"sport": sport, "utc_date": day, "page_state": page_state, "shape": dict(result),
               "leagues": {k: dict(v) for k, v in sorted(buckets.items())}}
    if sport == "table-tennis" and day in TT_REFERENCE:
        summary["archived_apish_accepted_utc_rows_not_truth"] = TT_REFERENCE[day]
        summary["archived_apish_native_pairs"] = TT_REFERENCE_NATIVE[day]
    return summary

def run(env=None, request=fetch, now=None):
    env = os.environ if env is None else env
    report = {"http_attempts": 0, "data_attempts": 0, "data_completed": 0,
              "status_may_consume_one_request": True, "receipts": [], "results": []}
    try:
        if (env.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
                or env.get("GITHUB_REF") != "refs/heads/main"
                or env.get("SAP_PILOT_APPROVAL") != APPROVAL
                or env.get("SAP_FREE_NO_TOPUP_CONFIRMED") != "true"):
            raise Stop("not_approved_manual_main")
        key = env.get("SAP")
        if not isinstance(key, str) or not key or key.strip() != key or any(c in key for c in "\r\n"):
            raise Stop("sap_secret_missing_or_invalid")
        now = now or datetime.now(timezone.utc)
        report["http_attempts"] += 1
        payload, _ = request(key, STATUS_PATH)
        remaining, reset = status_quota(payload, now)
        report["free_plan_verified"] = True
        report["remaining_after_status_reported"] = remaining
        ids = {sport: set() for sport in SPORTS}
        for sport, day in REQUESTS:
            if report["data_attempts"] >= MAX_DATA or remaining <= 0:
                raise Stop("hard_cap")
            report["data_attempts"] += 1
            report["http_attempts"] += 1
            payload, headers = request(key, f"/{sport}/api/schedule/{day}?timezoneName=UTC")
            remaining_new = header_quota(headers, remaining, reset, first=report["data_attempts"] == 1)
            report["receipts"].append({"sport": sport, "utc_date": day,
                                        "remaining": remaining_new, "observed_delta": remaining - remaining_new})
            remaining = remaining_new
            report["results"].append(summarize(payload, sport, day, ids[sport]))
            report["data_completed"] += 1
        report["outcome"] = "COMPLETE_AGGREGATE_ONLY"
    except Stop as exc:
        report["outcome"] = "STOPPED"
        # Stop reasons are constant internal strings; do not expose provider data.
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
