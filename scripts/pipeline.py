from __future__ import annotations

import sqlite3

import argparse
import gzip
import json
import math
import os
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from hashlib import sha256
from pathlib import Path

from _bootstrap import ROOT
from morning_prices import public_counts, public_odds_report, public_refresh_report
from morning_clock import (
    early_publication_enabled, morning_odds_gate_delay, morning_publication_delay,
    morning_selection_delay, morning_selection_now,
)
from download_tennis_history import read_json, write_json
from history_download_budget import LocalRequestBudget
from release_store import ReleaseStore
from rank_feature_inputs import load_rank_feature_inputs
from ace_rank_sources import supplement_ace_ranks
from tbt.config import settings
from tbt.errors import ProviderError
from tbt.data.history_snapshot import (
    load_partitions,
    sync_year_partition,
    _provider_event_id,
)
from tbt.data.history_safety import sanitize_history_identities, merge_trusted_history_batch
from tbt.data.atp_leaderboards import ATPLeaderboardPriors
from tbt.data.atp_rank_history import ATP_RANK_HISTORY_FEATURE_NAMES
from tbt.data.wta_rank_history import WTA_RANK_HISTORY_FEATURE_NAMES
from tbt.data.wta_season_stats import WTASeasonPriors
from tbt.models.artifact import load_model, save_model
from tbt.providers.rapidapi import RapidTennisClient
from tbt.providers.budget import RequestBudgetExceeded
from tbt.providers.statistics import NoSupportedStatisticsError, parse_statistics
from tbt.services.engine import event_id as ledger_event_id, predict, reconcile_ledger, serving_feed
from tbt.services import settlement_safeguard
from tbt.services.comparator import build_serving_artifact
from tbt.services.publication import (
    validate_market_publication_candidate,
    restore_published_market_snapshots,
    carry_forward_betting_day_market_rows,
    carry_forward_prepared_offer,
    assert_no_prepared_offer_regression,
    prepared_offer_clock,
    build_daily_offer_snapshot,
    daily_telegram_offer_locked,
    validate_no_late_telegram_offer_rows,
    validate_publication_candidate,
)
from tbt.services import aces_limits
from tbt.services.ace_selection import select_ace_picks, select_ace_winner_picks
from tbt.services.ace_market_price import priced_candidates
from tbt.services.most_aces_pricing import freeze_most_aces_price
from ace_working_odds import eligible_local_ace_projection, verified_ace_odds, local_player_aces_ou
import ace_api_price_policy
from pulse_sk_offer import verified_contract
from propline_evening_quotes import (
    load_evening_report as load_propline_evening_report,
    attach_prices as attach_propline_evening_prices,
    TZ as PROPLINE_TZ,
)
from fortuna_aces_quotes import (
    load_evening_report as load_fortuna_aces_report,
    attach_prices as attach_fortuna_aces_prices,
)
from tbt.services.sg_selection import select_sg_picks, public_sg_preselection_funnel
from tbt.services.projection_odds import (
    enrich_projection_odds, prefetch_projection_market_board,
    extract_match_total_odds,
)
from tbt.services.indicative_odds import annotate_feed_indicative_odds
from tbt.services.propline_live import (
    PropLineClient, discover_propline_fallback,
    PROVIDER_DAILY_PLAN_LIMIT, MIN_PROVIDER_REMAINING, supplemental_keys,
)
from tbt.tour_scope import doubles_match_scope
from tbt.services.doubles_selection import (
    build_predictions as build_doubles_predictions,
    select_picks as select_doubles_picks,
    merge_history as merge_doubles_history,
    history_report as doubles_history_report,
    walk_forward_validation as validate_doubles_history,
)
from tbt.services.comeback_projection import annotate_live_second_set_projections
from tbt.services.market_selection import (
    winner_input_audit,
    annotate_market_publication_candidates,
    build_selection_candidate_snapshot,
    attach_market_sections_to_feed,
    betting_day_bounds,
    attach_match_winner_market,
    enrich_current_betting_day_odds,
    extract_match_winner_odds,
)
from tbt.services.training import refit_serving_model, train_from_matches
from tbt.services.training_profiles import RESEARCH_PROFILES, TRAINING_PROFILES
from tbt.services.backtest_service import walk_forward_backtest
from tbt.services.shadow_evaluation import update_shadow_ledger, build_shadow_report


def _memory_checkpoint(phase: str) -> int:
    """Free unreachable objects and log process memory at a phase boundary.

    25.11.2026 the morning runner was lost after 69 min (suspected OOM); these
    lines show where RSS peaks. Never affects outputs; failures are ignored.
    """
    import gc
    gc.collect()
    try:
        status = Path("/proc/self/status").read_text(encoding="utf-8")
        mem = {k: int(v.split()[0]) // 1024 for k, v in
               (line.split(":", 1) for line in status.splitlines()
                if line.startswith(("VmRSS", "VmHWM")))}
        print(json.dumps({"memory_checkpoint": phase, "rss_mib": mem.get("VmRSS"),
                          "peak_mib": mem.get("VmHWM")}), flush=True)
        return mem.get("VmHWM", 0)
    except (OSError, ValueError):
        return 0


def _morning_memory_probe(phase: str) -> None:
    """Best-effort numeric phase sample; deliberately no GC or malloc trimming.

    Keep the existing memory budget and its checkpoints completely independent.
    Static phase names and procfs numeric fields are the only emitted values.
    """
    if os.getenv("MORNING_REFRESH", "").lower() != "true":
        return
    try:
        values = {}
        for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
            if line.startswith(("VmRSS:", "VmHWM:")):
                key, raw = line.split(":", 1)
                fields = raw.split()
                if len(fields) == 2 and fields[1] == "kB":
                    values[key] = int(fields[0])
        print(json.dumps({"morning_memory_probe": phase,
                          "rss_kib": values.get("VmRSS"),
                          "peak_kib": values.get("VmHWM")}), flush=True)
    except Exception:
        # Diagnostics must never alter data, guard decisions or failure paths.
        pass


# #1945: phases whose own working set is small (private monthly candidate
# archive + paired status). Judged on CURRENT free memory, not lifetime peak:
# VmHWM already exceeds 10 GiB right after the mandatory history load
# (10,518 MiB, run 46801318871), so a peak-based gate skipped them every morning.
# point_handoff only streams staged history to a blob; gate it on real free
# memory like the other post-offer phases, not on the earlier process peak.
_HEADROOM_PHASES = {"selection_diagnostics": 1536, "paired_capture": 1536, "point_handoff": 1536,
                    "settlement_backfill": 1536}


def _read_int_file(path: Path) -> int | None:
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if text == "max":
        return -1  # explicit "no limit"
    try:
        return int(text)
    except ValueError:
        return None


def _cgroup_available_mib(root: Path = Path("/sys/fs/cgroup")) -> tuple[int | None, bool]:
    """(container headroom MiB, known). ``(None, True)`` = no container limit;
    ``(None, False)`` = a cgroup exists but its limit/usage is unreadable."""
    for limit_name, usage_name in (("memory.max", "memory.current"),
                                   ("memory/memory.limit_in_bytes", "memory/memory.usage_in_bytes")):
        limit_path = root / limit_name
        if not limit_path.exists():
            continue
        limit = _read_int_file(limit_path)
        if limit == -1 or (limit is not None and limit >= 1 << 60):  # v1 "unlimited"
            return None, True
        usage = _read_int_file(root / usage_name)
        if limit is None or usage is None or usage < 0:
            return None, False
        return max(0, limit - usage) // (1024 * 1024), True
    return None, True


def _available_mib(meminfo: Path = Path("/proc/meminfo"),
                   cgroup_root: Path = Path("/sys/fs/cgroup")) -> int | None:
    """Effective free memory: min(host MemAvailable, cgroup limit - usage),
    after returning freed heap to the OS. None (fail closed) if either the host
    value or an existing cgroup limit is unknown."""
    try:
        import ctypes
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass
    host = None
    try:
        for line in meminfo.read_text(encoding="utf-8").splitlines():
            if line.startswith("MemAvailable:"):
                host = int(line.split()[1]) // 1024
                break
    except (OSError, ValueError, IndexError):
        host = None
    if host is None:
        return None
    container, known = _cgroup_available_mib(cgroup_root)
    if not known:
        return None
    return host if container is None else min(host, container)


def _optional_allowed(phase):
    if os.getenv("MORNING_REFRESH", "").lower() != "true":
        return True
    peak = _memory_checkpoint(phase)
    reserve = _HEADROOM_PHASES.get(phase)
    if reserve is not None:
        available = _available_mib()
        allowed = available is not None and available >= reserve
        print(json.dumps({"morning_memory_headroom": phase, "available_mib": available,
                          "reserve_mib": reserve, "allowed": allowed}), flush=True)
        if not allowed:
            print(json.dumps({"warning": "morning_memory_budget", "skipped": phase}), flush=True)
        return allowed
    if peak > 10 * 1024:
        print(json.dumps({"warning": "morning_memory_budget", "skipped": phase}), flush=True)
        return False
    return True


def _today_offer_predictions(predictions, now):
    """Predictions that can enter today's offer shadow (Bratislava 06:00 day).

    Shadow rows outside today's offer are discarded later (build_offer_shadow
    keeps only today's events), so filtering first keeps outputs identical
    while not scoring tomorrow's slate twice.
    """
    from tbt.services.market_selection import _belongs_to_public_offer_day
    _, _, day = betting_day_bounds(now, start_hour=6)
    return [row for row in predictions or []
            if isinstance(row, dict) and _belongs_to_public_offer_day(row, day)]


