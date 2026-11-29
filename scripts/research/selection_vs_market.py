"""Aggregate offline test of model-versus-market adverse selection.

Uses the existing pinned replay inputs. No fitting, provider calls, CDB writes,
public pick changes or individual match/player records in the output.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
import math
from pathlib import Path
import random
import re

from replay_selection_reliability import (
    anchors, canonical_index, dt, load_snapshots, prepare, sha, verify_pins,
)
from tbt.services.top_policy import competition_group

EPS = 1e-12
TOP_GROUPS = {"ATP": 0, "WTA": 0, "Challenger": 1, "WTA 125": 1,
              "BJK Cup": 1, "Davis Cup": 1}
GROUPS = (*TOP_GROUPS, "ITF", "UTR", "other", "unknown")
EDGE_BANDS = ("<=0", "(0,3]", "(3,6]", "(6,10]", ">10", "unknown")
ODDS_BANDS = ("<1.2", "[1.2,1.4)", "[1.4,1.6)", "[1.6,1.8)", "[1.8,2.2]", ">2.2")
VARIANTS = ("A", "B", "C", "D", "E")


def number(value):
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError, OverflowError):
        return None


@dataclass(frozen=True)
class Candidate:
    event: str
    model: str
    day: str
    group: str
    section: str | None
    model_p: float
    public_p: float
    odds: float
    fair: float | None
    depth: float
    surface: float | None
    median: float | None
    top_safe: bool

    @property
    def edge(self):
        return self.model_p - self.fair if self.fair is not None else None


def candidate(frozen, row, generated, diagnostics):
    if not row["quote_ok"]:
        diagnostics["no_valid_prematch_quote"] += 1
        return None
    bet = frozen["betting"]
    market = row["two_way"]
    side = "player1" if str(frozen["winner_id"]) == str(frozen["player1"]["id"]) else "player2"
    a, b = (number(market.get(key + "_odds")) for key in ("player1", "player2"))
    odds = number(row["odds"])
    if odds is None or odds <= 1:
        diagnostics["invalid_selected_odds"] += 1
        return None
    fair = None
    if a is None or b is None or min(a, b) <= 1:
        diagnostics["missing_two_way_prices"] += 1
    else:
        side_odds = a if side == "player1" else b
        if abs(odds - side_odds) > 1e-6:
            diagnostics["selected_price_side_mismatch"] += 1
        else:
            # Proportional no-vig, from the same frozen two-sided quote.
            fair = (1 / side_odds) / (1 / a + 1 / b)
    median = None
    recorded = bet.get("odds_market_median")
    if isinstance(recorded, dict) and (number(bet.get("odds_bookmaker_count")) or 0) >= 2:
        try:
            if dt(bet.get("odds_price_at")) <= dt(bet.get("captured_at")) <= generated:
                m = number(recorded.get(side))
                if m is not None and m > 1:
                    median = m
        except ValueError:
            pass
    if median is None:
        diagnostics["missing_pit_classical_median"] += 1
    group = competition_group(frozen)
    reasons = frozen.get("top_rejection_reasons")
    # Exact combined TOP hypothesis from 73: preserve its frozen safety gate,
    # original VALUE reservation and approved competitions; no emergency fill.
    top_safe = (isinstance(reasons, list) and not reasons and group in TOP_GROUPS
                and row["public"] >= .60 and row["depth"] >= .30
                and row["min_surface"] is not None and row["min_surface"] >= 5
                and odds >= 1.50)
    if not top_safe:
        diagnostics["not_frozen_top_safe"] += 1
    return Candidate(row["event"], row["model"], row["day"], group, row["section"],
                     row["raw"], row["public"], odds, fair, row["depth"],
                     row["min_surface"], median, top_safe)


def edge_band(edge):
    if edge is None:
        return "unknown"
    for limit, label in zip((0, .03, .06, .10), EDGE_BANDS):
        if edge <= limit + EPS:
            return label
    return ">10"


def odds_band(odds):
    for limit, label in zip((1.2, 1.4, 1.6, 1.8), ODDS_BANDS):
        if odds < limit:
            return label
    return "[1.8,2.2]" if odds <= 2.2 else ">2.2"


def select(rows, variant):
    """No CDB result argument. B/C are uncapped, D/E at most 3 per day."""
    if variant == "A":
        return [r for r in rows if r.section == "top_daily"]
    eligible = [r for r in rows if r.edge is not None and r.edge >= -EPS]
    if variant in ("B", "C"):
        agreed = [r for r in eligible if r.fair >= .55 - EPS and r.edge <= .06 + EPS
                  and r.odds >= 1.30 - EPS]
        return agreed if variant == "B" else [r for r in agreed if r.depth >= .5
                                               and r.surface is not None and r.surface >= 8]
    if variant == "D":
        return sorted(eligible, key=lambda r: (-r.model_p, r.event))[:3]
    if variant == "E":
        selected = [r for r in eligible if r.top_safe and r.section != "value"
                    and r.depth >= .50 and r.surface is not None and r.surface >= 8
                    and 1.50 <= r.odds <= 2.20 and r.median is not None
                    and abs(r.odds / r.median - 1) <= .15 + EPS and r.edge >= .03 - EPS]
        return sorted(selected, key=lambda r: (TOP_GROUPS[r.group], -r.public_p, -r.depth, -r.surface, r.event))[:3]
    raise ValueError("unknown variant")


def wilson95(wins, n):
    if not n:
        return None
    z = 1.959963984540054
    p = wins / n
    den = 1 + z*z/n
    center = (p + z*z/(2*n))/den
    radius = z*math.sqrt(p*(1-p)/n + z*z/(4*n*n))/den
    return [max(0., center-radius), min(1., center+radius)]


def yield_ci95(days):
    """Percentile bootstrap of betting-day clusters, fixed seed, 2000 draws."""
    if len(days) < 2:
        return None
    rng = random.Random(74)
    values = []
    for _ in range(2000):
        draw = rng.choices(days, k=len(days))
        values.append(sum(x[1] for x in draw) / sum(x[0] for x in draw))
    values.sort()
    return [values[49], values[1949]]


def score(rows, outcomes):
    days = defaultdict(list)
    wins = n = 0
    profit = 0.
    for r in rows:
        result = outcomes.get((r.model, r.event))
        if type(result) is not bool:
            continue
        n += 1
        wins += int(result)
        units = r.odds - 1 if result else -1.
        profit += units
        days[r.day].append(units)
    clusters = [(len(v), sum(v)) for _, v in sorted(days.items())]
    return {"selected": len(rows), "n": n, "wins": wins, "losses": n-wins,
            "unsettled_or_unmatched": len(rows)-n,
            "hit_rate": wins/n if n else None, "hit_ci95": wilson95(wins, n),
            "yield": profit/n if n else None, "roi": profit/n if n else None,
            "yield_ci95": yield_ci95(clusters), "settled_days": len(clusters),
            "small_sample": n < 30 or len(clusters) < 10}


def bands(rows, outcomes):
    return {name: {label: score([r for r in rows if key(r) == label], outcomes)
                   for label in labels}
            for name, labels, key in (
                ("edge_pp", EDGE_BANDS, lambda r: edge_band(r.edge)),
                ("odds", ODDS_BANDS, lambda r: odds_band(r.odds)),
                ("competition", GROUPS, lambda r: r.group))}


def evaluate(snapshots, canonical):
    # Build and select the entire slate before consulting any canonical outcome.
    diagnostics, settlement_diagnostics = Counter(), Counter()
    by_model = defaultdict(dict)
    seen, frozen_by_id = set(), {}
    anchored = anchors(sorted(snapshots, key=lambda s: dt(s["generated_at"])))
    for day, snap in sorted(anchored.items()):
        generated = dt(snap["generated_at"])
        for frozen in snap["rows"]:
            if not isinstance(frozen, dict):
                diagnostics["invalid_row"] += 1
                continue
            version = str(frozen.get("model_version") or "").strip()
            # A model active in a snapshot gets a day even with zero valid quotes.
            if not version or not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", version):
                diagnostics["invalid_model_version"] += 1
                continue
            daily = by_model[version].setdefault(day, [])
            row = prepare(frozen, generated, day, {}, diagnostics)
            if row is None:
                continue
            identity = (row["model"], row["event"])
            if identity in seen:
                diagnostics["duplicate_model_event"] += 1
                continue
            seen.add(identity)
            item = candidate(frozen, row, generated, diagnostics)
            if item is not None:
                daily.append(item)
                frozen_by_id[identity] = (frozen, generated, day)
    # Empty index intentionally makes prepare increment this counter; not a real join.
    diagnostics.pop("no_canonical_event", None)
    choices = {model: {v: {day: select(rows, v) for day, rows in days.items()}
                       for v in VARIANTS} for model, days in by_model.items()}
    index = canonical_index([dict(row) for row in canonical])
    outcomes = {}
    for identity, (frozen, generated, day) in frozen_by_id.items():
        result = prepare(frozen, generated, day, index, settlement_diagnostics)
        outcomes[identity] = result["correct"] if result is not None else None
    models = {}
    for model, days in sorted(by_model.items()):
        all_rows = [r for daily in days.values() for r in daily]
        variants = {}
        for v, daily in choices[model].items():
            picked = [r for rows in daily.values() for r in rows]
            counts = [len(rows) for rows in daily.values()]
            variants[v] = {**score(picked, outcomes), "days": len(counts),
                           "picks_per_day": len(picked)/len(counts),
                           "days_below_2": sum(n < 2 for n in counts)}
        models[model] = {"days": len(days), "all_priced": score(all_rows, outcomes),
                         "bands_all_priced": bands(all_rows, outcomes),
                         "bands_A_top": bands([r for r in all_rows if r.section == "top_daily"], outcomes),
                         "variants": variants}
    return {"status": "READ_ONLY_RESEARCH_NOT_ISSUED_RESULTS", "anchored_days": len(anchored),
            "models": models, "diagnostics": dict(sorted(diagnostics.items())),
            "settlement_diagnostics": dict(sorted(settlement_diagnostics.items())),
            "definitions": {"A": "frozen TOP assignment, priced PIT; not reconstruction of today's selector",
                            "B": "fair >=55%, edge 0–6 pp, odds >=1.30; uncapped",
                            "C": "B + depth >=0.50, both surface matches >=8; uncapped",
                            "D": "top 3 by model_p, edge >=0; all priced competitions",
                            "E": "task73 combined TOP, frozen safety gate, reserve VALUE, depth >=0.50, both surface >=8, odds 1.50–2.20, recorded classical median >=2 books deviation <=15%, edge >=3pp, max 3",
                            "fair": "selected reciprocal odds normalized by both reciprocal odds; not an independent consensus",
                            "day": "earliest snapshot at/after 06:00 Europe/Bratislava, same betting day, >=15min pre-start; model-active days include zero picks",
                            "ci95": "Wilson hit; 2000 deterministic day-cluster bootstrap yield (null <2 settled days); small sample descriptive",
                            "yield": "flat 1u at frozen quoted odds, not executable-price guarantee; pending/void excluded, ROI=yield",
                            "scope": "B/C/D intentionally test unconstrained alternatives, not production eligibility; A may include missing fair, alternatives cannot; E missing median/gate excluded; no promotion"},
            "provider_requests": 0, "cdb_writes": 0, "production_changes": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshots", nargs="+", type=Path, required=True)
    parser.add_argument("--canonical", type=Path, required=True)
    for name in ("prediction-before", "prediction-after", "history-before", "history-after"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    import pandas as pd
    folder = args.snapshots[0].parent
    if any(p.parent != folder for p in args.snapshots):
        raise ValueError("snapshot files must share pinned directory")
    verify_pins(args.prediction_before, args.prediction_after,
                [p.name for p in args.snapshots] + ["_tbt_bundle_manifest.json"],
                folder, require_manifest=True)
    history = args.canonical.parent
    verify_pins(args.history_before, args.history_after,
                [args.canonical.name, "history_manifest.json", "_tbt_bundle_manifest.json"],
                history, require_manifest=True)
    expected = json.loads((history / "history_manifest.json").read_text())["years"]["2026"]["sha256"]
    if not expected or sha(args.canonical) != expected:
        raise ValueError("canonical year differs from history manifest SHA256")
    columns = ["match_id", "player1_id", "player2_id", "winner_id", "status", "scheduled_at",
               "tour", "tournament_level", "provider_context_json"]
    canonical = pd.read_parquet(args.canonical, columns=columns).to_dict("records")
    snapshots = load_snapshots(args.snapshots)
    report = evaluate(snapshots, canonical)
    from selection_v2_shadow import evaluate as evaluate_frozen_v2
    report["selection_v2_shadow"] = evaluate_frozen_v2(snapshots, canonical)
    print(json.dumps(report, ensure_ascii=False, allow_nan=False, sort_keys=True))


if __name__ == "__main__":
    main()
