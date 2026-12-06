"""Read-only preflight for a narrowly scoped primary TennisAPI denominator batch."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
import httpx
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401
from tbt.data.history_snapshot import load_partitions
from tbt.errors import ProviderError
from tbt.providers.budget import RequestBudgetExceeded
from tbt.providers.statistics import ConflictingStatisticsError, NoSupportedStatisticsError, parse_statistics
from tbt.services.statistics_enrichment import _same_canonical_stat
from tbt.services.statistics_gapfill import event_id, identity_quarantined, recent_score_identity_conflict
from tbt.tour_scope import match_is_250_plus

FIELDS = frozenset(f"p{side}_{metric}" for side in (1, 2)
                   for metric in ("service_points_total", "return_points_total"))
CONTROLS = frozenset(f"p{side}_{metric}" for side in (1, 2)
                     for metric in ("aces", "double_faults", "first_serve_win",
                                    "second_serve_win", "first_return_win", "second_return_win",
                                    "service_points_won", "return_points_won"))


def exact_identity(match, now):
    if (str(match.status).lower() not in {"finished", "completed"}
            or match.scheduled_at > now - timedelta(days=2)
            or not match.winner_id or not match_is_250_plus(match)):
        return None
    raw = match.provider_payload or {}
    identity = raw.get("_tbt_event_identity") or {}
    eid = event_id(match)
    if not isinstance(identity, dict) or not eid:
        return None
    home, away = str(identity.get("home") or ""), str(identity.get("away") or "")
    p1, p2 = str(match.player1_id or ""), str(match.player2_id or "")
    if (str(identity.get("event_id") or "") != eid or identity.get("status") != "finished"
            or not home or not away or home == away or {home, away} != {p1, p2}
            or str(match.winner_id) not in {p1, p2} or identity_quarantined(match)
            or recent_score_identity_conflict(match, now)):
        return None
    if "/" in (match.player1_name or "") or "/" in (match.player2_name or ""):
        return None
    return eid, home == p1


def plan(matches, now):
    # Reject duplicate native identities anywhere in the pinned snapshot,
    # including a duplicate outside the requested season or tour.
    census = Counter(event_id(m) for m in matches)
    match_ids = Counter(str(m.match_id) for m in matches)
    selected = []
    for match in matches:
        identity = exact_identity(match, now)
        if not identity or census[identity[0]] != 1 or match_ids[str(match.match_id)] != 1:
            continue
        stats = match.stats or {}
        gaps = {k for k in FIELDS if stats.get(k) is None}
        if gaps and len({k for k in CONTROLS if stats.get(k) is not None}) >= 4:
            selected.append((match, identity, gaps))
    return sorted(selected, key=lambda x: (-x[0].scheduled_at.year, -len(x[2]),
                                           -x[0].scheduled_at.timestamp(), str(x[0].match_id)))


def select_cohort(candidates, year):
    """Alternate tours and favor distinct tournaments before a repeat."""
    groups = defaultdict(dict)
    for candidate in candidates:
        match = candidate[0]
        if match.scheduled_at.year == year:
            tour = str(match.tour)
            tournament = str(match.tournament or "").strip().casefold()
            groups[tour].setdefault(tournament, deque()).append(candidate)
    tours = {tour: deque(tournaments.values()) for tour, tournaments in sorted(groups.items())}
    while tours:
        for tour in list(tours):
            tournaments = tours[tour]
            matches = tournaments.popleft()
            yield matches.popleft()
            if matches:
                tournaments.append(matches)
            if not tournaments:
                del tours[tour]


def stage_one(match, snapshot_identity, payload, rejection_counts=None):
    """Return only exact cross-checked NULL cells; never mutate the match."""
    def reject(reason):
        if rejection_counts is not None:
            rejection_counts[reason] += 1
        return {}

    if not isinstance(payload, dict):
        return reject("invalid_envelope")
    if not payload:
        return reject("empty_json")
    claimed = payload.get("eventId", payload.get("event_id"))
    if claimed is not None and str(claimed) != snapshot_identity[0]:
        return reject("event_identity_mismatch")
    try:
        stats = parse_statistics(payload, home_is_player1=snapshot_identity[1])
    except NoSupportedStatisticsError:
        return reject("unsupported_statistics")
    except ConflictingStatisticsError:
        return reject("provider_stat_conflict")
    except ProviderError:
        return reject("unusable_statistics")
    if not FIELDS <= stats.keys():
        return reject("missing_point_totals")
    old = match.stats or {}
    controls = {k for k in CONTROLS if old.get(k) is not None and stats.get(k) is not None}
    if len(controls) < 4:
        return reject("insufficient_overlap")
    if any(not _same_canonical_stat(k, old[k], stats[k]) for k in controls):
        return reject("canonical_control_conflict")
    if any(old.get(k) is not None and old[k] != stats[k] for k in FIELDS):
        return reject("canonical_total_conflict")
    for a,b in (("p1_service_points_total","p2_return_points_total"),
                ("p2_service_points_total","p1_return_points_total")):
        x = stats[a]
        if not (type(x) in (float,int) and x > 0 and x == int(x) and x == stats[b]):
            return reject("nonconserved_totals")
    values = {k:int(stats[k]) for k in sorted(FIELDS) if old.get(k) is None}
    return values or reject("no_null_fields")


def recent_pilot_ids(archive, now, workflow):
    """Reuse verified private usage as a 24h cooldown, not as CDB evidence."""
    from tbt.providers.quota_clock import provider_day_start

    earliest = now - timedelta(hours=24)
    archive.initialize()
    days = {provider_day_start(stamp).date().isoformat() for stamp in (earliest, now)}
    result = set()
    for day in sorted(days):
        rows, _ = archive.load_day(day)
        for row in rows:
            if (row["workflow"] != workflow or row["job"] != "verify-and-stage"
                    or row["provider"] != "tennisapi1"
                    or row["endpoint"] != "/api/tennis/event/{event}/statistics"
                    or not row["event_id"] or row["cache_hit"]):
                continue
            status, outcome = row["status"], row["outcome"]
            # Transport, quota rejection, malformed JSON and other HTTP
            # errors are not evidence of a source miss.
            known = ((status == 200 and outcome in {"data", "empty", "unchanged"})
                     or (status == 204 and outcome == "empty")
                     or (status == 404 and outcome == "http"))
            if known and earliest <= datetime.fromisoformat(row["attempted_at"]) <= now:
                result.add(str(row["event_id"]))
    return result


def collect(candidates, client, limit, now, deadline, *, recently_attempted=frozenset()):
    if not 1 <= limit <= 24:
        raise ValueError("Primary pilot limit must be 1..24")
    report = Counter()
    staged = []
    rejections = Counter()
    by_tour = Counter()
    misses = 0
    for match, identity, _ in candidates:
        if client.attempts >= limit:
            break
        if identity[0] in recently_attempted:
            report["recent_verified_response_skipped"] += 1
            continue
        if now() >= deadline:
            report["deadline"] += 1
            break
        try:
            response = client.get("https://tennisapi1.p.rapidapi.com/api/tennis/event/" + identity[0] + "/statistics")
        except RequestBudgetExceeded:
            report["budget_stop"] += 1
            break
        except httpx.RequestError:
            report["transport_stop"] += 1
            break
        if response.status_code not in (200, 204, 404):
            report["unexpected_http_stop"] += 1
            break
        tour = str(match.tour)
        if tour in {"atp", "wta"}:
            by_tour[f"{tour}_responses"] += 1
        updates = {}
        if response.status_code == 200:
            try:
                updates = stage_one(match, identity, response.json(), rejections)
            except ValueError:
                rejections["invalid_json"] += 1
        else:
            rejections["http_no_statistics"] += 1
        if updates:
            staged.append({"match_id": str(match.match_id), "stats": updates})
            report["new_values"] += len(updates)
            if tour in {"atp", "wta"}:
                by_tour[f"{tour}_new_values"] += len(updates)
            misses = 0
        else:
            report["no_accepted_values"] += 1
            misses += 1
            if misses >= 6:
                report["no_gain_stop"] += 1
                break
    report["provider_calls"] = client.attempts
    report["accepted_matches"] = len(staged)
    return staged, {**report, "sample_by_tour": dict(by_tour), "rejections": dict(rejections)}


def paid_window(now):
    from api_hourly_evening import collection_window
    from c046_morning_evidence import read_morning_publication
    from urllib.request import Request, urlopen

    repo = os.environ.get("GITHUB_REPOSITORY")
    token = os.environ.get("GITHUB_ACTIONS_READ_TOKEN")
    window = collection_window(now)
    if (repo != "BackstageTalks/tbt" or os.environ.get("GITHUB_REF") != "refs/heads/main"
            or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
            or not token or window is None or window.phase != "day"
            or now >= window.launch_deadline):
        raise SystemExit("Outside protected manual provider window; no API call")

    def get_json(url):
        request = Request(url, headers={"Authorization": "Bearer " + token,
                                       "Accept": "application/vnd.github+json"})
        with urlopen(request, timeout=15) as result:
            return json.load(result)

    if not read_morning_publication(now, repo, get_json):
        raise SystemExit("No confirmed morning offer; no API call")
    return min(window.launch_deadline, now + timedelta(minutes=5))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history-dir", type=Path, required=True)
    parser.add_argument("--collect", type=int)
    parser.add_argument("--cohort", choices=("current", "2023"), default="current")
    parser.add_argument("--private-stage", type=Path)
    parsed = parser.parse_args()
    matches = load_partitions(parsed.history_dir)
    now = datetime.now(timezone.utc)
    eligible = plan(matches, now)
    by_tour = Counter(str(m.tour) for m,_,_ in eligible)
    report = {"eligible": len(eligible), "missing_values": sum(len(x[2]) for x in eligible),
              "by_tour": by_tour, "provider_calls": 0, "production_mutated": False}
    if parsed.collect is not None:
        if not 1 <= parsed.collect <= 24 or parsed.private_stage is None:
            parser.error("A paid pilot requires a private stage path and 1..24 calls")
        from tbt.providers.guarded_rapidapi import GuardedRapidApiHttp
        from api_usage_report import PrivateArchive

        workflow = os.getenv("GITHUB_WORKFLOW")
        if not workflow or not os.getenv("BLINQ_API_USAGE_SPOOL"):
            raise SystemExit("Private usage ledger unavailable; no API call")
        try:
            recently_attempted = recent_pilot_ids(PrivateArchive(), datetime.now(timezone.utc), workflow)
        except Exception:
            raise SystemExit("Private usage history unavailable; no API call") from None
        deadline = paid_window(datetime.now(timezone.utc))
        year = now.year if parsed.cohort == "current" else int(parsed.cohort)
        choices = list(select_cohort(eligible, year))
        report.update(sample_year=year, sample_candidate_pool=len(choices))
        with GuardedRapidApiHttp(os.environ["RAPIDAPI_KEY"], "tennisapi1.p.rapidapi.com") as client:
            if client._usage_spool is None:
                raise SystemExit("Private usage spool not initialized; no API call")
            rows, sampled = collect(
                choices, client, parsed.collect, lambda: datetime.now(timezone.utc), deadline,
                recently_attempted=recently_attempted,
            )
        report.update(sampled)
        if rows:
            part = parsed.history_dir / f"history-{year}.parquet"
            with part.open("rb") as stream:
                fingerprint = hashlib.file_digest(stream, "sha256").hexdigest()
            with parsed.private_stage.open("x", encoding="utf-8") as handle:
                json.dump({"source": "tennisapi1_verified_point_totals_v1",
                           "year_digests": {str(year): fingerprint}, "rows": rows}, handle,
                          sort_keys=True, allow_nan=False)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
