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

PILOT_LIMIT = 24
SCALE_LIMIT = 96
CAMPAIGN_LIMIT = 1_000
CAMPAIGN_START = datetime(2026, 12, 6, 14, 0, 27, tzinfo=timezone.utc)
CAMPAIGN_END = CAMPAIGN_START + timedelta(days=14)
STATISTICS_ENDPOINT = "/api/tennis/event/{event}/statistics"
PILOT_WORKFLOW_PATH = "tennisapi-point-totals-pilot.yml"
TOURS = frozenset({"atp", "wta"})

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


def _statistics_attempt(row):
    return (row["provider"] == "tennisapi1" and row["endpoint"] == STATISTICS_ENDPOINT
            and not row["cache_hit"])


def _provider_days(first, now):
    from tbt.providers.quota_clock import provider_day_start

    day = provider_day_start(first).date()
    last = provider_day_start(now).date()
    while day <= last:
        yield day.isoformat()
        day += timedelta(days=1)


def _usage_rows(archive, first, now):
    archive.initialize()
    for day in _provider_days(first, now):
        rows, _ = archive.load_day(day)
        yield from rows


def _recent_statistics_ids(rows, now, *, campaign_workflow=None):
    earliest = now - timedelta(hours=24)
    result = set()
    for row in rows:
        if not _statistics_attempt(row) or not row["event_id"]:
            continue
        status, outcome = row["status"], row["outcome"]
        # Transport, quota rejection, malformed JSON and other HTTP
        # errors are not evidence of a source miss.
        known = ((status == 200 and outcome in {"data", "empty", "unchanged"})
                 or (status == 204 and outcome == "empty")
                 or (status == 404 and outcome == "http"))
        stamp = datetime.fromisoformat(row["attempted_at"])
        own_campaign = (campaign_workflow is not None
                        and row["workflow"] == campaign_workflow
                        and row["job"] == "verify-and-stage"
                        and stamp >= CAMPAIGN_START)
        if known and stamp <= now and (stamp >= earliest or own_campaign):
            result.add(str(row["event_id"]))
    return result


def recent_pilot_ids(archive, now):
    """Reuse recent private statistics responses across all workflows."""
    return _recent_statistics_ids(_usage_rows(archive, now - timedelta(hours=24), now), now)


def campaign_remaining(rows, run_listing, now, current_run, workflow):
    """Budget conservatively across this workflow's serialized manual runs."""
    if (type(run_listing.get("total_count")) is not int
            or not isinstance(run_listing.get("workflow_runs"), list)
            or run_listing["total_count"] != len(run_listing["workflow_runs"])
            or run_listing["total_count"] >= 100):
        raise ValueError("Incomplete campaign run inventory")
    listed = run_listing["workflow_runs"]
    current = [run for run in listed if int(run["id"]) == current_run]
    if len(current) != 1 or int(current[0]["run_attempt"]) != 1:
        raise ValueError("Current fresh run missing from campaign inventory")
    current_created = datetime.fromisoformat(current[0]["created_at"].replace("Z", "+00:00"))
    if not CAMPAIGN_START <= current_created <= now:
        raise ValueError("Current run outside campaign inventory")
    counts = Counter()
    for row in rows:
        if (row["workflow"] == workflow and row["job"] == "verify-and-stage"
                and _statistics_attempt(row)
                and CAMPAIGN_START <= datetime.fromisoformat(row["attempted_at"]) <= now):
            counts[(int(row["run_id"]), int(row["run_attempt"]))] += 1
    runs = set()
    used = 0
    for run in listed:
        run_id = int(run["id"])
        created = datetime.fromisoformat(run["created_at"].replace("Z", "+00:00"))
        if (created, run_id) >= (current_created, current_run) or created < CAMPAIGN_START:
            continue
        if run_id in runs or run["status"] != "completed" or created > now:
            raise ValueError("Unsettled or ambiguous earlier campaign run")
        runs.add(run_id)
        attempts = int(run["run_attempt"])
        if not 1 <= attempts <= 25:
            raise ValueError("Invalid campaign execution count")
        for attempt in range(1, attempts + 1):
            archived = counts.pop((run_id, attempt), 0)
            if archived > SCALE_LIMIT:
                raise ValueError("Invalid campaign usage shard")
            # A canceled/failing run can have an incomplete spool. A run with
            # no proven receipt could also have spent quota: reserve its full
            # bound rather than silently granting the allowance again.
            verified = archived and attempt == attempts and run["conclusion"] == "success"
            used += archived if verified else SCALE_LIMIT
    if counts:
        # Count even reruns of jobs created before the campaign. The current
        # collector never accepts paid reruns, and an unexplained receipt fails
        # closed instead of being omitted from the cap.
        raise ValueError("Campaign usage outside verified run inventory")
    return max(0, CAMPAIGN_LIMIT - used)


