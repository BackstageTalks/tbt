"""Download/resume TennisApi history into private GitHub Release partitions."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from _bootstrap import ROOT
from tbt.config import settings
from tbt.errors import ProviderError
from tbt.data.history_snapshot import (
    load_partitions,
    merge_matches,
    sync_year_partition,
    _provider_event_id,
)
from tbt.data.history_safety import sanitize_history_identities, quarantine_budget, merge_trusted_history_batch
from tbt.providers.budget import RequestBudgetExceeded
from tbt.providers.shared_budget import ItfDailyExhausted, SharedBudgetExhausted, SharedBudgetUnavailable
from tbt.providers.quota_clock import daytime_history_cutoff, provider_day_start, history_window as provider_history_phase
from tbt.providers.rapidapi import RapidTennisClient
from tbt.tour_scope import match_is_250_plus, match_is_250_plus_or_native_itf, match_is_itf_like
from tbt.services.statistics_enrichment import StatisticsEnricher
from tbt.services.statistics_enrichment import STATISTICS_SCHEMA_VERSION
from tbt.services.statistics_gapfill import (
    BREAK_POINT_FIELDS, MODEL_INPUT_FIELDS, canonical_statistics_complete, event_id, identity_quarantined, lacks_model_input, missing_fields,
    recent_score_identity_conflict, retry_due,
)
from tbt.services.tennisapi_extras_enrichment import needs_extras, enrich_event_extras


from release_store import ReleaseStore
from date_window import history_window
from empty_event_order import EmptyEventOrder, TARGET_FALLBACK_BOUNDARY, selected_priority_year, utc_year
import api_pro_yield
from hourly_extras_queue import HourlyExtrasQueue, extras_yield_guard_enabled
from history_backfill import PROBE_DAYS, REQUEST_RESERVE, LegacyTwinFilter, next_task, rescan_days, split_years
from itf_enrichment_budget import ItfEnrichmentBudget, ItfEnrichmentCapReached, itf_enrichment_max, split_enrichment_priority
from audit_statistics_inventory import _quality_ready, statistics_value_change
from adaptive_statistics_queue import AdaptiveStatisticsQueue
from statistics_availability_circuit import DaytimeItfEmptyProbe, StatisticsAvailabilityCircuit
from adaptive_verified_prior import read_prior
from recover_native_event_id import candidate_days, recover_day, identity_gap_inventory, rejected_event_id_reason

# Initial priorities use recent independently read-back CDB yield:
# WTA 2021: 100 paid calls, 1,310 exact persisted CDB NULL-only cells
# (13.1 fields/call), 47 quality-ready transitions in run 43581904980.
# ATP 2024 and WTA 2023 remain historical productive priors, but their
# current eligible backlog is depleted. WTA 2025 is sampled only if
# identity and retry gates find eligible provider-native matches.
# These are initial ordering priors, not fixed quota shares: the online queue
# relearns from paid CDB gains each run, with >=25% baseline exploration.
# ATP 2025 and 2026 remain available for exploration, never guessed or forced.
VERIFIED_HIGH_YIELD_COHORTS = (("atp", 2024), ("wta", 2021), ("wta", 2023), ("wta", 2024), ("wta", 2022))


def read_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2), encoding="utf-8")
    temporary.replace(path)



def merge_match(existing, incoming):
    """Compatibility helper for one unambiguous logical match."""
    if existing is None:
        return incoming
    merged = merge_matches([existing], [incoming])
    if len(merged) != 1:
        raise ValueError("Cannot merge conflicting match identities")
    result = merged[0]
    return result if result.player1_id == incoming.player1_id else result.swapped()


def _history_identity_counter(rows):
    from collections import Counter
    return Counter(
        (
            str(match.match_id or ""),
            str(_provider_event_id(match) or ""),
            match.scheduled_at.isoformat(),
            str(match.player1_id or ""),
            str(match.player2_id or ""),
        )
        for match in rows
    )


def _merge_completed_rows(matches, completed_rows, provider_years, quarantine=None):
    """Merge a provider batch without letting one bad identity block the day."""
    before = list(matches.values()) if isinstance(matches, dict) else list(matches)
    final, accepted_incoming, safety = merge_trusted_history_batch(before, completed_rows)

    if safety.get("quarantined_rows"):
        if quarantine is not None:
            quarantine.extend(safety.get("rows") or [])
        print(json.dumps({"provider_identity_quarantine": safety}, ensure_ascii=False), flush=True)

    if isinstance(matches, dict):
        matches.clear()
        matches.update({match.match_id: match for match in final})
    else:
        matches[:] = final

    for match in accepted_incoming:
        provider_id = _provider_event_id(match)
        if provider_id is not None:
            provider_years[str(provider_id)] = (
                match.scheduled_at.astimezone(timezone.utc).year
            )

    years = {
        int(match.scheduled_at.astimezone(timezone.utc).year)
        for match in [*before, *final]
    }
    affected_years = set()
    for year in years:
        left = _history_identity_counter(
            m for m in before if m.scheduled_at.astimezone(timezone.utc).year == year
        )
        right = _history_identity_counter(
            m for m in final if m.scheduled_at.astimezone(timezone.utc).year == year
        )
        if left != right:
            affected_years.add(year)
    return affected_years


def download_days(provider, matches, progress, start, end, checkpoint, quarantine=None,
                  *, accept=None, keep_going=None):
    """Newest first. Mark a day complete only after BOTH tours succeed."""
    done = set(progress.get("completed_days", []))
    current = list(matches.values()) if isinstance(matches, dict) else list(matches)
    provider_years = {
        provider_id: match.scheduled_at.astimezone(timezone.utc).year
        for match in current
        if (provider_id := _provider_event_id(match)) is not None
    }
    day = end
    count = 0
    monthly_enabled = True
    while day >= start:
        if day.isoformat() not in done:
            # Optimization only: batch category discovery without affecting
            # per-day match fetch, identity, checkpoints, or the CDB writer.
            prefetch = getattr(provider, "prefetch_calendar_categories", None)
            if monthly_enabled and callable(prefetch):
                batch_days = []
                cursor = day
                while (cursor >= start and len(batch_days) < 5
                       and (cursor.year, cursor.month) == (day.year, day.month)):
                    if cursor.isoformat() not in done:
                        batch_days.append(cursor)
                    cursor -= timedelta(days=1)
                if len(batch_days) >= 2:
                    try:
                        prefetch(batch_days)
                        if getattr(provider, "calendar_batch_metrics", {}).get(
                                "invalid_responses", 0):
                            monthly_enabled = False
                    except RequestBudgetExceeded:
                        # This is a subclass of ProviderError. Never mask the
                        # global quota stop as an optional calendar fallback.
                        raise
                    except ProviderError:
                        # Optional monthly discovery unavailable: daily fallback.
                        monthly_enabled = False
            rows = []
            for tour in ("atp", "wta"):
                rows.extend(provider.matches_for_day(tour, day, historical=True))
                provider_events = getattr(provider, "historical_event_quarantine", None)
                if quarantine is not None and isinstance(provider_events, list) and provider_events:
                    quarantine.extend(provider_events)
                    provider_events.clear()
            completed_rows = [match for match in rows if match.is_completed]
            if accept is not None:
                completed_rows = accept(completed_rows)
            affected_years = set()
            if completed_rows:
                affected_years = _merge_completed_rows(
                    matches, completed_rows, provider_years, quarantine
                )
            done.add(day.isoformat())
            progress["completed_days"] = sorted(done)
            count += 1
            checkpoint(affected_years, count % 7 == 0)
            print(json.dumps({"completed_day": day.isoformat(), "rows": len(rows),
                              "requests": provider.request_count}), flush=True)
            if keep_going is not None and not keep_going(count, len(matches)):
                return
        day -= timedelta(days=1)



def reopen_history_gap_days(matches, progress, start, end, existing_years):
    """Re-open progress dates when a requested year is missing or catastrophically partial."""
    requested_years = set(range(start.year, end.year + 1))
    missing_years = requested_years - set(existing_years)

    represented_days = {}
    values = matches.values() if isinstance(matches, dict) else matches
    for match in values:
        match_day = match.scheduled_at.astimezone(timezone.utc).date()
        if start <= match_day <= end:
            represented_days.setdefault(match_day.year, set()).add(match_day.isoformat())

    completed_by_year = {}
    valid_completed = []
    invalid_completed = []
    for raw_day in progress.get("completed_days", []):
        try:
            parsed_day = date.fromisoformat(str(raw_day))
        except ValueError:
            invalid_completed.append(raw_day)
            continue
        valid_completed.append((raw_day, parsed_day))
        if start <= parsed_day <= end:
            completed_by_year.setdefault(parsed_day.year, set()).add(parsed_day.isoformat())

    suspicious_partial_years = set()
    partial_coverage = {}
    for year in sorted(requested_years & set(existing_years)):
        completed = completed_by_year.get(year, set())
        if len(completed) < 14:
            continue
        represented = represented_days.get(year, set())
        represented_completed = completed & represented
        ratio = len(represented_completed) / max(1, len(completed))
        # A healthy tennis year has matches on most completed calendar days.
        # Below 50% is intentionally conservative and catches catastrophic
        # partial-year uploads without re-fetching ordinary no-match days.
        if ratio < 0.50:
            suspicious_partial_years.add(year)
            partial_coverage[str(year)] = {
                "completed_days": len(completed),
                "represented_completed_days": len(represented_completed),
                "represented_ratio": round(ratio, 4),
            }

    kept_days = list(invalid_completed)
    reopened_days = []
    for raw_day, parsed_day in valid_completed:
        reopen = False
        if start <= parsed_day <= end and parsed_day.year in missing_years:
            reopen = True
        elif start <= parsed_day <= end and parsed_day.year in suspicious_partial_years:
            if parsed_day.isoformat() not in represented_days.get(parsed_day.year, set()):
                reopen = True
        if reopen:
            reopened_days.append(raw_day)
        else:
            kept_days.append(raw_day)

    if reopened_days:
        progress["completed_days"] = sorted(kept_days)
    return {
        "missing_partition_years": sorted(missing_years),
        "partial_partition_years": sorted(suspicious_partial_years),
        "partial_partition_coverage": partial_coverage,
        "reopened_days": reopened_days,
    }


def _quality_gaps(match):
    stats = getattr(match, "stats", None) or {}
    return tuple(f"{side}_{field}" for side in ("p1", "p2")
                 for field in ("service_points_won", "return_points_won")
                 if stats.get(f"{side}_{field}") is None)


def _completion_cost(match):
    stats = getattr(match, "stats", None) or {}
    if all(_quality_ready(stats, side) for side in ("p1", "p2")):
        # A row that only lacks archive detail waits for every row a model can use.
        return 5 if lacks_model_input(match) else 6
    return len(_quality_gaps(match))


def _record_targeted_statistics_outcome(segments, unavailable_reasons, match, status,
                                        requests, value_change):
    """Account for actual per-match provider spend and CDB gains by tour/year."""
    key = f"{str(match.tour or 'unknown').lower()}:{match.scheduled_at.year}"
    counts = segments.setdefault(key, Counter())
    counts["processed_matches"] += 1
    counts[f"status_{status}"] += 1
    counts["api_requests_including_retries"] += requests
    source = "api" if requests else "local_or_cache"
    if requests:
        counts["matches_with_provider_requests"] += 1
    for field in _quality_gaps(match):
        counts[f"{source}_missing_after_{field}"] += 1
    for metric in ("new_statistic_values", "new_quality_ready_rows", "new_ace_df_values"):
        value = int(value_change.get(metric, 0))
        counts[metric] += value
        counts[f"{source}_{metric}"] += value
    if status == "unavailable":
        marker = (getattr(match, "provider_payload", None) or {}).get("_tbt_statistics")
        reason = marker.get("reason") if isinstance(marker, dict) else None
        # Bound categories to the provider adapter's known coverage states;
        # never emit raw provider payloads or player identities in this report.
        if reason not in {"no_supported_fields", "missing_unambiguous_all_period",
                          "empty_whole_match_statistics", "provider_event_not_finished"}:
            reason = "unspecified"
        counts[f"unavailable_{reason}"] += 1
        unavailable_reasons[reason] += 1


def _statistics_segment_yield(segments):
    """Compact, denominator-aware outcome evidence for the next API schedule."""
    result = {}
    for key, counts in sorted(segments.items(), reverse=True):
        requests = counts["api_requests_including_retries"]
        result[key] = {
            **dict(counts),
            "api_new_statistic_values_per_1000_requests": (
                1000 * counts["api_new_statistic_values"] / requests if requests else None
            ),
            "api_new_quality_ready_rows_per_1000_requests": (
                1000 * counts["api_new_quality_ready_rows"] / requests if requests else None
            ),
        }
    return result


def _balanced_targeted_gap_order(candidates, bucket_total, bucket_ready, *, verified_prior=None):
    """Favour eligible 2025-26 NULL gaps without abandoning valuable history.

    The 20-slot deterministic baseline samples 2025-26 incomplete rates
    more often (8 slots), while retaining 6 verified recent-cohort slots,
    4 historical slots and 2 broad exploration slots. These are *baseline*
    slots, not fixed paid API quotas: the
    online adaptive queue still follows measured new CDB values per call.
    Canonical identity and provider retry/cooldown gates ran before this step.
    """
    from collections import defaultdict, deque

    # Only a separately validated, independently CDB-read-back prior is used.
    # Prior scores adjust *ordering*, never eligibility, API limits or writes.
    verified_prior = verified_prior or {}

    def observed_priority(tour, year):
        item = verified_prior.get(f"{tour}:{year}:serve_return", {})
        if not isinstance(item, dict):
            return None
        paid = int(item.get("api_requests", 0))
        fields = int(item.get("new_fields", 0))
        ready = int(item.get("full_serve_return_rows", 0))
        if paid < 12:
            return None  # insufficient paid evidence: retain historical order
        # Model-usable (quality_ready) transitions dominate raw cell volume.
        score = (100 * ready + 0.05 * fields) / paid
        return score if score > 0 else 0.0

    families = ("recent_verified", "recent_gap", "historic_verified",
                "historic_gap", "other")
    grouped = {name: defaultdict(list) for name in families}
    for candidate in candidates:
        match = candidate[-1]
        tour = str(match.tour or "unknown").lower()
        year = int(match.scheduled_at.year)
        bucket = (tour, year)
        stats = match.stats if isinstance(match.stats, dict) else {}
        incomplete_rates = not (
            _quality_ready(stats, "p1") and _quality_ready(stats, "p2")
        )
        coverage = bucket_ready[bucket] / max(1, bucket_total[bucket])
        # A still-missing 2026 row is eligible even when the *overall* year's
        # quality-ready rate exceeds 75%. Identity/cooldown gates already ran.
        # A proven productive cohort still receives the verified lane.
        if (incomplete_rates and year in (2025, 2026)
                and tour in {"atp", "wta"}):
            family = "recent_verified" if candidate[0] == 0 else "recent_gap"
        elif candidate[0] == 0:
            family = "recent_verified" if year >= 2024 else "historic_verified"
        elif (incomplete_rates and 2022 <= year <= 2023 and
              tour in {"atp", "wta"} and coverage < 0.55):
            family = "historic_gap"
        else:
            family = "other"
        grouped[family][bucket].append(candidate)

    pending = {}
    years = {}
    for family in families:
        pending[family] = {
            bucket: deque(sorted(rows, key=lambda r: (
                r[4], r[2], r[3], r[5], r[6], r[7]
            )))
            for bucket, rows in grouped[family].items()
        }

        def bucket_priority(bucket):
            observed = observed_priority(*bucket)
            # Positive CDB gains outrank stale static priors, while confirmed
            # zero-gain groups stay in the rotation with lower preference.
            if observed is not None:
                return (0 if observed > 0 else 2, -observed,
                        -bucket[1], bucket[0])
            if family == "recent_gap":
                # Lowest-coverage recent season first (2026 before ~99 % 2025).
                return (1, bucket_ready[bucket] / max(1, bucket_total[bucket]),
                        -bucket[1], bucket[0])
            prior = (VERIFIED_HIGH_YIELD_COHORTS.index(bucket)
                     if family in {"recent_verified", "historic_verified"}
                     and bucket in VERIFIED_HIGH_YIELD_COHORTS
                     else len(VERIFIED_HIGH_YIELD_COHORTS))
            return (1, prior, -bucket[1], bucket[0])

        years[family] = deque(sorted(pending[family], key=bucket_priority))

    # Interleave families so each gets early paid samples before adaptation.
    # 8 eligible 2025-26 gap slots, 6 verified recent, 4 historical and
    # 2 broad slots. This is a soft ranking, not an API allowance or limit;
    # actual provider consumption still follows online observed CDB yield.
    schedule = (
        "recent_gap", "recent_verified", "recent_gap", "historic_verified",
        "recent_gap", "recent_verified", "historic_gap", "recent_gap",
        "recent_verified", "other",
        "recent_gap", "recent_verified", "historic_verified", "recent_gap",
        "recent_verified", "recent_gap", "historic_verified", "recent_gap",
        "recent_verified", "other",
    )
    result = []
    while len(result) < len(candidates):
        advanced = False
        for family in schedule:
            if not years[family]:
                continue
            bucket = years[family].popleft()
            queue = pending[family][bucket]
            result.append(queue.popleft())
            advanced = True
            if queue:
                years[family].append(bucket)
        if not advanced:
            raise RuntimeError("Targeted gap queue stopped before consuming candidates")
    return result


def _finished_pair_matches(match):
    identity = (getattr(match, "provider_payload", None) or {}).get("_tbt_event_identity")
    if not isinstance(identity, dict) or identity.get("status") != "finished":
        return False
    home, away = identity.get("home"), identity.get("away")
    return bool(home and away and home != away
                and (home, away) in ((match.player1_id, match.player2_id),
                                     (match.player2_id, match.player1_id))
                and identity.get("event_id") and identity["event_id"] == event_id(match))


def _statistics_candidates(matches, start, end, *, targeted=False, historical_high_yield=False, target_tour=None, break_points_focus=False, verified_prior=None):
    """Prioritize verified gaps; optional high-yield historical cohort first."""
    if historical_high_yield and not targeted:
        raise ValueError("High-yield priority requires identity-checked targeted statistics")
    if verified_prior is not None and not (targeted and historical_high_yield):
        raise ValueError("Verified cohort preferences require hourly high-yield statistics")
    if break_points_focus and (not targeted or historical_high_yield):
        raise ValueError("Break-point focus is isolated targeted statistics, not the hourly adaptive queue")
    if target_tour not in (None, "atp", "wta"):
        raise ValueError("Unsupported statistics target tour")
    in_window = [
        match for match in matches
        if (match.is_completed and start <= match.scheduled_at.date() <= end
            and (not break_points_focus or match.scheduled_at.year >= 2016)
            and (target_tour is None or str(match.tour or "").lower() == target_tour))
    ]
    bucket_total = Counter()
    bucket_ready = Counter()
    for match in in_window:
        key = (str(match.tour or "unknown").lower(), int(match.scheduled_at.year))
        bucket_total[key] += 1
        stats = match.stats if isinstance(match.stats, dict) else {}
        if _quality_ready(stats, "p1") and _quality_ready(stats, "p2"):
            bucket_ready[key] += 1

    candidates = []
    skipped = Counter()
    rejected_ids = Counter()
    eligibility_by_cohort = defaultdict(Counter)
    for match in in_window:
        stats = match.stats if isinstance(match.stats, dict) else {}
        p1_ready = _quality_ready(stats, "p1")
        p2_ready = _quality_ready(stats, "p2")
        cohort = f"{str(match.tour or 'unknown').lower()}:{match.scheduled_at.year}"
        if canonical_statistics_complete(match, break_points_focus=break_points_focus):
            skipped["target_fields_present"] += 1
            eligibility_by_cohort[cohort]["target_fields_present"] += 1
            continue
        if targeted:
            if event_id(match) is None:
                rejected_ids[rejected_event_id_reason(match)] += 1
                skipped["missing_or_conflicting_event_id"] += 1
                eligibility_by_cohort[cohort]["missing_or_conflicting_event_id"] += 1
                continue
            if recent_score_identity_conflict(match) or (
                    (os.getenv("BLINQ_HOURLY_COLLECTION_PHASE") in {"primary", "historical"}
                     or os.getenv("BLINQ_CDB_FILL_AUTO") == "1")
                    and identity_quarantined(match)):
                skipped["recent_identity_conflict"] += 1
                eligibility_by_cohort[cohort]["recent_identity_conflict"] += 1
                continue
            if not retry_due(match, STATISTICS_SCHEMA_VERSION, break_points_focus=break_points_focus):
                skipped["retry_not_due"] += 1
                eligibility_by_cohort[cohort]["retry_not_due"] += 1
                continue
            eligibility_by_cohort[cohort]["eligible"] += 1
        elif p1_ready and p2_ready:
            continue
        key = (str(match.tour or "unknown").lower(), int(match.scheduled_at.year))
        coverage = bucket_ready[key] / max(1, bucket_total[key])
        populated = sum(value is not None for value in stats.values())
        partial_priority = 0 if (p1_ready or p2_ready) else 1 if populated else 2
        # Within a recent year, complete missing serve/return quality before
        # spending the same budget on ace/DF-only gaps in already-ready rows.
        # Existing complete, verified identity also saves an event-detail call.
        verified_identity = targeted and _finished_pair_matches(match)
        # Opt-in hourly only: use currently evidenced productive cohorts,
        # not the historic ATP-2025 preference after repeated zero-yield calls.
        # Prefer incomplete serve/return quality; ace/DF-only rows are explored
        # by the baseline and adaptively if empirical value warrants it.
        prior = (verified_prior or {}).get(
            f"{key[0]}:{key[1]}:serve_return", {})
        paid = int(prior.get("api_requests", 0)) if isinstance(prior, dict) else 0
        new = int(prior.get("new_fields", 0)) if isinstance(prior, dict) else 0
        observed = paid >= 12
        # Zero gain is only a *demotion*, never permanent exclusion. A fresh
        # paid gain can restore the cohort through the adaptive queue.
        high_yield = bool(historical_high_yield
                          and not (p1_ready and p2_ready)
                          and ((observed and new > 0)
                               or (key in VERIFIED_HIGH_YIELD_COHORTS
                                   and not (observed and new == 0))))
        candidates.append((
            0 if break_points_focus else (0 if high_yield else 1),
            int(not verified_identity) if break_points_focus else (-match.scheduled_at.year if targeted else coverage),
            -len(missing_fields(match, break_points_focus=True)) if break_points_focus else (int(p1_ready and p2_ready) if targeted else 0),
            partial_priority,
            int(not verified_identity) if targeted and not break_points_focus else 0,
            -populated,
            -match.scheduled_at.timestamp(),
            str(match.match_id),
            match,
        ))
    candidates.sort(key=lambda row: row[:-1])
    if historical_high_yield:
        candidates = _balanced_targeted_gap_order(
            candidates, bucket_total, bucket_ready,
            verified_prior=verified_prior)
    candidates.sort(key=lambda row: match_is_itf_like(row[-1]))
    first_1000 = candidates[:1000]
    priority_preview = dict(Counter(
        f"{str(entry[-1].tour or 'unknown').lower()}:{entry[-1].scheduled_at.year}"
        for entry in first_1000
    )) if historical_high_yield else {}
    return [row[-1] for row in candidates], {
        "window_completed": len(in_window),
        "already_quality_ready": sum(bucket_ready.values()),
        "candidate_rows": len(candidates),
        "targeted": targeted,
        "break_points_focus": break_points_focus,
        "focus_fields": ("break_point_serve_win", "break_point_return_win") if break_points_focus else ("service_points_won", "return_points_won", "aces", "double_faults"),
        "historical_high_yield": historical_high_yield,
        "preferred_verified_cohort": (
            (f"{str(candidates[0][-1].tour).lower()}:{candidates[0][-1].scheduled_at.year}:serve_return_incomplete"
             if verified_prior and candidates else "atp:2024:serve_return_incomplete")
            if historical_high_yield else None),
        "verified_high_yield_cohorts": [f"{tour}:{year}" for tour, year in VERIFIED_HIGH_YIELD_COHORTS] if historical_high_yield else [],
        "priority_policy": "6_recent_verified_8_recent_gap_3_historic_verified_1_historic_gap_2_other" if historical_high_yield else None,
        "preferred_recent_gap_years": [2025, 2026] if historical_high_yield else [],
        "verified_cohort_preference_active": bool(verified_prior) if historical_high_yield else False,
        "verified_cohort_yield_per_paid_call": {
            name: round(int(item["new_fields"]) / int(item["api_requests"]), 4)
            for name, item in sorted((verified_prior or {}).items())
            if (name.endswith(":serve_return") and isinstance(item, dict)
                and int(item.get("api_requests", 0)) >= 12)
        } if historical_high_yield else {},
        "first_1000_by_tour_year": priority_preview,
        "recent_focus_years": [2024, 2025, 2026] if historical_high_yield else [],
        "planned_recent_baseline_share_if_all_families_available": 0.7 if historical_high_yield else None,
        "skipped": dict(skipped),
        "rejected_event_id_reasons": dict(rejected_ids),
        "eligibility_by_tour_year": {
            cohort: dict(counts) for cohort, counts in sorted(eligibility_by_cohort.items())
        } if targeted else {},
        "bucket_coverage": {
            f"{tour}:{year}": {
                "completed": bucket_total[(tour, year)],
                "quality_ready": bucket_ready[(tour, year)],
                "quality_ready_rate": round(
                    bucket_ready[(tour, year)] / max(1, bucket_total[(tour, year)]), 6
                ),
            }
            for tour, year in sorted(bucket_total)
        },
    }




def _extras_candidates(matches, start, end):
    """Newest season first (2026, then 2025, ...), verified identity within year.

    The daily extras backlog must not let a previously verified old event jump
    ahead of a 2026 event. Completed/cooldown-covered matches are skipped by
    needs_extras; the queue naturally advances to older seasons when current
    season coverage is exhausted, without re-spending calls on cached markers.
    """
    rows = [m for m in matches
            if start <= m.scheduled_at.date() <= end and needs_extras(m)]
    def key(match):
        raw = match.provider_payload or {}
        ident = raw.get("_tbt_event_identity") if isinstance(raw, dict) else None
        eid = event_id(match)
        verified = (isinstance(ident, dict) and ident.get("event_id") == eid
                    and ident.get("status") == "finished"
                    and {ident.get("home"), ident.get("away")}
                    == {match.player1_id, match.player2_id})
        return (match_is_itf_like(match), -match.scheduled_at.year, int(not verified),
                -match.scheduled_at.timestamp(), str(match.match_id))
    return sorted(rows, key=key)



def _only_itf_denied(exc, match, now):
    """The remaining queue still uses the normal reservation on every call."""
    if not isinstance(exc, ItfDailyExhausted) or not match_is_itf_like(match):
        return False
    denial = getattr(exc, "denial", None)
    if not isinstance(denial, dict) or denial.get("reason") != "itf_daily_limit":
        return False
    if type(denial.get("itf_remaining")) is not int or denial["itf_remaining"] != 0:
        return False
    if not all(type(denial.get(k)) is int and denial[k] > 0
               for k in ("global_remaining", "purpose_remaining")):
        return False
    if denial["purpose_remaining"] != denial["global_remaining"]:
        return False
    try:
        measured = datetime.fromisoformat(denial["observed_at_utc"].replace("Z", "+00:00"))
    except (AttributeError, KeyError, ValueError):
        return False
    return (measured.utcoffset() == timedelta(0) and abs(now - measured) <= timedelta(seconds=60)
            and provider_day_start(measured) == provider_day_start(now)
            and provider_history_phase(measured) == provider_history_phase(now) == "day")


def _continue_regular_after_itf_cap(auto, empty_events, match):
    """Only normal auto discovery may skip an exhausted *separate* ITF run cap."""
    return bool(auto and empty_events is not None and empty_events.preferred_year is not None
                and match_is_itf_like(match))


def _record_budget_stop(report, exc):
    report["budget_stopped"] = 1
    if isinstance(exc, SharedBudgetExhausted):
        if "budget_denial" in report:
            report["prior_itf_denial"] = report["budget_denial"]
        report["budget_denial"] = exc.denial
        return exc.denial["reason"]
    return str(exc)


def auto_statistics_order(candidates, prediction_players, now, request_count=None, *, day_hit=None, policy=None,
                          preferred_year=None, target_regular_floor=None, emit_target_boundary=False):
    from collections import deque
    def within_day(match):
        # Break ties by newest UTC day. Reusable identity avoids a detail lookup.
        timestamp = match.scheduled_at.timestamp()
        rank = policy.priority(match) if policy and match.scheduled_at < recent else ()
        return (_completion_cost(match), rank, -(timestamp // 86400), not _finished_pair_matches(match), -timestamp)

    regular, itf = split_enrichment_priority(candidates)
    groups = {}
    recent = now - timedelta(days=7)
    for match in regular:
        players = {str(match.player1_id), str(match.player2_id)}
        tier = 0 if match.scheduled_at >= recent else 1 if players & prediction_players else 2
        group = groups.setdefault((target_regular_floor is not None and utc_year(match) < target_regular_floor,
                                   preferred_year is not None and utc_year(match) != preferred_year,
                                   tier, -match.scheduled_at.year), {})
        group.setdefault(str(match.tour).lower(), []).append(match)
    boundary_sent = False
    for key in sorted(groups):
        # Yield the boundary BEFORE measuring any fallback tour's request
        # counter. Early target discovery cannot be charged to that tour.
        if emit_target_boundary and target_regular_floor is not None and key[0] and not boundary_sent:
            boundary_sent = True
            yield TARGET_FALLBACK_BOUNDARY
        tours = {tour: deque(sorted(rows, key=within_day))
                 for tour, rows in groups[key].items()}
        # Balance paid attempts inside each priority/year. With one queue empty,
        # the other immediately receives the rest of the run allowance.
        spent = Counter()
        served = Counter()
        while tours:
            def priority(tour):
                weight = 3 if tour == "atp" else 2
                if policy:
                    weight *= policy.weight("main:" + tour)
                return spent[tour] / weight, served[tour] / weight, tour
            tour = min(tours, key=priority)
            before = request_count() if request_count else 0
            yield tours[tour].popleft()
            spent[tour] += request_count() - before if request_count else 1
            served[tour] += 1
            if not tours[tour]:
                del tours[tour]
    if emit_target_boundary and target_regular_floor is not None and itf and not boundary_sent:
        yield TARGET_FALLBACK_BOUNDARY
    def itf_priority(match):
        cost, *ties = within_day(match)
        # Within each gap size, keep fresh matches first. For older ITF
        # prefer evidence from this exact event, draw and day over recency.
        unproven = day_hit is not None and match.scheduled_at < recent and not day_hit(match)
        return cost, unproven, *ties

    ordered = sorted(itf, key=itf_priority)
    if not policy or policy.weight("itf:atp") == policy.weight("itf:wta"):
        yield from ordered
        return
    # Allocate actual attempts between ITF tours only within equivalent
    # freshness, completeness, proven-day and active-player priorities.
    from itertools import groupby
    def band(match):
        cost, unproven, rank, *_ = itf_priority(match)
        return cost, unproven, rank[:1]
    for _, rows in groupby(ordered, key=band):
        queues = defaultdict(deque)
        for match in rows:
            queues[str(match.tour).lower()].append(match)
        weights = {tour: policy.weight("itf:" + tour) for tour in queues}
        if len(set(weights.values())) == 1:
            yield from sorted((m for q in queues.values() for m in q), key=itf_priority)
            continue
        spent, served = Counter(), Counter()
        while queues:
            tour = min(queues, key=lambda t: (spent[t] / weights[t], served[t] / weights[t],
                                              itf_priority(queues[t][0])))
            before = request_count() if request_count else 0
            yield queues[tour].popleft()
            spent[tour] += request_count() - before if request_count else 1
            served[tour] += 1
            if not queues[tour]:
                del queues[tour]


def paid_statistics_scope(hourly_phase, include_itf="false", *, mode="statistics"):
    """Scheduled primary-phase paid statistics: 250+ only unless ITF is opted in.

    Only statistics mode is narrowed; extras keeps its own ITF ordering/cap.
    """
    if mode == "statistics" and hourly_phase == "primary" and str(include_itf).lower() != "true":
        return match_is_250_plus
    return match_is_250_plus_or_native_itf

def fallback_extras_scope(plan, run_id, max_requests):
    from hourly_extras_fallback import EARLY_EMPTY_QUEUE_MAX_REQUESTS, EARLY_EMPTY_QUEUE_REASON
    if plan.get("reason") != EARLY_EMPTY_QUEUE_REASON:
        return match_is_250_plus_or_native_itf
    if (not run_id or plan.get("run_id") != run_id or plan.get("allowed") is not True
            or type(plan.get("max_requests")) is not int
            or not 1 <= max_requests == plan["max_requests"] <= EARLY_EMPTY_QUEUE_MAX_REQUESTS):
        raise ValueError("Invalid same-run early extras plan")
    return match_is_250_plus


# Same classified singles scope as the CDB model-input census. Do not spend
# this owner-initiated block on optional archive-only data, ITF, old seasons,
# unclassified records, or calendar discovery. Existing identity/retry gates
# still determine which of these rows may actually be requested.
def critical_model_target(match):
    from cdb_coverage_inventory import dimensions
    if utc_year(match) < 2020 or match_is_itf_like(match):
        return False
    if not any((match.stats or {}).get(key) is None
               for key in MODEL_INPUT_FIELDS if key not in BREAK_POINT_FIELDS):
        return False
    tour, tier, discipline, *_ = dimensions({
        "tour": match.tour, "tournament": match.tournament,
        "tournament_id": match.tournament_id, "tournament_level": match.tournament_level,
        "provider_context_json": match.provider_payload,
    })
    tiers = {"ATP Grand Slam", "Masters 1000", "ATP 500", "ATP 250",
             "ATP Tour (historical)", "WTA Grand Slam", "WTA 1000", "WTA 500",
             "WTA 250", "WTA 125", "WTA International", "WTA Premier",
             "WTA Premier Mandatory", "WTA Premier 5", "Challenger"}
    return tour in {"atp", "wta"} and discipline == "singles" and tier in tiers


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default=None, help="Optional oldest date; overrides lookback")
    parser.add_argument("--end", default=None, help="Optional newest date; default yesterday UTC")
    parser.add_argument("--lookback-days", type=int, default=1095)
    parser.add_argument("--mode", choices=["history", "statistics", "extras", "identity"], default="history")
    parser.add_argument("--identity-max-days", type=int, default=40,
                        help="Maximum native provider calendar dates for event-ID recovery")
    parser.add_argument("--targeted-statistics", action="store_true",
                        help="Queue only identifiable missing fields whose retry is due, recent years first")
    parser.add_argument("--target-tour", choices=("atp", "wta"), default=None,
                        help="Limit statistics candidates to the selected tour; never affects history mode")
    parser.add_argument("--break-points-focus", action="store_true",
                        help="Use existing native statistics importer for BP-only NULL gaps (<=500 attempts)")
    parser.add_argument("--max-requests", type=int, default=4000)
    parser.add_argument("--history-dir", default=str(ROOT / ".cache/tbt/history"))
    parser.add_argument("--data-repository", default=os.getenv("TBT_DATA_REPOSITORY", ""))
    parser.add_argument("--release-tag", default="tbt-data-v1")
    parser.add_argument("--publish", action="store_true", help="Download/publish via gh; use the supplied serialized workflow")
    args = parser.parse_args()
    auto = os.getenv("BLINQ_CDB_FILL_AUTO") == "1"
    target_model_only = os.getenv("BLINQ_CDB_TARGET_MODEL_ONLY", "false")
    if target_model_only not in {"true", "false"}:
        parser.error("Invalid critical-model-only setting")
    target_model_only = target_model_only == "true"
    if target_model_only and (not auto or not args.targeted_statistics
            or args.mode != "statistics" or os.getenv("BLINQ_HISTORY_BACKFILL_NOW") == "true"
            or os.getenv("NIGHT_FOLLOWUP_CLAIM")):
        parser.error("Critical model scope requires ordinary auto statistics, not backfill or followup")
    if auto and (not args.targeted_statistics or args.mode != "statistics" or
                 not 1 <= args.max_requests <= 3000 or
                 not os.getenv("BLINQ_SHARED_API_BUDGET_URL") or
                 os.getenv("BLINQ_SHARED_API_BUDGET_PURPOSE") != "history"):
        parser.error("Auto requires shared history reservations and a targeted statistics cap of 1..3000")
    if args.targeted_statistics and args.mode != "statistics":
        parser.error("--targeted-statistics requires statistics mode")
    if args.target_tour and (args.mode != "statistics" or not args.targeted_statistics):
        parser.error("--target-tour requires targeted statistics mode")
    if args.break_points_focus and (args.mode != "statistics" or not args.targeted_statistics
                                    or args.max_requests > 500):
        parser.error("Break-point focus requires targeted statistics and <=500 provider attempts")
    high_yield_setting = os.environ.get("BLINQ_AUTOFILL_HIGH_YIELD", "false").lower()
    if high_yield_setting not in ("true", "false"):
        parser.error("BLINQ_AUTOFILL_HIGH_YIELD must be true or false")
    if high_yield_setting == "true" and (args.mode != "statistics" or not args.targeted_statistics):
        parser.error("High-yield priority requires targeted statistics mode")
    if args.break_points_focus and high_yield_setting == "true":
        parser.error("Break-point focus cannot modify the ordinary adaptive hourly queue")
    try:
        start, end = history_window(args.start, args.end, args.lookback_days)
    except ValueError as exc:
        parser.error(str(exc))
    if auto:
        end = datetime.now(timezone.utc).date()
    if not 1 <= args.max_requests <= 12000:
        parser.error("max-requests must be 1..12000")
    try:
        itf_budget = ItfEnrichmentBudget(itf_enrichment_max() if args.mode in {"statistics", "extras"} else 0)
    except ValueError as exc:
        parser.error(str(exc))
    if not 1 <= args.identity_max_days <= 366:
        parser.error("identity-max-days must be 1..366")
    if not settings.rapidapi_key:
        parser.error("Set RAPIDAPI_KEY before starting")
    if settings.rapidapi_host != "tennisapi1.p.rapidapi.com" or settings.rapidapi_base_url != "https://tennisapi1.p.rapidapi.com":
        parser.error("Downloader requires the subscribed tennisapi1 host and HTTPS base URL")
    directory = Path(args.history_dir)
    directory.mkdir(parents=True, exist_ok=True)
    store = None
    if args.publish:
        store = ReleaseStore(args.data_repository, args.release_tag, directory)
        if os.getenv("BLINQ_HISTORICAL_COHORT") and os.getenv("BLINQ_HOURLY_COLLECTION_PHASE") == "historical":
            # Reuse the same locked primary checkout; verify every local partition
            # against the current remote manifest before reusing its bytes.
            from cdb_global_writer_lock import verify
            verify(args.data_repository, ROOT/".cdb-global-writer-lock.json")
            remote = store._remote_bundle_files()
            inventory = {p.name for p in directory.glob("history-*.parquet")}
            if not inventory or inventory != {name for name in remote if re.fullmatch(r"history-\d{4}\.parquet",name)}:
                raise ValueError("Historical continuation partition inventory mismatch")
            for name in inventory | {"history_manifest.json","download_progress.json"}:
                if store._sha256(directory/name) != remote[name]["sha256"]:
                    raise ValueError("Historical continuation canonical checksum mismatch")
        else:
            store.download()
    # The operator-supplied --max-requests value is the only local request cap.
    # No rolling reservation ledger is used for history/statistics downloads.
    allocation = args.max_requests
    rows = load_partitions(directory) if list(directory.glob("history-*.parquet")) else []
    clean, history_safety = sanitize_history_identities(rows)
    protected_provider_ids = set()
    if history_safety.get("changed"):
        # Existing canonical IDs may be mutually incompatible, but they are
        # NOT permission to delete rows from the authoritative release.
        # Verified repair/readback for 2026 exposed six such ITF rows.
        only_ambiguous = (
            int(history_safety.get("merged_rows_removed") or 0) == 0
            and int(history_safety.get("quarantined_rows") or 0) > 0
            and not history_safety.get("duplicate_match_ids")
            and len(rows) == len(clean) + int(history_safety["quarantined_rows"])
        )
        if not only_ambiguous:
            raise ValueError(
                "Canonical history identity repair would change stored rows; "
                "review required before paid API requests"
            )
        protected_provider_ids = set(
            history_safety.get("duplicate_provider_event_ids") or []
        )
        if not protected_provider_ids:
            raise ValueError("Ambiguous identity lacks a provider collision witness")
        print(json.dumps({
            "canonical_existing_collision_quarantine": {
                "status": "PRESERVED_UNCHANGED",
                "protected_rows": history_safety["quarantined_rows"],
                "duplicate_provider_events": len(protected_provider_ids),
                "production_rows_removed": 0,
                "canonical_repair_published": False,
            }
        }, sort_keys=True), flush=True)
    # Preserve every original byte-backed canonical match in the in-memory
    # writer; merge_trusted_history_batch protects colliding pairs and
    # quarantines incoming claims. Never publish the sanitized/subset list.
    matches = rows
    if protected_provider_ids and args.mode == "identity":
        # Identity recovery may rewrite an event identifier. The conflicts
        # must first receive independent source-level adjudication.
        raise ValueError("Identity recovery blocked on unresolved existing provider IDs")
    hourly_phase = os.getenv("BLINQ_HOURLY_COLLECTION_PHASE")
    historical_key = os.getenv("BLINQ_HISTORICAL_COHORT")
    if historical_key:
        if hourly_phase != "historical" or not (args.targeted_statistics and args.publish):
            raise ValueError("Historical cohorts require the serialized hourly statistics writer")
        from historical_statistics_cohorts import keys
        oldest_primary_year = int(os.environ["BLINQ_PRIMARY_OLDEST_YEAR"])

    # Scheduled paid statistics (hourly/night primary phase) skip native ITF:
    # the 2026-12-05/06 night probe returned 100/100 empty ITF responses. ITF
    # fixtures, results and the separate ITF staging path are unchanged.
    # BLINQ_PAID_STATS_INCLUDE_ITF=true restores the previous scope.
    paid_scope = paid_statistics_scope(hourly_phase, os.getenv("BLINQ_PAID_STATS_INCLUDE_ITF", "false"),
                                       mode=args.mode)
    if args.mode == "extras" and hourly_phase == "fallback":
        extras_plan = read_json(directory / "hourly_extras_fallback_plan.json", {})
        paid_scope = fallback_extras_scope(extras_plan, os.environ.get("GITHUB_RUN_ID"), args.max_requests)

    if auto:
        from cdb_fill import family
        paid_scope = family

    def eligible_rows_for_enrichment():
        return [
            row for row in matches
            if (str(_provider_event_id(row) or "") not in protected_provider_ids
                and (historical_key in keys(row, oldest_primary_year) if historical_key else paid_scope(row)))
        ]
    progress_file = directory / "download_progress.json"
    progress = read_json(progress_file, {"schema": 1, "completed_days": []})
    if progress.get("schema") != 1:
        raise ValueError("Unsupported download progress schema")

    # Recovery guard: an interrupted/partial release upload can leave
    # download_progress.json ahead of the physical yearly parquet.
    if args.mode == "history":
        existing_years = set()
        for part in directory.glob("history-*.parquet"):
            try:
                existing_years.add(int(part.stem.split("-")[-1]))
            except (TypeError, ValueError):
                continue
        recovery = reopen_history_gap_days(matches, progress, start, end, existing_years)
        reopened_days = recovery.pop("reopened_days")
        if reopened_days:
            progress["recovery_reset"] = {
                "at": datetime.now(timezone.utc).isoformat(),
                **recovery,
                "reopened_day_count": len(reopened_days),
                "requested_start": start.isoformat(),
                "requested_end": end.isoformat(),
            }
            write_json(progress_file, progress)
            print(json.dumps({
                "warning": "completed_days_reopened_for_history_gap_recovery",
                **recovery,
                "reopened_day_count": len(reopened_days),
            }), flush=True)

    pending_years = set()
    pending_removals = set()

    progress_pending = [False]  # Backfilled days without a match still count as collected.

    def checkpoint(years, publish=False):
        if auto and not (years or pending_years or pending_removals or progress_pending[0]):
            return
        pending_years.update(years)
        for year in sorted(years):
            path, was_removed = sync_year_partition(
                matches,
                directory,
                year,
                extra_manifest={"coverage_status": "incremental_download"},
            )
            asset_name = f"history-{int(year):04d}.parquet"
            if path is not None:
                pending_removals.discard(asset_name)
            elif was_removed:
                pending_removals.add(asset_name)
        progress["updated_at"] = datetime.now(timezone.utc).isoformat()
        write_json(progress_file, progress)
        if publish and store:
            bundle = [
                directory / f"history-{y}.parquet"
                for y in sorted(pending_years)
                if (directory / f"history-{y}.parquet").is_file()
            ]
            manifest_file = directory / "history_manifest.json"
            if manifest_file.is_file():
                bundle.append(manifest_file)
            bundle.append(progress_file)
            removals = sorted(
                name
                for name in pending_removals
                if not (directory / name).is_file()
            )
            if removals:
                store.upload_bundle(bundle, remove_names=removals)
            else:
                store.upload_bundle(bundle)
            pending_years.clear()
            pending_removals.clear()
            progress_pending[0] = False

    if hourly_phase in {"primary", "fallback"} and os.getenv("BLINQ_API_AUTOFILL_STOP_AT_UTC"):
        from historical_statistics_cohorts import deadline
        clock = datetime.now(timezone.utc)
        cutoff = datetime.fromisoformat(os.environ["BLINQ_API_AUTOFILL_STOP_AT_UTC"].replace("Z","+00:00"))
        os.environ["BLINQ_API_AUTOFILL_STOP_AT_UTC"] = (deadline(clock,cutoff) or clock).isoformat()
    guard_extras_yield = extras_yield_guard_enabled(
        mode=args.mode, publish=args.publish, hourly_phase=hourly_phase,
    )
    if auto and os.getenv("BLINQ_CDB_PRIORITY_GUARD") == "1":
        from cdb_fill_priority import RefreshGuard

        class CooperativeClient(RapidTennisClient):
            def __init__(self, **kwargs):
                super().__init__(**kwargs)
                self.refresh_guard = RefreshGuard()

            def _throttle(self):
                super()._throttle()
                self.refresh_guard.check()

        provider = CooperativeClient(request_budget=None)
    else:
        provider = RapidTennisClient(request_budget=None)
    if hourly_phase in {"primary", "historical", "fallback"} or guard_extras_yield:
        from tbt.services.hourly_http_metrics import HourlyHttpMetrics

        provider.http_metrics = HourlyHttpMetrics()
    provider.request_limit = allocation
    report = Counter()
    from tbt.services.collection_yield import STATS, MARKETS, PBP, TARGETS, PRIVATE_EXTRAS_EXPECTED, paid_units
    endpoint_gains = {}
    def endpoint_calls(endpoint):
        metrics = getattr(provider, "http_metrics", None)
        return sum(metrics.endpoints.get(endpoint, {}).values()) if metrics else 0

    statistics_value = Counter()
    statistics_segments = {}
    statistics_adaptive_queue = None
    statistics_coverage_circuit = None
    statistics_unavailable_reasons = Counter()
    expected_statistics = {}
    expected_per_set = {}
    statistics_changed_years = set()
    extras_expected = {}
    extras_changed_years = set()
    extras_processed_by_year = Counter()
    provider_quarantine = []
    identity_recovered_expected = {}
    identity_changed_years = set()
    enricher = None
    empty_events = None
    deferred_started = deferred_processed = deferred_paid_requests = 0
    statistics_queue_termination = "not_started"
    statistics_queue_checkpointed = False
    budget_stop_reason = None
    primary_error = None
    primary_traceback = None
    secondary_errors = []
    try:
        if args.mode == "history":
            download_days(provider, matches, progress, start, end, checkpoint, provider_quarantine)
        elif args.mode == "identity":
            # Use the same first-party TennisApi calendar as the history collector.
            # This branch NEVER promotes cross-provider research candidates.
            attempts = progress.setdefault("identity_day_attempts", {})
            # Missing provider IDs != native-calendar eligibility. Preserve a
            # machine-readable blocker inventory on every zero-gain run.
            gaps = identity_gap_inventory(
                eligible_rows_for_enrichment(), start=start, end=end, attempts=attempts,
                max_days=args.identity_max_days)
            report["identity_gap_inventory"] = gaps
            print(json.dumps({"identity_gap_inventory": gaps}, sort_keys=True), flush=True)
            # Independent NULL-gap eligibility inventory on the SAME canonical
            # snapshot: identify productive ATP/WTA 2016-21 segments that the
            # ordinary hourly 2022+ scheduler has not yet considered. Zero API
            # calls, no provider claim promotion, and no canonical mutations.
            _, stats_snapshot = _statistics_candidates(
                eligible_rows_for_enrichment(), start, end, targeted=True)
            _, bp_snapshot = _statistics_candidates(
                eligible_rows_for_enrichment(), start, end, targeted=True,
                break_points_focus=True)
            identity_statistics_opportunity = {
                "schema": 1,
                "policy": "existing_native_identity_missing_field_cooldown_eligibility_only",
                "eligible_by_tour_year": {
                    cohort: int(counts.get("eligible", 0))
                    for cohort, counts in sorted(
                        stats_snapshot["eligibility_by_tour_year"].items())
                },
                "eligible_rows": int(stats_snapshot["candidate_rows"]),
                "bp_only_eligible_by_tour_year": {
                    cohort: int(counts.get("eligible", 0))
                    for cohort, counts in sorted(
                        bp_snapshot["eligibility_by_tour_year"].items())
                },
                "bp_only_eligible_rows": int(bp_snapshot["candidate_rows"]),
                "provider_requests": 0,
                "cdb_writes": 0,
            }
            report["identity_parallel_statistics_opportunity"] = identity_statistics_opportunity
            print(json.dumps({"identity_parallel_statistics_opportunity":
                              identity_statistics_opportunity}, sort_keys=True), flush=True)
            planned = candidate_days(eligible_rows_for_enrichment(), start=start, end=end,
                                     attempts=attempts, max_days=args.identity_max_days)
            if (len(planned) != gaps["scheduled_days"] or
                    sum(r[2] for r in planned) != gaps["scheduled_eligible_rows"]):
                raise RuntimeError("Identity calendar and blocker audit disagree")
            report["identity_candidate_days"] = len(planned)
            report["identity_candidate_rows"] = sum(row[2] for row in planned)
            changed = set()
            for index, (day, tours, _total) in enumerate(planned, 1):
                requests_before = provider.request_count
                source_rows = []
                for tour in tours:
                    source_rows.extend(provider.matches_for_day(tour, day, historical=True))
                before_stats = {
                    str(m.match_id): dict(m.stats or {})
                    for m in matches
                    if m.is_completed and m.scheduled_at.astimezone(timezone.utc).date() == day
                }
                updates, outcomes = recover_day(matches, source_rows, day=day)
                for mid, row in updates.items():
                    row["stats_before"] = before_stats[mid]
                    identity_recovered_expected[mid] = row
                    changed.add(row["year"])
                    identity_changed_years.add(row["year"])
                for key, amount in outcomes.items():
                    if isinstance(amount, int) and not isinstance(amount, bool):
                        report["identity_" + key] += amount
                attempts[day.isoformat()] = {
                    "at": datetime.now(timezone.utc).isoformat(),
                    "recovered": len(updates),
                    "api_requests": provider.request_count - requests_before,
                }
                report["identity_scanned_days"] += 1
                # Reuse the only approved publisher, checkpoint and writer lock.
                if index % 10 == 0:
                    checkpoint(changed, True)
                    changed.clear()
            checkpoint(changed, True)
        elif args.mode == "extras":
            changed = set()
            pending = _extras_candidates(eligible_rows_for_enrichment(), start, end)
            report["extras_candidate_rows"] = len(pending)
            report["extras_candidate_rows_by_year"] = dict(Counter(
                str(m.scheduled_at.year) for m in pending
            ))
            report["extras_priority_policy"] = "non_itf_first_then_newest_season_and_verified_identity"
            report["extras_first_100_by_year"] = dict(Counter(
                str(m.scheduled_at.year) for m in pending[:100]
            ))
            # Direct scheduled and manual publication must not drain the day
            # on empty responses just because they did not enter via fallback.
            recovery = HourlyExtrasQueue(pending, TARGETS["extras"]) if guard_extras_yield else None
            for index, match in enumerate(recovery if recovery is not None else pending, 1):
                before = dict(match.provider_payload or {})
                before_calls = provider.request_count
                endpoint_before = {key: endpoint_calls(key) for key in (MARKETS, PBP)}
                try:
                    with itf_budget.for_candidate(provider, match):
                        outcome = enrich_event_extras(match, provider)
                    report["extras_" + outcome["status"]] += 1
                    if outcome["status"] == "processed":
                        extras_processed_by_year[str(match.scheduled_at.year)] += 1
                    for field in ("markets", "pbp"):
                        report[f"extras_{field}_{outcome[field]}"] += 1
                    if outcome.get("market_fallback_attempted"):
                        report["extras_provider5_fallback_attempted"] += 1
                        if outcome["markets"] == "available":
                            report["extras_provider5_winner_available"] += 1
                except ItfEnrichmentCapReached:
                    report["itf_enrichment_cap_reached"] = 1
                    break
                except RequestBudgetExceeded:
                    # Reaching the allocated API cap is a normal checkpoint stop,
                    # not a rejected provider event. The outer handler saves progress.
                    raise
                except ProviderError as exc:
                    report["extras_rejected"] += 1
                    print(json.dumps({"extras_rejected_count": report["extras_rejected"],
                                      "reason_type": type(exc).__name__}), flush=True)
                    if report["extras_rejected"] >= 25:
                        raise RuntimeError("Too many rejected extras events; fail closed") from exc
                finally:
                    if (match.provider_payload or {}) != before:
                        year = match.scheduled_at.year
                        changed.add(year)
                        pending_years.add(year)
                        extras_changed_years.add(year)
                        raw = match.provider_payload or {}
                        observed = {key: raw[key] for key in
                                    ("_tbt_tennisapi_markets", "_tbt_tennisapi_pbp")
                                    if key in raw and before.get(key) != raw[key]}
                        if observed:
                            extras_expected[str(match.match_id)] = observed
                            for field, marker in observed.items():
                                endpoint = PBP if field.endswith("_pbp") else MARKETS
                                if marker.get("status") == "available" and endpoint_calls(endpoint) > endpoint_before[endpoint]:
                                    endpoint_gains.setdefault(endpoint, Counter())["extras"] += 1
                    report["extras_requests"] += provider.request_count - before_calls
                if recovery is not None:
                    positive = sum(values.get("extras", 0) for values in endpoint_gains.values())
                    recovery.observe(report["extras_requests"], positive)
                    if recovery.blocked:
                        report["extras_low_yield_cohorts_skipped"] = len(recovery.blocked)
                    if recovery.stopped:
                        report["extras_low_yield_stop"] = 1
                        break
                if index % 40 == 0:
                    checkpoint(changed, True)
                    changed.clear()
            checkpoint(changed, True)
        else:
            enricher = StatisticsEnricher(provider, directory / "statistics_cache.sqlite",
                                         targeted=args.targeted_statistics,
                                         break_points_focus=args.break_points_focus)
            enricher.quarantine_identity = hourly_phase in {"primary", "historical"} or os.getenv("BLINQ_CDB_FILL_AUTO") == "1"
            changed = set()
            # Load CDB-verified cohort evidence BEFORE choosing the initial
            # baseline order, not only after the paid queue has been built.
            prior = {}
            if args.targeted_statistics and high_yield_setting == "true":
                prior_path = os.getenv("BLINQ_ADAPTIVE_VERIFIED_PRIOR_FILE", "").strip()
                prior = read_prior(prior_path, parser_version=STATISTICS_SCHEMA_VERSION)
            statistics_candidates, statistics_plan = _statistics_candidates(
                eligible_rows_for_enrichment(), start, end, targeted=args.targeted_statistics,
                historical_high_yield=high_yield_setting == "true",
                target_tour=args.target_tour, break_points_focus=args.break_points_focus,
                verified_prior=prior if high_yield_setting == "true" else None)
            if target_model_only:
                before_scope = len(statistics_candidates)
                statistics_candidates = [m for m in statistics_candidates if critical_model_target(m)]
                statistics_plan["critical_model_only"] = True
                statistics_plan["critical_model_candidate_rows"] = len(statistics_candidates)
                statistics_plan["outside_critical_model_scope"] = before_scope - len(statistics_candidates)
                report["statistics_target_model_only"] = True
                report["statistics_target_model_candidate_rows"] = len(statistics_candidates)
            normal_statistics, itf_statistics = split_enrichment_priority(statistics_candidates)
            clock = datetime.now(timezone.utc)
            daytime_itf_probe = (
                DaytimeItfEmptyProbe(id(match) for match in itf_statistics)
                if (hourly_phase == "primary" and args.publish and args.targeted_statistics
                    and high_yield_setting == "true" and provider_history_phase(clock) == "day"
                    and os.getenv("BLINQ_API_AUTOFILL_STOP_AT_UTC") == daytime_history_cutoff(clock).isoformat())
                else None
            )
            write_json(directory / "statistics_gap_plan.json", statistics_plan)
            report["statistics_candidate_rows"] = int(statistics_plan["candidate_rows"])
            report["statistics_already_quality_ready"] = int(statistics_plan["already_quality_ready"])
            # Only the scheduled hourly high-yield mode self-tunes; manual
            # statistics requests retain their existing deterministic order.
            if args.targeted_statistics and high_yield_setting == "true":
                priority_ids = set()
                if hourly_phase == "primary" and args.publish and normal_statistics:
                    from historical_statistics_cohorts import primary_priority
                    priority_ids = primary_priority(normal_statistics, args.data_repository)
                statistics_adaptive_queue = AdaptiveStatisticsQueue(
                    statistics_candidates, statistics_plan["bucket_coverage"],
                    verified_prior=prior, priority_ids=priority_ids,
                    tail_ids=(id(match) for match in itf_statistics))
                statistics_plan["online_adaptive_priority"] = True
                # Previous independently verified CDB no-gain cohorts allow
                # a smaller cross-tour recovery probe. The circuit falls back
                # to the ordinary 120-match evidence window on any gain or
                # when the prior is missing, incompatible or insufficient.
                eligible_cohorts = {
                    (str(match.tour or "unknown").lower(), int(match.scheduled_at.year))
                    for match in statistics_candidates
                }
                statistics_coverage_circuit = StatisticsAvailabilityCircuit(
                    verified_prior=prior, eligible_cohorts=eligible_cohorts)
            print(json.dumps({"statistics_gap_plan": statistics_plan}, ensure_ascii=False), flush=True)
            processed = 0
            paid_statistics = (statistics_adaptive_queue if statistics_adaptive_queue is not None
                               else statistics_candidates)
            if os.getenv("BLINQ_CDB_FILL_AUTO") == "1":
                from enrich_ace_history import _feed_player_ids
                players = _feed_player_ids(read_json(Path(os.environ["CDB_FILL_FEED"]), {}))
                selected_year = selected_priority_year(
                    clock, provider_history_phase(clock),
                    explicit_backfill=os.getenv("BLINQ_HISTORY_BACKFILL_NOW") == "true",
                    followup=bool(os.getenv("NIGHT_FOLLOWUP_CLAIM")),
                    configured=os.getenv("BLINQ_CDB_PRIORITY_YEAR"))
                # Explicit default-OFF owner coverage lane. No override of an
                # explicitly older selected year, manual backfill or followup.
                target_floor = (2020 if target_model_only or (
                                os.getenv("BLINQ_CDB_TARGET_REGULAR_FIRST") == "on"
                                and selected_year is not None and selected_year >= 2020) else None)
                report["statistics_target_regular_floor"] = target_floor
                paid_statistics = EmptyEventOrder(
                    statistics_candidates, matches, clock,
                    stop_empty_day=(os.getenv("BLINQ_HISTORY_BACKFILL_NOW") != "true"
                                    and not os.getenv("NIGHT_FOLLOWUP_CLAIM")),
                    # The bounded discovery rotation must also protect daytime
                    # from a prefix consisting entirely of an older cohort.
                    diverse_night_probe=selected_year is not None, preferred_year=selected_year,
                    target_regular_floor=target_floor)
                if selected_year is not None:
                    report["statistics_priority_match_year"] = selected_year
                if paid_statistics.stop_empty_day and os.getenv("CDB_YIELD_INPUT"):
                    paid_statistics.policy = api_pro_yield.load(provider_history_phase(clock), players)
                paid_statistics.candidates = auto_statistics_order(
                    statistics_candidates, players, clock, lambda: provider.request_count,
                    day_hit=paid_statistics.has_day_hit if paid_statistics.stop_empty_day else None,
                    policy=paid_statistics.policy, preferred_year=selected_year, target_regular_floor=target_floor,
                    emit_target_boundary=target_floor is not None)
            itf_denied = False
            itf_run_cap_deferred = False
            empty_events = paid_statistics if auto else None
            # Crons backfill first at night only. By day a block follows an exhausted
            # queue, never close to a tennis refresh, or the owner starts one by hand.
            task, block = next_task(progress, clock.date(), matches) if auto else (None, None)
            phases = {"night"} | ({"day"} if os.getenv("BLINQ_HISTORY_BACKFILL_NOW") == "true" else set())
            backfill_due = bool(block) and provider_history_phase(clock) in phases
            queue_done = False
            # The verified child spends its bounded allowance on statistics only.
            followup = auto and bool(os.getenv("NIGHT_FOLLOWUP_CLAIM"))
            if followup or target_model_only:
                backfill_due = False
            # Ordinary night auto runs use the same bounded, diverse discovery
            # queue as daytime. Keep explicit calendar backfill and its reserve
            # unchanged; the child remains statistics-only.
            night_statistics_first = auto and backfill_due and "day" not in phases
            if auto:
                report["night_statistics_first"] = int(night_statistics_first)
            unsafe_statistics_attempt = False
            statistics_queue_termination = "running"
            for match in paid_statistics:
                if target_model_only and not critical_model_target(match):
                    raise RuntimeError("Out-of-scope critical model statistics candidate")
                # Preserve the calendar reserve. Only explicit backfill
                # transfers before the first deferred probe.
                if backfill_due and ((empty_events.deferred_asked and not night_statistics_first) or (
                        allocation > REQUEST_RESERVE
                        and provider.request_count >= allocation - REQUEST_RESERVE)):
                    # A calendar day costs six calls and may prove statistics already paid for.
                    statistics_queue_termination = "backfill_transfer"
                    break
                if (itf_denied or itf_run_cap_deferred) and match_is_itf_like(match):
                    report["itf_after_run_cap_skipped" if itf_run_cap_deferred
                           else "itf_after_denial_skipped"] += 1
                    continue
                if daytime_itf_probe is not None and daytime_itf_probe.defer(match):
                    # No attempt, no write, no new cooldown marker: this row
                    # remains eligible on the next natural run.
                    statistics_adaptive_queue.record(match, 0, {})
                    report["daytime_itf_empty_deferred"] += 1
                    continue
                processed += 1
                stats_before = dict(match.stats or {})
                per_set_before = (match.provider_payload or {}).get("_tbt_statistics_by_set")
                requests_before = provider.request_count
                prior_stats_calls = endpoint_calls(STATS)
                deferred_trial = auto and empty_events.is_deferred_trial
                try:
                    with itf_budget.for_candidate(provider, match):
                        if deferred_trial:
                            deferred_started += 1
                        status = enricher.enrich(match)
                    if deferred_trial:
                        deferred_processed += 1
                except ItfEnrichmentCapReached:
                    report["itf_enrichment_cap_reached"] = 1
                    statistics_queue_termination = "itf_run_cap"
                    # A blocked retry may follow actual HTTP attempts. Keep
                    # observed paid totals and the adaptive audit reconciled.
                    if statistics_adaptive_queue is not None:
                        statistics_adaptive_queue.record(match, provider.request_count - requests_before, {})
                    # The ordinary scan can encounter ITF after deferring all
                    # regular candidates but BEFORE the deferred regular probes.
                    # Never spend beyond the ITF cap; skip only that scope.
                    # Global/purpose/deadline errors still propagate below.
                    if _continue_regular_after_itf_cap(auto, empty_events, match):
                        itf_run_cap_deferred = True
                        report["itf_run_cap_regular_continuation"] = 1
                        continue
                    break
                except RequestBudgetExceeded as exc:
                    if statistics_adaptive_queue is not None:
                        statistics_adaptive_queue.record(match, provider.request_count - requests_before, {})
                    if auto and _only_itf_denied(exc, match, datetime.now(timezone.utc)):
                        report["budget_denial"] = exc.denial
                        report["itf_daily_limit_reached"] = 1
                        itf_denied = True
                        continue
                    raise
                finally:
                    if auto and empty_events.policy:
                        empty_events.policy.record(match, stats_before, provider.request_count - requests_before)
                    if deferred_trial:
                        deferred_paid_requests += provider.request_count - requests_before
                if auto:
                    marker = (match.provider_payload or {}).get("_tbt_statistics") or {}
                    reason = marker.get("reason") if isinstance(marker, dict) else None
                    unsafe_statistics_attempt |= (
                        status not in {"available", "enriched", "cached", "canonical_stats_complete", "unavailable"}
                        or (status == "unavailable" and
                            reason not in {"empty_whole_match_statistics", "no_supported_fields"}))
                if endpoint_calls(STATS) > prior_stats_calls:
                    endpoint_gains.setdefault(STATS, Counter()).update(paid_units(stats_before, match.stats or {}))
                if historical_key:
                    report["historical_processed"] += 1
                    if provider.request_count > requests_before:
                        report["historical_paid_responses"] += 1
                        reason = ((match.provider_payload or {}).get("_tbt_statistics") or {}).get("reason")
                        if status == "conflict" or reason == "empty_whole_match_statistics":
                            report["historical_paid_bad"] += 1
                per_set_after = (match.provider_payload or {}).get("_tbt_statistics_by_set")
                if args.targeted_statistics and per_set_after and per_set_before != per_set_after:
                    expected_per_set[str(match.match_id)] = per_set_after
                value_change = statistics_value_change(stats_before, match.stats)
                if daytime_itf_probe is not None:
                    daytime_itf_probe.observe(
                        match, status, endpoint_calls(STATS) - prior_stats_calls,
                        value_change["new_statistic_values"],
                    )
                if args.targeted_statistics and value_change["new_statistic_values"]:
                    expected_statistics[str(match.match_id)] = {
                        key: value for key, value in match.stats.items()
                        if value is not None and stats_before.get(key) is None
                    }
                statistics_value.update(value_change)
                source = "api" if provider.request_count > requests_before else "local_or_cache"
                statistics_value[source + "_new_quality_ready_rows"] += value_change["new_quality_ready_rows"]
                statistics_value[source + "_new_statistic_values"] += value_change["new_statistic_values"]
                if args.targeted_statistics:
                    _record_targeted_statistics_outcome(
                        statistics_segments, statistics_unavailable_reasons,
                        match, status, provider.request_count - requests_before, value_change,
                    )
                    if statistics_adaptive_queue is not None:
                        statistics_adaptive_queue.record(
                            match, provider.request_count - requests_before, value_change)
                report[status] += 1
                if status in {"enriched", "unavailable", "conflict"} or (auto and status == "available"):
                    statistics_changed_years.add(match.scheduled_at.year)
                    changed.add(match.scheduled_at.year)
                    pending_years.add(match.scheduled_at.year)
                    if processed % (250 if args.targeted_statistics else 50) == 0:
                        checkpoint(changed, True)
                        changed.clear()
                if getattr(provider, "refresh_guard", None) is not None:
                    provider.refresh_guard.check()  # completed cache rows also reach the checkpoint
                # Only the scheduled, adaptive high-yield statistics route can
                # pause on cross-tour evidence of near-universal paid misses.
                # Record the already-processed row before stopping. The normal
                # checkpoint and independent read-back still run unchanged.
                priority_pending = statistics_adaptive_queue is not None and statistics_adaptive_queue.priority_remaining
                if (hourly_phase == "primary" and not priority_pending and provider.request_count >= 100
                        and statistics_value["api_new_statistic_values"] < provider.request_count):
                    report["primary_low_paid_yield"] = 1
                    statistics_queue_termination = "adaptive_low_yield"
                    break
                if (not priority_pending and statistics_coverage_circuit is not None
                        and statistics_coverage_circuit.observe(
                            match, status, provider.request_count - requests_before,
                            value_change)):
                    report["statistics_availability_circuit_open"] += 1
                    print(json.dumps({
                        "statistics_availability_circuit": statistics_coverage_circuit.summary(),
                    }, sort_keys=True), flush=True)
                    statistics_queue_termination = "availability_circuit"
                    break
            else:
                queue_done = True
                statistics_queue_termination = (
                    "itf_run_cap" if itf_run_cap_deferred else
                    "itf_denied" if itf_denied else
                    "prior_empty_probe_limit" if auto and empty_events.not_asked else
                    "ordinary_exhausted")
            checkpoint(changed, True)
            statistics_queue_checkpointed = True
            if auto:
                report["eligible_queue_empty"] = int(queue_done and not itf_denied
                                                      and not itf_run_cap_deferred
                                                      and not empty_events.not_asked)
                now = datetime.now(timezone.utc)
                backfill_due = (backfill_due and not itf_denied
                                and provider_history_phase(now) in phases)
                # Existing night/manual backfill stays unchanged. A naturally exhausted
                # zero-gain statistics queue may use one bounded calendar block in the
                # daytime window too. Its new matches feed the statistics of the next runs.
                if not target_model_only and not followup and not backfill_due and "day" not in phases:
                    from api_hourly_evening import closeout_budget_remaining, day_calendar_limit
                    last = provider._shared_reservation.last_budget or {}
                    if not last and provider.request_count == 0:
                        try:
                            last = json.loads(os.getenv("CDB_FILL_OPENING_BUDGET", "{}"))
                        except (TypeError, ValueError):
                            last = {}
                    remaining = closeout_budget_remaining(now, last)
                    new_limit = day_calendar_limit(
                        now, cutoff=os.getenv("BLINQ_API_AUTOFILL_STOP_AT_UTC", ""),
                        morning_confirmed=os.getenv("BLINQ_CDB_FILL_MORNING_CONFIRMED") == "true",
                        queue_exhausted=queue_done and not itf_run_cap_deferred, itf_denied=itf_denied,
                        unsafe_attempt=unsafe_statistics_attempt,
                        useful_gain=bool(statistics_value["new_statistic_values"] or
                                         expected_statistics or expected_per_set),
                        has_block=bool(block), paid=provider.request_count,
                        allocation=allocation, remaining=remaining)
                    if new_limit is not None:
                        report["closeout_calendar_fallback"] = 1
                        report["closeout_calendar_call_cap"] = new_limit - provider.request_count
                        provider.request_limit = new_limit
                        backfill_due = True
                if backfill_due and task == "rescan":
                    calls_before, counts = provider.request_count, {}
                    progress_pending[0] = True
                    try:
                        rescan_days(provider, matches, block, progress, years=pending_years,
                                    provider_id=_provider_event_id, counts=counts)
                    except RequestBudgetExceeded:
                        raise
                    except ProviderError as exc:
                        report["backfill_provider_error"] = 1
                        print(json.dumps({"rescan_stopped": type(exc).__name__}), flush=True)
                    finally:
                        report.update({"rescan_" + name: value for name, value in counts.items()})
                        report["rescan_requests"] = provider.request_count - calls_before
                    # The independent readback compares these partitions with the release too.
                    statistics_changed_years.update(pending_years)
                    checkpoint(set(pending_years), True)
                elif backfill_due:
                    near, rest = split_years(matches, block)
                    twins = LegacyTwinFilter(near, elsewhere=rest, provider_id=_provider_event_id)
                    near_before = len(near)
                    days_done = set(progress["completed_days"])
                    before, days_before = len(matches), len(progress["completed_days"])
                    calls_before = provider.request_count

                    def save_days(years, _publish):
                        # One release write per block: every write costs dozens of GitHub requests.
                        progress_pending[0] = True
                        pending_years.update(years)
                        matches[:] = rest + near
                        # Undecided pairs stay out of the CDB but remain on record.
                        review = {row["match_id"]: row for row in progress.get("backfill_review", [])}
                        review.update((row["match_id"], row) for row in twins.review)
                        progress["backfill_review"] = list(review.values())
                        fact_days = set(progress.get("fact_days", [])) | (
                            set(progress["completed_days"]) - days_done)
                        progress["fact_days"] = sorted(fact_days)
                        progress.setdefault("legacy_event_links", {}).update(twins.links)

                    trial_days = PROBE_DAYS
                    if auto and empty_events.policy:
                        trial_days = empty_events.policy.trial_days(PROBE_DAYS)
                        report["calendar_trial_days"] = trial_days
                    try:
                        download_days(
                            provider, near, progress, *block, save_days, provider_quarantine,
                            accept=twins,
                            keep_going=lambda days, total: days < trial_days or total > near_before)
                    except RequestBudgetExceeded:
                        raise
                    except ProviderError as exc:
                        # The day stays open; verified statistics must still be read back.
                        report["backfill_provider_error"] = 1
                        print(json.dumps({"backfill_stopped": type(exc).__name__}), flush=True)
                    finally:
                        report["backfill_days"] = len(progress["completed_days"]) - days_before
                        report["backfill_new_matches"] = len(matches) - before
                        report["backfill_legacy_twins_skipped"] = twins.skipped
                        report["backfill_legacy_links"] = len(twins.links)
                        report["backfill_review"] = len(twins.review)
                        report["backfill_known_events_skipped"] = twins.known_skipped
                        report["backfill_requests"] = provider.request_count - calls_before
                    statistics_changed_years.update(pending_years)
                    checkpoint(set(pending_years), True)
    except RequestBudgetExceeded as exc:
        if not statistics_queue_checkpointed:
            statistics_queue_termination = "budget_stop"
        budget_stop_reason = _record_budget_stop(report, exc)
        if auto:
            if isinstance(exc, ItfDailyExhausted):
                report["itf_daily_limit_reached"] = 1
            if isinstance(exc, SharedBudgetUnavailable):
                primary_error, primary_traceback = exc, exc.__traceback__
        if hourly_phase == "historical":
            report["historical_batch_cap_stop"] = int(str(exc) == "Per-run request limit exhausted")
        print(budget_stop_reason, flush=True)
    except Exception as exc:
        if not statistics_queue_checkpointed:
            statistics_queue_termination = "collection_error"
        # Preserve the real provider/parser failure even if best-effort
        # checkpoint/report/cleanup work also fails. Secondary failures are
        # chained/noted below but must never replace the primary cause.
        primary_error = exc
        primary_traceback = exc.__traceback__
    finally:
        try:
            # Includes partial statistics/history batches on a budget stop
            # or parser/provider error.
            if auto:
                statistics_changed_years.update(pending_years)
            checkpoint(set(pending_years), True)
        except Exception as exc:
            report["checkpoint_failed"] = 1
            secondary_errors.append(("final checkpoint", exc))

        report["requests_including_retries"] = provider.request_count
        report["stored_matches"] = len(matches)
        report["completed_days"] = len(progress["completed_days"])
        report["allocated_requests"] = allocation
        if args.mode in {"statistics", "extras"}:
            report["itf_enrichment_max"] = itf_budget.maximum
            report["itf_enrichment_paid_requests"] = itf_budget.requests
        if auto:
            report["statistics_queue_termination"] = statistics_queue_termination
            if not statistics_queue_checkpointed:
                report["eligible_queue_empty"] = 0
            if empty_events is not None:
                if empty_events.policy:
                    report["api_pro"] = empty_events.policy.report(provider.request_count)
                    report["cooldown_held"] = empty_events.cooldown_held
                report["empty_events_deferred"] = empty_events.deferred
                report["empty_event_cohort_diagnostics"] = empty_events.cohort_diagnostics()
                report["empty_event_prefix_stop"] = int(empty_events.empty_prefix_stop)
                report["empty_event_siblings_held"] = empty_events.skipped_same_day
                if empty_events.diverse_night_probe:
                    report["empty_event_discovery_cohorts_yielded"] = dict(
                        empty_events.discovery_yielded_by_cohort)
                report["empty_events_asked_last"] = deferred_started
                report["empty_events_completed"] = deferred_processed
                report["empty_events_deferred_yielded"] = empty_events.deferred_asked
                report["empty_events_probe_yielded"] = empty_events.probe_yielded
                report["empty_events_recovered_yielded"] = empty_events.recovered_yielded
                report["empty_events_paid_requests"] = deferred_paid_requests
                # On an early stop, deferred-unasked is a known lower bound.
                report["empty_events_not_asked"] = max(0, empty_events.deferred - deferred_started)
                report["empty_events_not_asked_complete"] = int(empty_events.ordinary_scan_complete)
        report["existing_cdb_conflict_rows_preserved"] = int(
            history_safety.get("quarantined_rows") or 0
        )
        report["existing_cdb_conflict_event_ids"] = len(protected_provider_ids)
        report["existing_cdb_conflict_row_removals"] = 0
        if provider_quarantine:
            report["provider_identity_quarantined"] = len(provider_quarantine)
        try:
            output_report = dict(report)
            if auto:
                reservation = provider._shared_reservation
                last = reservation.last_budget or {}
                remaining = last.get("global_remaining")
                if remaining is None and os.getenv("CDB_FILL_OPENING_REMAINING"):
                    remaining = int(os.environ["CDB_FILL_OPENING_REMAINING"])
                output_report.update(lane="auto", reserved_calls=reservation.reservations,
                                     used_calls=provider.request_count, budget_stop_reason=budget_stop_reason,
                                     day_remaining_at_last_observation=remaining,
                                     empty_statistics=statistics_unavailable_reasons["empty_whole_match_statistics"],
                                     collection_error=type(primary_error).__name__ if primary_error else None)
            if hourly_phase in {"primary", "historical"}:
                output_report["provider_remaining"] = getattr(provider,"rate_limit_remaining",None)
            if args.mode == "history":
                # Counts actual provider requests and cache population; no
                # unverified API saving is reported as a measured result.
                output_report["calendar_batch_metrics"] = dict(
                    getattr(provider, "calendar_batch_metrics", {}))
            if args.mode == "statistics":
                if enricher is not None and getattr(enricher, "durable", None) is not None:
                    # A cache hit avoids an HTTP call; never include it in the
                    # denominator of paid per-request CDB value yield.
                    output_report["private_raw_cache"] = {
                        **enricher.durable.metrics,
                        "scope": "configured_private_sqlite",
                        "paid_provider_attempts": provider.request_count,
                    }
                requests = provider.request_count
                output_report["break_points_focus"] = args.break_points_focus
                if statistics_coverage_circuit is not None:
                    output_report["statistics_availability_circuit"] = statistics_coverage_circuit.summary()
                output_report["statistics_data_value"] = {
                    **dict(statistics_value),
                    "api_quality_ready_rows_per_1000_requests": (
                        1000 * statistics_value["api_new_quality_ready_rows"] / requests if requests else None
                    ),
                    "api_new_statistic_values_per_1000_requests": (
                        1000 * statistics_value["api_new_statistic_values"] / requests if requests else None
                    ),
                    "policy": "Actual full serve+return readiness transitions; cache/local gains separated. Denominator includes provider retries/failures. Not an estimate of model accuracy gain.",
                }
                if enricher is not None:
                    output_report["statistics_provider_key_inventory"] = enricher.statistics_key_summary()
                    output_report["statistics_conflict_diagnostics"] = enricher.conflict_diagnostics()
            if args.mode == "identity":
                output_report["identity_backfill"] = {
                    "recovered_native_event_ids": len(identity_recovered_expected),
                    "changed_years": sorted(identity_changed_years),
                    "provider": "tennisapi1_native_calendar",
                    "identity_evidence": "native_category_two_participants_round_winner_day_unique",
                    "cross_provider_guesses": 0,
                    "raw_statistics_overwrites": 0,
                    "independent_cdb_readback_pending": True,
                }
                write_json(directory / "identity_expected.json", {
                    "schema": 1, "years": sorted(identity_changed_years),
                    "recovered": identity_recovered_expected,
                })
            if args.mode == "extras":
                output_report["extras_observed_matches"] = len(extras_expected)
                output_report["extras_processed_by_year"] = dict(extras_processed_by_year)
                output_report["extras_coverage_policy"] = (
                    "Post-match research only. Opening/latest lack as-of timestamps; "
                    "PBP is structural, not model features."
                )
            if args.targeted_statistics:
                if statistics_adaptive_queue is not None:
                    output_report["statistics_adaptive_priority"] = statistics_adaptive_queue.summary()
                    output_report["statistics_schema_version"] = STATISTICS_SCHEMA_VERSION
                output_report["statistics_segment_yield"] = _statistics_segment_yield(statistics_segments)
                output_report["statistics_unavailable_reasons"] = dict(statistics_unavailable_reasons)
                output_report["statistics_segment_yield_policy"] = (
                    "Tour/year diagnostic only; per-match API request deltas include detail "
                    "lookups and retries; local/cache gains are separate; no extra API calls."
                )
            if getattr(provider, "http_metrics", None) is not None:
                write_json(directory / f"hourly_{hourly_phase}_collection.json", {
                    **provider.http_metrics.snapshot(),
                    "endpoint_gains": endpoint_gains,
                    "paid_by_purpose": dict(endpoint_gains.get(STATS, {})),
                    "attempts": provider.request_count,
                    "paid_statistic_values": output_report.get("statistics_data_value", {}).get(
                        "api_new_statistic_values", 0
                    ),
                    "conflicts": {
                        "statistics": output_report.get("statistics_conflict_diagnostics", {}).get(
                            "rejected_responses", 0
                        ),
                        "statistics_partial": output_report.get("statistics_conflict_diagnostics", {}).get("partial_responses", 0),
                        "extras_rejected": output_report.get("extras_rejected", 0),
                    },
                })
            write_json(directory / "download_report.json", output_report)
            if args.targeted_statistics:
                write_json(directory / "statistics_expected.json", {
                    "years": sorted(statistics_changed_years),
                    "added_fields": expected_statistics,
                    "per_set_markers": expected_per_set,
                })
            if args.mode == "extras":
                write_json(directory / PRIVATE_EXTRAS_EXPECTED, {
                    "years": sorted(extras_changed_years), "markers": extras_expected,
                })
            public_report = dict(output_report)
            if "api_pro" in public_report:
                public_report["api_pro"] = {k: v for k, v in output_report["api_pro"].items()
                                            if k != "events"}
            print(json.dumps(public_report, indent=2), flush=True)
        except Exception as exc:
            secondary_errors.append(("download report", exc))

        try:
            if provider_quarantine:
                quarantine_path = directory / "history_provider_quarantine.json"
                write_json(quarantine_path, {
                    "schema": 1,
                    "count": len(provider_quarantine),
                    "rows": provider_quarantine,
                    "policy": "skip ambiguous incoming provider identities; preserve canonical history",
                })
                if store:
                    store.upload_bundle([quarantine_path])
        except Exception as exc:
            secondary_errors.append(("provider quarantine report", exc))

        try:
            provider.client.close()
        except Exception as exc:
            secondary_errors.append(("provider cleanup", exc))
        if enricher:
            try:
                enricher.close()
            except Exception as exc:
                secondary_errors.append(("statistics cleanup", exc))

    if primary_error is not None:
        for label, error in secondary_errors:
            try:
                primary_error.add_note(f"Secondary {label} failure: {error!r}")
            except AttributeError:
                pass
        cause = secondary_errors[0][1] if secondary_errors else None
        if cause is not None:
            raise primary_error.with_traceback(primary_traceback) from cause
        raise primary_error.with_traceback(primary_traceback)

    if secondary_errors:
        label, first_error = secondary_errors[0]
        for extra_label, error in secondary_errors[1:]:
            try:
                first_error.add_note(f"Secondary {extra_label} failure: {error!r}")
            except AttributeError:
                pass
        raise first_error


if __name__ == "__main__":
    main()
