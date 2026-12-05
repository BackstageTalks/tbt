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


# Fair (margin-free) market odds bands of the ISSUED selection.
ODDS_BANDS = ((1.0, 1.3), (1.3, 1.5), (1.5, 1.7), (1.7, 1.9), (1.9, 2.2),
              (2.2, 2.6), (2.6, 3.5), (3.5, None))


def odds_band_calibration(rows):
    """Own, auditable equivalent of a provider "actual": hit rate of BlinQ's
    issued tips per fair-odds band, with n and Wilson 95 %. Scope: issued
    BlinQ tips only, not the whole market. Bands under MIN_GROUP are marked
    INSUFFICIENT_SAMPLE ("malo dat")."""
    bands = []
    for lo, hi in ODDS_BANDS:
        sel = [r for r in rows if r["market"] > 0
               and lo <= 1 / r["market"] and (hi is None or 1 / r["market"] < hi)]
        n = len(sel)
        wins = sum(1 for r in sel if r["y"])
        bands.append({
            "fair_odds_from": lo, "fair_odds_to": hi, "n": n, "wins": wins,
            "hit_rate": wins / n if n else None,
            "mean_market_probability": math.fsum(r["market"] for r in sel) / n if n else None,
            "wilson95": list(scorecard.wilson(wins, n)) if n else None,
            "status": "NOT_MEASURED" if not n else
                      "INSUFFICIENT_SAMPLE" if n < shadow.MIN_GROUP else "MEASURED",
        })
    return {"scope": "issued_blinq_tips_only_not_whole_market",
            "basis": "fair_market_odds_of_issued_selection", "bands": bands}


# Original (with margin) odds bands of the MARKET FAVOURITE of a canonical match.
FAVORITE_BANDS = ((1.0, 1.2), (1.2, 1.3), (1.3, 1.4), (1.4, 1.5), (1.5, 1.6),
                  (1.6, 1.7), (1.7, 1.8), (1.8, 1.9), (1.9, 2.0), (2.0, None))


def favorite_matches(rows):
    """One decided canonical match per row: original favourite odds and whether
    the market favourite won. Equal prices and contradicting issued
    selections of the same match are excluded and counted."""
    by_match, counts = defaultdict(list), defaultdict(int)
    for r in rows:
        pair, idx = r.get("original_pair"), r.get("selected_index")
        cluster = shadow.ident(r.get("match_cluster"))
        if r.get("y") is None or not cluster or not pair or idx not in (0, 1):
            counts["excluded_unverified"] += 1
            continue
        if pair[0] == pair[1]:
            counts["excluded_equal_prices"] += 1
            continue
        fav = 0 if pair[0] < pair[1] else 1
        won = r["y"] if idx == fav else 1 - r["y"]
        by_match[cluster].append((tuple(pair), won, r["day"]))
    matches = []
    for items in by_match.values():
        if len({(p, w) for p, w, _ in items}) != 1:
            counts["excluded_conflict"] += 1
            continue
        pair, won, d = items[0]
        matches.append({"odds": min(pair), "won": won, "day": min(i[2] for i in items)})
        counts["matches"] += 1
    return matches, dict(sorted(counts.items()))


def favorite_bands(matches):
    bands = []
    for lo, hi in FAVORITE_BANDS:
        sel = [m for m in matches if lo <= m["odds"] and (hi is None or m["odds"] < hi)]
        n, wins = len(sel), sum(m["won"] for m in sel)
        bands.append({
            "original_odds_from": lo, "original_odds_to": hi, "n": n, "wins": wins,
            "hit_rate": wins / n if n else None,
            "wilson95": list(scorecard.wilson(wins, n)) if n else None,
            "status": "NOT_MEASURED" if not n else
                      "INSUFFICIENT_SAMPLE" if n < shadow.MIN_GROUP else "MEASURED",
        })
    return bands


def market_favorite_calibration(rows, new_since):
    """Separate from the issued-selection table: one decided canonical match,
    original two-way price with margin, outcome of the market favourite.
    ``new_since`` splits matches first issued after the fixed-config adoption
    day (not overlapping the original research sample)."""
    matches, counts = favorite_matches(rows)
    return {"scope": "canonical_issued_matches_one_row_per_match",
            "basis": "original_two_way_price_with_margin_market_favorite",
            "counts": counts,
            "rolling_window": favorite_bands(matches),
            "new_matches_after_adoption": {
                "after_day": new_since,
                "bands": favorite_bands([m for m in matches if m["day"] > new_since])}}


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
        "odds_band_calibration": odds_band_calibration(
            [r for r in rows if shadow.ident(r.get("match_cluster"))]),
        "market_favorite_calibration": market_favorite_calibration(
            rows, config["provenance"]["date"]),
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