def collect(candidates, client, limit, now, deadline, *, recently_attempted=frozenset()):
    if not 1 <= limit <= SCALE_LIMIT:
        raise ValueError("Primary statistics limit must be 1..96")
    report = Counter()
    staged = []
    rejections = Counter()
    by_tour = Counter()
    misses = Counter()
    paused_tours = set()
    scale = limit > PILOT_LIMIT
    seen = set()
    for match, identity, _ in candidates:
        if client.attempts >= limit:
            break
        tour = str(match.tour)
        if scale and (tour not in TOURS or tour in paused_tours):
            continue
        if identity[0] in recently_attempted:
            report["recent_verified_response_skipped"] += 1
            continue
        if identity[0] in seen:
            report["duplicate_candidate_skipped"] += 1
            continue
        if now() >= deadline:
            report["deadline"] += 1
            break
        seen.add(identity[0])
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
        miss_key = tour if scale else "all"
        if tour in TOURS:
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
            if tour in TOURS:
                by_tour[f"{tour}_new_values"] += len(updates)
            misses[miss_key] = 0
        else:
            report["no_accepted_values"] += 1
            misses[miss_key] += 1
            if misses[miss_key] >= 6:
                if scale:
                    paused_tours.add(tour)
                    by_tour[f"{tour}_no_gain_pause"] += 1
                    if paused_tours != TOURS:
                        continue
                report["no_gain_stop"] += 1
                break
    report["provider_calls"] = client.attempts
    report["accepted_matches"] = len(staged)
    return staged, {**report, "sample_by_tour": dict(by_tour), "rejections": dict(rejections)}


def paid_window(now):
    from api_hourly_evening import collection_window
    from c046_morning_evidence import read_morning_publication
    repo = os.environ.get("GITHUB_REPOSITORY")
    token = os.environ.get("GITHUB_ACTIONS_READ_TOKEN")
    window = collection_window(now)
    if (repo != "BackstageTalks/tbt" or os.environ.get("GITHUB_REF") != "refs/heads/main"
            or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
            or not token or window is None or window.phase != "day"
            or now >= window.launch_deadline):
        raise SystemExit("Outside protected manual provider window; no API call")

    if not read_morning_publication(now, repo, _github_json):
        raise SystemExit("No confirmed morning offer; no API call")
    return min(window.launch_deadline, now + timedelta(minutes=5))


def _github_json(url):
    from urllib.request import Request, urlopen

    token = os.environ["GITHUB_ACTIONS_READ_TOKEN"]
    request = Request(url, headers={"Authorization": "Bearer " + token,
                                   "Accept": "application/vnd.github+json"})
    with urlopen(request, timeout=15) as result:
        return json.load(result)


def authorized_usage(archive, now, workflow):
    """Return recent IDs and remaining campaign attempts, without paid reads."""
    from urllib.parse import urlencode

    active = CAMPAIGN_START <= now < CAMPAIGN_END
    if not active:
        return recent_pilot_ids(archive, now), None
    opts = urlencode({
        "event": "workflow_dispatch", "created": ">=" + CAMPAIGN_START.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "per_page": 100,
    })
    url = ("https://api.github.com/repos/BackstageTalks/tbt/actions/workflows/"
           f"{PILOT_WORKFLOW_PATH}/runs?{opts}")
    rows = list(_usage_rows(archive, min(now - timedelta(hours=24), CAMPAIGN_START), now))
    return _recent_statistics_ids(rows, now, campaign_workflow=workflow), campaign_remaining(
        rows, _github_json(url), now, int(os.environ["GITHUB_RUN_ID"]), workflow)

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
        maximum = SCALE_LIMIT if parsed.cohort == "2023" else PILOT_LIMIT
        if not 1 <= parsed.collect <= maximum or parsed.private_stage is None:
            parser.error(f"This cohort needs a private stage path and 1..{maximum} calls")
        from tbt.providers.guarded_rapidapi import GuardedRapidApiHttp
        from api_usage_report import PrivateArchive

        workflow = os.getenv("GITHUB_WORKFLOW")
        if not workflow or not os.getenv("BLINQ_API_USAGE_SPOOL"):
            raise SystemExit("Private usage ledger unavailable; no API call")
        if os.getenv("GITHUB_RUN_ATTEMPT") != "1":
            raise SystemExit("Paid collection requires a fresh manual run")
        paid_window(datetime.now(timezone.utc))
        try:
            recently_attempted, remaining = authorized_usage(PrivateArchive(), datetime.now(timezone.utc), workflow)
        except Exception:
            raise SystemExit("Private usage or campaign inventory unavailable; no API call") from None
        if parsed.collect > PILOT_LIMIT and remaining is None:
            raise SystemExit("Outside the authorized scale-up campaign; no API call")
        if remaining is not None:
            report["campaign_remaining_before"] = remaining
            if parsed.collect > remaining:
                raise SystemExit("Request exceeds verified campaign allowance; no API call")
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
