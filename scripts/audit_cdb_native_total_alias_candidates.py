"""Read-only opt-in core-stat gap census (2020–26) plus CH alias audit (2022–23).

Reuse the #2355 snapshot/identity/eligibility validators. The report is
aggregate-only; no provider transport, workflow, archive or canonical write.
A candidate is an already-held, mathematically corroborated native alias,
not import authorization. Row-level source markers are not field-level raw
receipts; exact receipt/lineage must still be verified before an intake draft.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime
import json
from pathlib import Path

import _bootstrap  # noqa: F401
import pyarrow.parquet as pq

from cdb_coverage_inventory import (CORE, COUNTS, Cohort, metrics, checked_snapshot, decode, dimensions, identifier,
                                    positive_provider_aliases, reason, register_identity,
                                    stat_valid)
from tbt.services.cdb_fill_fields import TOLERANCE

YEARS = ("2022", "2023")
CENSUS_YEARS = tuple(str(y) for y in range(2020, 2027))
ATP_WTA_TIERS = frozenset(("ATP Grand Slam", "Masters 1000", "ATP 500", "ATP 250",
    "ATP Tour (historical)", "WTA Grand Slam", "WTA 1000", "WTA 500", "WTA 250",
    "WTA 125", "WTA International", "WTA Premier", "WTA Premier Mandatory",
    "WTA Premier 5", "Challenger"))
LEGACY = tuple(f"p{side}_{metric}_points_total"
               for side in (1, 2) for metric in ("service", "return"))


def exact_positive_count(key, value):
    return stat_valid(key, value) and value > 0


def native_reason(row):
    """Require the actual native reader's final identity and source marker."""
    ctx = row["provider_context_json"] or {}
    events = positive_provider_aliases(ctx)
    if len(events) != 1:
        return "missing_native_event_claim"
    event = next(iter(events))
    marker, identity = ctx.get("_tbt_statistics"), ctx.get("_tbt_event_identity")
    if not isinstance(marker, dict) or not isinstance(identity, dict):
        return "missing_native_marker"
    if (marker.get("source") != "tennisapi1" or marker.get("status") != "available"
            or marker.get("conflicting_fields") or marker.get("reason")
            or type(marker.get("schema")) is not int or marker["schema"] <= 0
            or str(marker.get("event_id")) != event
            or identity.get("status") != "finished"
            or str(identity.get("event_id")) != event
            or not identifier(str(identity.get("home") or ""))
            or not identifier(str(identity.get("away") or ""))
            or {str(identity["home"]), str(identity["away"])}
               != {row["player1_id"], row["player2_id"]}):
        return "native_marker_or_identity_mismatch"
    try:
        fetched = datetime.fromisoformat(str(marker.get("fetched_at")).replace("Z", "+00:00"))
        if fetched.utcoffset() is None or fetched < row["scheduled_at"]:
            return "native_marker_time_unverified"
    except (ValueError, TypeError):
        return "native_marker_time_unverified"
    return None


def corroborate(row):
    """Return one hold reason, or None for a corroborated candidate match.

    Both sides, both service and return axes must conserve the same whole-match
    counts and agree with independent existing canonical rate observations.
    A non-NULL legacy value must already agree; never replace it.
    """
    provenance = native_reason(row)
    if provenance:
        return provenance
    st = row["stats_json"] or {}
    totals, wins = {}, {}
    for key in LEGACY:
        total_key, win_key = key + "_n", key.replace("_total", "_won_n")
        rate_key = key.replace("_total", "_won")
        n, w, rate = st.get(total_key), st.get(win_key), st.get(rate_key)
        if not exact_positive_count(total_key, n) or not stat_valid(win_key, w):
            return "missing_or_invalid_native_count_pair"
        if w > n:
            return "native_count_pair_conflict"
        if not stat_valid(rate_key, rate) or abs(rate - w/n) > TOLERANCE + 1e-12:
            return "existing_rate_control_missing_or_conflict"
        legacy = st.get(key)
        if legacy is not None and (not exact_positive_count(key, legacy) or legacy != n):
            return "legacy_total_conflict"
        totals[key], wins[key] = int(n), int(w)
    for service, returned in (("p1_service_points_total", "p2_return_points_total"),
                              ("p2_service_points_total", "p1_return_points_total")):
        if totals[service] != totals[returned] or wins[service] + wins[returned] != totals[service]:
            return "opposing_service_return_conservation_conflict"
    return None


def add(counter, row):
    counter["scanned_year_rows"] += 1
    ctx = row["provider_context_json"]
    stats = row["stats_json"]
    if ctx is False or stats is False:
        counter["malformed_row"] += 1
        return
    _, tier, discipline, *_ = dimensions(row)
    if tier == "unclassified":
        counter["unclassified_rows"] += 1
        return
    if tier != "Challenger":
        return
    counter["classified_ch_rows"] += 1
    eligibility, why = reason(row, discipline)
    if eligibility != "eligible":
        counter["held_" + why] += 1
        return
    counter["eligible_ch_finished_singles"] += 1
    st = stats or {}
    missing = [k for k in LEGACY if st.get(k) is None]
    valid = sum(exact_positive_count(k, st.get(k)) for k in LEGACY if st.get(k) is not None)
    invalid = len(LEGACY) - valid - len(missing)
    counter["eligible_legacy_total_cells"] += len(LEGACY)
    counter["valid_legacy_total_cells"] += valid
    counter["missing_legacy_total_cells"] += len(missing)
    counter["invalid_nonnull_legacy_total_cells"] += invalid
    if not missing:
        return
    counter["matches_with_legacy_total_gap"] += 1
    hold = corroborate(row)
    if hold:
        counter["held_gap_matches_" + hold] += 1
        counter["held_gap_cells_" + hold] += len(missing)
    else:
        counter["corroborated_candidate_matches"] += 1
        counter["corroborated_candidate_cells"] += len(missing)


