#!/usr/bin/env python3
"""Aggregate-only daily 30-day settlement monitor of the fixed #2077 blend.

Same admission and earliest-publication dedup as the private shadow analysis.
No provider, serving, training, selector, KPI or data mutation. Only aggregate
metrics (never individual observations or identifiers) leave the runner.
"""
import argparse
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import json
import math
from pathlib import Path
import random

from scripts import blinq_blend_shadow as shadow
from scripts import blinq_scorecard as scorecard

BOOTSTRAP_REPLICATES = 2000
BOOTSTRAP_SEED = 2077
FIELDS = ("champion", "market", "blend")


def losses(row, field, epsilon):
    p, y = row[field], row["y"]
    return ((p - y) ** 2,
            -math.log(max(epsilon, min(1 - epsilon, p if y else 1 - p))))


def percentile(sorted_values, q):
    x = (len(sorted_values) - 1) * q
    lo = int(x)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (x - lo) * (sorted_values[hi] - sorted_values[lo])


def paired_ci(groups, replicates=BOOTSTRAP_REPLICATES, seed=BOOTSTRAP_SEED):
    """Resample canonical match clusters, preserving paired loss differences."""
    if len(groups) < 2:
        return None, None
    if replicates < 2:
        raise ValueError("At least two bootstrap replicates required")
    rng = random.Random(seed)
    brier, logloss = [], []
    for _ in range(replicates):
        sample = rng.choices(groups, k=len(groups))
        n = sum(g[0] for g in sample)
        brier.append(math.fsum(g[1] for g in sample) / n)
        logloss.append(math.fsum(g[2] for g in sample) / n)
    return ([percentile(sorted(brier), .025), percentile(sorted(brier), .975)],
            [percentile(sorted(logloss), .025), percentile(sorted(logloss), .975)])


def aggregate(rows, config, *, replicates=BOOTSTRAP_REPLICATES):
    # Defensive invariant for direct aggregate callers as well as collector.
    accepted = [r for r in rows if shadow.ident(r.get("match_cluster"))]
    missing_cluster = len(rows) - len(accepted)
    rows = accepted
    n = len(rows)
    eps = config["logit_epsilon"]
    group_losses = defaultdict(list)
    loss_by_field = {f: [] for f in FIELDS}
    for r in rows:
        values = {f: losses(r, f, eps) for f in FIELDS}
        for f, v in values.items():
            loss_by_field[f].append(v)
        group_losses[r["match_cluster"]].append(
            (values["blend"][0] - values["market"][0],
             values["blend"][1] - values["market"][1]))
    groups = [(len(vals), math.fsum(v[0] for v in vals), math.fsum(v[1] for v in vals))
              for _, vals in sorted(group_losses.items())]
    ci_b, ci_l = paired_ci(groups, replicates=replicates)
    metrics = {}
    for field in FIELDS:
        vals = loss_by_field[field]
        metrics["model" if field == "champion" else field] = {
            "brier": math.fsum(v[0] for v in vals) / n if n else None,
            "logloss": math.fsum(v[1] for v in vals) / n if n else None}
    return {
        "status": "NOT_MEASURED" if not n else
                  "INSUFFICIENT_SAMPLE" if n < shadow.MIN_GROUP or len(groups) < 2 else "MEASURED",
        "n": n, "match_clusters": len(groups), "metrics": metrics,
        "excluded_missing_cluster": missing_cluster,
        "blend_minus_market": {
            "brier": {"difference": math.fsum(g[1] for g in groups) / n if n else None,
                      "bootstrap95": ci_b},
            "logloss": {"difference": math.fsum(g[2] for g in groups) / n if n else None,
                        "bootstrap95": ci_l},
        },
        "bootstrap": {"replicates": replicates, "seed": BOOTSTRAP_SEED,
                      "unit": "canonical_match_cluster", "method": "paired_percentile"},
    }


def build_monitor(ledger, config, as_of, status_snapshot=None, *, replicates=BOOTSTRAP_REPLICATES):
    shadow.validate_config(config)
    if as_of.tzinfo is None:
        raise ValueError("Timezone-aware cutoff required")
    as_of = as_of.astimezone(timezone.utc)
    since = as_of - timedelta(days=30)
    # Select by verified settlement time, not betting day. Read all available
    # issue history so an earlier contract is never replaced by a later one.
    rows, counts = shadow.collect(
        ledger, config, date.min, as_of.date() + timedelta(days=1), as_of,
        status_snapshot, settlement_since=since)
    result = aggregate(rows, config, replicates=replicates)
    return {
        "schema": 1, "purpose": "shadow_only_no_promotion",
        "window_basis": "verified_settlement_timestamp_inclusive_rolling_30_days",
        "since": since.isoformat(), "as_of": as_of.isoformat(),
        **result,
        "timing_basis": {k: sum(r["timing_basis"] == k for r in rows)
                         for k in ("actual_start_verified", "frozen_scheduled_start_only")},
        "admission_counts_all_available_issued_history": counts,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=shadow.CONFIG)
    parser.add_argument("--as-of")
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        now = shadow.stamp(args.as_of) if args.as_of else datetime.now(timezone.utc)
        if now is None:
            raise ValueError("Timezone-aware cutoff required")
        ledger, _ = shadow.checked_ledger(args.ledger, args.manifest)
        config, _, _ = shadow.read(args.config)
        report = build_monitor(ledger, config, now)
        args.out_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        day = now.astimezone(scorecard.ZONE).date().isoformat()
        scorecard.private_write(args.out_dir / f"blend-monitor-{day}.json",
                                json.dumps(report, indent=2, allow_nan=False) + "\n")
        return 0
    except (OSError, ValueError, TypeError, OverflowError, KeyError):
        parser.exit(2, "Daily blend monitor unavailable: invalid or incomplete inputs/output\n")


if __name__ == "__main__":
    raise SystemExit(main())
