"""Manual, aggregate-only SAP V2 tennis gap pilot; no database mutations."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener
import unicodedata

from scripts import sap_v2_coverage_probe as base
from tbt.services.cdb_fill_fields import extract, equivalent
from tbt.services.statistics_gapfill import identity_quarantined
from tbt.services.tiers import tier_of

DAYS = ("2026-07-01", "2026-11-10", "2026-12-29")
APPROVAL = "SAP TENNIS GAP 24"
SPORT = "/tennis"
MISSING_STATS = object()
STATUS = SPORT + "/status"
TOTAL_CAP, PAGE_CAP, DETAIL_CAP, DAILY_CAP = 24, 8, 15, 100
REPOSITORY = "BackstageTalks/tbt-data"
GROUPS = ("ITF-M", "ITF-W", "NON-ITF")
TARGET = frozenset(f"p{p}_{name}" for p in (1, 2) for name in (
    "aces", "double_faults", "first_serve_win", "second_serve_win",
    "service_points_won", "return_points_won",
    "break_point_serve_win", "break_point_return_win",
))
SINGLE_LEVELS = {"ATP", "WTA", "CHALLENGER", "ITF-M", "ITF-W"}
CATEGORY_TOURS = {
    "atp": "ATP", "wta": "WTA", "challenger": "CHALLENGER",
    "itf men": "ITF-M", "itf women": "ITF-W", "itf-m": "ITF-M", "itf-w": "ITF-W",
}


def norm(value):
    """Only Unicode composition, case and whitespace; no initials/fuzzy aliases."""
    return " ".join(unicodedata.normalize("NFC", value).casefold().split()) if isinstance(value, str) else ""


def group_of(tour):
    return tour if tour in GROUPS else "NON-ITF"


def source_tour(event):
    tournament = base.obj(event.get("tournament"))
    unique = base.obj(tournament.get("uniqueTournament"))
    raw = [base.obj(tournament.get("category")).get("name"),
           base.obj(unique.get("category")).get("name")]
    found = {CATEGORY_TOURS[norm(x)] for x in raw if norm(x) in CATEGORY_TOURS}
    return next(iter(found)) if len(found) == 1 else None


def canonical_tour(match):
    tier = tier_of({"tour": match.tour, "tournament": match.tournament,
                    "tournament_id": match.tournament_id,
                    "tournament_level": match.tournament_level,
                    "provider_context_json": match.provider_payload})
    if tier in ("ITF-M", "ITF-W"):
        return tier
    if tier == "Challenger":
        return "CHALLENGER"
    if tier == "Masters 1000" or tier.startswith("ATP "):
        return "ATP"
    if tier.startswith("WTA "):
        return "WTA"
    return None


def canonical_sets(match):
    old = match.stats or {}
    pairs = []
    missing = False
    for i in range(1, 6):
        x, y = old.get(f"p1_set{i}_games"), old.get(f"p2_set{i}_games")
        if x is None and y is None:
            missing = True
            continue
        if missing or not all(type(v) in (int, float) and 0 <= v <= 99 and v == int(v) for v in (x, y)):
            return None
        pairs.append((int(x), int(y)))
    if len(pairs) < 2:
        return None
    won = (sum(x > y for x, y in pairs), sum(y > x for x, y in pairs))
    if (won[0] == won[1] or sum(won) != len(pairs)
            or (old.get("total_sets") is not None and old["total_sets"] != len(pairs))
            or str(match.winner_id) != str(match.player1_id if won[0] > won[1] else match.player2_id)):
        return None
    return tuple(pairs)


def native_id(value):
    return base.native(value)


def canonical_key(match):
    n1, n2, tournament = norm(match.player1_name), norm(match.player2_name), norm(match.tournament)
    tour = canonical_tour(match)
    when = match.scheduled_at
    if (not match.is_completed or str(match.status).lower() not in ("finished", "completed")
            or identity_quarantined(match) or not tour or not tournament
            or not n1 or not n2 or n1 == n2 or "/" in n1 or "/" in n2
            or not match.player1_id or not match.player2_id
            or str(match.player1_id) == str(match.player2_id)
            or when.tzinfo is None or when.microsecond
            or when.astimezone(timezone.utc).date().isoformat() not in DAYS
            or (when.astimezone(timezone.utc).hour, when.minute, when.second) == (0, 0, 0)):
        return None
    return tour, int(when.timestamp()), tuple(sorted((n1, n2))), tournament


def event_record(event, day):
    if not isinstance(event, dict):
        return None
    tournament = base.obj(event.get("tournament"))
    unique = base.obj(tournament.get("uniqueTournament"))
    home, away = base.obj(event.get("homeTeam")), base.obj(event.get("awayTeam"))
    ts = event.get("startTimestamp")
    tournament_id = unique.get("id", tournament.get("id"))
    if (not all(native_id(x) for x in (event.get("id"), ts, home.get("id"), away.get("id"), tournament_id))
            or home["id"] == away["id"] or any(x.get("type") == 2 for x in (home, away))
            or base.obj(event.get("status")).get("type") != "finished"
            or not base.score_facts(event, "tennis")[2]):
        return None
    try:
        if datetime.fromtimestamp(ts, timezone.utc).date().isoformat() != day:
            return None
    except (ValueError, OverflowError, OSError):
        return None
    names = (norm(home.get("name")), norm(away.get("name")))
    tournaments = {norm(x) for x in (tournament.get("name"), unique.get("name"))} - {""}
    tour = source_tour(event)
    if (tour not in SINGLE_LEVELS or not all(names) or names[0] == names[1]
            or any("/" in s for s in names)
            or not tournaments or any("doubles" in s for s in tournaments)):
        return None
    hs, aws = event["homeScore"], event["awayScore"]
    pairs = tuple((hs[f"period{i}"], aws[f"period{i}"])
                  for i in range(1, int(hs["current"] + aws["current"]) + 1))
    winner = 1 if hs["current"] > aws["current"] else 2
    if type(event.get("winnerCode")) is not int or event["winnerCode"] != winner:
        return None
    return {"id": event["id"], "tour": tour, "ts": ts, "names": names, "pairs": pairs,
            "winner": winner, "keys": [(tour, ts, tuple(sorted(names)), t) for t in sorted(tournaments)]}


def matches_for(events_by_day, canonical):
    by_key, ids = defaultdict(list), Counter(str(m.match_id) for m in canonical)
    report = Counter()
    for match in canonical:
        k = canonical_key(match)
        if k is not None:
            by_key[k].append(match)
    records, source_ids, source_keys = [], Counter(), Counter()
    for day, events in events_by_day.items():
        for event in events:
            if isinstance(event, dict) and native_id(event.get("id")):
                source_ids[event["id"]] += 1
            r = event_record(event, day)
            if r is not None:
                records.append(r)
                source_keys.update(r["keys"])
            else:
                report["source_ineligible"] += 1
    links = []
    for r in records:
        if source_ids[r["id"]] != 1 or any(source_keys[k] != 1 for k in r["keys"]):
            report["source_duplicate_id"] += 1
            continue
        candidates = {}
        for k in r["keys"]:
            for m in by_key.get(k, []):
                candidates[str(m.match_id)] = m
        if len(candidates) != 1:
            report["canonical_missing_or_ambiguous"] += 1
            continue
        m = next(iter(candidates.values()))
        if ids[str(m.match_id)] != 1:
            report["canonical_duplicate_id"] += 1
            continue
        orientation = norm(m.player1_name) == r["names"][0]
        expected = canonical_sets(m)
        oriented = r["pairs"] if orientation else tuple((a, h) for h, a in r["pairs"])
        if expected is None or expected != oriented:
            report["score_missing_or_conflict"] += 1
            continue
        winner_id = m.player1_id if (r["winner"] == 1) == orientation else m.player2_id
        if str(winner_id) != str(m.winner_id):
            report["winner_conflict"] += 1
            continue
        links.append((r, m, orientation))
    counts = Counter(str(m.match_id) for _, m, _ in links)
    out = [(r, m, o) for r, m, o in links if counts[str(m.match_id)] == 1]
    report["duplicate_target_held"] = len(links) - len(out)
    report["exact_linked"] = len(out)
    return out, dict(report)


def sample(links):
    groups = defaultdict(list)
    for r, m, o in links:
        gap = sum((m.stats or {}).get(k) is None for k in TARGET)
        groups[group_of(r["tour"])].append((gap, r, m, o))
    picked = []
    for group in GROUPS:
        # Fixed 3 highest-gap, 2 completely observed controls; no replacement by
        # another cohort or by a request outcome. Recent and deterministic.
        rows = groups[group]
        gaps = sorted((x for x in rows if x[0]), key=lambda x: (-x[0], -x[1]["ts"], x[1]["id"]))[:3]
        controls = sorted((x for x in rows if not x[0]), key=lambda x: (-x[1]["ts"], x[1]["id"]))[:2]
        picked += [(group, "gap", r, m, o) for _, r, m, o in gaps]
        picked += [(group, "control", r, m, o) for _, r, m, o in controls]
    return picked


def analyse(payload, record, match, orientation):
    # A route-specific response is tied to a single native ID. If an explicit
    # ID is present, it must agree. No broad recursive/label-guessing parser.
    nested = base.obj(payload.get("data"))
    envelopes = [x for x in (payload, nested) if "statistics" in x]
    if len(envelopes) != 1:
        return {"shape_held": 1}
    env = envelopes[0]
    for e in (payload, env):
        for key in ("matchId", "eventId"):
            if key in e and e[key] != record["id"]:
                return {"identity_conflict": 1}
    parsed = extract(env, home_is_player1=orientation, expected_sets=len(record["pairs"]),
                     existing=match.stats)
    old = match.stats or {}
    core = {k: v for k, v in parsed.values.items() if k in TARGET}
    controls = sum(old.get(k) is not None and equivalent(k, old[k], v) for k, v in core.items())
    additions = sum(old.get(k) is None for k in core)
    family_counts = {}
    for tag, suffixes in (("aces_df", ("aces", "double_faults")),
                          ("serve_return", ("first_serve_win", "second_serve_win", "service_points_won", "return_points_won")),
                          ("bp", ("break_point_serve_win", "break_point_return_win"))):
        fields = {k: v for k, v in core.items() if k[3:] in suffixes}
        family_counts[f"null_cells_{tag}"] = sum(old.get(k) is None for k in fields) if not parsed.conflicts else 0
        family_counts[f"controls_{tag}"] = sum(old.get(k) is not None and equivalent(k, old[k], v) for k, v in fields.items()) if not parsed.conflicts else 0
    # Any family conflict quarantines the entire response in this pilot,
    # even if independent families are structurally usable.
    return {**family_counts, "observed": parsed.observed, "usable": parsed.usable,
            "conflict": int(bool(parsed.conflicts)), "core_controls": controls,
            "candidate_core_null_cells": additions if not parsed.conflicts else 0,
            "extra_candidate_null_cells": sum(old.get(k) is None for k in parsed.values if k not in TARGET)
                if not parsed.conflicts else 0,
            "nonempty": int(bool(core) and not parsed.conflicts)}


def page_continuation(payload, page):
    """Require explicit coherent pagination. No missing-page inference."""
    reported = payload.get("page")
    pages = payload.get("totalPages")
    more = payload.get("hasMore")
    if payload.get("partial") is True or payload.get("tournamentsPending", 0):
        raise base.Stop("schedule_partial")
    if reported is not None and (type(reported) is not int or reported != page):
        raise base.Stop("page_number_mismatch")
    if pages is not None and (type(pages) is not int or pages < page):
        raise base.Stop("pagination_invalid")
    if more is not None and type(more) is not bool:
        raise base.Stop("pagination_invalid")
    if pages is not None and more is not None and more != (page < pages):
        raise base.Stop("pagination_conflict")
    if payload.get("nextCursor") or payload.get("nextPage"):
        raise base.Stop("unsupported_continuation")
    # Provider may return an unpaginated events list on quieter days.
    return (page < pages) if pages is not None else more is True


def schedule_path(day, page):
    if day not in DAYS or type(page) is not int or not 1 <= page <= PAGE_CAP:
        raise base.Stop("route_denied")
    return f"{SPORT}/api/schedule/{day}?timezoneName=UTC&page={page}"


def stats_path(event_id):
    if not native_id(event_id):
        raise base.Stop("route_denied")
    return f"{SPORT}/api/match/{event_id}/statistics"


def fetch(key, path, permitted):
    if path not in permitted:
        raise base.Stop("route_denied")
    try:
        req = Request(base.BASE + path, headers={"x-api-key": key, "Accept": "application/json",
                                                "User-Agent": base.USER_AGENT})
        with build_opener(ProxyHandler({}), base.NoRedirect()).open(req, timeout=30) as resp:
            if resp.status != 200:
                raise base.Stop("unexpected_http")
            headers = dict((k.lower(), v) for k, v in resp.headers.items())
            data = resp.read(base.MAX_BYTES + 1)
        if len(data) > base.MAX_BYTES:
            raise base.Stop("response_too_large")
        return json.loads(data, object_pairs_hook=unique_json), headers
    except HTTPError as exc:
        # A missing match-statistics resource is a metered observation, not
        # a reason to abandon the sample. Never interpret its response body.
        # All other routes/statuses remain terminal.
        if exc.code == 404 and re.fullmatch(r"/tennis/api/match/[1-9][0-9]*/statistics", path):
            headers = dict((k.lower(), v) for k, v in (exc.headers or {}).items())
            exc.close()
            return MISSING_STATS, headers
        raise base.Stop(f"http_{exc.code}" if exc.code in (401, 403, 404, 429) else "http_error") from None
    except (URLError, OSError, UnicodeError, ValueError):
        raise base.Stop("network_or_json_error") from None


def unique_json(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def quota(payload, now):
    if not isinstance(payload, dict) or payload.get("success") is not True:
        raise base.Stop("status_unverified")
    plan = base.obj(payload.get("account")).get("plan")
    usage = base.obj(payload.get("usage"))
    remaining, used = usage.get("remaining"), usage.get("requests_today")
    if (not isinstance(plan, str) or plan.strip().lower() != "free"
            or usage.get("daily_limit") != DAILY_CAP or not base.count(remaining)
            or not base.count(used) or used + remaining != DAILY_CAP
            or remaining < TOTAL_CAP):
        raise base.Stop("quota_or_free_unverified")
    reset = base.utc_time(usage.get("reset_at"))
    if ((reset.hour, reset.minute, reset.second, reset.microsecond) != (0, 0, 0, 0)
            or not 900 < (reset-now).total_seconds() <= 86400):
        raise base.Stop("reset_unsafe")
    return remaining, reset


def reserve_day(now, env):
    """Reserve all 24 attempts once per UTC day using atomic private tag create.

    Never delete/reuse the tag; a crash before request or readback forfeits
    this day's pilot. This is separate from all canonical release tags/files.
    """
    day = now.date().isoformat()
    if env.get("GITHUB_REPOSITORY") != "BackstageTalks/tbt" or not env.get("GH_TOKEN"):
        raise base.Stop("private_reservation_unavailable")
    tag = f"refs/tags/blinq-sap-tennis-gap-pilot-budget24-{day}"
    def gh(*args):
        try:
            return subprocess.run(["gh", "api", *args], env={k: v for k, v in env.items() if k != "SAP"}, check=True,
                                  capture_output=True, timeout=25, text=True).stdout
        except (OSError, subprocess.SubprocessError):
            raise base.Stop("private_reservation_failed") from None
    repo = json.loads(gh(f"repos/{REPOSITORY}"))
    if repo.get("private") is not True:
        raise base.Stop("private_destination_unverified")
    default = repo.get("default_branch")
    if not isinstance(default, str) or not re.fullmatch(r"[a-zA-Z0-9._/-]+", default):
        raise base.Stop("private_ref_unverified")
    tree = json.loads(gh(f"repos/{REPOSITORY}/commits/{default}"))
    sha = tree.get("sha")
    if not isinstance(sha, str) or re.fullmatch(r"[a-f0-9]{40}", sha) is None:
        raise base.Stop("private_ref_unverified")
    # GitHub rejects an existing ref. Failure, including ambiguous response,
    # is terminal. Do not retry and do not treat an existing tag as ownership.
    created = json.loads(gh(f"repos/{REPOSITORY}/git/refs", "-X", "POST",
                            "-f", f"ref={tag}", "-f", f"sha={sha}"))
    proof = json.loads(gh(f"repos/{REPOSITORY}/git/ref/{tag.removeprefix('refs/')}"))
    for item in (created, proof):
        if item.get("ref") != tag or base.obj(item.get("object")).get("sha") != sha:
            raise base.Stop("private_reservation_unverified")
    return day


def run(canonical, *, env=None, request=fetch, reserve=reserve_day, clock=None, pause=time.sleep):
    env = os.environ if env is None else env
    clock = clock or (lambda: datetime.now(timezone.utc))
    report = {"attempts": 0, "schedule_attempts": 0, "stats_attempts": 0,
              "days": {}, "cohorts": {}, "persisted_cdb_values": 0}
    try:
        if (env.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
                or env.get("GITHUB_REPOSITORY") != "BackstageTalks/tbt"
                or env.get("GITHUB_REF") != "refs/heads/main"
                or env.get("GITHUB_RUN_ATTEMPT") != "1"
                or env.get("SAP_GAP_ENABLED") != "on"
                or env.get("SAP_GAP_APPROVAL") != APPROVAL
                or not isinstance(env.get("GITHUB_SHA"), str)
                or not re.fullmatch(r"[a-f0-9]{40}", env["GITHUB_SHA"])
                or env.get("SAP_GAP_APPROVED_SHA") != env.get("GITHUB_SHA")
                or env.get("SAP_FREE_NO_TOPUP_CONFIRMED") != "true"
                or env.get("SAP_V2_PILOT_ENABLED") == "on"
                or env.get("SAP_V6_PBP_PILOT_ENABLED") == "on"):
            raise base.Stop("not_approved_isolated_main")
        key = env.get("SAP")
        if not isinstance(key, str) or not key or key.strip() != key or any(c in key for c in "\r\n"):
            raise base.Stop("sap_secret_invalid")
        now = clock()
        if now.tzinfo is None or now.utcoffset().total_seconds() != 0:
            raise base.Stop("clock_invalid")
        midnight = datetime.combine(now.date(), datetime.min.time(), timezone.utc)
        if (now-midnight).total_seconds() >= 86400-900:
            raise base.Stop("reset_unsafe")
        day_claim = reserve(now, env)
        if day_claim != now.date().isoformat() or clock().date().isoformat() != day_claim:
            raise base.Stop("reservation_day_mismatch")
        report["reserved_attempts"] = TOTAL_CAP
        permitted = {STATUS}
        report["attempts"] += 1
        status, _ = request(key, STATUS, permitted)
        remaining, reset = quota(status, clock())
        report["remaining_reported"] = remaining

        def get(path, kind, cohort=None):
            nonlocal remaining
            # One request per seven seconds across the entire pilot.
            pause(7)
            if (clock().date().isoformat() != day_claim
                    or (reset-clock()).total_seconds() <= 30
                    or report["attempts"] >= TOTAL_CAP or remaining <= 0):
                raise base.Stop("hard_cap_or_reset")
            if report[kind + "_attempts"] >= (PAGE_CAP if kind == "schedule" else DETAIL_CAP):
                raise base.Stop("lane_cap")
            permitted.add(path)
            report["attempts"] += 1
            report[kind + "_attempts"] += 1
            if cohort is not None:
                cohort["attempted"] = cohort.get("attempted", 0) + 1
            payload, headers = request(key, path, permitted)
            remaining = base.header_quota(headers, remaining, reset, first=report["attempts"] == 2)
            report["remaining_reported"] = remaining
            if payload is MISSING_STATS and kind == "stats":
                return MISSING_STATS
            if not isinstance(payload, dict) or payload.get("success") is False:
                raise base.Stop("unexpected_response")
            return payload

        complete_days = {}
        for day in DAYS:
            page, rows = 1, []
            while True:
                p = get(schedule_path(day, page), "schedule")
                events = p.get("events")
                if not isinstance(events, list):
                    raise base.Stop("events_missing")
                rows.extend(events)
                if not page_continuation(p, page):
                    complete_days[day] = rows
                    report["days"][day] = {"pages": page, "rows": len(rows),
                                            "pagination_explicit": "totalPages" in p or "hasMore" in p}
                    break
                page += 1

        links, facts = matches_for(complete_days, canonical)
        report["identity"] = facts
        samples = sample(links)
        for group, kind, r, m, orient in samples:
            c = report["cohorts"].setdefault(group, {}).setdefault(kind, {})
            payload = get(stats_path(r["id"]), "stats", c)
            result = {"missing": 1, "nonempty": 0} if payload is MISSING_STATS else analyse(payload, r, m, orient)
            for k, v in result.items():
                c[k] = c.get(k, 0) + v
        all_counts = [c for groups in report["cohorts"].values() for c in groups.values()]
        observed = sum(c.get("observed", 0) for c in all_counts)
        usable = sum(c.get("usable", 0) for c in all_counts)
        report["usable_ratio"] = usable / observed if observed else 0
        report["gate_for_followup_review"] = (len(samples) == DETAIL_CAP
                and all(c.get("attempted", 0) == c.get("nonempty", 0) for c in all_counts)
                and not any(c.get(k, 0) for c in all_counts for k in ("conflict", "identity_conflict", "shape_held"))
                and report["usable_ratio"] >= 0.90
                and all(report["cohorts"][g]["control"].get("core_controls", 0) >= 8 for g in GROUPS)
                and all(report["cohorts"][g]["gap"].get("candidate_core_null_cells", 0) > 0 for g in GROUPS)
                and all(report["cohorts"][g]["gap"].get("null_cells_serve_return", 0) > 0
                        and report["cohorts"][g]["control"].get("controls_serve_return", 0) >= 4
                        for g in ("ITF-M", "ITF-W")))
        report["outcome"] = "COMPLETE_AGGREGATE_ONLY"
    except base.Stop as exc:
        report["outcome"], report["reason"] = "STOPPED", str(exc)
    except Exception:
        report["outcome"], report["reason"] = "STOPPED", "unexpected_internal_error"
    # Rates include actual attempted requests; an unverified response never
    # qualifies as missing or nonempty. Preserve partial evidence on STOP.
    for groups in report["cohorts"].values():
        for c in groups.values():
            attempted = c.get("attempted", 0)
            for k in ("missing", "nonempty"):
                c.setdefault(k, 0)
                c[k + "_rate"] = c[k] / attempted if attempted else 0
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--history", required=True, type=Path)
    parser.add_argument("--snapshot-report", required=True, type=Path)
    a = parser.parse_args()
    try:
        from tbt.data.history_snapshot import load_partitions
        proof = json.loads(a.snapshot_report.read_text(encoding="utf-8"))
        digest = proof.get("manifest_sha256")
        if (proof.get("schema") != 1 or proof.get("status") != "verified" or proof.get("provider_api_requests") != 0
                or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)):
            raise ValueError("snapshot_unverified")
        # Recheck local immutable snapshot evidence, not just the report.
        manifest_path = a.history / "_tbt_bundle_manifest.json"
        if hashlib.sha256(manifest_path.read_bytes()).hexdigest() != digest:
            raise ValueError("manifest_changed")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        files = manifest["files"]
        for filename in ("history_manifest.json", "history-2026.parquet"):
            expected = files[filename]["sha256"]
            with (a.history / filename).open("rb") as stream:
                actual = hashlib.file_digest(stream, "sha256").hexdigest()
            if actual != expected:
                raise ValueError("partition_changed")
        canonical = load_partitions(a.history, years=[2026])
        report = run(canonical)
    except Exception:
        report = {"outcome": "STOPPED", "reason": "snapshot_or_internal_error",
                  "persisted_cdb_values": 0}
    print(json.dumps(report, sort_keys=True))
    return 0 if report["outcome"] == "COMPLETE_AGGREGATE_ONLY" else 1


if __name__ == "__main__":
    sys.exit(main())