def add_census(groups, scope, row):
    """Reuse canonical #2355 definitions; never assume unclassified means non-ITF."""
    scope["scanned"] += 1
    if row["provider_context_json"] is False or row["stats_json"] is False:
        scope["held_malformed"] += 1
        return
    tour, tier, discipline, *_ = dimensions(row)
    if tier == "unclassified" or tour == "unknown":
        scope["held_unclassified"] += 1
    elif tier in {"ITF-M", "ITF-W"}:
        scope["excluded_itf"] += 1
    elif tier == "doubles":
        scope["excluded_doubles"] += 1
    elif tier not in ATP_WTA_TIERS:
        scope["excluded_other_tier"] += 1
    else:
        scope["classified_scope"] += 1
        groups[(tour, tier)].add(row, discipline)


def census_report(groups, scope):
    result = []
    for group, cohort in sorted(groups.items()):
        report = cohort.result(group)
        fields = {k: metrics(report["fields"]["stats." + k]) for k in sorted(CORE)}
        core = [sum(report["fields"]["stats." + k][i] for k in CORE)
                for i in range(len(COUNTS))]
        result.append({"tour": group[0], "tier": group[1], "rows": report["rows"],
                       "states": report["states"], "reasons": report["reasons"],
                       "complete_core_matches": report["complete_10"],
                       "core_cells": metrics(core), "fields": fields})
    if sum(g["rows"] for g in result) != scope["classified_scope"] or (
        sum(v for k, v in scope.items() if k != "scanned") != scope["scanned"]):
        raise ValueError("Core census row accounting mismatch")
    return {"scope": dict(scope), "groups": result}


def audit(root, receipt):
    pin, generated, years = checked_snapshot(root, receipt)
    if any(y not in years for y in CENSUS_YEARS):
        raise ValueError("All 2020–26 historical partitions required")
    # Same repository-wide identity uniqueness as #2355; cannot hide duplicate
    # native IDs on another year by only scanning the target cohorts.
    seen = (set(), set())
    fixed = ("scanned_year_rows", "unclassified_rows", "classified_ch_rows",
             "eligible_ch_finished_singles", "eligible_legacy_total_cells",
             "valid_legacy_total_cells", "missing_legacy_total_cells",
             "invalid_nonnull_legacy_total_cells", "matches_with_legacy_total_gap",
             "corroborated_candidate_matches", "corroborated_candidate_cells")
    counters = {y: Counter({k: 0 for k in fixed}) for y in YEARS}
    groups = {y: defaultdict(Cohort) for y in CENSUS_YEARS}
    scope = {y: Counter({k: 0 for k in ("scanned", "held_malformed", "held_unclassified",
        "excluded_itf", "excluded_doubles", "excluded_other_tier", "classified_scope")})
             for y in CENSUS_YEARS}
    for y, entry in sorted(years.items()):
        p = pq.ParquetFile(root / entry["asset"])
        if p.metadata.num_rows != entry["rows"]:
            raise ValueError("Partition row count mismatch")
        columns = None if y in CENSUS_YEARS else ["match_id", "scheduled_at", "provider_context_json"]
        for batch in p.iter_batches(columns=columns, batch_size=2048):
            for row in batch.to_pylist():
                row["provider_context_json"] = decode(row["provider_context_json"])
                register_identity(row, y, seen)
                if y in CENSUS_YEARS:
                    row["stats_json"] = decode(row["stats_json"])
                    add_census(groups[y], scope[y], row)
                    if y in YEARS:
                        add(counters[y], row)
    after = checked_snapshot(root, receipt)
    if after != (pin, generated, years):
        raise ValueError("Snapshot changed during audit")
    for y, c in counters.items():
        if (c["scanned_year_rows"] != years[y]["rows"]
                or c["eligible_legacy_total_cells"] != c["valid_legacy_total_cells"]
                   + c["missing_legacy_total_cells"] + c["invalid_nonnull_legacy_total_cells"]
                or c["missing_legacy_total_cells"] != c["corroborated_candidate_cells"]
                   + sum(v for k, v in c.items() if k.startswith("held_gap_cells_"))):
            raise ValueError("Aggregate accounting mismatch")
    if any(scope[y]["scanned"] != years[y]["rows"] for y in CENSUS_YEARS):
        raise ValueError("Core census partition accounting mismatch")
    return {"schema": 2, "snapshot_manifest_sha256": pin, "data_as_of_utc": generated,
            "provider_calls": 0, "canonical_writes": 0, "import_ready": False,
            "method": "CH_2022_23_legacy_totals_only_native_corroboration_v1",
            "core_census_2020_26": {y: census_report(groups[y], scope[y]) for y in CENSUS_YEARS},
            "year_counts": {y: dict(c) for y, c in counters.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history-dir", type=Path, required=True)
    parser.add_argument("--snapshot-report", type=Path, required=True)
    parser.add_argument("--confirm-read-only", action="store_true")
    args = parser.parse_args()
    if not args.confirm_read_only:
        parser.error("Explicit read-only confirmation required")
    print(json.dumps(audit(args.history_dir, args.snapshot_report), sort_keys=True))


if __name__ == "__main__":
    main()