def clean(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [clean(v) for v in value]
    return value


_RANK_FEATURE_NAMES = set(ATP_RANK_HISTORY_FEATURE_NAMES) | set(WTA_RANK_HISTORY_FEATURE_NAMES)


def _model_requires_rank_history(model) -> bool:
    names = set(getattr(model, "feature_names", None) or ())
    return bool(names & _RANK_FEATURE_NAMES)



def _promotion_metric_gate(report):
    """Evidence-led review: reward better probabilities, cap material regressions.

    A candidate must improve *aggregate* log loss versus both Elo and the
    serving champion on the same untouched, chronological evaluation cohort.
    Brier/accuracy tolerate small tradeoffs; tour-level metrics act as
    catastrophic-regression guards, not eight separate improvement hurdles.
    Missing, mismatched or leakage-invalid evidence always fails closed.
    This is a review gate only: production --promote stays disabled and
    still requires separately approved, independently verified rollback.
    """
    holdout = report.get("holdout") or {}
    delta = report.get("delta_vs_elo") or {}
    required = ("accuracy", "log_loss", "brier_score", "ece_10")
    if int(holdout.get("n") or 0) < 200:
        return False, ["holdout_n_below_200"]

    def missing_metrics(values, prefix):
        missing = []
        for key in required:
            try:
                value = float(values[key])
                if not math.isfinite(value):
                    missing.append(prefix + key)
            except (KeyError, ValueError, TypeError, OverflowError):
                missing.append(prefix + key)
        return missing

    absent = missing_metrics(delta, "missing_or_nonfinite_")
    if absent:
        return False, absent

    reasons = []
    # A measurable aggregate improvement in calibrated probabilities is
    # mandatory. Do not upgrade because of a tiny accuracy-only fluctuation.
    minimum_log_loss_gain = 0.001
    max_aggregate_accuracy_drop = 0.01
    max_aggregate_brier_regression = 0.003
    if float(delta["log_loss"]) > -minimum_log_loss_gain:
        reasons.append("log_loss_gain_vs_elo_below_minimum")
    if float(delta["accuracy"]) < -max_aggregate_accuracy_drop:
        reasons.append("accuracy_materially_worse_than_elo")
    if float(delta["brier_score"]) > max_aggregate_brier_regression:
        reasons.append("brier_materially_worse_than_elo")

    governance = report.get("evaluation_governance") or {}
    if governance.get("eligibility_reason"):
        reasons.append(str(governance["eligibility_reason"]))
    if governance.get("production_present"):
        champion_delta = report.get("delta_vs_production") or {}
        if int((report.get("production_holdout") or {}).get("n") or 0) != int(holdout["n"]):
            reasons.append("production_evaluation_set_mismatch")
        absent_prod = missing_metrics(champion_delta, "missing_production_")
        if absent_prod:
            reasons.extend(absent_prod)
        else:
            if float(champion_delta["log_loss"]) > -minimum_log_loss_gain:
                reasons.append("log_loss_gain_vs_production_below_minimum")
            if float(champion_delta["accuracy"]) < -max_aggregate_accuracy_drop:
                reasons.append("accuracy_materially_worse_than_production")
            if float(champion_delta["brier_score"]) > max_aggregate_brier_regression:
                reasons.append("brier_materially_worse_than_production")

        # Retain comparable ATP and WTA paired evidence, but don't veto a
        # strong overall improvement for small, noisy subgroup fluctuations.
        candidate_tours = ((report.get("subgroups") or {}).get("tour") or {})
        production_tours = ((report.get("production_subgroups") or {}).get("tour") or {})
        max_segment_accuracy_drop = 0.05
        max_segment_log_loss_regression = 0.03
        max_segment_brier_regression = 0.015
        for tour in ("atp", "wta"):
            candidate = candidate_tours.get(tour) or {}
            baseline = production_tours.get(tour) or {}
            candidate_n = int(candidate.get("n") or 0)
            baseline_n = int(baseline.get("n") or 0)
            if candidate_n < 50 or baseline_n != candidate_n:
                reasons.append(f"{tour}_promotion_sample_missing_or_below_50")
                continue
            missing = (missing_metrics(candidate, f"{tour}_candidate_")
                       + missing_metrics(baseline, f"{tour}_champion_"))
            if missing:
                reasons.extend(missing)
                continue
            if float(candidate["accuracy"]) < float(baseline["accuracy"]) - max_segment_accuracy_drop:
                reasons.append(f"{tour}_accuracy_material_regression")
            if float(candidate["log_loss"]) > float(baseline["log_loss"]) + max_segment_log_loss_regression:
                reasons.append(f"{tour}_log_loss_material_regression")
            if float(candidate["brier_score"]) > float(baseline["brier_score"]) + max_segment_brier_regression:
                reasons.append(f"{tour}_brier_material_regression")
    return not reasons, reasons


def _promotion_history(path):
    value = read_json(path, [])
    if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
        raise ValueError("Invalid promotion history; refusing to forget previous decisions")
    return value


def _holdout_already_used(history, fingerprint):
    return any(
        isinstance(row, dict)
        and not (row.get("promotion_requested") is False and row.get("decision") == "not_requested")
        and row.get("holdout_fingerprint") == fingerprint
        for row in history
    )


def _merge_refresh_batch_safely(matches, incoming, *, day, tour):
    """Quarantine only ambiguous incoming identities; preserve canonical history."""
    merged, accepted, safety = merge_trusted_history_batch(matches, incoming)
    if safety.get("quarantined_rows"):
        print(json.dumps({
            "warning": "ambiguous_match_identity_quarantined",
            "day": day.isoformat(),
            "tour": tour,
            "rows_skipped": safety.get("quarantined_rows"),
            "details": safety.get("rows"),
            "collision": safety.get("collision"),
        }, ensure_ascii=False), flush=True)
    return merged, accepted


def _refresh_history(provider, matches, history_dir, history_store, start, end):
    """Refresh recent completed history without letting one broken old provider day
    take down the whole publication job.

    TennisApi occasionally returns a hard 4xx for one historical calendar date
    while adjacent dates remain healthy. Existing canonical history is
    append/merge-only here, so skipping that *past* day preserves the last known
    good partition and lets the next refresh retry it. The current day remains
    fail-closed because publishing a feed after losing today's discovery would
    be unsafe.
    """
    _morning_memory_probe("history_provider_index_before")
    provider_years = {
        provider_id: match.scheduled_at.astimezone(timezone.utc).year
        for match in matches
        if (provider_id := _provider_event_id(match)) is not None
    }
    _morning_memory_probe("history_provider_index_after")
    skipped_days: set[str] = set()
    # Persist canonical history once per refresh instead of rewriting/uploading
    # the same year after every ATP/WTA calendar response. Keep all provider and
    # identity checks unchanged, collect affected years, then publish one bundle.
    # If a later provider call fails unexpectedly, flush the already-validated
    # earlier rows once before propagating the error so refresh still checkpoints
    # useful work without N repeated rewrites of the same partition.
    affected_years: set[int] = set()

    def persist_pending() -> None:
        if not affected_years:
            return
        written = []
        removed = []
        for year in sorted(affected_years):
            _morning_memory_probe("history_partition_write_before")
            path, was_removed = sync_year_partition(matches, history_dir, year)
            _morning_memory_probe("history_partition_write_after")
            if path is not None:
                written.append(path)
            elif was_removed:
                removed.append(f"history-{year}.parquet")
        if written or removed:
            bundle = written + [history_dir / "history_manifest.json"]
            _morning_memory_probe("history_bundle_upload_before")
            if removed:
                history_store.upload_bundle(bundle, remove_names=removed)
            else:
                history_store.upload_bundle(bundle)
            _morning_memory_probe("history_bundle_upload_after")
        affected_years.clear()

    day = start
    try:
        while day <= end:
            day_failed = False
            for tour in ("atp", "wta"):
                try:
                    previous_limit = getattr(provider, "request_limit", None)
                    optional_cap = getattr(provider, "historical_request_limit", None)
                    if day < end and optional_cap is not None:
                        provider.request_limit = optional_cap
                    try:
                        _morning_memory_probe("history_discovery_before")
                        incoming = [
                            match
                            for match in provider.matches_for_day(
                                tour, day, historical=True
                            )
                            if match.is_completed
                        ]
                        _morning_memory_probe("history_discovery_after")
                    finally:
                        if optional_cap is not None:
                            provider.request_limit = previous_limit
                except ProviderError as exc:
                    # A historical provider hole must not destroy an otherwise valid
                    # refresh. Do not apply this to today: current-day discovery is
                    # required before we are allowed to publish a new betting feed.
                    if day >= end:
                        raise
                    skipped_days.add(day.isoformat())
                    day_failed = True
                    print(json.dumps({
                        "warning": "historical_provider_day_skipped",
                        "day": day.isoformat(),
                        "tour": tour,
                        "reason": str(exc)[:300],
                        "policy": "preserve_existing_history_and_retry_next_refresh",
                    }, ensure_ascii=False), flush=True)
                    break

                _morning_memory_probe("history_identity_merge_before")
                matches, accepted_incoming = _merge_refresh_batch_safely(
                    matches, incoming, day=day, tour=tour
                )
                _morning_memory_probe("history_identity_merge_after")

                affected_years.update(
                    match.scheduled_at.astimezone(timezone.utc).year
                    for match in accepted_incoming
                )
                for match in accepted_incoming:
                    provider_id = _provider_event_id(match)
                    if provider_id is not None and provider_id in provider_years:
                        affected_years.add(provider_years[provider_id])

                for match in accepted_incoming:
                    provider_id = _provider_event_id(match)
                    if provider_id is not None:
                        provider_years[provider_id] = (
                            match.scheduled_at.astimezone(timezone.utc).year
                        )
            if day_failed:
                # The same calendar discovery powers ATP, WTA and doubles. Avoid
                # spending another request on a date that just returned a provider
                # error in this run.
                pass
            day += timedelta(days=1)
    except Exception:
        persist_pending()
        raise

    persist_pending()
    provider._tbt_skipped_history_days = skipped_days
    return matches




def _load_prediction_ledger(store):
    """Load a complete prior prediction generation, or bootstrap only if absent.

    An entirely empty prediction release is the only bootstrap state. If either
    feed.json or ledger.json exists, both are required and checksum-verified.
    """
    required = {"feed.json", "ledger.json"}
    assets = store._asset_names()
    present = required & assets
    if not present:
        return []
    if present != required:
        missing = sorted(required - present)
        raise FileNotFoundError(
            "Prediction release is incomplete; missing assets: " + ", ".join(missing)
        )
    optional_snapshot = "daily_offer_snapshot.json" if "daily_offer_snapshot.json" in assets else None
    candidate_month_asset = f"selection_candidates_{datetime.now(timezone.utc):%Y-%m}.json.gz"
    extra_names = ["feed.json", "ledger.json"]
    if optional_snapshot:
        extra_names.append(optional_snapshot)
    if candidate_month_asset in assets and os.getenv("MORNING_REFRESH", "").lower() != "true":
        extra_names.append(candidate_month_asset)
    store.download(
        extra_names=tuple(extra_names),
        required_names=("feed.json", "ledger.json"),
    )
    ledger = read_json(store.directory / "ledger.json", None)
    feed = read_json(store.directory / "feed.json", None)
    if not isinstance(ledger, list):
        raise ValueError("Invalid prediction ledger")
    validate_publication_candidate(feed, ledger)
    if (feed.get("market_selection") or {}).get("publication_schema") == 1:
        feed = restore_published_market_snapshots(feed, ledger)
        validate_market_publication_candidate(feed, ledger)
    return ledger

def attach_propline_doubles(rows, payloads, betting_day):
    """PropLine median for a pair still without a primary price."""
    if os.getenv("BLINQ_PROPLINE_WINNER_FALLBACK", "true").strip().lower() == "false":
        return rows, 0
    out, attached = [], 0
    for row in rows:
        quote = (payloads.get(str(row.get("event_id") or "").strip()) or {}).get("match_winner")
        captured_at = None
        if isinstance(quote, dict) and not (row.get("betting") or {}).get("odds"):
            try:
                captured_at = datetime.fromisoformat(str(quote.get("captured_at") or "").replace("Z", "+00:00"))
            except ValueError:
                pass
        if captured_at is not None and captured_at.tzinfo is not None:
            market = extract_match_winner_odds(
                quote.get("payload"), str((row.get("player1") or {}).get("name") or ""),
                str((row.get("player2") or {}).get("name") or ""))
            if market is not None:
                market.update(quote.get("provenance") or {})
                row = attach_match_winner_market(row, market, captured_at=captured_at,
                                                 provider_id=2, betting_day=betting_day)
                attached += 1
        out.append(row)
    return out, attached


def doubles_shadow_rows(predictions):
    """Compact ITF doubles predictions for a later evaluation. Private, never part of the offer."""
    rows = []
    for row in predictions:
        betting = row.get("betting") or {}
        rows.append({
            **{key: row.get(key) for key in ("event_id", "model_version", "generated_at", "scheduled_at", "tour",
                                             "tournament", "surface", "winner_id", "confidence", "data_depth")},
            **{f"{side}_id": (row.get(side) or {}).get("id") for side in ("player1", "player2")},
            "odds": betting.get("odds"), "fair": betting.get("fair_implied_probability"),
            "odds_bookmaker": betting.get("odds_bookmaker"), "odds_captured_at": betting.get("captured_at"),
        })
    return rows


DOUBLES_HISTORY_ASSET = "doubles_history.json"
DOUBLES_REPORT_ASSET = "doubles_history_report.json"


def _load_doubles_history(store):
    assets = store._asset_names()
    if DOUBLES_HISTORY_ASSET not in assets:
        return []
    store.download(extra_names=(DOUBLES_HISTORY_ASSET,), required_names=(DOUBLES_HISTORY_ASSET,))
    payload = read_json(store.directory / DOUBLES_HISTORY_ASSET, {})
    rows = payload.get("matches") if isinstance(payload, dict) else []
    return rows if isinstance(rows, list) else []


def _save_doubles_history(store, rows, *, extra_report=None):
    report = {
        **doubles_history_report(rows),
        "validation": validate_doubles_history(rows),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        **(extra_report or {}),
    }
    write_json(store.directory / DOUBLES_HISTORY_ASSET, {
        "schema": 1,
        "generated_at": report["generated_at"],
        "matches": rows,
    })
    write_json(store.directory / DOUBLES_REPORT_ASSET, report)
    store.upload_bundle([store.directory / DOUBLES_HISTORY_ASSET, store.directory / DOUBLES_REPORT_ASSET])
    return report


ACE_DF_TERMINAL_EXCLUSIONS = frozenset({
    "unknown_price_contract", "issued_after_actual_start", "invalid_issued_at",
    "invalid_projection_selection", "invalid_published_ou_contract",
})


def _pending_ace_df_settlement_requirements(ledger):
    """Return issued ACES/DF markets that still need a result, keyed by event."""
    required = {}
    for row in ledger if isinstance(ledger, list) else []:
        if not isinstance(row, dict):
            continue
        event_id = str(row.get("event_id") or row.get("id") or row.get("match_id") or "").strip()
        if not event_id:
            continue
        for publication in row.get("market_publications", []) or []:
            if not isinstance(publication, dict) or not publication.get("issued_at"):
                continue
            market = str(publication.get("market") or "").strip().lower()
            if market not in {"aces", "double_faults"}:
                continue
            result = publication.get("result")
            if isinstance(result, dict):
                status = str(result.get("status") or "").strip().lower()
                if status in {"hit", "miss", "void"}:
                    continue
            # Engine excluded it for good (no O/U contract, issued after start,
            # invalid selection): never settleable, never in KPI. Not pending.
            if str(publication.get("excluded_reason") or "") in ACE_DF_TERMINAL_EXCLUSIONS:
                continue
            required.setdefault(event_id, set()).add(market)
    return required


def _ace_df_required_counts_ready(match, markets):
    stats = match.stats if isinstance(getattr(match, "stats", None), dict) else {}
    keys = []
    if "aces" in markets:
        keys.extend(("p1_aces", "p2_aces"))
    if "double_faults" in markets:
        keys.extend(("p1_double_faults", "p2_double_faults"))
    for key in keys:
        try:
            value = float(stats.get(key))
        except (TypeError, ValueError):
            return False
        if not math.isfinite(value) or value < 0:
            return False
    return True


ACE_DF_VOID_AFTER_DAYS = 7
ACE_DF_BACKFILL_MAX_DAYS = 10


def _ledger_row_time(row):
    raw = str(row.get("original_scheduled_at") or row.get("scheduled_at") or "").strip()
    try:
        value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _ledger_rows_by_key(ledger):
    rows = {}
    for row in ledger if isinstance(ledger, list) else []:
        if isinstance(row, dict):
            key = str(row.get("event_id") or row.get("id") or row.get("match_id") or "").strip()
            if key:
                rows[key] = row
    return rows


def _match_keys(match):
    keys = {str(getattr(match, "match_id", "") or "")}
    try:
        keys.add(str(ledger_event_id(match) or ""))
    except Exception:
        pass
    return keys - {""}


def _backfill_pending_ace_df_days(provider, ledger, matches, now):
    """Re-read the scheduled day of pending ACES/DF bets missing from history."""
    report = {"days": [], "added": 0, "errors": 0}
    requirements = _pending_ace_df_settlement_requirements(ledger)
    if not requirements:
        return matches, report
    known = set()
    for match in matches:
        known |= _match_keys(match)
    rows = _ledger_rows_by_key(ledger)
    days = set()
    for key in requirements:
        if key in known:
            continue
        when = _ledger_row_time(rows.get(key) or {})
        if when is None:
            continue
        day = when.astimezone(timezone.utc).date()
        if 0 <= (now.date() - day).days <= 21:
            days.add(day)
    for day in sorted(days)[-ACE_DF_BACKFILL_MAX_DAYS:]:
        report["days"].append(day.isoformat())
        for tour in ("atp", "wta"):
            try:
                incoming = [m for m in provider.matches_for_day(tour, day, historical=True)
                            if m.is_completed]
            except RequestBudgetExceeded:
                report["budget_stopped"] = True
                return matches, report
            except ProviderError:
                report["errors"] += 1
                continue
            matches, accepted = _merge_refresh_batch_safely(matches, incoming, day=day, tour=tour)
            report["added"] += len(accepted)
    return matches, report


def _void_unresolvable_ace_df(ledger, key, now, reason):
    """Owner 27.11: unresolved after 7 days -> VOID (0 units, not in hit rate)."""
    voided = 0
    for row in ledger if isinstance(ledger, list) else []:
        if not isinstance(row, dict):
            continue
        row_key = str(row.get("event_id") or row.get("id") or row.get("match_id") or "").strip()
        if row_key != key:
            continue
        when = _ledger_row_time(row)
        for publication in row.get("market_publications", []) or []:
            if not isinstance(publication, dict) or not publication.get("issued_at"):
                continue
            if str(publication.get("market") or "").strip().lower() not in {"aces", "double_faults"}:
                continue
            if isinstance(publication.get("result"), dict):
                continue
            publication["result"] = {
                "status": "void", "reason": reason, "correct": None,
                "staked_units": 0.0, "return_units": 0.0, "profit_units": 0.0,
                "settled_at": now.isoformat(),
                "scheduled_at": when.isoformat() if when else None,
            }
            publication.pop("excluded_reason", None)
            voided += 1
    return voided


def _void_if_stale(ledger, key, match, now, report):
    if now is None:
        return
    when = getattr(match, "scheduled_at", None)
    if when is not None and now - when >= timedelta(days=ACE_DF_VOID_AFTER_DAYS):
        report["voided_stats_unavailable"] = report.get("voided_stats_unavailable", 0) + \
            _void_unresolvable_ace_df(ledger, key, now, "stats_unavailable_7d")


def _enrich_pending_ace_df_settlement_stats(provider, ledger, matches, now=None):
    """Fetch post-match counts only for issued ACES/DF bets that cannot settle yet.

    This is deliberately narrow: no board-wide statistics sweep and no relaxed
    publication rules. A provider miss leaves the bet pending for the next run.
    """
    requirements = _pending_ace_df_settlement_requirements(ledger)
    report = {
        "pending_events": len(requirements),
        "pending_aces": sum("aces" in markets for markets in requirements.values()),
        "pending_double_faults": sum("double_faults" in markets for markets in requirements.values()),
        "completed_candidates": 0,
        "already_ready": 0,
        "enriched": 0,
        "partial_or_unavailable": 0,
        "missing_match": 0,
        "missing_provider_event_id": 0,
        "identity_unavailable": 0,
        "errors": 0,
        "budget_stopped": False,
        "requests_used": 0,
    }
    if not requirements:
        return report

    before_requests = int(getattr(provider, "request_count", 0) or 0)
    # The ledger is keyed by the provider event id (engine.event_id), the same
    # key reconcile_ledger uses; internal match_id kept as a fallback. Several
    # history rows for one key are ambiguous and never guessed.
    by_key: dict[str, list] = {}
    for match in matches:
        keys = {str(getattr(match, "match_id", "") or "")}
        try:
            keys.add(str(ledger_event_id(match) or ""))
        except Exception:
            pass
        for key in keys - {""}:
            bucket = by_key.setdefault(key, [])
            if match not in bucket:
                bucket.append(match)
    expected_players = {}
    for row in ledger if isinstance(ledger, list) else []:
        if isinstance(row, dict):
            key = str(row.get("event_id") or row.get("id") or row.get("match_id") or "").strip()
            ids = {str((row.get(side) or {}).get("id") or "") for side in ("player1", "player2")}
            if key and "" not in ids and len(ids) == 2:
                expected_players[key] = ids
    report["ambiguous_match"] = 0

    for event_id, markets in sorted(requirements.items()):
        candidates = by_key.get(event_id, [])
        expected = expected_players.get(event_id)
        if expected:
            candidates = [m for m in candidates
                          if {str(m.player1_id), str(m.player2_id)} == expected]
        if not candidates:
            row_time = _ledger_row_time(_ledger_rows_by_key(ledger).get(event_id) or {})
            if (now is not None and row_time is not None
                    and now - row_time >= timedelta(days=ACE_DF_VOID_AFTER_DAYS)):
                report["voided_not_found"] = report.get("voided_not_found", 0) + \
                    _void_unresolvable_ace_df(ledger, event_id, now, "match_not_found_7d")
                continue
            report["missing_match"] += 1
            if report["missing_match"] <= 5:
                print(json.dumps({
                    "warning": "ace_df_settlement_missing_match",
                    "event_id": event_id,
                    "key_in_history": bool(by_key.get(event_id)),
                    "history_players": [sorted({str(m.player1_id), str(m.player2_id)})
                                        for m in by_key.get(event_id, [])][:2],
                    "ledger_players": sorted(expected or []),
                }, ensure_ascii=False), flush=True)
            continue
        if len(candidates) > 1:
            report["ambiguous_match"] += 1
            continue
        match = candidates[0]
        if not getattr(match, "is_completed", False):
            continue
        report["completed_candidates"] += 1
        if _ace_df_required_counts_ready(match, markets):
            report["already_ready"] += 1
            reasons = sorted({str(p.get("excluded_reason")) for p in
                              (_ledger_rows_by_key(ledger).get(event_id) or {}).get("market_publications", []) or []
                              if isinstance(p, dict) and p.get("excluded_reason")})
            if reasons and report["already_ready"] <= 8:
                print(json.dumps({"warning": "ace_df_ready_but_excluded", "event_id": event_id,
                                  "excluded_reasons": reasons}), flush=True)
            continue

        provider_event_id = _provider_event_id(match)
        if provider_event_id is None:
            report["missing_provider_event_id"] += 1
            continue

        try:
            raw = match.provider_payload if isinstance(match.provider_payload, dict) else {}
            identity = raw.get("_tbt_event_identity") if isinstance(raw.get("_tbt_event_identity"), dict) else {}
            home = str(identity.get("home") or "")
            away = str(identity.get("away") or "")
            if (
                identity.get("event_id") != str(provider_event_id)
                or identity.get("status") != "finished"
                or {home, away} != {str(match.player1_id), str(match.player2_id)}
                or not home or home == away
            ):
                detail = provider._get(f"/api/tennis/event/{provider_event_id}", enrichment=True)
                event = detail.get("event", detail) if isinstance(detail, dict) else {}
                home = str((event.get("homeTeam") or {}).get("id") or "")
                away = str((event.get("awayTeam") or {}).get("id") or "")
                if (
                    str((event.get("status") or {}).get("type") or "") != "finished"
                    or {home, away} != {str(match.player1_id), str(match.player2_id)}
                    or not home or home == away
                ):
                    report["identity_unavailable"] += 1
                    continue

            payload = provider.event_statistics(provider_event_id)
            # Settlement needs only Aces/DF; a provider conflict in another
            # field (seen 26.11: service_points_won) must not block the bet.
            needed = set()
            if "aces" in markets:
                needed |= {"p1_aces", "p2_aces"}
            if "double_faults" in markets:
                needed |= {"p1_double_faults", "p2_double_faults"}
            stats = parse_statistics(payload, home_is_player1=home == str(match.player1_id),
                                     only_fields=needed)
            stats = {k: v for k, v in stats.items() if k in needed}
            match.stats = {**(match.stats if isinstance(match.stats, dict) else {}), **stats}
            if _ace_df_required_counts_ready(match, markets):
                report["enriched"] += 1
            else:
                report["partial_or_unavailable"] += 1
                _void_if_stale(ledger, event_id, match, now, report)
        except NoSupportedStatisticsError:
            report["partial_or_unavailable"] += 1
            _void_if_stale(ledger, event_id, match, now, report)
        except RequestBudgetExceeded:
            report["budget_stopped"] = True
            break
        except ProviderError as exc:
            report["errors"] += 1
            if report["errors"] <= 5:
                print(json.dumps({
                    "warning": "ace_df_settlement_statistics_error",
                    "event_id": event_id,
                    "provider_event_id": str(provider_event_id),
                    "reason": str(exc)[:300],
                }, ensure_ascii=False), flush=True)

    report["requests_used"] = max(
        0, int(getattr(provider, "request_count", 0) or 0) - before_requests
    )
    return report


def _projection_presentation_integrity(feed, *, ace_picks=None, sg_picks=None,
                                       quarantined=None):
    expected = {
        "aces": sum(1 for row in (ace_picks or []) if str(row.get("market") or "").lower() == "aces"),
        "most_aces": sum(1 for row in (ace_picks or []) if str(row.get("market") or "").lower() == "most_aces"),
        "double_faults": sum(1 for row in (ace_picks or []) if str(row.get("market") or "").lower() == "double_faults"),
        "sets": sum(1 for row in (sg_picks or []) if str(row.get("market") or "").lower() == "sets"),
        "games": sum(1 for row in (sg_picks or []) if str(row.get("market") or "").lower() == "games"),
    }
    actual = {
        "aces": sum(1 for row in (feed.get("ace_picks") or []) if str(row.get("market") or "").lower() == "aces"),
        "most_aces": sum(1 for row in (feed.get("ace_picks") or []) if str(row.get("market") or "").lower() == "most_aces"),
        "double_faults": sum(1 for row in (feed.get("ace_picks") or []) if str(row.get("market") or "").lower() == "double_faults"),
        "sets": sum(1 for row in (feed.get("sg_picks") or []) if str(row.get("market") or "").lower() == "sets"),
        "games": sum(1 for row in (feed.get("sg_picks") or []) if str(row.get("market") or "").lower() == "games"),
    }
    # Only restore_published_market_snapshots may suppress a projection:
    # it first checks the immutable ledger and drops ambiguous/legacy snapshots
    # individually. An unaccounted loss still aborts the entire deployment.
    quarantined = list(quarantined or [])
    withheld = {market: sum(item.get("market") == market for item in quarantined)
                for market in expected}
    mismatches = {
        market: {
            "selected": expected[market], "published": actual[market],
            "ledger_quarantined": withheld[market],
        }
        for market in expected
        if expected[market] != actual[market] + withheld[market]
    }
    report = {
        "ok": not mismatches, "selected": expected, "published": actual,
        "ledger_quarantined": withheld, "quarantine_details": quarantined,
        "mismatches": mismatches,
    }
    if mismatches:
        raise RuntimeError(
            "Projection presentation integrity failure: unexplained selector output loss: "
            + json.dumps(mismatches, sort_keys=True)
        )
    return report


def _bounded_paired_counts(counts):
    """Only the fixed aggregate vocabulary; never copy rows or error strings."""
    fields = (
        "missing_active_candidate", "offer_day_fixtures", "missing_or_ambiguous_pair",
        "invalid_pair_clock", "already_captured", "no_verified_two_way_quote",
        "invalid_probability", "new_priced_pairs",
    )
    if not isinstance(counts, dict):
        return {}
    return {key: counts[key] for key in fields
            if type(counts.get(key)) is int and 0 <= counts[key] <= 1_000_000}


def _remote_daily_offer_snapshot(repository):
    """C-011 (flag ON only): read the currently released daily offer snapshot."""
    from tempfile import TemporaryDirectory
    with TemporaryDirectory(prefix="blinq-prepared-offer-guard-") as directory:
        reader = ReleaseStore(repository, "tbt-predictions-v1", Path(directory))
        if "daily_offer_snapshot.json" not in reader._asset_names():
            return None
        reader.download(extra_names=("daily_offer_snapshot.json",))
        return read_json(Path(directory) / "daily_offer_snapshot.json", None)


def _published_comparator(repository, directory, *, model_version, cutoff):
    """Today's comparator of this champion, if a checksum-verified one is published.

    It only uses matches before ``cutoff`` (UTC midnight), so an hourly rebuild
    repeats the same replay. The workflow still reads it back independently.
    """
    from tbt.services.comparator_index import INDEX_ASSET, index_core
    try:
        store = ReleaseStore(repository, "tbt-predictions-v1", directory)
        names = ("comparator.json.gz", INDEX_ASSET)
        store.download(extra_names=names, required_names=names, require_bundle_manifest=True)
        core = index_core(directory / INDEX_ASSET)
        if (model_version and (core.get("model") or {}).get("model_version") == model_version
                and core.get("cutoff_utc") == cutoff.isoformat()):
            return {"model": core["model"], "source": core.get("source") or {}, "reused": True}
    except Exception as exc:  # optional shortcut: build it as before
        print(json.dumps({"comparator_reuse": "unavailable", "error_type": type(exc).__name__}), flush=True)
    return None


def _publish_predictions(
    store, ledger, predictions, matches, model, report, upcoming,
    *, odds_report=None, ace_picks=None, ace_report=None, ace_winner_picks=None,
    sg_picks=None, sg_report=None, doubles_picks=None, doubles_report=None,
    doubles_matches=None, doubles_upcoming=None, prior_feed=None, prior_snapshot=None,
    settlement_matches=None, comparator_artifact=None,
    betting_day_start_hour=6, morning_refresh=False,
    champion_sha256=None, tier_picks=None, ace_shadow_rows=None, line_first_shadow_rows=None,
    paired_candidate_predictions=(), paired_candidate_path=None, paired_status_out=None,
    settlement_backfill_attempts=None,
    winner_offer=(), winner_pairs=None, morning_board=None,
):
    # This stage publishes a pending deployment candidate. `issued_at` stays
    # empty until the workflow confirms a successful public Azure deployment.
    now = datetime.now(timezone.utc)
    _, _, public_offer_day = betting_day_bounds(now, start_hour=betting_day_start_hour)
    # C-011: an early (pre-06:00) morning generation is prepared for the day
    # that opens at the next 06:00. Candidates target that day; the real
    # `generated_at` stays untouched and the previous day is not reused.
    prepared_offer_day = None
    if morning_refresh and early_publication_enabled():
        _, _, selection_day = betting_day_bounds(
            morning_selection_now(now, start_hour=betting_day_start_hour),
            start_hour=betting_day_start_hour)
        if selection_day != public_offer_day:
            prepared_offer_day = public_offer_day = selection_day
    # Offer-day clock: the opening 06:00 of the prepared day, else real `now`.
    # Only betting-day attribution uses it; issued/generated stamps stay real.
    offer_now = now
    if prepared_offer_day:
        _opening = datetime.fromisoformat(prepared_offer_day).date()
        offer_now = datetime(
            _opening.year, _opening.month, _opening.day, int(betting_day_start_hour),
            tzinfo=ZoneInfo("Europe/Bratislava"),
        ).astimezone(timezone.utc)
    # Betting sections have their own publication lifecycle. The Match Winner
    # probability may already be public before provider odds arrive, so freeze
    # pending Daily / Prime / Value candidates independently and confirm them only
    # after the exact feed is deployed.
    ledger_predictions = list(predictions) + list(doubles_picks or [])
    # Model selection precedes bookmaker discovery. Freeze an exact provider
    # price or the owner's full-value local fallback in BOTH ledger and feed.
    # Only the surest aces of the day, both settings off by default (Admin → Ponuka → Esá).
    # Aces without a real bookmaker price are not offered; offer_shadow still records them.
    prior_ace_ids = aces_limits.published(ledger, "aces", public_offer_day)
    if ace_api_price_policy.enabled():
        ace_picks, sk_price_audit = ace_api_price_policy.filter_new_aces(ace_picks, prior_ace_ids, now)
        print(json.dumps({"ace_sk_only_policy": sk_price_audit}), flush=True)
    ace_picks = priced_candidates(ace_picks, prior_ace_ids)
    ace_winner_picks = priced_candidates(
        ace_winner_picks, aces_limits.published(ledger, "most_aces", public_offer_day))
    ace_picks, aces_kept = aces_limits.apply(ace_picks, "aces", ledger, public_offer_day, now)
    ace_winner_picks, most_aces_kept = aces_limits.apply(
        ace_winner_picks, "most_aces", ledger, public_offer_day, now)
    print(json.dumps({"aces_limits": {"aces": aces_kept, "most_aces": most_aces_kept}}), flush=True)
    issued_ace_picks = list(ace_picks) + [
        freeze_most_aces_price(row) for row in ace_winner_picks
    ]
    from tbt.services.winner_wave import enabled as waves_enabled
    wave_options, wave_audit, pulse = {}, [], {}
    if waves_enabled():
        try:
            from winner_price_waves import prepare
            quotes, pulse = prepare(predictions, winner_offer, winner_pairs or {}, now=now, day=public_offer_day)
            wave_options["winner_quotes"] = quotes
            from tbt.services.top_blend import enabled as top_blend_enabled, late_context
            if top_blend_enabled():
                wave_options["top_late_context"] = late_context(
                    prior_feed, ledger, public_offer_day, morning=morning_refresh,
                )
        except Exception as exc:
            # Optional enrichment can never hold the morning publication.
            print(json.dumps({"winner_waves_unavailable": type(exc).__name__}), flush=True)
    ledger_predictions = annotate_market_publication_candidates(
        ledger_predictions, ace_picks=issued_ace_picks, sg_picks=sg_picks,
        doubles_picks=doubles_picks, public_offer_day=public_offer_day, **wave_options,
    )
    _morning_memory_probe("publication_settlement_input_before")
    settlement_source = matches if settlement_matches is None else settlement_matches
    settlement_rows = list(settlement_source) + list(doubles_matches or [])
    _morning_memory_probe("publication_reconcile_before")
    records = reconcile_ledger(ledger, ledger_predictions, settlement_rows, now)
    _morning_memory_probe("publication_reconcile_after")
    if morning_refresh and settlement_backfill_attempts is not None:
        count = settlement_safeguard.void_unresolved(
            records, now, settlement_backfill_attempts, morning_refresh=morning_refresh
        ) if settlement_safeguard.AUTO_VOID else 0
        cancelled = settlement_safeguard.void_cancelled(
            records, now, settlement_backfill_attempts, morning_refresh=morning_refresh)
        print(json.dumps({"settlement_safeguard": {
            "void_unresolved": count, "void_cancelled": cancelled, "auto_void": settlement_safeguard.AUTO_VOID,
            "failed_lookups": len(settlement_backfill_attempts.failures)}}), flush=True)
    feed_upcoming = list(upcoming) + list(doubles_upcoming or [])
    _morning_memory_probe("publication_serving_feed_before")
    feed = serving_feed(records, model, matches, report, feed_upcoming, now)
    _morning_memory_probe("publication_serving_feed_after")
    # Market presentation fields are derived from current odds-backed predictions
    # and never alter the immutable Match Winner probability commitment.
    _morning_memory_probe("publication_market_selection_before")
    feed = attach_market_sections_to_feed(
        feed, ledger_predictions, odds_report=odds_report,
        ace_picks=issued_ace_picks, ace_report=ace_report,
        sg_picks=sg_picks, sg_report=sg_report,
        doubles_picks=doubles_picks, doubles_report=doubles_report,
        public_offer_day=public_offer_day, **wave_options,
    )
    _morning_memory_probe("publication_market_selection_after")
    paired_requested = os.getenv("TBT_PAIRED_MARKET_SHADOW_ENABLED", "").lower() == "true"
    paired_shadow_enabled = paired_requested and _optional_allowed("paired_capture")
    paired_status = {
        "schema": 1,
        "requested": paired_requested,
        "status": ("PENDING" if paired_shadow_enabled else
                   "SKIPPED_MORNING_MEMORY_BUDGET" if paired_requested else "DISABLED"),
        "phase": "paired_capture" if paired_requested else None,
        "candidate_archive_status": "NOT_ATTEMPTED",
        "readback_status": "NOT_ATTEMPTED",
        "counts": {},
        "provider_requests_added": 0,
        "production_model_or_offer_modified": False,
    }

    def emit_paired_status():
        # This constant-size diagnostic is independent of the private monthly
        # candidate archive (the same memory guard may deliberately skip it).
        if paired_status_out is not None:
            paired_status_out.update(paired_status)
        print(json.dumps({"paired_market_shadow_status": paired_status}, sort_keys=True), flush=True)

    def finish():
        emit_paired_status()
        if prepared_offer_day and isinstance(feed, dict):
            feed["prepared_offer_day"] = prepared_offer_day
        return feed

    paired_sections = {
        key: feed.get(key, []) for key in ("top_daily_picks", "prime_picks", "value_picks")
    } if paired_shadow_enabled else {}
    # Audit only aggregate publication gates: real-provider prices may exist
    # without enough model confidence, history, or a valid close-odds VALUE
    # quote. Never expose names, full provider payloads or private evidence.
    _selection_audit = feed.get("market_selection") or {}
    print(json.dumps({"match_winner_selection_audit": {
        "betting_day": public_offer_day,
        "prediction_rows": len(predictions),
        "winner_inputs": winner_input_audit(ledger_predictions, public_offer_day),
        "priced_rows": (_selection_audit.get("selection_counts") or {}).get("priced_match_winner_rows"),
        "top_qualified": len(feed.get("top_daily_picks") or []),
        "value_qualified": len(feed.get("value_picks") or []),
        "top_rejection_counts": _selection_audit.get("top_rejection_counts") or {},
        "value_qualification": _selection_audit.get("value_audit") or {},
        "top_floor": (_selection_audit.get("top_daily_rule") or {}).get("core_min_probability"),
        "value_floor": (_selection_audit.get("value_rule") or {}).get("min_probability"),
        "provider_requests_added": 0,
    }}, default=str), flush=True)
    # PRIME remains internal, but its rows carry a separately trained-on-history
    # conditional projection used only after the favourite loses set 1 LIVE.
    _morning_memory_probe("publication_comeback_before")
    feed, comeback_report = annotate_live_second_set_projections(feed, matches, now=now)
    _morning_memory_probe("publication_comeback_after")
    feed["market_selection"] = {
        **(feed.get("market_selection") or {}),
        "live_second_set_projection_report": comeback_report,
    }
    # First validate/restore the *current selector output* before daily carry-forward.
    # The selector integrity contract is exact only at this stage: after the
    # betting-day snapshot is merged, the final public feed is intentionally a
    # superset because already-issued morning rows remain visible after start.
    _morning_memory_probe("publication_integrity_before")
    feed = clean(feed)
    projection_quarantine = []
    feed = restore_published_market_snapshots(
        feed, records, quarantine_report=projection_quarantine,
    )
    integrity = _projection_presentation_integrity(
        feed, ace_picks=issued_ace_picks, sg_picks=sg_picks,
        quarantined=projection_quarantine,
    )
    if projection_quarantine:
        print(json.dumps({"projection_publication_quarantine": integrity},
                         sort_keys=True), flush=True)
    feed["market_selection"] = {
        **(feed.get("market_selection") or {}),
        "presentation_integrity": integrity,
    }

    # r55 daily offer snapshot: once an exact market row has been successfully
    # deployed/issued during the current BlinQ betting day, keep that immutable
    # row in the public offer even after its event starts. New TOP/VALUE/ACES
    # rows may not append after the confirmed morning offer is locked. Other
    # categories remain independent. Do this after current-selector integrity;
    # carried rows are expected to make final section counts larger than the
    # current selector counts.
    snapshot_sources = []
    if isinstance(prior_snapshot, dict) and prior_snapshot:
        snapshot_sources.append(prior_snapshot)
    if isinstance(prior_feed, dict) and prior_feed:
        snapshot_sources.append(prior_feed)
    if prepared_offer_day:
        # C-011: D sections on the offer clock; D-1 keeps only issued rows.
        feed, daily_snapshot_report = carry_forward_prepared_offer(
            feed, snapshot_sources, records, now=now, offer_now=offer_now,
            start_hour=betting_day_start_hour,
        )
        feed["prepared_offer_day"] = prepared_offer_day
    elif snapshot_sources or morning_refresh or daily_telegram_offer_locked(
        records, now=now, start_hour=betting_day_start_hour,
    ):
        feed, daily_snapshot_report = carry_forward_betting_day_market_rows(
            feed,
            snapshot_sources,
            records,
            now=now,
            start_hour=betting_day_start_hour,
        )
        feed["market_selection"] = {
            **(feed.get("market_selection") or {}),
            "daily_offer_snapshot": daily_snapshot_report,
        }

    feed = clean(feed)
    validate_publication_candidate(feed, records)
    validate_market_publication_candidate(feed, records)
    validate_no_late_telegram_offer_rows(
        feed, records, now=now, start_hour=betting_day_start_hour,
    )
    if prepared_offer_day:
        validate_no_late_telegram_offer_rows(
            feed, records, now=offer_now, start_hour=betting_day_start_hour,
        )
    snapshot = build_daily_offer_snapshot(
        feed,
        now=now,
        start_hour=betting_day_start_hour,
        **({"offer_day_now": offer_now} if prepared_offer_day else {}),
    )
    # Decorate only the serving feed, after all immutable issuance checks.
    # Historical ledger, snapshots and REAL betting ROI stay untouched.
    feed, indicative_audit = annotate_feed_indicative_odds(feed)
    feed["indicative_odds_audit"] = indicative_audit
    if wave_options:
        try:
            from winner_price_waves import decorate
            shown = dict(feed)
            wave_audit = decorate(shown, prior_feed, pulse, now=now)
            feed = shown
        except Exception as exc:
            print(json.dumps({"winner_display_unavailable": type(exc).__name__}), flush=True)
    try:  # Coloured dots: which Slovak bookmakers list the pick. Display only, no provider call.
        from pulse_sk_offer import mark_books
        from tennis_state import State
        board = morning_board() if morning_board else State("pulse-sk")
        print(json.dumps({"sk_marks": mark_books(feed, prior_feed, board.data.get("offer") or {},
                                                 datetime.now(timezone.utc))}), flush=True)
    except Exception as exc:
        print(json.dumps({"sk_marks": "unavailable:" + type(exc).__name__}), flush=True)
    if ace_api_price_policy.enabled():
        ace_api_price_policy.mark_issued_sk_sources(feed)
    # Separate ACCA ledger never enters the singles betting KPI or ordinary
    # publication arrays. All existing data comes from this generation.
    acca_asset = None
    from tbt.services import acca_triple
    if acca_triple.enabled():
        try:
            from winner_price_waves import all_pairs, price_row, event_id
            from actual_start_archive import verify_private_destination
            if store.repository != "BackstageTalks/tbt-data" or not verify_private_destination():
                raise RuntimeError("ACCA private archive unverified")
            acca_asset = store.directory / acca_triple.ASSET
            if acca_triple.ASSET in store._asset_names():
                store.download(extra_names=(acca_triple.ASSET,), required_names=(acca_triple.ASSET,),
                               require_bundle_manifest=True)
                previous = read_json(acca_asset,None)
            else:
                previous = acca_triple.empty_state()
            pairs = {event_id(row): all_pairs(row, winner_pairs or {}, pulse, now)
                     for row in predictions if isinstance(row,dict)} if wave_options else {}
            catalog = acca_triple.eligible_legs(predictions, pairs, day=public_offer_day,
                                                now=now, price_row=price_row) if wave_options else {}
            acca = acca_triple.update(previous,catalog,records,day=public_offer_day,now=now,morning=morning_refresh)
            feed[acca_triple.KEY] = acca_triple.display(acca,public_offer_day,now)
            write_json(acca_asset,clean(acca))
        except Exception as exc:
            acca_asset = None
            feed.pop(acca_triple.KEY,None)
            print(json.dumps({"acca_triple_unavailable": type(exc).__name__}),flush=True)
    write_json(store.directory / "ledger.json", records)
    write_json(store.directory / "feed.json", feed)
    write_json(store.directory / "daily_offer_snapshot.json", snapshot)
    _morning_memory_probe("publication_candidate_files_after")

    # Persist the complete pre-match singles selector universe for chronological
    # replay. Monthly gzip partitions keep release asset count bounded while
    # preserving every generated snapshot. Outcomes are deliberately absent.
    archive_ready = False
    try:
        if not _optional_allowed("selection_diagnostics"):
            paired_status["candidate_archive_status"] = "SKIPPED_MORNING_MEMORY_BUDGET"
            if paired_shadow_enabled:
                paired_status.update(status="SKIPPED_MORNING_MEMORY_BUDGET", phase="selection_diagnostics")
            raise MemoryError("morning memory budget")
        _morning_memory_probe("selection_archive_prepare_before")
        candidate_snapshot = clean(build_selection_candidate_snapshot(
            predictions, generated_at=now, public_offer_day=public_offer_day,
        ))
        if os.getenv("TBT_MORNING_EVIDENCE") == "true":
            try:
                from morning_diagnostics import annotate
                annotate(candidate_snapshot)
            except Exception:
                print("::warning::Morning diagnostics unavailable, original candidate snapshot retained")
        if wave_options:
            candidate_snapshot["winner_waves"] = clean(wave_audit)
        candidate_month_path = store.directory / f"selection_candidates_{now:%Y-%m}.json.gz"
        candidate_history = {"schema": 1, "month": f"{now:%Y-%m}", "snapshots": []}
        if morning_refresh and os.getenv("MORNING_REFRESH", "").lower() == "true":
            if candidate_month_path.name in store._asset_names():
                from tempfile import TemporaryDirectory
                with TemporaryDirectory() as directory:
                    reader = ReleaseStore(store.repository, store.tag, Path(directory))
                    reader.download(extra_names=(candidate_month_path.name,), required_names=(candidate_month_path.name,))
                    import shutil
                    shutil.copyfile(reader.directory / candidate_month_path.name, candidate_month_path)
            else:
                candidate_month_path.unlink(missing_ok=True)
        if candidate_month_path.exists():
            with gzip.open(candidate_month_path, "rt", encoding="utf-8") as handle:
                existing = json.load(handle)
            if not isinstance(existing, dict) or not isinstance(existing.get("snapshots"), list):
                raise ValueError("Invalid selection candidate history; refusing to overwrite replay evidence")
            candidate_history = existing
        _morning_memory_probe("selection_archive_existing_loaded")
        # The owner approved prospective selector shadow, NOT public champion
        # promotion. Reuse the existing single-writer private monthly candidate
        # partition instead of creating a new ledger, scheduler, API or writer.
        new_market_rank_shadow = None
        if os.getenv("TBT_MARKET_RANK_SHADOW_ENABLED", "").lower() == "true" and _optional_allowed("market_rank_shadow"):
            try:
                from tbt.services.market_rank_shadow import (
                    build_market_rank_shadow, first_day_shadow)
                frozen = first_day_shadow(candidate_history, public_offer_day=public_offer_day)
                if frozen is None:
                    new_market_rank_shadow, shadow_counts = build_market_rank_shadow(
                        predictions, observed_at=now,
                        public_offer_day=public_offer_day,
                        champion_sha256=champion_sha256,
                    )
                    if new_market_rank_shadow is not None:
                        candidate_snapshot["market_rank_shadow"] = new_market_rank_shadow
                    print(json.dumps({"market_rank_shadow_capture": {
                        "status": "FIRST_CAPTURE_PREPARED" if new_market_rank_shadow else "NO_PRESTART_SINGLES",
                        "counts": shadow_counts, "public_offer_day": public_offer_day,
                        "incremental_provider_requests": 0,
                        "production_modified": False,
                    }}), flush=True)
                else:
                    print(json.dumps({"market_rank_shadow_capture": {
                        "status": "FROZEN_DAY_UNCHANGED",
                        "public_offer_day": public_offer_day,
                        "original_sha256": frozen["sha256"],
                        "incremental_provider_requests": 0,
                        "production_modified": False,
                    }}), flush=True)
            except Exception as exc:
                # Report research failure; do not block a valid public prediction
                # transaction or silently mark a failed shadow capture as success.
                print(json.dumps({"warning": "market_rank_shadow_capture_failed",
                                  "error_type": type(exc).__name__,
                                  "detail": str(exc)[:280],
                                  "production_modified": False}), flush=True)
        if os.getenv("BLINQ_SELECTION_V2_SHADOW", "false").strip().lower() == "true":
            try:
                from selection_v2_shadow import FIELD, capture
                frozen_v2 = capture(candidate_snapshot, candidate_history, public_offer_day)
                if frozen_v2 is not None:
                    candidate_snapshot[FIELD] = frozen_v2
                    print(json.dumps({"selection_v2_shadow_prepared": len(frozen_v2["picks"]),
                                      "betting_day": public_offer_day}), flush=True)
            except Exception as exc:
                print(json.dumps({"selection_v2_shadow_failed": type(exc).__name__}), flush=True)
        # Offer SHADOW testing: virtual, never-published picks in categories the
        # admin 'Ponuka' excludes. Frozen once per betting day; research only.
        if _optional_allowed("offer_shadow"):
            try:
                from tbt.services.offer_shadow import build_offer_shadow, first_day_capture
                from tbt.services.tier_results import quote_snapshot
                candidate_snapshot["tier_quotes"] = quote_snapshot(tier_picks or [], now)
                if first_day_capture(candidate_history, public_offer_day=public_offer_day) is None:
                    offer_shadow = build_offer_shadow(
                        predictions, observed_at=now, public_offer_day=public_offer_day,
                        tier_picks=tier_picks, extra_variants={"aces_all_levels": ace_shadow_rows or [],
                                        "df_main_draw_paused": [r for r in ace_shadow_rows or [] if r.get("paused_main_draw")],
                                        "aces_line_first": line_first_shadow_rows or []})
                    if offer_shadow is not None:
                        candidate_snapshot["offer_shadow"] = offer_shadow
                        print(json.dumps({"offer_shadow_capture": {
                            k: len(v) for k, v in offer_shadow["variants"].items()}}), flush=True)
            except Exception as exc:
                print(json.dumps({"warning": "offer_shadow_capture_failed",
                                  "error_type": type(exc).__name__,
                                  "detail": str(exc)[:280]}), flush=True)
        paired_capture = None
        if paired_shadow_enabled:
            try:
                from paired_market_shadow import FIELD, build_capture
                if paired_candidate_predictions:
                    paired_capture, counts = build_capture(
                        candidate_history, predictions, paired_candidate_predictions, paired_sections,
                        observed_at=now, public_offer_day=public_offer_day,
                        champion_sha256=champion_sha256,
                        candidate_sha256=sha256(paired_candidate_path.read_bytes()).hexdigest(),
                    )
                    if paired_capture is not None:
                        candidate_snapshot[FIELD] = paired_capture
                    status = "PREPARED" if paired_capture else "NO_NEW_VERIFIED_PRICE_PAIRS"
                else:
                    status, counts = "NO_ACTIVE_CANDIDATE_PREDICTIONS", {}
                paired_status.update(status=status, counts=_bounded_paired_counts(counts))
                print(json.dumps({"paired_market_capture": {
                    "status": status, "counts": paired_status["counts"],
                }}), flush=True)
            except Exception:
                paired_status.update(status="FAILED", phase="paired_capture")
                print(json.dumps({"warning": "paired_market_capture_failed"}), flush=True)
        if paired_requested:
            candidate_snapshot["paired_market_shadow_status"] = {
                "status": paired_status["status"], "counts": paired_status["counts"],
            }
        candidate_history["snapshots"].append(candidate_snapshot)
        _morning_memory_probe("selection_archive_write_before")
        with gzip.open(candidate_month_path, "wt", encoding="utf-8", compresslevel=6) as handle:
            json.dump(clean(candidate_history), handle, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        _morning_memory_probe("selection_archive_write_after")
        archive_ready = True
        paired_status["candidate_archive_status"] = "PREPARED"
    except Exception as exc:
        if paired_status["candidate_archive_status"] != "SKIPPED_MORNING_MEMORY_BUDGET":
            paired_status["candidate_archive_status"] = "PREPARATION_FAILED"
            if paired_status["status"] == "PENDING":
                paired_status.update(status="NOT_RUN", phase="selection_diagnostics")
        if not morning_refresh:
            emit_paired_status()
            raise
        print(json.dumps({"warning": "selection_diagnostics_skipped", "error_type": type(exc).__name__}), flush=True)

    bundle = [
        store.directory / "ledger.json",
        store.directory / "feed.json",
        store.directory / "daily_offer_snapshot.json",
    ]
    if acca_asset is not None:
        bundle.append(acca_asset)
    if archive_ready and not morning_refresh:
        bundle.append(candidate_month_path)
    if isinstance(comparator_artifact, dict) and not comparator_artifact.get("reused"):
        from tbt.services.comparator_index import cache_serving_index
        comparator_path = store.directory / "comparator.json.gz"
        try:
            artifact = clean(comparator_artifact)
            index_path = cache_serving_index(artifact, store.directory)
            with gzip.open(comparator_path, "wt", encoding="utf-8", compresslevel=6) as handle:
                json.dump(artifact, handle, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            bundle.extend([comparator_path, index_path])
        except (ValueError, OSError, sqlite3.Error) as exc:
            comparator_artifact = None
            print(f"::warning::COMPARATOR_DEGRADED: cache generation failed ({type(exc).__name__})")
    # Verify the sent/reserved TG contract at the native writer boundary,
    # after computing the candidate but immediately before remote mutation.
    # No new TOP/VALUE/ESÁ may silently appear in a finalized betting day.
    def _telegram_offer_before_upload():
        from prepare_feed import _read_confirmed_telegram_state
        from telegram_offer_publisher import verify_frozen_daily_offer
        fence_now = datetime.now(timezone.utc)
        if early_publication_enabled():
            # C-011: never let a D-1 generation replace an early D offer,
            # and fence a prepared offer against its own day's reservation.
            assert_no_prepared_offer_regression(
                snapshot.get("betting_day"), _remote_daily_offer_snapshot(store.repository))
            fence_now = prepared_offer_clock(snapshot, fence_now,
                                             start_hour=betting_day_start_hour)
        print("Telegram exact offer native-writer fence:", json.dumps(
            verify_frozen_daily_offer(
                snapshot, _read_confirmed_telegram_state(store.repository),
                fence_now,
            ), sort_keys=True,
        ))

    try:
        store.upload_bundle(
            bundle,
            before_upload=_telegram_offer_before_upload,
            remove_names=("comparator.json.gz", "comparator-serving.sqlite3") if not isinstance(comparator_artifact, dict) else (),
        )
    except Exception:
        emit_paired_status()
        raise
    if not archive_ready:
        return finish()
    if morning_refresh:
        try:
            store.upload_bundle([candidate_month_path])
        except Exception as exc:
            paired_status["candidate_archive_status"] = "UPLOAD_FAILED"
            print(json.dumps({"warning": "selection_archive_upload_failed", "error_type": type(exc).__name__}), flush=True)
            return finish()
    paired_status["candidate_archive_status"] = "UPLOADED_UNVERIFIED"
    if paired_shadow_enabled:
        try:
            from paired_market_shadow import compare, verified_captures
            from tempfile import TemporaryDirectory

            with TemporaryDirectory(prefix="blinq-paired-market-") as temp:
                reader = ReleaseStore(store.repository, store.tag, Path(temp))
                previous_month = now.replace(day=1) - timedelta(days=1)
                previous_name = f"selection_candidates_{previous_month:%Y-%m}.json.gz"
                names = [candidate_month_path.name]
                if previous_name in reader._asset_names():
                    names.insert(0, previous_name)
                reader.download(extra_names=tuple(names), required_names=tuple(names),
                                require_bundle_manifest=True)
                histories = []
                local_hash = sha256(candidate_month_path.read_bytes()).hexdigest()
                remote = reader.directory / candidate_month_path.name
                if sha256(remote.read_bytes()).hexdigest() != local_hash:
                    raise RuntimeError("Paired market archive byte mismatch")
                for name in names:
                    with gzip.open(reader.directory / name, "rt", encoding="utf-8") as handle:
                        histories.append(json.load(handle))
                if paired_capture is not None:
                    if paired_capture not in list(verified_captures(histories[-1])):
                        raise RuntimeError("Paired market receipt missing from remote archive")
                    paired_status["readback_status"] = "PRIVATE_READBACK_VERIFIED"
                    print(json.dumps({"paired_market_readback": {
                        "status": "PRIVATE_READBACK_VERIFIED", "asset_sha256": local_hash,
                        "capture_sha256": paired_capture["sha256"],
                    }}), flush=True)
                else:
                    paired_status["readback_status"] = "ARCHIVE_VERIFIED_NO_NEW_CAPTURE"
                comparison = compare(histories, matches, asof=datetime.now(timezone.utc))
            print(json.dumps({"paired_market_comparison": comparison}, allow_nan=False), flush=True)
        except Exception:
            if paired_status["readback_status"] == "NOT_ATTEMPTED":
                paired_status["readback_status"] = "FAILED"
            print(json.dumps({"warning": "paired_market_readback_or_evaluation_failed"}), flush=True)
    if _optional_allowed("offer_shadow"):
        try:
            _publish_offer_shadow(candidate_history, settlement_source, now)
        except Exception as exc:
            print(json.dumps({"warning": "offer_shadow_publish_failed",
                              "error_type": type(exc).__name__,
                              "detail": str(exc)[:280]}), flush=True)
    if os.getenv("TBT_MARKET_RANK_SHADOW_ENABLED", "").lower() == "true" and _optional_allowed("market_rank_shadow"):
        try:
            from tbt.services.market_rank_shadow import (
                first_day_shadow, settled_comparison, markdown_summary)
            from tempfile import TemporaryDirectory
            if new_market_rank_shadow is not None:
                # Independent remote byte read-back from a new ReleaseStore,
                # not simply an upload success message or local file parse.
                with TemporaryDirectory(prefix="blinq-rank-shadow-readback-") as temp:
                    reader = ReleaseStore(store.repository, store.tag, Path(temp))
                    reader.download(
                        extra_names=(candidate_month_path.name,),
                        required_names=(candidate_month_path.name,),
                        require_bundle_manifest=True,
                    )
                    remote = reader.directory / candidate_month_path.name
                    if sha256(remote.read_bytes()).hexdigest() != sha256(
                            candidate_month_path.read_bytes()).hexdigest():
                        raise RuntimeError("Private shadow monthly release byte mismatch")
                    with gzip.open(remote, "rt", encoding="utf-8") as handle:
                        remote_history = json.load(handle)
                    remote_capture = first_day_shadow(
                        remote_history, public_offer_day=public_offer_day)
                    if remote_capture != new_market_rank_shadow:
                        raise RuntimeError("Remote immutable shadow receipt mismatch")
                print(json.dumps({"market_rank_shadow_readback": {
                    "status": "PRIVATE_READBACK_VERIFIED",
                    "source_asset": candidate_month_path.name,
                    "asset_sha256": sha256(candidate_month_path.read_bytes()).hexdigest(),
                    "capture_sha256": new_market_rank_shadow["sha256"],
                    "variants": list(new_market_rank_shadow["variants"]),
                    "real_provider_requests_added": 0,
                    "production_modified": False,
                }}), flush=True)
            # Canonical completed winners are only read, never appended to the
            # immutable pre-match candidate/receipt snapshots.
            comparison = settled_comparison(
                candidate_history, settlement_source, asof=now)
            print(json.dumps({"market_rank_shadow_comparison": comparison},
                             ensure_ascii=False, allow_nan=False), flush=True)
            summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
            if summary_path:
                with Path(summary_path).open("a", encoding="utf-8") as handle:
                    handle.write("\n" + markdown_summary(comparison))
        except Exception as exc:
            print(json.dumps({"warning": "market_rank_shadow_readback_unverified",
                              "error_type": type(exc).__name__,
                              "detail": str(exc)[:280],
                              "production_modified": False}), flush=True)
    return finish()


def _publish_offer_shadow(candidate_history, settlement_source, now) -> None:
    """Settle this month's virtual picks and send aggregates to Admin."""
    from urllib.request import Request, urlopen
    from tbt.services.offer_shadow import settle_month
    report = settle_month(candidate_history, settlement_source, asof=now)
    print(json.dumps({"offer_shadow_month": report}, ensure_ascii=False), flush=True)
    base = os.getenv("BLINQ_SHARED_API_BUDGET_URL", "")
    token = os.getenv("BLINQ_SHARED_API_BUDGET_TOKEN", "")
    if not base.endswith("/api-budget/reserve") or not token or not report["days"]:
        return
    url = base[: -len("/api-budget/reserve")] + "/offer-shadow"
    from tbt.services.tier_results import observations
    report["tier_rows"] = list(observations(candidate_history, settlement_source, now))
    body = json.dumps({"month": candidate_history.get("month") or f"{now:%Y-%m}",
                       "report": report}).encode()
    request = Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json", "X-Blinq-Worker-Token": token})
    with urlopen(request, timeout=20) as response:
        print(json.dumps({"offer_shadow_publish": response.status}), flush=True)


def _require_training_backup_gate(*, read_only_frozen: bool = False) -> dict:
    """Only one run-bound, independently read-back immutable full-input backup permits fit.

    No flag-only escape hatch: validate SHA-256 of the exact local frozen inputs,
    previously downloaded complete private release, and champion restore parity.
    """
    try:
        from guarded_candidate_backup import validate_certificate
        if read_only_frozen:
            return validate_certificate(require_writer_lock=False)
        return validate_certificate()
    except Exception as exc:
        raise RuntimeError(
            "Candidate training blocked: missing per-run immutable full-input "
            "backup, independent hash readback and isolated champion restore. "
            + str(exc)[:400]
        ) from exc


def _sg_handoff_stopped(reason, phase, *, failure=False):
    # Preserve the existing failure fields. Never include paths or row data.
    record = {"BLINQ_SG_HANDOFF": {"phase": phase, "reason": reason}}
    if failure:
        record.update(warning="point_model_shadow_failed", error_type=reason)
    else:
        record["notice"] = "Point shadow handoff skipped"
    print(json.dumps(record), flush=True)


def _late_point_shadow(now, morning):
    """The morning run has no room for the frozen candidate (challenger_load is
    memory-gated), so the first daytime refreshes hand over its predictions.
    Cards freeze once per match and only before its start (point_shadow_blob)."""
    if morning:
        return False
    # Until 13:59: the 12:15 refresh carries the noon Slovak prices and reaches this
    # point well after its start. The next refresh is at 14:15 or later.
    if not 8 <= now.astimezone(ZoneInfo("Europe/Bratislava")).hour <= 13:
        _sg_handoff_stopped("outside_window", "daytime")
        return False
    available = _available_mib()
    if available is None or available < _HEADROOM_PHASES["point_handoff"]:
        _sg_handoff_stopped("memory_unavailable" if available is None else "low_memory", "daytime")
        return False
    return True


def _point_shadow_after_offer(upcoming, predictions, challenger_predictions, champion, candidate_path, history, sg_context=None, weather=None, sk_links=None):
    if os.getenv("BLINQ_POINT_MODEL_SHADOW", "").lower() != "true":
        return _sg_handoff_stopped("disabled", "configuration")
    if not _optional_allowed("point_handoff"):
        return _sg_handoff_stopped("memory_gate", "morning")
    phase = "champion"
    try:
        from hashlib import file_digest
        from point_shadow_job import stage
        from tbt.models.point_anchor import MODEL_SHA
        with champion.open("rb") as source:
            champion_sha = file_digest(source, "sha256").hexdigest()
        if champion_sha != MODEL_SHA:
            if not challenger_predictions:
                return _sg_handoff_stopped("MissingCandidatePredictions", "candidate", failure=True)
            phase = "candidate"
            with candidate_path.open("rb") as source:
                if file_digest(source, "sha256").hexdigest() != MODEL_SHA:
                    raise ValueError("Frozen candidate unavailable")
        rows = predictions if champion_sha == MODEL_SHA else challenger_predictions
        phase = "transfer"
        if sg_context and sk_links:
            from pulse_sk_offer import shadow_totals
            offer, fresh, primary, alternatives, floors = sg_context
            sg_context = (offer, fresh, primary, shadow_totals(fresh, sk_links, alternatives), floors)
        stage(upcoming, rows, history, sg_context, weather, MODEL_SHA)
        if not sg_context:
            _sg_handoff_stopped("no_sg_context", "transfer")
    except Exception as exc:
        _sg_handoff_stopped(type(exc).__name__, phase, failure=True)


def _persist_candidate_shadow(store, paths):
    """Store the evidence. A failed upload must not discard finished predictions."""
    try:
        store.upload_bundle(paths)
    except Exception as exc:
        print(json.dumps({"warning": "candidate_shadow_not_stored",
                          "error_type": type(exc).__name__}), flush=True)
        return False
    return True


def _sg_counts(rows):
    return {market: sum(row.get("market") == market for row in rows)
            for market in ("sets", "games")}


def _sg_selection_counts(report, tier, live, shadow):
    # Only the two known keys and validated counters can enter the public log.
    def count(market):
        value = (report.get("candidate_cards") or {}).get(market)
        return value if type(value) is int and value >= 0 else None

    return {
        "preselection_funnel": public_sg_preselection_funnel(report),
        "candidates": {m: count(m) for m in ("sets", "games")},
        "passed_confidence_before_pause": _sg_counts(tier),
        "suspended": {m: report.get(m + "_suspended") is True
                      if type(report.get(m + "_suspended")) is bool else None
                      for m in ("sets", "games")},
        "live_before_pricing": _sg_counts(live),
        "shadow_only_pool": _sg_counts(shadow),
        "price_rejected": None,
        "value_rejected": None,
    }


def main():
    parser = argparse.ArgumentParser(description="Offline BlinQ training and prediction publication")
    parser.add_argument("mode", choices=["train", "refresh", "current-refresh", "backtest"])
    parser.add_argument("--data-repository", default=os.getenv("TBT_DATA_REPOSITORY", "BackstageTalks/tbt-data"))
    parser.add_argument("--max-requests", type=int, default=14500)
    parser.add_argument(
        "--market-odds-max-events",
        type=int,
        default=-1,
        help="Provider-1 odds event cap (-1 = use remaining request budget; 0 = disable)",
    )
    parser.add_argument(
        "--propline-max-events", type=int, default=-1,
        help="PropLine fallback events (-1 = provider-quota guarded; 0 = disable)",
    )
    parser.add_argument(
        "--doubles-odds-max-events",
        type=int,
        default=-1,
        help="Doubles event cap (-1 = unlimited events, bounded by request budget; 0 = disable)",
    )
    parser.add_argument(
        "--betting-day-start-hour",
        type=int,
        default=6,
        help="Europe/Bratislava local hour that starts the BlinQ betting day",
    )
    parser.add_argument(
        "--morning-refresh", action="store_true",
        help="Prepare the upcoming local betting day before 06:00 and wait until 06:01 to publish",
    )
    parser.add_argument("--promote", action="store_true")
    parser.add_argument("--training-profile", choices=sorted(TRAINING_PROFILES), default="standard")
    parser.add_argument("--verified-feature-cache", default=None,
                        help="Same-run SHA-sealed frame produced by the protected leakage audit")
    parser.add_argument("--frozen-backed-compute", action="store_true",
                        help="Protected training only: fit from immutable local snapshot without writer lock")
    args = parser.parse_args()
    if args.morning_refresh:
        os.environ["MORNING_REFRESH"] = "true"
    # Issue #405: the metric flag alone is NOT operator approval or rollback proof.
    # Fail before any canonical/model release read or write, or provider request.
    if args.promote:
        parser.error(
            "Production model promotion disabled: requires separate explicit "
            "operator approval and verified isolated champion rollback evidence"
        )
    # Without an independently restored immutable complete input backup, every
    # real candidate fit must fail before any model/CDB/network access.
    frozen = bool(args.frozen_backed_compute)
    if frozen and (args.mode != "train" or not args.verified_feature_cache or args.promote):
        parser.error("Frozen lock-free fitting requires protected nonpromoting training and audited feature cache")
    training_certificate = None
    if args.mode == "train":
        try:
            training_certificate = (_require_training_backup_gate(read_only_frozen=True) if frozen
                                    else _require_training_backup_gate())
        except RuntimeError as exc:
            parser.error(str(exc))
    if not 1 <= args.max_requests <= 14500:
        parser.error("refresh allowance must be 1..14500")
    if args.market_odds_max_events < -1:
        parser.error("market-odds-max-events must be >= -1 (-1 means uncapped)")
    if args.propline_max_events < -1:
        parser.error("propline-max-events must be >= -1 (-1 means provider-quota guarded)")
    if args.doubles_odds_max_events < -1:
        parser.error("doubles-odds-max-events must be >= -1 (-1 means uncapped)")
    if not 0 <= args.betting_day_start_hour <= 23:
        parser.error("betting-day-start-hour must be 0..23")
    cache = ROOT / ".cache/tbt"
    history_dir = cache / "history"
    history_store = ReleaseStore(args.data_repository, "tbt-data-v1", history_dir)
    # Immutable local snapshot was already downloaded and remotely read back
    # under the writer lock. Do not overwrite it with a newer mutable CDB tag.
    if not frozen:
        history_store.download(pin_asset_ids=True)  # half the GitHub requests
    # Repeated strings are shared: same records, about a fifth less memory. Training and backtests load as before.
    light = args.morning_refresh or args.mode == "current-refresh"
    matches = (load_partitions(history_dir, compact=True,
                               release_unused_memory=args.mode in {"refresh", "current-refresh"})
               if light else load_partitions(history_dir))
    matches, history_safety = sanitize_history_identities(matches)
    _memory_checkpoint("history_loaded")
    if history_safety.get("changed"):
        print(json.dumps({"history_safety": history_safety}, ensure_ascii=False), flush=True)

    atp_leaderboards = None
    if args.mode in {"train", "backtest", "refresh", "current-refresh"}:
        atp_dir = cache / "atp-leaderboards"
        atp_asset = "atp_leaderboards_1991_2026_52week_career.csv"
        try:
            atp_store = ReleaseStore(
                args.data_repository,
                "tbt-atp-leaderboards-v1",
                atp_dir,
            )
            assets = ({atp_asset} if (atp_dir / atp_asset).is_file() else set()) if frozen else atp_store._asset_names()
            if atp_asset in assets:
                if not frozen:
                    atp_store.download(
                        extra_names=(atp_asset,),
                        required_names=(atp_asset,),
                        require_bundle_manifest=True,
                    )
                atp_leaderboards = ATPLeaderboardPriors.from_csv(
                    atp_dir / atp_asset
                )
                print(json.dumps({
                    "atp_leaderboards": {
                        "status": "loaded",
                        "asset": atp_asset,
                        "historical_policy": "previous_completed_season_only",
                        "current_policy": "rolling_52week",
                    }
                }, ensure_ascii=False), flush=True)
            else:
                print(json.dumps({
                    "warning": "atp_leaderboards_release_missing_asset",
                    "asset": atp_asset,
                }), flush=True)
        except Exception as exc:
            print(json.dumps({
                "warning": "atp_leaderboards_unavailable",
                "reason": str(exc)[:300],
            }), flush=True)
    wta_season_stats = None
    if args.mode in {"train", "backtest", "refresh", "current-refresh"}:
        wta_dir = cache / "wta-season-stats"
        wta_asset = "wta_stats_2010_2026_serving_returning.csv"
        try:
            wta_store = ReleaseStore(
                args.data_repository,
                "tbt-wta-season-stats-v1",
                wta_dir,
            )
            wta_assets = ({wta_asset} if (wta_dir / wta_asset).is_file() else set()) if frozen else wta_store._asset_names()
            if wta_asset in wta_assets:
                if not frozen:
                    wta_store.download(
                        extra_names=(wta_asset,),
                        required_names=(wta_asset,),
                        require_bundle_manifest=True,
                    )
                wta_season_stats = WTASeasonPriors.from_csv(wta_dir / wta_asset)
                print(json.dumps({
                    "wta_season_stats": {
                        "status": "loaded",
                        "asset": wta_asset,
                        "historical_policy": "previous_completed_season_only",
                        "current_policy": "previous_completed_season_only",
                    }
                }, ensure_ascii=False), flush=True)
            else:
                print(json.dumps({
                    "warning": "wta_season_stats_release_missing_asset",
                    "asset": wta_asset,
                }), flush=True)
        except Exception as exc:
            print(json.dumps({
                "warning": "wta_season_stats_unavailable",
                "reason": str(exc)[:300],
            }), flush=True)

    atp_rank_history = None
    wta_rank_history = None
    rank_feature_input_report = {}
    if args.mode in {"train", "backtest"}:
        rank_inputs = load_rank_feature_inputs(
            args.data_repository,
            cache / "rank-feature-inputs",
            matches,
            frozen=bool(frozen),
        )
        atp_rank_history = rank_inputs.atp
        wta_rank_history = rank_inputs.wta
        rank_feature_input_report = rank_inputs.report
        print(json.dumps({"rank_feature_inputs": rank_feature_input_report}, ensure_ascii=False), flush=True)

    model_dir = cache / "model"
    if args.mode == "backtest":
        report = clean(walk_forward_backtest(
            matches,
            atp_leaderboards=atp_leaderboards,
            atp_rank_history=atp_rank_history,
            wta_rank_history=wta_rank_history,
            wta_season_stats=wta_season_stats,
        ))
        report["rank_feature_input_bundle"] = clean(rank_feature_input_report)
        path = cache / "backtest.json"
        write_json(path, report)
        store = ReleaseStore(args.data_repository, "tbt-reports-v1", cache / "reports")
        store.upload([path])
        print(json.dumps(report.get("overall", report.get("metrics", {})), indent=2))
        return
    if args.mode == "train":
        if not isinstance(training_certificate, dict) or not training_certificate.get("candidate_tag"):
            parser.error("No run-bound independently backed-up candidate release target")
        # Keep Model Lab's current candidate untouched. Store each new candidate
        # under an immutable per-run tag until separately reviewed.
        candidate = ReleaseStore(args.data_repository, training_certificate["candidate_tag"], model_dir,
                                 draft=True)
        candidate_assets = candidate._asset_names()
        if frozen and candidate_assets:
            parser.error("Reserved immutable per-run candidate already contains assets; refusing overwrite")
        candidate.download(
            extra_names=("promotion_history.json",),
            required_names=("promotion_history.json",) if "promotion_history.json" in candidate_assets else (),
        )
        promotion_history_path = model_dir / "promotion_history.json"
        promotion_history = (_promotion_history(promotion_history_path)
                             if "promotion_history.json" in candidate_assets else [])
        production_dir = cache / "production"
        production = ReleaseStore(args.data_repository, "tbt-model-production-v1", production_dir)
        production_assets = production._asset_names()
        champion = None
        if production_assets:
            if not frozen:
                production.download(
                    extra_names=("model.joblib", "training_report.json", "promotion_history.json"),
                    required_names=("model.joblib", "training_report.json") +
                        (("promotion_history.json",) if "promotion_history.json" in production_assets else ()),
                )
            champion = load_model(str(production_dir / "model.joblib"))
            for decision in (_promotion_history(production_dir / "promotion_history.json")
                             if "promotion_history.json" in production_assets else []):
                if decision not in promotion_history:
                    promotion_history.append(decision)
        # Remote source lookups and prior loading may race concurrent metadata
        # changes; compare every locally consumed raw input to the immutable
        # remotely verified backup immediately before any model fitting.
        (_require_training_backup_gate(read_only_frozen=True) if frozen
                                    else _require_training_backup_gate())
        verified_frame = None
        if args.verified_feature_cache is not None:
            from verified_training_frame import load as load_verified_frame
            verified_frame = load_verified_frame(
                args.verified_feature_cache, args.training_profile, matches)
        # Hand over the only reference: ~1m match objects take most of the 16 GB
        # runner, and the fit drops the ones outside its learning window.
        history_rows, frame_rows = [matches], [verified_frame]
        del matches, verified_frame
        result = train_from_matches(
            history_rows.pop(),
            production_model=champion,
            promotion_history=promotion_history,
            atp_leaderboards=atp_leaderboards,
            atp_rank_history=atp_rank_history,
            wta_rank_history=wta_rank_history,
            wta_season_stats=wta_season_stats,
            training_profile=args.training_profile,
            verified_frame=frame_rows.pop(),
        )
        report = clean(result.report)
        report["rank_feature_input_bundle"] = clean(rank_feature_input_report)
        governance = report.get("evaluation_governance") or {}
        fingerprint = str(governance.get("holdout_fingerprint") or "")
        eligibility_reason = governance.get("eligibility_reason")
        deferred = eligibility_reason == "no_eligible_unseen_evaluation_rows"

        if deferred:
            # This is not a model/data failure. The candidate is reproducibly
            # trainable, but production promotion must wait for later matches
            # that neither the champion nor an earlier promotion decision saw.
            eligible = False
            gate_reasons = [eligibility_reason]
        else:
            eligible, gate_reasons = _promotion_metric_gate(report)
            if not fingerprint:
                eligible = False
                gate_reasons.append("missing_holdout_fingerprint")
            elif _holdout_already_used(promotion_history, fingerprint):
                eligible = False
                gate_reasons.append("reused_holdout_fingerprint")

        if args.training_profile in RESEARCH_PROFILES:
            eligible = False
            gate_reasons.append("top_market_validation_required")

        if not args.promote:
            decision_status = "not_requested"
        elif deferred:
            decision_status = "deferred"
        elif eligible:
            decision_status = "approved"
        else:
            decision_status = "rejected"

        decision = {
            "holdout_fingerprint": fingerprint,
            "candidate_version": result.model.version,
            "production_version": getattr(champion, "version", None),
            "decided_at": datetime.now(timezone.utc).isoformat(),
            "reference": governance.get("promotion_reference"),
            "holdout_period": (report.get("periods") or {}).get("holdout"),
            "holdout_metrics": report.get("holdout"),
            "production_metrics": report.get("production_holdout"),
            "delta_vs_elo": report.get("delta_vs_elo"),
            "delta_vs_production": report.get("delta_vs_production"),
            "eligible": eligible,
            "promotion_requested": args.promote,
            "decision": decision_status,
            "reasons": gate_reasons,
        }
        model_to_save = result.model
        if args.promote and eligible:
            # The untouched holdout has finished its only governance job. Build
            # a fresh serving artifact that consumes all outcomes through the
            # evaluated period while freezing the selected blend/calibrator type.
            model_to_save = refit_serving_model(result)
            decision["serving_version"] = model_to_save.version
            decision["serving_history_end"] = model_to_save.metadata.get("history_end")
            report["serving_refit"] = {
                "enabled": True,
                "selection_model_version": result.model.version,
                "serving_model_version": model_to_save.version,
                "selection_evaluation_end": result.model.metadata.get("evaluation_end"),
                "serving_history_end": model_to_save.metadata.get("history_end"),
                "production_train_matches": model_to_save.metadata.get("production_train_matches"),
                "production_calibration_matches": model_to_save.metadata.get(
                    "production_calibration_matches"
                ),
                "blend_weight_boost": model_to_save.blend_weight,
                "elo_weight": getattr(model_to_save, "elo_weight", 0.0),
                "calibration_method": model_to_save.calibrator.kind,
            }

        # Only an actual requested promotion decision consumes holdout evidence.
        # Preview training and deferred attempts must leave unseen data reusable.
        # Rejected *requested* promotions still consume the tested cohort.
        if args.promote and fingerprint and not deferred:
            promotion_history.append(decision)

        # Keep the current attempt visible even when it is deferred and thus is
        # intentionally absent from promotion_history.
        report["promotion_decision"] = decision
        report["immutable_training_backup"] = {
            "tag": training_certificate["backup_tag"],
            "champion_sha256": training_certificate["champion_sha256"],
            "application_sha": training_certificate["application_sha"],
            "asset_count": training_certificate["all_assets_remotely_verified"],
            "candidate_tag": training_certificate["candidate_tag"],
        }
        # The canonical/prior inputs must not drift during the fit.
        (_require_training_backup_gate(read_only_frozen=True) if frozen
                                    else _require_training_backup_gate())
        save_model(model_to_save, str(model_dir / "model.joblib"))
        write_json(model_dir / "training_report.json", report)
        write_json(promotion_history_path, promotion_history)
        if frozen:
            # EXISTING canonical single-writer primitive, re-acquired only for
            # remote model publication. The protected workflow finally step
            # releases it after independent evidence/readback.
            from cdb_global_writer_lock import acquire
            from guarded_candidate_backup import sha as file_sha
            acquire(args.data_repository, ROOT / ".cdb-global-writer-lock.json",
                    wait_seconds=1200)
            _require_training_backup_gate()  # prove exact writer ownership
            latest_dir = cache / "current-champion-publication-check"
            latest = ReleaseStore(args.data_repository, "tbt-model-production-v1", latest_dir)
            latest.download(extra_names=("model.joblib",),
                            required_names=("model.joblib",), require_bundle_manifest=True)
            if file_sha(latest_dir / "model.joblib") != training_certificate["champion_sha256"]:
                raise RuntimeError("Serving champion changed during frozen fit; refusing candidate publication")
            if candidate._asset_names():
                raise RuntimeError("Frozen candidate release already contains assets; refusing overwrite")
        candidate_files = [model_dir / "model.joblib", model_dir / "training_report.json",
                           promotion_history_path]
        candidate.upload_bundle(candidate_files)
        # Seal the release only now, with every file in place.
        from guarded_candidate_backup import publish_verified_draft, sha as asset_sha
        publish_verified_draft(training_certificate["candidate_tag"], {
            path.name: asset_sha(path)
            for path in [*candidate_files, model_dir / candidate.BUNDLE_MANIFEST]})
        print(json.dumps(decision, indent=2))
        if args.promote:
            if deferred:
                print(
                    "Candidate saved. Promotion deferred until new unseen evaluation rows exist; "
                    "current champion unchanged.",
                    flush=True,
                )
                return
            if not eligible:
                raise SystemExit("Candidate saved. Promotion refused by governance gate; current champion unchanged.")
            production.upload_bundle([model_dir / "model.joblib", model_dir / "training_report.json",
                                      promotion_history_path])
        return
    if not settings.rapidapi_key:
        parser.error("RAPIDAPI_KEY is required")
    model_store = ReleaseStore(args.data_repository, "tbt-model-production-v1", model_dir)
    model_store.download(
        extra_names=("model.joblib", "training_report.json"),
        required_names=("model.joblib", "training_report.json"),
    )
    model = load_model(str(model_dir / "model.joblib"))
    report = read_json(model_dir / "training_report.json", {})

    # Private challenger shadow evaluation. This never mutates the public feed
    # and never consumes Tennis provider requests. A broken/missing shadow
    # artifact must not block the production refresh.
    challenger_model = None
    challenger_version = ""
    shadow_dir = cache / "shadow"
    shadow_store = None
    shadow_ledger = []
    shadow_report = {}
    shadow_enabled = False
    candidate_dir = cache / "candidate-shadow"
    try:
        if not _optional_allowed("challenger_load"):
            raise MemoryError("morning memory budget")
        candidate_store = ReleaseStore(
            args.data_repository, "tbt-model-candidate-v1", candidate_dir
        )
        candidate_assets = candidate_store._asset_names()
        if "model.joblib" in candidate_assets:
            candidate_store.download(
                extra_names=("model.joblib",),
                required_names=("model.joblib",),
            )
            challenger_model = load_model(str(candidate_dir / "model.joblib"))
            challenger_version = str(getattr(challenger_model, "version", "") or "")

        shadow_store = ReleaseStore(
            args.data_repository, "tbt-model-shadow-v1", shadow_dir
        )
        shadow_assets = shadow_store._asset_names()
        shadow_required = {"shadow_ledger.json", "shadow_report.json"}
        if shadow_required <= shadow_assets:
            shadow_store.download(
                extra_names=tuple(sorted(shadow_required)),
                required_names=tuple(sorted(shadow_required)),
            )
            prior_shadow = read_json(shadow_dir / "shadow_ledger.json", [])
            if not isinstance(prior_shadow, list):
                raise ValueError("Invalid shadow ledger")
            shadow_ledger = prior_shadow
        elif shadow_assets & shadow_required:
            raise FileNotFoundError("Incomplete private shadow evaluation release")
        elif not shadow_assets:
            # Bootstrap the private shadow release immediately.  A later provider
            # failure (for example shared-budget exhaustion) must never leave a
            # created release with no ledger/report assets.
            initial_report = build_shadow_report(
                [],
                production_model_version=str(getattr(model, "version", "") or ""),
                challenger_model_version=challenger_version,
            )
            initial_report["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
            initial_report["status"] = "initialized_waiting_for_first_pre_match_snapshot"
            write_json(shadow_dir / "shadow_ledger.json", [])
            write_json(shadow_dir / "shadow_report.json", clean(initial_report))
            shadow_store.upload_bundle([
                shadow_dir / "shadow_ledger.json",
                shadow_dir / "shadow_report.json",
            ])
            shadow_assets = shadow_required

        shadow_enabled = bool(
            challenger_model is not None
            and challenger_version
            and challenger_version != str(getattr(model, "version", "") or "")
        )
    except Exception as exc:
        print(json.dumps({
            "warning": "shadow_evaluation_disabled",
            "detail": str(exc)[:500],
        }, ensure_ascii=False), flush=True)
        challenger_model = None
        challenger_version = ""
        shadow_store = None
        shadow_enabled = False

    production_requires_rank_history = _model_requires_rank_history(model)
    shadow_requires_rank_history = bool(
        shadow_enabled and _model_requires_rank_history(challenger_model)
    )
    if production_requires_rank_history:
        rank_inputs = load_rank_feature_inputs(
            args.data_repository,
            cache / "rank-feature-inputs",
            matches,
        )
        atp_rank_history = rank_inputs.atp
        wta_rank_history = rank_inputs.wta
        rank_feature_input_report = rank_inputs.report
        print(json.dumps({"rank_feature_inputs": rank_feature_input_report}, ensure_ascii=False), flush=True)
    elif shadow_requires_rank_history:
        try:
            rank_inputs = load_rank_feature_inputs(
                args.data_repository,
                cache / "rank-feature-inputs",
                matches,
            )
            atp_rank_history = rank_inputs.atp
            wta_rank_history = rank_inputs.wta
            rank_feature_input_report = rank_inputs.report
            print(json.dumps({"rank_feature_inputs": rank_feature_input_report}, ensure_ascii=False), flush=True)
        except Exception as exc:
            print(json.dumps({
                "warning": "rank_enabled_shadow_disabled",
                "detail": str(exc)[:500],
            }, ensure_ascii=False), flush=True)
            challenger_model = None
            challenger_version = ""
            shadow_enabled = False

    prediction_dir = cache / "predictions"
    morning_board = None
    if args.morning_refresh and os.getenv("TBT_BLEND_TWO_WAVE", "").strip().lower() == "true":
        from winner_price_waves import prefetch_board
        from tennis_state import State as StoredTennisState
        morning_board = prefetch_board(lambda: StoredTennisState("pulse-sk"))
    prediction_store = ReleaseStore(
        args.data_repository,
        "tbt-predictions-v1",
        prediction_dir,
    )
    prediction_ledger = _load_prediction_ledger(prediction_store)
    # _load_prediction_ledger downloads the complete prior release when one
    # exists. Keep the previously deployed candidate as the source of truth for
    # today's already-issued offer rows.
    prior_feed = read_json(prediction_dir / "feed.json", {})
    if not isinstance(prior_feed, dict):
        prior_feed = {}
    prior_snapshot = read_json(prediction_dir / "daily_offer_snapshot.json", {})
    if not isinstance(prior_snapshot, dict):
        prior_snapshot = {}
    doubles_dir = cache / "doubles"
    doubles_store = ReleaseStore(args.data_repository, "tbt-doubles-data-v1", doubles_dir)
    doubles_history = _load_doubles_history(doubles_store)
    current_only = args.mode == "current-refresh"
    # The Azure CAS shared budget is the authoritative provider-day limit.
    # Reserve *actual calls* through RapidTennisClient, not the requested
    # maximum in the historical CDB ledger. Pre-reserving 14500 could starve
    # later jobs even if the morning refresh used only a small fraction, and
    # needlessly created an extra GitHub release bundle transaction.
    # Keep the existing secondary local per-run guard and shared 500 reserve.
    allowance = args.max_requests
    # A complete refresh now includes the verified rank-history/identity inputs,
    # canonical recent-history checkpoints, and multiple odds-backed markets.
    # The former 30-minute local deadline expired *before* upcoming discovery on
    # 2026-10-15. Allow up to two hours for provider work; per-run request caps,
    # the shared provider-day budget, and the Actions job timeout stay enforced.
    budget = LocalRequestBudget(history_dir / "local_request_budget.sqlite", duration_seconds=7200)
    provider = RapidTennisClient(request_budget=budget)
    provider.request_limit = allowance
    if args.morning_refresh:
        provider.retry_attempts = 3
        if os.getenv("BLINQ_ODDS_RECOVERY") == "true":
            provider.odds_attempt_limit = 150
    from morning_prices import reserved_for_winners
    odds_reserve = reserved_for_winners(allowance) if args.morning_refresh else 0
    if odds_reserve:
        provider.historical_request_limit = allowance - odds_reserve
    now = datetime.now(timezone.utc)
    refresh_error = None
    upcoming = []
    row_quarantine = []
    odds_report = None
    prop_client = None
    ace_picks = []
    ace_report = None
    propline_aces_shadow_result = {"status": "NOT_ENABLED"}
    ace_winner_picks = []
    ace_shadow_rows = None
    line_first_shadow_rows = None
    ace_winner_report = None
    fortuna_attachment_report = None
    sg_picks = []
    tier_picks = []
    tier_projections = []
    sg_shadow_only = []
    sk_links = {}
    sg_report = None
    doubles_picks = []
    doubles_report = None
    doubles_completed = []
    ace_df_settlement_stats_report = {}
    settlement_backfill_evidence, settlement_backfill_attempts = {}, None
    doubles_upcoming = []
    # United Cup events do not name the tour; a player seen on one tour only proves it.
    player_tours = {}
    for match in matches:
        for player_id in (match.player1_id, match.player2_id):
            if player_tours.setdefault(str(player_id), match.tour) != match.tour:
                player_tours[str(player_id)] = ""
    provider.player_tours = {key: tour for key, tour in player_tours.items() if tour}
    try:
        if current_only:
            # Recovery refreshes keep canonical history read-only, but they still
            # need the latest completed matches in memory. Otherwise yesterday's
            # issued picks cannot settle and today's model misses the most recent
            # form. Fetch only yesterday + today and merge safely without writing
            # or publishing history partitions.
            skipped_history_days = set()
            recent_completed = 0
            recent_start = now.date() - timedelta(days=1)
            recent_day = recent_start
            while recent_day <= now.date():
                day_failed = False
                for tour in ("atp", "wta"):
                    try:
                        incoming = [
                            match for match in provider.matches_for_day(
                                tour, recent_day, historical=True
                            )
                            if match.is_completed
                        ]
                    except ProviderError as exc:
                        if recent_day >= now.date():
                            raise
                        skipped_history_days.add(recent_day.isoformat())
                        day_failed = True
                        print(json.dumps({
                            "warning": "current_refresh_recent_day_skipped",
                            "day": recent_day.isoformat(),
                            "tour": tour,
                            "reason": str(exc)[:300],
                        }, ensure_ascii=False), flush=True)
                        break
                    matches, accepted = _merge_refresh_batch_safely(
                        matches, incoming, day=recent_day, tour=tour
                    )
                    recent_completed += len(accepted)
                recent_day += timedelta(days=1)
            print(json.dumps({
                "current_refresh": {
                    "canonical_history": "read_only",
                    "history_matches": len(matches),
                    "recent_completed_refreshed_in_memory": recent_completed,
                    "recent_window_start": recent_start.isoformat(),
                    "recent_window_end": now.date().isoformat(),
                    "window_start": now.date().isoformat(),
                    "window_end": (now.date() + timedelta(days=3)).isoformat(),
                }
            }), flush=True)
        else:
            _morning_memory_probe("full_history_refresh_before")
            matches = _refresh_history(
                provider, matches, history_dir, history_store,
                now.date() - timedelta(days=7), now.date()
            )
            _morning_memory_probe("full_history_refresh_after")
            skipped_history_days = set(
                getattr(provider, "_tbt_skipped_history_days", set())
            )

        # Owner 27.11: pending ACES/DF bets whose match is older than the
        # refresh window are retried by re-reading their own day (max 10 days,
        # in-memory only, canonical history stays read-only).
        # This is a local cap for optional collection. The shared budget is charged per request.
        provider.request_limit = max(provider.request_count, allowance - odds_reserve)
        if args.morning_refresh:
            # Even a deferred/failed provider pass has an explicit reason;
            # ordinary reconciliation still gets priority before 72h VOID.
            settlement_backfill_attempts = settlement_safeguard.deferred_attempts(prediction_ledger, now)
        try:
            # The targeted lookup needs little memory, so it checks free memory. The
            # whole-history ACES/DF index below keeps the stricter peak limit.
            if args.morning_refresh:
                if not _optional_allowed("settlement_backfill"):
                    raise MemoryError("morning memory budget")
                settlement_backfill_evidence, settlement_backfill_attempts, targeted_report = (
                    settlement_safeguard.collect(provider, prediction_ledger, matches, now)
                )
                print(json.dumps({"settlement_targeted_backfill": targeted_report}), flush=True)
                # Stale events have a single bounded targeted path. The old
                # day/tour sweep is retained only for non-morning refreshes.
                recent_ledger = [row for row in prediction_ledger
                                 if str(row.get("event_id") or "") not in settlement_backfill_attempts.reasons]
            else:
                matches, ace_backfill_report = _backfill_pending_ace_df_days(
                    provider, prediction_ledger, matches, now
                )
                print(json.dumps({"ace_df_settlement_backfill": ace_backfill_report}), flush=True)
                recent_ledger = prediction_ledger
            if not _optional_allowed("settlement_statistics"):
                raise MemoryError("morning memory budget")
            # Existing recent ACES/DF enrichment remains intact.
            ace_df_settlement_stats_report = _enrich_pending_ace_df_settlement_stats(
                provider, recent_ledger, matches, now=now
            )
            print(json.dumps({
                "ace_df_settlement_statistics": ace_df_settlement_stats_report
            }, ensure_ascii=False), flush=True)
        except Exception as exc:
            if not args.morning_refresh:
                raise
            ace_df_settlement_stats_report = {"deferred": True, "error_type": type(exc).__name__}
            print(json.dumps({"warning": "settlement_statistics_deferred", **ace_df_settlement_stats_report}), flush=True)
        finally:
            provider.request_limit = allowance
        for tour in ("atp", "wta"):
            upcoming.extend(provider.upcoming(tour, now.date(), now.date() + timedelta(days=3)))

        # Provider calls retain their actual timestamps. Before 06:00, evaluate
        # eligibility against the upcoming local betting day; never backdate.
        selection_now = (
            morning_selection_now(
                datetime.now(timezone.utc), start_hour=args.betting_day_start_hour
            ) if args.morning_refresh else now
        )
        if args.morning_refresh:
            print(json.dumps({"morning_selection_clock": selection_now.isoformat()}), flush=True)

        # Doubles uses a separate pair/member model. The raw daily event calls are
        # already cached by the singles refresh above, so maintaining the recent
        # doubles history adds very little discovery traffic.
        if current_only:
            # Keep the doubles release read-only during recovery, but merge the
            # latest completed matches in memory so Results and today's doubles
            # model do not lag a day behind.
            doubles_day = now.date() - timedelta(days=1)
            while doubles_day <= now.date():
                if doubles_day.isoformat() in skipped_history_days:
                    doubles_day += timedelta(days=1)
                    continue
                try:
                    doubles_completed.extend(
                        match for match in provider.doubles_for_day(
                            doubles_day, historical=True
                        )
                        if match.is_completed
                    )
                except ProviderError:
                    if doubles_day >= now.date():
                        raise
                doubles_day += timedelta(days=1)
            doubles_history = merge_doubles_history(doubles_history, doubles_completed)
            doubles_history_state = {
                "status": "reused_plus_recent_in_memory",
                "matches": len(doubles_history),
                "recent_completed_refreshed": len(doubles_completed),
            }
        else:
            doubles_day = now.date() - timedelta(days=7)
            while doubles_day <= now.date():
                if doubles_day.isoformat() in skipped_history_days:
                    doubles_day += timedelta(days=1)
                    continue
                doubles_completed.extend(
                    match for match in provider.doubles_for_day(doubles_day, historical=True)
                    if match.is_completed
                )
                doubles_day += timedelta(days=1)
            doubles_history = merge_doubles_history(doubles_history, doubles_completed)
            doubles_history_state = _save_doubles_history(
                doubles_store, doubles_history,
                extra_report={"recent_completed_refreshed": len(doubles_completed)},
            )
        doubles_upcoming = provider.doubles_upcoming(now.date(), now.date() + timedelta(days=3))
        doubles_predictions, doubles_model_report = build_doubles_predictions(
            doubles_history, doubles_upcoming, now=now
        )
        del doubles_history
        # Only the offer scope may be priced by paid calls, shown or settled. ITF is measured privately.
        offer_ids = {str(ledger_event_id(match)) for match in doubles_upcoming
                     if doubles_match_scope(match) == "offer"}
        doubles_shadow = [row for row in doubles_predictions if str(row.get("event_id")) not in offer_ids]
        doubles_predictions = [row for row in doubles_predictions if str(row.get("event_id")) in offer_ids]
        doubles_upcoming_seen = len(doubles_upcoming)
        doubles_upcoming = [match for match in doubles_upcoming if doubles_match_scope(match) == "offer"]
        doubles_completed = [match for match in doubles_completed if doubles_match_scope(match) == "offer"]
        _memory_checkpoint("doubles_built")
        doubles_odds_report = {}
        # Odds-first for ACES/DF/GAMES/SETS: obtain actual available offers
        # BEFORE evaluating their projection models. Match Winner continues to
        # use its independent qualification rules and shares cached payloads.
        prediction_now = datetime.now(timezone.utc)
        _morning_memory_probe("champion_predict_before")
        predictions, prediction_context = predict(
            model, matches, upcoming, now=prediction_now,
            atp_leaderboards=atp_leaderboards,
            atp_rank_history=atp_rank_history,
            wta_rank_history=wta_rank_history,
            wta_season_stats=wta_season_stats,
            return_context=True, quarantine=row_quarantine if args.morning_refresh else None,
        )
        _morning_memory_probe("champion_predict_after")
        comparator_artifact = None
        try:
            _morning_memory_probe("comparator_before")
            comparator_artifact = _published_comparator(
                args.data_repository, cache / "comparator-today",
                model_version=str(getattr(model, "version", "") or ""), cutoff=prediction_context["cutoff"],
            ) or build_serving_artifact(
                model,
                matches,
                now=prediction_now,
                atp_leaderboards=atp_leaderboards,
                atp_rank_history=atp_rank_history,
                wta_rank_history=wta_rank_history,
                wta_season_stats=wta_season_stats,
                builder=prediction_context["builder"],
                cutoff=prediction_context["cutoff"],
                replay_history=prediction_context["replay_history"],
            )
            print(json.dumps({
                "comparator_artifact": {
                    "status": "reused_today" if comparator_artifact.get("reused") else "ready",
                    "model_version": comparator_artifact["model"]["model_version"],
                    "players": comparator_artifact["source"]["players"],
                    "canonical_matches_replayed": comparator_artifact["source"]["canonical_matches_replayed"],
                    "provider_requests_per_user_compare": 0,
                }
            }, ensure_ascii=False), flush=True)
        except Exception as exc:
            # Comparator is an isolated read-only product surface. A failure must
            # not take down the already-governed prediction publication path.
            print(json.dumps({
                "warning": "comparator_artifact_unavailable",
                "detail": str(exc)[:500],
            }, ensure_ascii=False), flush=True)

        # The comparator is the last consumer of the champion replay builder.
        del prediction_context
        _morning_memory_probe("comparator_context_released")

        # Score the exact same pre-match fixtures with the private challenger.
        # Only the first snapshot for a model-pair/fixture is retained. Results
        # are settled later from canonical completed history.
        challenger_predictions = []
        try:
            if shadow_store is not None and _optional_allowed("challenger_capture"):
                challenger_predictions = (
                    predict(
                        challenger_model, matches, upcoming, now=prediction_now,
                        atp_leaderboards=atp_leaderboards,
                        atp_rank_history=atp_rank_history,
                        wta_rank_history=wta_rank_history,
                        wta_season_stats=wta_season_stats,
                    )
                    if shadow_enabled else []
                )
                from active_shadow_capture import update_active_shadow
                # Do not backdate a captured prediction to inference start: the
                # challenger and comparator may have taken minutes to finish.
                # A fixture which began during inference must fail the pre-match
                # guard in update_shadow_ledger instead of entering the cohort.
                shadow_capture_now = datetime.now(timezone.utc)
                shadow_ledger = update_active_shadow(
                    shadow_ledger,
                    production_predictions=predictions,
                    challenger_predictions=challenger_predictions,
                    completed_matches=matches,
                    production_model_version=str(getattr(model, "version", "") or ""),
                    challenger_model_version=challenger_version if shadow_enabled else "",
                    now=shadow_capture_now,
                )
                if shadow_enabled:
                    shadow_report = build_shadow_report(
                        shadow_ledger,
                        production_model_version=str(getattr(model, "version", "") or ""),
                        challenger_model_version=challenger_version,
                    )
                    shadow_report["generated_at_utc"] = shadow_capture_now.isoformat()
                    write_json(shadow_dir / "shadow_ledger.json", shadow_ledger)
                    write_json(shadow_dir / "shadow_report.json", clean(shadow_report))
                    stored = _persist_candidate_shadow(shadow_store, [
                        shadow_dir / "shadow_ledger.json",
                        shadow_dir / "shadow_report.json",
                    ])
                    print(json.dumps({
                        "shadow_evaluation": {
                            "stored": stored,
                            "production": str(getattr(model, "version", "") or ""),
                            "challenger": challenger_version,
                            "captured": shadow_report.get("cohort", {}).get("captured", 0),
                            "settled": shadow_report.get("cohort", {}).get("settled", 0),
                            "minimum_for_review": shadow_report.get("cohort", {}).get("minimum_for_review", 200),
                            "ready_for_promotion_review": shadow_report.get("gate", {}).get("ready_for_promotion_review", False),
                        }
                    }, ensure_ascii=False), flush=True)
        except Exception as exc:
            challenger_predictions = []
            print(json.dumps({"warning": "challenger_capture_failed", "error_type": type(exc).__name__}), flush=True)

        # Optional v7.2.1 shadow is isolated from the existing challenger.
        # Scores already-discovered fixtures using local model/history only:
        # no second provider sweep, no effect on the public feed or LIVE radar.
        if os.getenv("BLINQ_FROZEN_721_SHADOW_ENABLED", "").strip().lower() == "true" and _optional_allowed("frozen_shadow"):
            try:
                from frozen_721_shadow_capture import capture_frozen_721_shadow
                frozen_shadow_result = capture_frozen_721_shadow(
                    data_repository=args.data_repository,
                    cache=cache,
                    champion_model=model,
                    production_predictions=predictions,
                    matches=matches,
                    upcoming=upcoming,
                    prediction_now=prediction_now,
                    atp_leaderboards=atp_leaderboards,
                    atp_rank_history=atp_rank_history,
                    wta_rank_history=wta_rank_history,
                    wta_season_stats=wta_season_stats,
                )
                print(json.dumps({"frozen_721_shadow": frozen_shadow_result},
                                 ensure_ascii=False), flush=True)
            except Exception as exc:
                # Research failure must NEVER cancel a valid market refresh or
                # cause another paid provider request.
                print(json.dumps({
                    "warning": "frozen_721_private_shadow_unavailable",
                    "detail": str(exc)[:500],
                    "public_feed_unchanged": True,
                    "additional_provider_calls": 0,
                }, ensure_ascii=False), flush=True)

        projection_odds_cap = (
            max(0, int(provider.request_limit) - int(provider.request_count))
            if args.market_odds_max_events == -1
            else max(0, int(args.market_odds_max_events))
        )
        # Provider fixtures often omit a current ranking even for an ATP
        # top-200 Challenger player. The already-published player profile asset
        # contains exact provider-player IDs and fresh ranks, but was formerly
        # attached *after* Aces candidate selection in prepare_feed.py.
        # Fill ONLY missing ranks in independent Aces/Most Aces rows. Never
        # mutate champion predictions, Match Winner, TOP or historical CDB.
        ace_predictions = predictions
        ace_rank_report = {"status": "unavailable", "ranks_filled": 0}
        try:
            rank_dir = cache / "ace-current-player-ranks"
            rank_store = ReleaseStore(
                args.data_repository, "tbt-player-assets-v1", rank_dir
            )
            if "player_profiles.json" not in rank_store._asset_names():
                raise FileNotFoundError("Recent player profile asset unavailable")
            rank_store.download(
                extra_names=("player_profiles.json",),
                required_names=("player_profiles.json",),
            )
            ace_predictions, ace_rank_report = supplement_ace_ranks(
                predictions, read_json(rank_dir / "player_profiles.json", {}),
                now=prediction_now,
            )
        except Exception as exc:
            # A missing/stale profile cannot veto an otherwise qualified
            # provider-native rank. It also must never bypass the TOP1000 gate.
            ace_rank_report = {
                "status": "unavailable", "ranks_filled": 0,
                "error_type": type(exc).__name__,
            }
        print(json.dumps({"ace_rank_supplement": ace_rank_report},
                         ensure_ascii=False), flush=True)

        # Freeze BlinQ's own statistically ranked Aces/DF picks before any
        # bookmaker market discovery. Quotes can attach to these identities,
        # never determine which matches the model originally selects.
        ace_picks, ace_report = select_ace_picks(
            matches, ace_predictions, now=selection_now,
            per_market_limit=10, total_limit=20, target_count=10,
            allow_local_aces_fallback=True,
        )
        # Private C-015 shadow only: freeze a minimal copy before any odds
        # attachment. The workflow persists it separately from serving artifacts.
        freeze_path = os.environ.get("BLINQ_ACE_PAIRING_PRIVATE_PLANNED_TMP")
        if args.morning_refresh and freeze_path:
            try:
                from ace_pairing_freeze import local_write, planned_snapshot
                local_write(freeze_path, planned_snapshot(
                    ace_picks, day=selection_now.astimezone(PROPLINE_TZ).date().isoformat(),
                    observed_at=datetime.now(timezone.utc)))
            except (OSError, RuntimeError, TypeError, ValueError, KeyError):
                print(json.dumps({"ace_pairing_shadow": "PLANNED_FREEZE_UNAVAILABLE"}), flush=True)
        # Independent player-superiority offer from the entire prediction pool.
        # It must survive the subsequent player-total O/U bookmaker filtering.
        ace_winner_picks, ace_winner_report = select_ace_winner_picks(
            matches, ace_predictions, now=selection_now,
        )
        if _optional_allowed("offer_shadow"):
            try:
                from tbt.services.offer_shadow import build_ace_shadow
                _memory_checkpoint("before_ace_shadow")
                ace_shadow_rows = build_ace_shadow(
                    matches, _today_offer_predictions(ace_predictions, selection_now),
                    now=selection_now,
                    projection_pool=tier_projections, live_picks=list(ace_picks) + list(ace_winner_picks))
            except Exception as exc:
                print(json.dumps({"warning": "ace_shadow_failed",
                                  "error_type": type(exc).__name__,
                                  "detail": str(exc)[:280]}), flush=True)
        if isinstance(ace_report, dict):
            ace_report["rank_supplement"] = ace_rank_report
        if isinstance(ace_report, dict):
            ace_report["selection_policy"] = "blinq_model_first_then_odds_attachment"
            ace_report["pre_odds_selected"] = len(ace_picks)

        market_odds_cap = projection_odds_cap
        # current-refresh now uses the same complete market discovery as a normal
        # refresh. The shared provider budget and per-run cap are the safety rails;
        # public market coverage must not be reduced merely to save requests.
        projection_odds_report = {}
        projection_market_cache = {}
        projection_market_capture_times = {}
        available_projection_markets = {}
        projection_discovery_report = {}
        bookmaker_lines_by_event = {}
        prop_market_payloads = {}
        winner_pairs, winner_offer = {}, ()
        market_guard_references = {}
        winner_skips = {}
        default_winner_skip = None if projection_odds_cap else "disabled"
        pre_refresh_priced = set()
        if args.morning_refresh and projection_odds_cap:
            # C-011: the ~15 min pre-odds gate follows the publication clock
            # (not-before in early mode, legacy 06:01 otherwise).
            gate_wait = morning_odds_gate_delay(
                datetime.now(timezone.utc), start_hour=args.betting_day_start_hour)
            if gate_wait:
                time.sleep(gate_wait)
            selection_now = morning_selection_now(datetime.now(timezone.utc), start_hour=args.betting_day_start_hour)
        if projection_odds_cap:
            # Price eligible singles first. The prop scan reuses the exact same payloads.
            remaining_total = max(0, allowance - provider.request_count)
            reserved_match_winner = min(remaining_total, odds_reserve)
            from tbt.services.bulk_winner_odds import full_market_payloads, prefetch as prefetch_daily_board
            board_report = prefetch_daily_board(provider, predictions, now=selection_now,
                                                payloads=projection_market_cache,
                                                captured=projection_market_capture_times)
            from_board = set(projection_market_cache)
            print(json.dumps({"daily_odds_board": board_report}), flush=True)
            predictions, odds_report = enrich_current_betting_day_odds(
                provider, predictions, now=selection_now,
                max_events=projection_odds_cap, provider_id=1,
                timezone_name="Europe/Bratislava",
                start_hour=args.betting_day_start_hour,
                quarantine=row_quarantine if args.morning_refresh else None,
                prefetched_payloads=projection_market_cache,
                prefetched_at=projection_market_capture_times,
            )
            # TOP Istota: attach frozen ~24h-before quotes. Never blocks the run.
            try:
                from tbt.services.odds_t24 import attach_t24, load_for_predictions
                odds_report["t24_attached"] = attach_t24(predictions, load_for_predictions(predictions))
            except Exception as exc:  # noqa: BLE001
                odds_report["t24_error"] = type(exc).__name__
            available_odds_calls = projection_odds_cap
            (projection_market_cache, available_projection_markets,
             projection_discovery_report) = prefetch_projection_market_board(
                provider, predictions, now=selection_now, max_events=available_odds_calls,
                provider_id=1, captured_times=projection_market_capture_times,
                initial_payloads=full_market_payloads(predictions, projection_market_cache, from_board),
            )
            projection_discovery_report["remaining_request_budget_at_start"] = remaining_total
            projection_discovery_report["reserved_match_winner_requests"] = reserved_match_winner
            projection_discovery_report["requested_event_cap"] = projection_odds_cap
            for event_id, markets in available_projection_markets.items():
                payload = projection_market_cache.get(event_id)
                bookmaker_lines_by_event[event_id] = {
                    market: [float(quote["line"]) for quote in
                             extract_match_total_odds(payload, market)]
                    for market in ("sets", "games") if market in markets
                }

            # Use the same priority for all five existing markets: exact
            # API PRO contract first, then exact PropLine fallback only.
            projection_discovery_report["ace_df_real_odds_policy"] = "rapidapi_first_propline_fallback"

            print(json.dumps({"primary_match_winner_enrichment": public_odds_report(odds_report),
                              "primary_odds_prefetch": public_counts(projection_discovery_report, ("reserved_match_winner_requests", "requested_event_cap")),
                              "primary_request_count": provider.request_count,
                              "primary_request_limit": provider.request_limit,
                              "primary_rate_limit_remaining": getattr(provider, "rate_limit_remaining", None)}, default=str), flush=True)

        # Price doubles after the existing singles primary work, but before
        # the optional secondary sweep. A complete primary price marks H2H
        # covered below, avoiding a redundant PropLine request for that pair.
        if args.doubles_odds_max_events and doubles_predictions:
            doubles_predictions, doubles_odds_report = enrich_current_betting_day_odds(
                provider, doubles_predictions, now=selection_now,
                max_events=args.doubles_odds_max_events, provider_id=1,
                timezone_name="Europe/Bratislava", start_hour=args.betting_day_start_hour,
                candidate_min_probability=0.55, candidate_min_data_depth=0.35,
                candidate_min_surface_matches=2, prefetched_at={},
            )

        if projection_odds_cap:
            # Paid/API requests only run as part of an explicitly authorized
            # refresh (the existing workflow auto-refresh gate is unchanged).
            # PropLine has its own independent 1000/day quota and keeps a hard
            # reserve. Its h2h output is used only when the primary provider left
            # the Match Winner contract unpriced; primary quotes are never replaced.
            prop_key = os.getenv("PROPL", "").strip()
            if prop_key and args.propline_max_events:
                propline_existing = {
                    event_id: set(markets)
                    for event_id, markets in available_projection_markets.items()
                }
                primary_match_winner = 0
                for row in predictions + doubles_predictions:
                    event_id = str(row.get("event_id") or "").strip()
                    betting = row.get("betting") if isinstance(row.get("betting"), dict) else {}
                    if not event_id:
                        continue
                    # Doubles only uses exact two-team H2H. Never request
                    # irrelevant singles prop totals for a doubles fixture.
                    if row.get("prediction_family") == "doubles":
                        propline_existing.setdefault(event_id, set()).update(
                            ("aces", "double_faults", "games", "sets")
                        )
                    if betting.get("market") == "match_winner" and betting.get("odds"):
                        propline_existing.setdefault(event_id, set()).add("match_winner")
                        primary_match_winner += 1

                prop_client = PropLineClient(
                    prop_key,
                    max_calls=(150 if os.getenv("BLINQ_ODDS_RECOVERY") == "true" else PROVIDER_DAILY_PLAN_LIMIT - MIN_PROVIDER_REMAINING),
                    min_remaining=MIN_PROVIDER_REMAINING,
                    fallback_keys=[key for _, key in supplemental_keys(os.environ)],
                )
                prop_market_payloads, prop_report = discover_propline_fallback(
                    prop_client, predictions + doubles_predictions, propline_existing,
                    now=now, max_events=args.propline_max_events, winner_skips=winner_skips,
                )

                match_winner_fallback_attached = 0
                doubles_predictions, doubles_match_winner_fallback_attached = attach_propline_doubles(
                    doubles_predictions, prop_market_payloads, odds_report.get("betting_day"))
                for target_predictions in (predictions,):
                    for index, row in enumerate(target_predictions):
                        event_id = str(row.get("event_id") or "").strip()
                        if not event_id:
                            continue
                        betting = row.get("betting") if isinstance(row.get("betting"), dict) else {}
                        if betting.get("market") == "match_winner" and betting.get("odds"):
                            continue
                        quote = (prop_market_payloads.get(event_id) or {}).get("match_winner")
                        if not isinstance(quote, dict):
                            continue
                        p1 = row.get("player1") if isinstance(row.get("player1"), dict) else {}
                        p2 = row.get("player2") if isinstance(row.get("player2"), dict) else {}
                        market = extract_match_winner_odds(
                            quote.get("payload"),
                            str(p1.get("name") or ""),
                            str(p2.get("name") or ""),
                        )
                        if market is None:
                            continue
                        try:
                            captured_at = datetime.fromisoformat(
                                str(quote.get("captured_at") or "").replace("Z", "+00:00")
                            )
                            if captured_at.tzinfo is None:
                                continue
                        except (TypeError, ValueError):
                            continue
                        market.update(quote.get("provenance") or {})
                        if quote.get("winner_pairs"):
                            winner_pairs[event_id] = quote["winner_pairs"]
                        enriched = attach_match_winner_market(
                            row, market, captured_at=captured_at,
                            provider_id=2, betting_day=odds_report.get("betting_day"),
                        )
                        target_predictions[index] = enriched
                        match_winner_fallback_attached += 1

                for rapid_id, by_metric in prop_market_payloads.items():
                    for metric, quote in by_metric.items():
                        if metric == "match_winner":
                            continue
                        available_projection_markets.setdefault(rapid_id, set()).add(metric)
                        if metric in ("games", "sets"):
                            bookmaker_lines_by_event.setdefault(rapid_id, {})[metric] = [
                                float(line["line"]) for line in
                                extract_match_total_odds(quote["payload"], metric)
                            ]

                prop_report["match_winner_primary_preserved"] = primary_match_winner
                prop_report["match_winner_fallback_attached"] = match_winner_fallback_attached
                prop_report["doubles_match_winner_fallback_attached"] = doubles_match_winner_fallback_attached
                prop_report["fallback_order"] = [
                    "primary_match_winner", "propline_match_winner",
                    "propline_aces_df_sets_games",
                ]
                prop_report["clv_followup"] = "published_offer_priority"
                market_guard_references = prop_report.pop("match_winner_shadow_references", {})
                print(json.dumps({"source_time_status": prop_report["source_time_status"],
                                  "no_usable_market": prop_report["no_usable_market"]}), flush=True)
                projection_discovery_report["propline"] = prop_report
                print(json.dumps({"propline_market_audit": public_counts(prop_report, (
                    "calls", "events_on_board", "matched_events", "events_queried", "errors",
                    "match_winner_primary_preserved", "match_winner_fallback_attached",
                    "doubles_match_winner_fallback_attached"))}, ensure_ascii=False), flush=True)
            else:
                default_winner_skip = "disabled"
                projection_discovery_report["propline"] = {
                    "enabled": False, "reason": (
                        "PROPL_secret_missing" if not prop_key else "disabled_by_event_cap"
                    ), "calls": 0,
                }
        # Read-only model/market shadow capture; shares the existing guarded
        # provider refresh, canonical writer lock and private shadow release.
        # No new API calls, model promotion, or public prediction mutation.
        if os.getenv("BLINQ_MARKET_A0_SHADOW_ENABLED", "").strip().lower() == "true" and _optional_allowed("market_shadow"):
            if shadow_store is None:
                print(json.dumps({"market_a0_private_shadow": {
                    "status": "BLOCKED_EXISTING_SHADOW_STORE_UNAVAILABLE",
                    "incremental_provider_requests": 0,
                    "production_modified": False,
                }}), flush=True)
            else:
                try:
                    from market_only_a0_private_capture import capture_using_existing_shadow_store
                    market_a0_status = capture_using_existing_shadow_store(
                        shadow_store, predictions, matches,
                        observed_at=datetime.now(timezone.utc),
                        model_sha256=sha256(
                            (model_dir / "model.joblib").read_bytes()
                        ).hexdigest(),
                    )
                    print(json.dumps({"market_a0_private_shadow": market_a0_status},
                                     ensure_ascii=False), flush=True)
                except Exception as exc:
                    # Research loss must not abort a valid production prediction
                    # refresh; it is NOT a success and needs an independent replay.
                    print(json.dumps({"warning": "market_a0_private_shadow_unavailable",
                                      "error_type": type(exc).__name__,
                                      "detail": str(exc)[:240],
                                      "production_modified": False,
                                      "incremental_provider_requests": 0},
                                     ensure_ascii=False), flush=True)

        # Doubles selection runs after primary, PropLine and stored SK pricing.
        # Stored Slovak prices fill pairs still without a price and price the ITF measurement; no provider call.
        doubles_sk = {}
        doubles_now = datetime.now(timezone.utc)
        try:
            from pulse_sk_offer import attach_winners, load_offer, match_doubles
            from tennis_state import State
            pairs = load_offer(morning_board() if morning_board else State("pulse-sk"), doubles_now, "doubles")
            doubles_predictions, doubles_sk["offer"] = attach_winners(
                doubles_predictions, pairs, odds_report.get("betting_day"), doubles_now, match_doubles)
            doubles_shadow, doubles_sk["shadow"] = attach_winners(
                doubles_shadow, pairs, odds_report.get("betting_day"), doubles_now, match_doubles)
            doubles_sk["stored"] = len(pairs)
        except Exception as exc:
            doubles_sk["status"] = "unavailable:" + type(exc).__name__
        if doubles_shadow:
            try:
                from tennis_state import State
                State("doubles-itf").archive(f"doubles-itf/{doubles_now:%Y-%m-%d-%H%M%S}", {
                    "schema": 1, "captured_at": doubles_now.isoformat(), "rows": doubles_shadow_rows(doubles_shadow)})
            except Exception as exc:
                doubles_sk["shadow_archive"] = type(exc).__name__
        doubles_picks, doubles_selection_report = select_doubles_picks(doubles_predictions)
        print(json.dumps({"doubles_funnel": {
            "upcoming": doubles_upcoming_seen, "upcoming_offer_scope": len(doubles_upcoming),
            "predicted": len(doubles_predictions), "predicted_itf_shadow": len(doubles_shadow),
            "priced": sum(bool((row.get("betting") or {}).get("odds")) for row in doubles_predictions),
            "selected": len(doubles_picks), "model_rejected": doubles_model_report.get("rejected"),
            "selection_rejected": doubles_selection_report.get("rejected"), "slovak": doubles_sk,
        }}), flush=True)
        doubles_report = {
            "history": doubles_history_state,
            "model": doubles_model_report,
            "odds": doubles_odds_report,
            "selection": doubles_selection_report,
        }

        # Sets/Games retain their established market-aware selection. Aces/DF
        # were chosen earlier, independent of provider market availability.
        projection_pool_per_market = (
            max(30, min(200, projection_odds_cap)) if projection_odds_cap else 10
        )
        # Real Slovak lines (owner 2026-12-19) from the stored offer; no provider call.
        sk_links, sk_ace_links, sk_report = {}, {}, {}
        sk_now = datetime.now(timezone.utc)
        try:
            from pulse_sk_offer import load_offer, match_ace_events, match_events, offer_totals
            from tennis_state import State
            sk_offer = load_offer(morning_board() if morning_board else State("pulse-sk"), sk_now)
            sk_links = match_events(sk_offer, predictions)
            sk_ace_links = match_ace_events(sk_offer, predictions)
            if projection_odds_cap:
                offer_totals(sk_links, available_projection_markets, bookmaker_lines_by_event)
        except Exception as exc:
            sk_links, sk_ace_links, sk_report = {}, {}, {"status": "unavailable:" + type(exc).__name__}
        sk_report["matched_events"] = len(sk_links)
        sk_report["ace_matched_events"] = len(sk_ace_links)
        tier_sg = []
        sg_picks, sg_report = select_sg_picks(
            matches, predictions, now=selection_now, tier_pool=tier_sg,
            per_market_limit=projection_pool_per_market,
            total_limit=2 * projection_pool_per_market,
            target_count=projection_pool_per_market,
            available_markets_by_event=(
                available_projection_markets if projection_odds_cap else None
            ),
            bookmaker_lines_by_event=(
                bookmaker_lines_by_event if projection_odds_cap else None
            ),
        )
        # Suspended SETS/GAMES selections are shadow-only: priced with the
        # published cards, then split off before any feed or publication.
        sg_shadow_only = list((sg_report or {}).pop("shadow_only_candidates", []) or [])
        sg_counts = _sg_selection_counts(sg_report or {}, tier_sg, sg_picks, sg_shadow_only)
        projection_odds_report["discovery"] = projection_discovery_report
        # Aces line-first candidate (PR #1798): virtual Shadow-testing rows only.
        # Reuses already captured Prop-Line offers and the RapidAPI cache
        # (0 new provider requests); never feeds the champion or TOP/Value.
        if _optional_allowed("offer_shadow"):
            try:
                _memory_checkpoint("before_line_first_shadow")
                from aces_line_first import project_candidates, select_candidate
                from stage_aces_offer_cdb import load_cdb_report
                candidate_now = datetime.now(timezone.utc)
                candidate_day = selection_now.astimezone(PROPLINE_TZ).date().isoformat()
                candidate_archive, _ = load_cdb_report(day=candidate_day, now=candidate_now)
                if candidate_archive is None:
                    candidate_archive, _ = load_propline_evening_report(
                        betting_day=candidate_day, now=candidate_now)
                candidate_result = select_candidate(
                    project_candidates(matches, predictions, now=candidate_now),
                    candidate_archive, now=candidate_now,
                    betting_day=candidate_day, rapid_payloads=projection_market_cache)
                from tbt.services.offer_shadow import line_first_rows
                line_first_shadow_rows = line_first_rows(candidate_result["picks"], predictions)
                del candidate_archive
                _memory_checkpoint("after_line_first_shadow")
            except Exception as exc:
                projection_odds_report["line_first_candidate"] = {
                    "status": "blocked", "error_type": type(exc).__name__,
                    "detail": str(exc)[:200], "incremental_provider_requests": 0,
                }
        # Before other providers: they may move a card to a neighbouring line.
        sk_sg = []
        if sk_links:
            try:
                from pulse_sk_offer import price_totals
                rows, sk_report["sets_games"] = price_totals(sg_picks + sg_shadow_only, sk_links, sk_now)
                sk_sg = [row for row in rows if row.get("odds_source") == "pulse_sk"]
                rows = [row for row in rows if row.get("odds_source") != "pulse_sk"]
                sg_shadow_only = [row for row in rows if row.get("shadow_only")]
                sg_picks = [row for row in rows if not row.get("shadow_only")]
            except Exception as exc:
                sk_report["sets_games"] = {"status": "unavailable:" + type(exc).__name__}
        if (projection_odds_cap or prop_market_payloads) and (ace_picks or sg_picks or sg_shadow_only):
            ace_picks, sg_picks, attachment_report = enrich_projection_odds(
                provider, ace_picks, sg_picks + sg_shadow_only,
                max_events=projection_odds_cap, provider_id=1,
                prefetched_payloads=projection_market_cache,
                prefetched_at=projection_market_capture_times,
                alternate_market_payloads=prop_market_payloads,
            )
            projection_odds_report.update(attachment_report)
            projection_odds_report["discovery"] = projection_discovery_report
            sg_shadow_only = [row for row in sg_picks if row.get("shadow_only")]
            sg_picks = [row for row in sg_picks if not row.get("shadow_only")]
        for row in sk_sg:
            (sg_shadow_only if row.get("shadow_only") else sg_picks).append(row)
        if (tier_projections or tier_sg) and _optional_allowed("offer_shadow"):
            # Strictly cache-only. The public selector and its quota are untouched.
            try:
                from unittest.mock import patch as shadow_patch
                with shadow_patch.dict(os.environ, {"TBT_ACES_CUSHION_RULE": "false"}):
                    players, totals, _ = enrich_projection_odds(
                        None, tier_projections, tier_sg, max_events=0, provider_id=1,
                        prefetched_payloads=projection_market_cache or {},
                        prefetched_at=projection_market_capture_times,
                        alternate_market_payloads=prop_market_payloads)
                tier_picks = players + totals
            except Exception as exc:
                print(json.dumps({"warning": "tier_prices_failed", "type": type(exc).__name__}))
        # Nightly quote read is optional and free: it must never reselect
        # matches, overwrite live API prices or mutate frozen issued cards.
        # Its only eligible use is exact pre-start player Aces O/U at the
        # already model-selected line. Single-sided N+ and Most Aces are research.
        if args.morning_refresh and ace_picks:
            try:
                observed_at = datetime.now(timezone.utc)
                evening_day = selection_now.astimezone(PROPLINE_TZ).date().isoformat()
                evening_report, evening_status = load_propline_evening_report(
                    betting_day=evening_day, now=observed_at)
                if evening_report is not None:
                    ace_picks, evening_stats = attach_propline_evening_prices(
                        ace_picks, evening_report,
                        now=observed_at, betting_day=evening_day)
                else:
                    evening_stats = {"matched_aces": 0, "eligible_events": 0}
                projection_odds_report["propline_evening_archive"] = {
                    "source_status": evening_status, **evening_stats,
                }
            except Exception as exc:
                # Optional archive loss/invalidity cannot stop the morning model,
                # change a selection or block the approved statistical fallback.
                projection_odds_report["propline_evening_archive"] = {
                    "source_status": "unavailable:" + type(exc).__name__,
                    "matched_aces": 0,
                }
        # Fortuna fills only exact unpriced, unissued player O/U contracts
        # left after the primary and PropLine readers. No live provider calls
        # in the model process and no change to model selection or old offers.
        if args.morning_refresh and not ace_picks:
            fortuna_attachment_report = {"source_status": "not_checked_no_candidates"}
        if args.morning_refresh and ace_picks:
            try:
                observed_at = datetime.now(timezone.utc)
                fortuna_day = selection_now.astimezone(PROPLINE_TZ).date().isoformat()
                fortuna_report, fortuna_status = load_fortuna_aces_report(
                    betting_day=fortuna_day, now=observed_at)
                fortuna_stats = {"matched_aces": 0, "eligible_events": 0}
                if fortuna_report is not None:
                    ace_picks, fortuna_stats = attach_fortuna_aces_prices(
                        ace_picks, fortuna_report, now=observed_at, betting_day=fortuna_day)
                projection_odds_report["fortuna_aces_archive"] = {
                    "source_status": fortuna_status, **fortuna_stats,
                }
                # No archive is an unknown coverage result, not a measured zero.
                fortuna_attachment_report = {"source_status": fortuna_status}
                if fortuna_report is not None:
                    fortuna_attachment_report.update(fortuna_stats)
            except Exception as exc:
                projection_odds_report["fortuna_aces_archive"] = {
                    "source_status": "unavailable:" + type(exc).__name__, "matched_aces": 0,
                }
                fortuna_attachment_report = {"source_status": "unavailable"}
        # The model projects exactly the matches with a Slovak line and takes a line it can back.
        if sk_ace_links:
            try:
                from pulse_sk_offer import apply_offer, price_most_aces
                ace_picks, sk_report["aces_double_faults"] = apply_offer(
                    ace_picks, sk_ace_links, predictions,
                    lambda rows: select_ace_picks(
                        matches, rows, now=selection_now, per_market_limit=20, total_limit=40, target_count=20,
                        allow_local_aces_fallback=True)[0],
                    sk_now, ace_min_probability=ace_api_price_policy.minimum_probability(),
                    ace_min_cushion=ace_api_price_policy.minimum_cushion())
                ace_winner_picks, sk_report["most_aces"] = price_most_aces(ace_winner_picks, sk_ace_links, sk_now)
            except Exception as exc:
                sk_report["aces_double_faults"] = {"status": "unavailable:" + type(exc).__name__}
        projection_odds_report["sk_offer"] = sk_report
        print(json.dumps({"sk_offer": sk_report}), flush=True)
        # Owner-approved research only. Model probability/EV is attached to
        # archived N+ bookmaker quotes in the EXISTING private shadow release;
        # production ESÁ/O-U selector, published feed and KPI never see it.
        # Intraday (owner 2026-12-14): hourly current-refresh runs also attach
        # fresh model projections to newly appeared PropLine N+ lines.
        if ((args.morning_refresh or (current_only and os.getenv(
                "TBT_INTRADAY_APPEND", "true").strip().lower() not in ("0", "false", "no", "off")))
                and _optional_allowed("propline_capture") and os.getenv(
                "BLINQ_PROPLINE_ACES_SHADOW_ENABLED", "").strip().lower() == "true"):
            if shadow_store is None:
                propline_aces_shadow_result = {
                    "status": "BLOCKED_EXISTING_SHADOW_STORE_UNAVAILABLE",
                    "incremental_provider_requests": 0,
                }
            else:
                try:
                    from propline_aces_shadow import capture_in_existing_store
                    observed_at = datetime.now(timezone.utc)
                    day = observed_at.astimezone(PROPLINE_TZ).date().isoformat()
                    observed_report, archive_status = load_propline_evening_report(
                        betting_day=day, now=observed_at)
                    propline_aces_shadow_result = capture_in_existing_store(
                        shadow_store, matches, predictions, observed_report,
                        observed_at=observed_at,
                        model_sha256=sha256(
                            (model_dir / "model.joblib").read_bytes()).hexdigest(),
                    )
                    propline_aces_shadow_result["archive_status"] = archive_status
                except Exception as exc:
                    # Failure of a research artifact cannot trigger more API
                    # calls or invalidate the already prepared official offer.
                    propline_aces_shadow_result = {
                        "status": "BLOCKED_" + type(exc).__name__,
                        "reason": str(exc)[:240],
                        "incremental_provider_requests": 0,
                        "official_results_modified": False,
                    }
            print(json.dumps({"propline_aces_shadow": propline_aces_shadow_result},
                             ensure_ascii=False), flush=True)
        # Market-first publication is strict: an unmatched card remains an
        # internal model diagnostic, never a bookmaker-looking bet.
        df_pre_price = sum(row.get("market") == "double_faults" for row in ace_picks)
        df_pre_priced = sum(row.get("market") == "double_faults" and row.get("price_status") == "priced_projection" for row in ace_picks)
        if projection_odds_cap:
            projection_odds_report["unpriced_model_candidates"] = {
                market: sum(row.get("market") == market and
                            row.get("price_status") != "priced_projection"
                            for row in ace_picks + sg_picks)
                for market in ("aces", "double_faults", "games", "sets")
            }
            # Do not publish penny-price bets or a confidence-derived estimate:
            # the bookmaker quote must belong to this exact market contract.
            def publishable_api_price(row):
                try:
                    odds = float(row.get("odds") or 0)
                    provider = int(row.get("provider_id") or 0)
                except (TypeError, ValueError, OverflowError):
                    return False
                market = str(row.get("market") or "").strip().lower()
                source = str(row.get("odds_source") or "").strip().lower()
                ace_df_real_api = (
                    market not in ("aces", "double_faults")
                    or (
                        row.get("odds_contract_version") == "ace_df_real_api_v1"
                        and (
                            (source == "rapidapi" and provider == 1)
                            or (
                                source == "propline"
                                and provider == 2
                                and bool(row.get("odds_bookmaker"))
                            )
                            or (market == "aces" and (source, provider) in (("fortuna_sk", 4), ("pulse_sk", 5))
                                and verified_ace_odds(row) is not None)
                            or (market == "double_faults" and (source, provider) == ("pulse_sk", 5)
                                and verified_contract(row))
                        )
                    )
                )
                return (
                    row.get("price_status") == "priced_projection"
                    and provider > 0 and bool(row.get("captured_at"))
                    and 1.50 <= odds < float("inf")
                    and ace_df_real_api
                    and (market != "aces" or verified_ace_odds(row) is not None)
                )
            # BlinQ fixes the match/player BEFORE odds discovery. An exactly
            # matched provider player O/U wins; otherwise reuse the approved
            # statistical half-ace O/U contract and local 1.60-1.80 price basis.
            # Do not issue Most Aces as a wager or pretend the local line is
            # bookmaker-quoted. Keep DF and other markets' policies unchanged.
            selected_aces = []
            for row in ace_picks:
                if publishable_api_price(row) and (
                    str(row.get("market") or "").lower() != "aces"
                    or row.get("price_contract") == "player_total_ou"
                ):
                    selected_aces.append(row)
                elif (os.getenv("TBT_ACES_REAL_LINE_STRICT", "").strip().lower() == "true"
                      and row.get("real_ou_market_rejected")):
                    # A real bookmaker line existed and did not qualify:
                    # never replace it with an easier model-made line.
                    continue
                elif eligible_local_ace_projection(row):
                    if ace_api_price_policy.enabled() and str(row.get("market") or "").lower() == "aces":
                        continue
                    local = local_player_aces_ou(row)
                    if local is not None:
                        selected_aces.append(local)
            ace_picks = selected_aces
            before_price = _sg_counts(sg_picks)
            sg_picks = [row for row in sg_picks if publishable_api_price(row)]
            priced = _sg_counts(sg_picks)
            sg_counts["price_rejected"] = {m: before_price[m] - priced[m] for m in priced}
            # Value gate: publish SETS/GAMES only where the model sees more than
            # the bookmaker (direction probability x real odds > 1).
            def sg_has_value(row):
                try:
                    return float(row.get("projection_confidence") or 0) * float(row.get("odds") or 0) > 1.0
                except (TypeError, ValueError, OverflowError):
                    return False
            sg_value_dropped = sum(not sg_has_value(row) for row in sg_picks)
            sg_picks = [row for row in sg_picks if sg_has_value(row)]
            after_value = _sg_counts(sg_picks)
            sg_counts["value_rejected"] = {m: priced[m] - after_value[m] for m in priced}
            projection_odds_report["sg_value_gate_dropped"] = sg_value_dropped
        # Ten per independent category, sorted by validated projection
        # confidence and evidence, NOT simply by the highest bookmaker price.
        def priced_first_ten(rows):
            indexed = list(enumerate(rows))
            chosen = []
            for metric in ("aces", "double_faults", "sets", "games"):
                group = [(i, row) for i, row in indexed if row.get("market") == metric]
                group.sort(key=lambda pair: (
                    str(pair[1].get("price_status") or "") == "priced_projection",
                    -pair[0],
                ), reverse=True)
                chosen.extend(group[:10])
            chosen.sort(key=lambda pair: pair[0])
            return [row for _, row in chosen]

        ace_picks = priced_first_ten(ace_picks)
        print("BLINQ_DF_SELECTION " + json.dumps({
            "gate_policy": (ace_report or {}).get("df_gate_policy"),
            "gates": (ace_report or {}).get("df_gate_counts"),
            "before_final_price_gate": df_pre_price,
            "priced_status_before_final_gate": df_pre_priced,
            "final_price_gate_active": bool(projection_odds_cap),
            "final_cards": sum(row.get("market") == "double_faults" for row in ace_picks),
            "final_priced_cards": sum(row.get("market") == "double_faults" and row.get("price_status") == "priced_projection" for row in ace_picks),
            "primary_complete_df": (projection_discovery_report.get("complete_markets_by_type") or {}).get("double_faults"),
            "attachment_reasons": (projection_odds_report.get("unpriced_reasons") or {}).get("double_faults"),
        }), flush=True)
        sg_counts["before_limit"] = _sg_counts(sg_picks)
        sg_picks = priced_first_ten(sg_picks)
        sg_counts["after_limit"] = _sg_counts(sg_picks)
        print("BLINQ_SG_SELECTION " + json.dumps(sg_counts))
        projection_odds_report["published_priced_cards"] = {
            metric: sum(
                row.get("market") == metric
                and row.get("price_status") == "priced_projection"
                for row in ace_picks + sg_picks
            )
            for metric in ("aces", "double_faults", "sets", "games")
        }
        if isinstance(ace_report, dict):
            ace_report = {
                **ace_report, "odds_attachment": projection_odds_report,
                "published_selected": len(ace_picks),
                "aces_local_fallback_published": sum(eligible_local_ace_projection(row) for row in ace_picks),
                "priced_selection_policy": "blinq_model_first_provider_player_ou_then_local_statistical_ou",
            }
        if isinstance(sg_report, dict):
            sg_report = {
                **sg_report, "odds_attachment": projection_odds_report,
                "published_selected": len(sg_picks),
                "priced_selection_policy": "odds_first_exact_market_then_model_independent_top10",
            }
        # Stored Slovak winner prices fill only matches both providers left unpriced; no provider call.
        if projection_odds_cap or os.getenv("TBT_BLEND_TWO_WAVE", "").strip().lower() == "true":
            try:
                from pulse_sk_offer import attach_winners, load_offer
                from tennis_state import State
                winners_now = datetime.now(timezone.utc)
                winner_offer = load_offer(morning_board() if morning_board else State("pulse-sk"), winners_now)
                if projection_odds_cap:
                    sk_skips = {}
                    predictions, sk_winners = attach_winners(
                        predictions, winner_offer, odds_report.get("betting_day"), winners_now, skip_counts=sk_skips)
                    sk_winners["matched_row_skips"] = sk_skips
                else:
                    sk_winners = {"status": "display_only"}
            except Exception as exc:
                sk_winners = {"status": "unavailable:" + type(exc).__name__}
            print(json.dumps({"sk_winner_offer": sk_winners}), flush=True)
        if args.morning_refresh:
            # A single job waits without spending provider requests, then publishes.
            # C-011: early mode publishes right after completion, never before
            # the not-before (05:30); legacy mode still waits for 06:01.
            if early_publication_enabled():
                delay = morning_publication_delay(
                    datetime.now(timezone.utc), start_hour=args.betting_day_start_hour
                )
            else:
                delay = morning_selection_delay(
                    datetime.now(timezone.utc), start_hour=args.betting_day_start_hour
                )
            if delay:
                print(json.dumps({"morning_publish_wait_seconds": round(delay, 1)}), flush=True)
                time.sleep(delay)
            # Reuse the already-authorized PropLine client; no new board discovery,
            # no fresh client/quota reset, no requests in deploy-only recovery.
            pre_refresh_priced = {str(r.get("event_id")) for r in predictions
                                  if (r.get("betting") or {}).get("market") == "match_winner"}
            if prop_client is not None:
                from tbt.services.match_winner_quote import refresh_stale_h2h
                predictions, freshness = refresh_stale_h2h(
                    prop_client, predictions, prediction_ledger, prior_feed,
                    now=datetime.now(timezone.utc), attach=attach_match_winner_market,
                    extract=extract_match_winner_odds, max_calls=150, winner_pairs=winner_pairs,
                )
                print(json.dumps({"match_winner_prepublish_freshness": freshness}), flush=True)
            from morning_prices import refresh_stale_primary
            primary_refresh_rejects = {}
            primary_refresh_totals = {}
            predictions = refresh_stale_primary(provider, predictions, prediction_ledger, prior_feed,
                                                datetime.now(timezone.utc), clock=lambda: datetime.now(timezone.utc),
                                                reject_counts=primary_refresh_rejects, totals=primary_refresh_totals)
            print(json.dumps({"primary_refresh_reject_reasons": primary_refresh_rejects, "primary_refresh_totals": primary_refresh_totals}), flush=True)
    except Exception as exc:
        refresh_error = exc
    finally:
        try:
            provider.client.close()
        finally:
            budget.close()

    if refresh_error is not None:
        # Partial completed history is checkpointed, but no new prediction
        # feed is published from an incomplete refresh.
        raise refresh_error
    # Keep supplementary observations private; no PropLine winner price enters the serving feed.
    observed_predictions = predictions
    # BLINQ_PROPLINE_WINNER_FALLBACK (default true): until the primary API
    # prices >=80 % of matches for 3 days in a row, PropLine median may still
    # price Match Winner. Set to false for primary-only winner prices.
    if os.getenv("BLINQ_PROPLINE_WINNER_FALLBACK", "true").strip().lower() == "false":
        predictions = [({k: v for k, v in row.items() if k not in ("betting", "match_winner_market")}
                        if (row.get("betting") or {}).get("provider_id") == 2 else row)
                       for row in predictions]
    settlement_history = matches
    if current_only:
        settlement_cutoff = now - timedelta(days=14)
        settlement_history = [
            match for match in matches
            if match.scheduled_at >= settlement_cutoff
        ]
        # Pending ACES/DF bets older than the 14-day window (max 30 days) are
        # reconciled too, only with an exact, unique, completed, ready match.
        pending = _pending_ace_df_settlement_requirements(prediction_ledger)
        rows_by_key = _ledger_rows_by_key(prediction_ledger)
        older = {}
        for match in matches:
            if not (now - timedelta(days=30) <= match.scheduled_at < settlement_cutoff):
                continue
            key = str(ledger_event_id(match) or "")
            if key in pending:
                older.setdefault(key, []).append(match)
        older_added = 0
        for key, candidates in older.items():
            if len(candidates) != 1:
                continue
            match = candidates[0]
            row = rows_by_key.get(key) or {}
            expected = {str((row.get(side) or {}).get("id") or "") for side in ("player1", "player2")}
            if (len(expected) == 2 and "" not in expected
                    and expected == {str(match.player1_id), str(match.player2_id)}
                    and match.is_completed and _ace_df_required_counts_ready(match, pending[key])):
                settlement_history.append(match)
                older_added += 1
        print(json.dumps({
            "current_refresh_settlement": {
                "history_matches_total": len(matches),
                "history_matches_checked": len(settlement_history),
                "cutoff": settlement_cutoff.isoformat(),
                "older_ace_df_added": older_added,
            }
        }), flush=True)

    if args.morning_refresh:
        settlement_history = settlement_safeguard.settlement_history(
            settlement_history, settlement_backfill_evidence)
    paired_market_shadow_status = {}
    feed = _publish_predictions(
        prediction_store, prediction_ledger,
        predictions, matches, model, report, upcoming,
        odds_report=odds_report, ace_picks=ace_picks, ace_report=ace_report,
        ace_winner_picks=ace_winner_picks,
        sg_picks=sg_picks, sg_report=sg_report,
        doubles_picks=doubles_picks, doubles_report=doubles_report,
        doubles_matches=doubles_completed, doubles_upcoming=doubles_upcoming,
        prior_feed=prior_feed, prior_snapshot=prior_snapshot,
        winner_offer=winner_offer, winner_pairs=winner_pairs, morning_board=morning_board,
        settlement_matches=settlement_history,
        settlement_backfill_attempts=settlement_backfill_attempts,
        comparator_artifact=comparator_artifact,
        ace_shadow_rows=ace_shadow_rows,
        line_first_shadow_rows=line_first_shadow_rows, tier_picks=tier_picks,
        paired_candidate_predictions=challenger_predictions,
        paired_candidate_path=candidate_dir / "model.joblib",
        paired_status_out=paired_market_shadow_status,
        betting_day_start_hour=args.betting_day_start_hour,
        morning_refresh=args.morning_refresh,
        champion_sha256=(
            sha256((model_dir / "model.joblib").read_bytes()).hexdigest()
            if any(os.getenv(flag, "").lower() == "true" for flag in (
                "TBT_MARKET_RANK_SHADOW_ENABLED", "TBT_PAIRED_MARKET_SHADOW_ENABLED"
            ))
            else None
        ),
    )
    if args.morning_refresh:
        from morning_prices import source_summary
        from morning_recovery import alert
        summary = source_summary(observed_predictions, odds_report, feed.get("top_daily_picks", []), market_guard_references)
        from morning_prices import winner_status_counts
        counts = winner_status_counts(observed_predictions, market_guard_references, (odds_report or {}).get("betting_day"),
                                      datetime.now(timezone.utc), winner_skips, default_winner_skip, pre_refresh_priced)
        print(json.dumps({"morning_winner_sources": {"odds_source_status": counts}}), flush=True)
        if summary["alerts"]:
            alert("winner prices", ", ".join(summary["alerts"]))
    if os.getenv("BLINQ_ODDS_MARKET_GUARD_SHADOW", "").strip().lower() == "true":
        from tbt.services.match_winner_quote import public_shadow_counts, shadow_record
        references = market_guard_references
        rows = [shadow_record(card, references.get(str(card.get("event_id") or "")))
                for key in ("top_daily_picks", "value_picks") for card in feed.get(key, [])]
        print(json.dumps({"match_winner_market_guard_shadow": public_shadow_counts(rows)}), flush=True)
    target = ROOT / "api/data/feed.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    write_json(target, feed)
    if args.morning_refresh:
        weather = {}
        if os.getenv("BLINQ_WEATHER_SHADOW", "").lower()=="true" and _optional_allowed("weather"):
            try:
                from forecast_shadow import morning
                weather=morning(upcoming,predictions,matches)
            except Exception as exc:
                print(json.dumps({"warning":"weather_shadow_failed","type":type(exc).__name__}),flush=True)
        _point_shadow_after_offer(upcoming, predictions, challenger_predictions, model_dir / "model.joblib",
                                  candidate_dir / "model.joblib", matches,
                                  (feed.get("sg_picks", []) + sg_shadow_only, sg_picks + sg_shadow_only,
                                   projection_market_cache, prop_market_payloads,
                                   {**(sg_report or {}).get("adaptive_confidence_floor", {}),
                                    **(sg_report or {}).get("shadow_confidence_floor", {})})
                                  if os.getenv("BLINQ_POINT_SG_SHADOW", "").lower() == "true" else None, weather=weather, sk_links=sk_links)
    elif _late_point_shadow(datetime.now(timezone.utc), args.morning_refresh):
        # Offer rows keep their morning quote; this run freezes its own fresh ones.
        _point_shadow_after_offer(upcoming, predictions, challenger_predictions, model_dir / "model.joblib",
                                  candidate_dir / "model.joblib", matches,
                                  (sg_picks + sg_shadow_only, sg_picks + sg_shadow_only,
                                   projection_market_cache, prop_market_payloads,
                                   {**(sg_report or {}).get("adaptive_confidence_floor", {}),
                                    **(sg_report or {}).get("shadow_confidence_floor", {})})
                                  if os.getenv("BLINQ_POINT_SG_SHADOW", "").lower() == "true" else None, weather={}, sk_links=sk_links)
    refresh_report = {
        "paired_market_shadow_status": paired_market_shadow_status,
        "row_quarantine": {"count": len(row_quarantine), "rows": row_quarantine},
        "requests": provider.request_count,
        "upcoming": len(feed["upcoming"]),
        "top200": len(feed.get("top200_picks", [])),
        "daily": len(feed.get("top_daily_picks", [])),
        "prime": len(feed.get("prime_picks", [])),
        "value": len(feed.get("value_picks", [])),
        "ace": len(feed.get("ace_picks", [])),
        # The independent VIAC ES issue contract was added after the 2026-11-08
        # morning release. Report the *actual* frozen rows and the selector /
        # ledger restoration counts separately so an empty offer cannot be
        # mistaken for a UI-only regression or a successful publication.
        "ace_winner": {
            "selected": int((ace_winner_report or {}).get("most_aces_selected") or 0),
            "presented": sum(
                isinstance(row, dict) and str(row.get("market") or "").lower() == "most_aces"
                for row in feed.get("ace_picks", [])
            ),
            "fresh_published": int(
                ((feed.get("market_selection") or {}).get("presentation_integrity") or {})
                .get("published", {}).get("most_aces") or 0
            ),
            "ledger_quarantined": int(
                ((feed.get("market_selection") or {}).get("presentation_integrity") or {})
                .get("ledger_quarantined", {}).get("most_aces") or 0
            ),
        },
        "ace_projection": ace_report or {},
        "fortuna_aces_attachment": fortuna_attachment_report,
        "propline_aces_shadow": propline_aces_shadow_result,
        "ace_df_settlement_statistics": ace_df_settlement_stats_report or {},
        "sg": len(feed.get("sg_picks", [])),
        "sg_projection": sg_report or {},
        "doubles": len(feed.get("doubles_picks", [])),
        "doubles_model": doubles_report or {},
        "odds": odds_report or {},
        "settled": len(feed["results"]),
        "model": model.version,
        "comparator": {
            "available": isinstance(comparator_artifact, dict),
            "model_version": (
                (comparator_artifact.get("model") or {}).get("model_version")
                if isinstance(comparator_artifact, dict) else None
            ),
            "players": (
                (comparator_artifact.get("source") or {}).get("players", 0)
                if isinstance(comparator_artifact, dict) else 0
            ),
            "active_window_days": (
                (comparator_artifact.get("source") or {}).get("active_window_days")
                if isinstance(comparator_artifact, dict) else None
            ),
            "provider_requests_per_user_compare": 0,
        },
        "shadow": {
            "enabled": shadow_enabled,
            "challenger_model": challenger_version or None,
            "captured": (shadow_report.get("cohort") or {}).get("captured", 0),
            "settled": (shadow_report.get("cohort") or {}).get("settled", 0),
            "minimum_for_review": (shadow_report.get("cohort") or {}).get("minimum_for_review", 200),
            "ready_for_promotion_review": (shadow_report.get("gate") or {}).get("ready_for_promotion_review", False),
        },
    }
    emit_public_refresh_report(prediction_dir, refresh_report)


def emit_public_refresh_report(prediction_dir, report):
    public = public_refresh_report(report)
    write_json(prediction_dir / "refresh_report.json", public)
    print(json.dumps(public))


if __name__ == "__main__":
    main()
