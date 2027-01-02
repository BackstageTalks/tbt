"""Point-in-time Aces / Double Faults projection shortlist.

This is deliberately a projection layer, not an odds model. TennisApi confirms
post-match Aces/DF counts in event statistics, but no dependable pre-match
Aces/DF price feed is assumed here. Cards therefore expose projected counts and
sample depth and must not be graded as odds-backed betting publications.
"""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timezone
import math
import os
from typing import Any

from .feed import ace_eligibility_reason, main_tour_aces


def _main_tour_for_aces(row: dict[str, Any]) -> bool:
    """Shared ESÁ and Viac Es market gate: ATP 250+, WTA 250+.

    WTA 125, ITF/Futures, ambiguous women's grades, and either player without
    a known TOP1000 rank are excluded. Match Winner, Value, DF unchanged.
    """
    return main_tour_aces(row)


EXCLUDED_STATUSES = {
    "retired", "walkover", "walk over", "cancelled", "canceled",
    "abandoned", "interrupted", "suspended", "postponed",
}


def _number(value: Any) -> float | None:
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return value


def _weighted_stats(samples: list[dict[str, Any]], field: str, now: datetime) -> tuple[float | None, float | None, int]:
    weighted: list[tuple[float, float]] = []
    for sample in samples:
        value = _number(sample.get(field))
        when = sample.get("scheduled_at")
        if value is None or not isinstance(when, datetime):
            continue
        days = max(0.0, (now - when).total_seconds() / 86400.0)
        weight = 0.5 ** (days / 120.0)
        weighted.append((value, weight))
    if not weighted:
        return None, None, 0
    total_w = sum(w for _, w in weighted)
    mean = sum(v * w for v, w in weighted) / total_w
    variance = sum(w * (v - mean) ** 2 for v, w in weighted) / total_w if len(weighted) > 1 else 0.0
    return mean, max(0.0, variance), len(weighted)


def _weighted_mean(samples: list[dict[str, Any]], field: str, now: datetime) -> tuple[float | None, int]:
    mean, _, count = _weighted_stats(samples, field, now)
    return mean, count


def _blend_special(
    base: float,
    samples: list[dict[str, Any]],
    field: str,
    now: datetime,
    *,
    surface: str,
    best_of: int | None,
) -> tuple[float, int, int]:
    surface_rows = [row for row in samples if surface and surface != "unknown" and row.get("surface") == surface]
    surface_mean, surface_n = _weighted_mean(surface_rows, field, now)
    if surface_mean is not None and surface_n >= 4:
        base = 0.75 * base + 0.25 * surface_mean

    best_rows = [row for row in samples if best_of and row.get("best_of") == best_of]
    best_mean, best_n = _weighted_mean(best_rows, field, now)
    if best_mean is not None and best_n >= 4:
        base = 0.82 * base + 0.18 * best_mean
    return base, surface_n, best_n


def _shrink(value: float, n: int, baseline: float, strength: float = 7.0) -> float:
    weight = n / (n + strength) if n > 0 else 0.0
    return weight * value + (1.0 - weight) * baseline


def _history_index(history, cutoff: datetime):
    by_player: dict[str, list[dict[str, Any]]] = defaultdict(list)
    baselines = {"aces": [], "double_faults": []}
    stat_matches = {"aces": 0, "double_faults": 0}

    for match in history:
        if match.scheduled_at >= cutoff:
            continue
        status = str(match.status or "").strip().lower()
        if status in EXCLUDED_STATUSES:
            continue
        stats = match.stats if isinstance(match.stats, dict) else {}
        a1, a2 = _number(stats.get("p1_aces")), _number(stats.get("p2_aces"))
        d1, d2 = _number(stats.get("p1_double_faults")), _number(stats.get("p2_double_faults"))
        if a1 is not None or a2 is not None:
            stat_matches["aces"] += 1
        if d1 is not None or d2 is not None:
            stat_matches["double_faults"] += 1
        if a1 is not None:
            baselines["aces"].append(a1)
        if a2 is not None:
            baselines["aces"].append(a2)
        if d1 is not None:
            baselines["double_faults"].append(d1)
        if d2 is not None:
            baselines["double_faults"].append(d2)

        common = {
            "scheduled_at": match.scheduled_at.astimezone(timezone.utc),
            "surface": str(match.surface or "unknown").lower(),
            "best_of": match.best_of,
        }
        by_player[str(match.player1_id)].append({
            **common,
            "own_aces": a1, "opponent_aces": a2,
            "own_double_faults": d1, "opponent_double_faults": d2,
        })
        by_player[str(match.player2_id)].append({
            **common,
            "own_aces": a2, "opponent_aces": a1,
            "own_double_faults": d2, "opponent_double_faults": d1,
        })

    baseline = {}
    for market in ("aces", "double_faults"):
        values = baselines[market]
        # Conservative fallback is used only for shrinkage; it never creates a
        # publishable pick without actual player samples.
        fallback = 4.0 if market == "aces" else 2.5
        baseline[market] = sum(values) / len(values) if values else fallback
    return by_player, baseline, stat_matches


def _projection(
    player_id: str,
    opponent_id: str,
    market: str,
    histories: dict[str, list[dict[str, Any]]],
    baseline: float,
    now: datetime,
    *,
    surface: str,
    best_of: int | None,
) -> dict[str, Any] | None:
    own_rows = histories.get(str(player_id), [])
    opponent_rows = histories.get(str(opponent_id), [])
    own_field = f"own_{market}"
    allowance_field = f"opponent_{market}"

    own_mean, own_var, own_n = _weighted_stats(own_rows, own_field, now)
    if own_mean is None or own_n < 6:
        return None
    own_mean, surface_n, best_n = _blend_special(
        own_mean, own_rows, own_field, now, surface=surface, best_of=best_of
    )
    own_estimate = _shrink(own_mean, own_n, baseline)

    allowed_mean, allowed_var, allowed_n = _weighted_stats(opponent_rows, allowance_field, now)
    if allowed_mean is None:
        allowed_estimate = baseline
        allowed_var = None
        allowed_n = 0
    else:
        allowed_estimate = _shrink(allowed_mean, allowed_n, baseline)

    # Opponent influence is market-specific and itself reliability weighted.
    base_opponent_weight = 0.30 if market == "aces" else 0.10
    allowance_reliability = min(1.0, allowed_n / 12.0)
    opponent_weight = base_opponent_weight * allowance_reliability
    estimate = (1.0 - opponent_weight) * own_estimate + opponent_weight * allowed_estimate

    own_var = float(own_var or 0.0)
    allowed_var = float(allowed_var if allowed_var is not None else own_var)
    variance = ((1.0 - opponent_weight) ** 2) * own_var + (opponent_weight ** 2) * allowed_var
    return {
        "estimate": max(0.0, estimate),
        "variance": max(0.0, variance),
        "samples": own_n,
        "surface_samples": surface_n,
        "best_of_samples": best_n,
        "opponent_allowance_samples": allowed_n,
        "opponent_weight": opponent_weight,
    }




def _predictive_confidence(
    market: str,
    p1_projection: dict[str, Any],
    p2_projection: dict[str, Any],
) -> tuple[float, float, float, float]:
    """Return evidence-adjusted next-match superiority confidence.

    Unlike a confidence interval for a historical mean, a future count retains
    match-to-match variance even with deep samples.  The returned tuple is
    (confidence, raw_superiority, predictive_sd, gap).
    """
    e1, e2 = float(p1_projection["estimate"]), float(p2_projection["estimate"])
    gap = abs(e1 - e2)
    depth_n = min(int(p1_projection["samples"]), int(p2_projection["samples"]))
    depth = min(1.0, depth_n / 20.0)
    surface_depth = min(int(p1_projection["surface_samples"]), int(p2_projection["surface_samples"]))
    surface_factor = min(1.0, surface_depth / 8.0) if surface_depth else 0.0
    v1 = float(p1_projection.get("variance") or 0.0)
    v2 = float(p2_projection.get("variance") or 0.0)
    poisson_scale = 0.90 if market == "aces" else 1.10
    variance_floor = 1.20 ** 2 if market == "aces" else 0.95 ** 2
    predictive_v1 = max(variance_floor, v1, max(0.0, e1) * poisson_scale)
    predictive_v2 = max(variance_floor, v2, max(0.0, e2) * poisson_scale)
    predictive_sd = math.sqrt(predictive_v1 + predictive_v2)
    z = gap / predictive_sd if predictive_sd > 0 else 0.0
    raw_superiority = 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))
    evidence = min(1.0, 0.85 * depth + 0.15 * surface_factor)
    confidence = 0.5 + (raw_superiority - 0.5) * evidence
    return confidence, raw_superiority, predictive_sd, gap


def _pav_points(examples: list[tuple[float, int]], *, min_bin: int = 60) -> list[dict[str, Any]]:
    """Small dependency-free isotonic calibrator over chronological backtest data."""
    if not examples:
        return []
    ordered = sorted((float(p), int(y)) for p, y in examples if 0.5 <= float(p) <= 1.0 and int(y) in {0, 1})
    if not ordered:
        return []
    bins = []
    for start in range(0, len(ordered), max(20, int(min_bin))):
        chunk = ordered[start:start + max(20, int(min_bin))]
        if len(chunk) < max(15, int(min_bin) // 3) and bins:
            bins[-1]["items"].extend(chunk)
        else:
            bins.append({"items": list(chunk)})
    blocks = []
    for b in bins:
        items = b["items"]
        n = len(items); wins = sum(y for _, y in items)
        # Beta(2,2) shrinkage keeps small bins away from 0/1 extremes.
        rate = (wins + 2.0) / (n + 4.0)
        blocks.append({"n": n, "wins": wins, "rate": rate, "min": items[0][0], "max": items[-1][0]})
    i = 0
    while i < len(blocks) - 1:
        if blocks[i]["rate"] <= blocks[i + 1]["rate"] + 1e-12:
            i += 1; continue
        a, b = blocks[i], blocks[i + 1]
        n = a["n"] + b["n"]; wins = a["wins"] + b["wins"]
        merged = {"n": n, "wins": wins, "rate": (wins + 2.0) / (n + 4.0), "min": a["min"], "max": b["max"]}
        blocks[i:i + 2] = [merged]
        i = max(0, i - 1)
    return [
        {"min_raw": round(float(b["min"]), 4), "max_raw": round(float(b["max"]), 4),
         "calibrated": round(float(b["rate"]), 4), "n": int(b["n"])}
        for b in blocks
    ]


def _mapped_probability(raw: float, points: list[dict[str, Any]]) -> float:
    if not points:
        return float(raw)
    value = float(raw)
    for point in points:
        if value <= float(point.get("max_raw") or 1.0) + 1e-12:
            return float(point.get("calibrated") or value)
    return float(points[-1].get("calibrated") or value)


def _apply_empirical_calibration(market: str, raw: float, calibration: dict[str, Any] | None) -> float:
    cfg = (calibration or {}).get(market) if isinstance(calibration, dict) else None
    if not isinstance(cfg, dict) or not cfg.get("applied"):
        return float(raw)
    mapped = _mapped_probability(raw, cfg.get("points") or [])
    # Calibration is deliberately one-sided: production history may reduce an
    # overconfident card but never inflate a raw model confidence for marketing.
    return max(0.5, min(float(raw), float(mapped)))


def build_ace_market_calibration(history, cutoff: datetime) -> dict[str, Any]:
    """Walk-forward backtest Aces/DF and build conservative empirical calibration.

    Every example is predicted from matches strictly earlier than that example,
    so the calibration has no same/future-match leakage. A chronological 70/30
    split decides whether calibration improves Brier score before it is enabled.

    The walk-forward state below is mathematically equivalent to repeatedly
    rescanning every player's prior matches, but maintains exponentially-decayed
    weighted moments incrementally. Daily refresh therefore stays linear in
    history size instead of growing toward quadratic work as the archive grows.
    """
    if cutoff.tzinfo is None:
        raise ValueError("build_ace_market_calibration requires timezone-aware cutoff")

    class _DecayMoments:
        __slots__ = ("weight", "mean", "m2", "count", "when")

        def __init__(self) -> None:
            self.weight = 0.0
            self.mean = 0.0
            self.m2 = 0.0
            self.count = 0
            self.when: datetime | None = None

        def _advance(self, now: datetime) -> None:
            if self.when is None:
                self.when = now
                return
            seconds = (now - self.when).total_seconds()
            if seconds > 0 and self.weight > 0:
                factor = 0.5 ** ((seconds / 86400.0) / 120.0)
                self.weight *= factor
                self.m2 *= factor
            if seconds >= 0:
                self.when = now

        def add(self, value: float | None, now: datetime) -> None:
            if value is None:
                return
            self._advance(now)
            value = float(value)
            if self.weight <= 0:
                self.weight = 1.0
                self.mean = value
                self.m2 = 0.0
                self.count = 1
                return
            new_weight = self.weight + 1.0
            delta = value - self.mean
            new_mean = self.mean + delta / new_weight
            self.m2 += delta * (value - new_mean)
            self.mean = new_mean
            self.weight = new_weight
            self.count += 1

        def stats(self, now: datetime) -> tuple[float | None, float | None, int]:
            if self.count <= 0 or self.weight <= 0:
                return None, None, 0
            self._advance(now)
            variance = max(0.0, self.m2 / self.weight)
            return self.mean, variance, self.count

    moments: dict[tuple[Any, ...], _DecayMoments] = {}

    def state(key: tuple[Any, ...]) -> _DecayMoments:
        value = moments.get(key)
        if value is None:
            value = _DecayMoments()
            moments[key] = value
        return value

    def stats(key: tuple[Any, ...], when: datetime) -> tuple[float | None, float | None, int]:
        value = moments.get(key)
        return value.stats(when) if value is not None else (None, None, 0)

    def add_player_sample(
        player_id: str,
        *,
        field: str,
        value: float | None,
        when: datetime,
        surface: str,
        best_of: int | None,
    ) -> None:
        if value is None:
            return
        state((player_id, field)).add(value, when)
        state((player_id, field, "surface", surface)).add(value, when)
        if best_of:
            state((player_id, field, "best_of", best_of)).add(value, when)

    def projection(
        player_id: str,
        opponent_id: str,
        market: str,
        when: datetime,
        *,
        baseline: float,
        surface: str,
        best_of: int | None,
    ) -> dict[str, Any] | None:
        own_field = f"own_{market}"
        allowance_field = f"opponent_{market}"
        own_mean, own_var, own_n = stats((player_id, own_field), when)
        if own_mean is None or own_n < 6:
            return None

        surface_n = 0
        if surface and surface != "unknown":
            surface_mean, _, surface_n = stats(
                (player_id, own_field, "surface", surface), when
            )
            if surface_mean is not None and surface_n >= 4:
                own_mean = 0.75 * own_mean + 0.25 * surface_mean

        best_n = 0
        if best_of:
            best_mean, _, best_n = stats(
                (player_id, own_field, "best_of", best_of), when
            )
            if best_mean is not None and best_n >= 4:
                own_mean = 0.82 * own_mean + 0.18 * best_mean

        own_estimate = _shrink(own_mean, own_n, baseline)
        allowed_mean, allowed_var, allowed_n = stats(
            (opponent_id, allowance_field), when
        )
        if allowed_mean is None:
            allowed_estimate = baseline
            allowed_var = None
            allowed_n = 0
        else:
            allowed_estimate = _shrink(allowed_mean, allowed_n, baseline)

        base_opponent_weight = 0.30 if market == "aces" else 0.10
        allowance_reliability = min(1.0, allowed_n / 12.0)
        opponent_weight = base_opponent_weight * allowance_reliability
        estimate = (
            (1.0 - opponent_weight) * own_estimate
            + opponent_weight * allowed_estimate
        )
        own_var = float(own_var or 0.0)
        allowed_var = float(allowed_var if allowed_var is not None else own_var)
        variance = (
            ((1.0 - opponent_weight) ** 2) * own_var
            + (opponent_weight ** 2) * allowed_var
        )
        return {
            "estimate": max(0.0, estimate),
            "variance": max(0.0, variance),
            "samples": own_n,
            "surface_samples": surface_n,
            "best_of_samples": best_n,
            "opponent_allowance_samples": allowed_n,
            "opponent_weight": opponent_weight,
        }

    sums = {"aces": 0.0, "double_faults": 0.0}
    counts = {"aces": 0, "double_faults": 0}
    examples: dict[str, list[tuple[float, int]]] = {
        "aces": [],
        "double_faults": [],
    }
    fallback = {"aces": 4.0, "double_faults": 2.5}
    rows = sorted(
        (m for m in history if m.scheduled_at < cutoff),
        key=lambda m: m.scheduled_at,
    )
    for match in rows:
        if str(match.status or "").strip().lower() in EXCLUDED_STATUSES:
            continue
        match_stats = match.stats if isinstance(match.stats, dict) else {}
        actuals = {
            "aces": (
                _number(match_stats.get("p1_aces")),
                _number(match_stats.get("p2_aces")),
            ),
            "double_faults": (
                _number(match_stats.get("p1_double_faults")),
                _number(match_stats.get("p2_double_faults")),
            ),
        }
        surface = str(match.surface or "unknown").lower()
        best_of = match.best_of
        p1_id, p2_id = str(match.player1_id), str(match.player2_id)
        when = match.scheduled_at.astimezone(timezone.utc)

        for market in ("aces", "double_faults"):
            a1, a2 = actuals[market]
            if a1 is None or a2 is None:
                continue
            baseline = (
                sums[market] / counts[market]
                if counts[market]
                else fallback[market]
            )
            q1 = projection(
                p1_id, p2_id, market, when,
                baseline=baseline, surface=surface, best_of=best_of,
            )
            q2 = projection(
                p2_id, p1_id, market, when,
                baseline=baseline, surface=surface, best_of=best_of,
            )
            if q1 is not None and q2 is not None:
                conf, _, _, gap = _predictive_confidence(market, q1, q2)
                min_gap = 0.85 if market == "aces" else 0.45
                if gap >= min_gap and conf >= 0.5 and a1 != a2:
                    selected_p1 = float(q1["estimate"]) > float(q2["estimate"])
                    hit = int((a1 > a2) if selected_p1 else (a2 > a1))
                    examples[market].append(
                        (max(0.5, min(0.99, float(conf))), hit)
                    )

        values_by_player = {
            p1_id: {
                "own_aces": actuals["aces"][0],
                "opponent_aces": actuals["aces"][1],
                "own_double_faults": actuals["double_faults"][0],
                "opponent_double_faults": actuals["double_faults"][1],
            },
            p2_id: {
                "own_aces": actuals["aces"][1],
                "opponent_aces": actuals["aces"][0],
                "own_double_faults": actuals["double_faults"][1],
                "opponent_double_faults": actuals["double_faults"][0],
            },
        }
        for player_id, player_values in values_by_player.items():
            for field, value in player_values.items():
                add_player_sample(
                    player_id,
                    field=field,
                    value=value,
                    when=when,
                    surface=surface,
                    best_of=best_of,
                )

        for market, pair in actuals.items():
            for value in pair:
                if value is not None:
                    sums[market] += float(value)
                    counts[market] += 1

    out = {
        "schema": 1,
        "method": "walk_forward_isotonic_conservative",
        "cutoff_utc": cutoff.isoformat(),
    }
    for market in ("aces", "double_faults"):
        ex = examples[market]
        split = max(1, int(len(ex) * 0.70)) if ex else 0
        train, valid = ex[:split], ex[split:]
        train_points = _pav_points(train) if len(train) >= 80 else []
        raw_brier = (
            sum((p - y) ** 2 for p, y in valid) / len(valid)
            if valid else None
        )
        calibrated_brier = (
            sum(
                (min(p, _mapped_probability(p, train_points)) - y) ** 2
                for p, y in valid
            ) / len(valid)
            if valid and train_points else None
        )
        applied = bool(
            len(train) >= 80
            and len(valid) >= 30
            and train_points
            and calibrated_brier is not None
            and raw_brier is not None
            and calibrated_brier <= raw_brier + 0.0025
        )
        points = _pav_points(ex) if applied else []
        out[market] = {
            "applied": applied,
            "examples": len(ex),
            "train_n": len(train),
            "validation_n": len(valid),
            "hit_rate": (
                round(sum(y for _, y in ex) / len(ex), 4) if ex else None
            ),
            "mean_raw_confidence": (
                round(sum(p for p, _ in ex) / len(ex), 4) if ex else None
            ),
            "validation_raw_brier": (
                round(raw_brier, 6) if raw_brier is not None else None
            ),
            "validation_calibrated_brier": (
                round(calibrated_brier, 6)
                if calibrated_brier is not None else None
            ),
            "points": points,
        }
    return out


def _card(
    row: dict[str, Any],
    market: str,
    p1_projection: dict[str, Any],
    p2_projection: dict[str, Any],
    *,
    calibration: dict[str, Any] | None = None,
    confidence_floor: float = 0.60,
) -> dict[str, Any] | None:
    p1 = row.get("player1") if isinstance(row.get("player1"), dict) else {}
    p2 = row.get("player2") if isinstance(row.get("player2"), dict) else {}
    e1, e2 = p1_projection["estimate"], p2_projection["estimate"]
    gap = abs(e1 - e2)
    min_gap = 0.85 if market == "aces" else 0.45
    if gap < min_gap:
        return None

    selected, other, selected_projection, opponent_projection = (
        (p1, p2, p1_projection, p2_projection) if e1 > e2
        else (p2, p1, p2_projection, p1_projection)
    )
    depth_n = min(int(p1_projection["samples"]), int(p2_projection["samples"]))
    depth = min(1.0, depth_n / 20.0)

    uncalibrated_confidence, raw_superiority, predictive_sd, _ = _predictive_confidence(
        market, p1_projection, p2_projection
    )
    confidence = _apply_empirical_calibration(market, uncalibrated_confidence, calibration)
    confidence_cap = 0.93 if market == "aces" else 0.88
    confidence = max(0.5, min(confidence_cap, confidence))
    if confidence < (confidence_floor if market == "aces" else 0.60):
        return None

    label = "Most Aces" if market == "aces" else "Most Double Faults"
    card = deepcopy(row)
    card.pop("market_publication_candidates", None)
    card.pop("betting", None)
    card.pop("match_winner_market", None)
    card.update({
        "market": market,
        "market_type": "Aces Count Projection" if market == "aces" else label,
        "aces_superiority_hint": (selected.get("name") or "") if market == "aces" else None,
        "projection_scope": "player",
        "projection_metric": market,
        "projection_subject": selected.get("name") or "—",
        "projection_kind": "player_aces" if market == "aces" else "player_double_faults",
        "projection_label": "Hráč · Esá" if market == "aces" else "Hráč · Dvojchyby",
        "pick": selected.get("name") or "—",
        "selection": selected.get("name") or "—",
        "selection_id": str(selected.get("id") or ""),
        "projection": round(float(selected_projection["estimate"]), 2),
        "opponent_projection": round(float(opponent_projection["estimate"]), 2),
        "projection_gap": round(float(gap), 2),
        "projection_confidence": round(float(confidence), 4),
        "uncalibrated_projection_confidence": round(float(uncalibrated_confidence), 4),
        "raw_superiority_confidence": round(float(raw_superiority), 4),
        "projection_uncertainty": round(float(predictive_sd), 3),
        "probability": None,
        "odds": None,
        "edge": None,
        "expected_value": None,
        "price_status": "projection_only",
        "projection_model": "ace-count-projection-v4",
        "projection_source": "historical_event_statistics",
        "projection_samples": {
            "player1": int(p1_projection["samples"]),
            "player2": int(p2_projection["samples"]),
            "player1_surface": int(p1_projection["surface_samples"]),
            "player2_surface": int(p2_projection["surface_samples"]),
        },
        "data_depth": round(depth, 4),
        "projection_score": confidence * (1.0 + min(2.0, gap / (2.5 if market == "aces" else 1.25))),
    })
    return card



def _adaptive_confidence_select(
    cards: list[dict[str, Any]],
    *,
    target_count: int = 10,
    start_probability: float = 0.80,
    minimum_probability: float = 0.48,
    step: float = 0.02,
) -> tuple[list[dict[str, Any]], float | None, dict[str, int]]:
    """Fill toward the daily target by relaxing confidence only.

    Data depth, sample-size, surface and signal/gap guards are applied before
    this helper and are never bypassed. If the hard floor still produces fewer
    than the target, the smaller honest set is returned.
    """
    minimum=max(0.0,min(1.0,float(minimum_probability)))
    threshold=max(minimum,min(1.0,float(start_probability)))
    thresholds=[]
    while threshold > minimum + 1e-9:
        thresholds.append(round(threshold, 4))
        threshold -= max(0.001,float(step))
    thresholds.append(round(minimum,4))
    thresholds=sorted(set(thresholds),reverse=True)
    selected=[];applied=None;counts={}
    for floor in thresholds:
        selected=[row for row in cards if float(row.get("projection_confidence") or 0.0) >= floor]
        counts[f"{floor:.2f}"]=len(selected)
        applied=floor
        if len(selected)>=max(1,int(target_count)):
            break
    return selected,applied,counts

ENV_ACES_MIN_GAP = "TBT_ACES_MIN_GAP"
ACES_MIN_GAP_RANGE = (0.85, 3.0)


def aces_preferred_gap(env: dict[str, str] | None = None) -> float | None:
    """Owner-gated Most Aces gap preference (default OFF -> None).

    Own results 2026-11-09..11-20 (n=360): gap >= 1.3 -> 85.5 % vs 80.6 % all
    (+5.2 pp, day-bootstrap CI +1.5..+9.3). Cards below the gap are never
    dropped, only ranked after the preferred ones, so the feed is never empty.
    """
    raw = str((os.environ if env is None else env).get(ENV_ACES_MIN_GAP, "")).strip()
    try:
        value = float(raw)
    except ValueError:
        return None
    lo, hi = ACES_MIN_GAP_RANGE
    return value if lo <= value <= hi else None


def minimum_stat_matches(env=None):
    value = (os.environ if env is None else env).get("TBT_ACE_MIN_STAT_MATCHES", "10")
    try:
        return max(0, min(200, int(value)))
    except (ValueError, TypeError):
        return 10


def eligible_projection(row, market, samples, *, shadow=False):
    from .top_policy import competition_group
    if min(samples) < minimum_stat_matches():
        return False
    qualifying = any("qual" in str(row.get(key) or "").lower() for key in ("round_name", "round", "tournament"))
    return (market != "double_faults" or shadow or qualifying
            or os.getenv("TBT_DF_ATP_WTA_ENABLED", "").lower() == "true"
            or competition_group(row) not in {"ATP", "WTA"})


def select_ace_picks(
    history,
    predictions: list[dict[str, Any]],
    *,
    now: datetime,
    per_market_limit: int = 10,
    total_limit: int = 20,
    target_count: int = 10,
    available_markets_by_event: dict[str, set[str]] | None = None,
    allow_local_aces_fallback: bool = False,
    shadow: bool = False,
    ace_min_probability: float = 0.60,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Keep odds-first selection; optionally allow model-qualified local Aces."""
    if ace_min_probability not in (0.55, 0.60):
        raise ValueError("unsupported player Aces probability floor")
    if now.tzinfo is None:
        raise ValueError("select_ace_picks requires timezone-aware now")
    now = now.astimezone(timezone.utc)
    # Match completion timestamps are unavailable, so mirror the conservative
    # Match Winner policy: no same-UTC-day post-match statistics are consumed.
    cutoff = now.replace(hour=0, minute=0, second=0, microsecond=0)
    histories, baselines, stat_matches = _history_index(history, cutoff)
    calibration = build_ace_market_calibration(history, cutoff)

    by_market: dict[str, list[dict[str, Any]]] = {"aces": [], "double_faults": []}
    eligible_matches = 0
    df_gate_counts = dict.fromkeys(("missing_player_identity", "eligible_identity", "missing_market", "missing_projection", "sample_floor", "main_draw_paused", "gap", "confidence_or_card", "candidate_before_limit", "per_market_limit", "adaptive_floor", "combined_limit", "selected"), 0)
    ace_gate_counts = {
        "eligible": 0, "unsupported_tour": 0,
        "excluded_itf_futures": 0, "excluded_atp_below_250": 0,
        "excluded_wta_below_250": 0,
        "unverified_wta_level": 0, "missing_player_rank": 0,
        "invalid_player_rank": 0, "outside_top1000": 0,
        "excluded_juniors_or_exhibition": 0,
    }
    for row in predictions:
        p1 = row.get("player1") if isinstance(row.get("player1"), dict) else {}
        p2 = row.get("player2") if isinstance(row.get("player2"), dict) else {}
        p1_id, p2_id = str(p1.get("id") or ""), str(p2.get("id") or "")
        if not p1_id or not p2_id:
            df_gate_counts["missing_player_identity"] += 1
            continue
        eligible_matches += 1
        df_gate_counts["eligible_identity"] += 1
        ace_gate_reason = ace_eligibility_reason(row)
        # A new exclusion reason must never abort the whole selection.
        ace_gate_counts[ace_gate_reason] = ace_gate_counts.get(ace_gate_reason, 0) + 1
        surface = str(row.get("surface") or "unknown").lower()
        best_of = row.get("best_of")
        try:
            best_of = int(best_of) if best_of is not None else None
        except (TypeError, ValueError):
            best_of = None

        for market in ("aces", "double_faults"):
            if market == "aces" and ace_gate_reason != "eligible":
                continue
            if (available_markets_by_event is not None
                and market not in available_markets_by_event.get(str(row.get("event_id") or ""), set())
                and not (allow_local_aces_fallback and market == "aces")):
                if market == "double_faults": df_gate_counts["missing_market"] += 1
                continue
            p1_projection = _projection(
                p1_id, p2_id, market, histories, baselines[market], now,
                surface=surface, best_of=best_of,
            )
            p2_projection = _projection(
                p2_id, p1_id, market, histories, baselines[market], now,
                surface=surface, best_of=best_of,
            )
            if p1_projection is None or p2_projection is None:
                if market == "double_faults": df_gate_counts["missing_projection"] += 1
                continue
            if not eligible_projection(row, market, (p1_projection["samples"], p2_projection["samples"]), shadow=shadow):
                if market == "double_faults":
                    reason = ("sample_floor" if min(p1_projection["samples"], p2_projection["samples"]) < minimum_stat_matches() else "main_draw_paused")
                    df_gate_counts[reason] += 1
                continue
            card = _card(row, market, p1_projection, p2_projection, calibration=calibration,
                         **({"confidence_floor": ace_min_probability} if market == "aces" and ace_min_probability != 0.60 else {}))
            if card is not None:
                by_market[market].append(card)
                if market == "double_faults": df_gate_counts["candidate_before_limit"] += 1
            elif market == "double_faults":
                reason = "gap" if abs(p1_projection["estimate"] - p2_projection["estimate"]) < .45 else "confidence_or_card"
                df_gate_counts[reason] += 1

    preferred_gap = aces_preferred_gap()
    for market in by_market:
        by_market[market].sort(
            key=lambda row: (
                market == "aces" and preferred_gap is not None
                and float(row.get("projection_gap") or 0.0) >= preferred_gap,
                float(row.get("projection_score") or 0.0),
                float(row.get("projection_confidence") or 0.0),
                float(row.get("projection_gap") or 0.0),
            ),
            reverse=True,
        )
        by_market[market] = by_market[market][: max(0, int(per_market_limit))]
    df_gate_counts["per_market_limit"] = df_gate_counts["candidate_before_limit"] - len(by_market["double_faults"])

    # Select ACES and DOUBLE FAULTS independently. The previous combined fill
    # allowed one market (typically high-confidence DF cards) to consume the
    # entire target before the confidence floor relaxed enough for the sibling
    # market. That is why valid ace projections could disappear from the feed.
    selected_by_market: dict[str, list[dict[str, Any]]] = {}
    applied_floors: dict[str, float | None] = {}
    tier_counts_by_market: dict[str, dict[str, int]] = {}
    per_market_target = max(1, min(int(per_market_limit), int(target_count)))
    for market in ("aces", "double_faults"):
        selected, floor, counts = _adaptive_confidence_select(
            by_market[market], target_count=per_market_target, minimum_probability=ace_min_probability if market == "aces" else 0.60
        )
        selected_by_market[market] = selected[: max(0, int(per_market_limit))]
        applied_floors[market] = None if floor is None else float(floor)
        tier_counts_by_market[market] = counts

    df_gate_counts["adaptive_floor"] = len(by_market["double_faults"]) - len(selected_by_market["double_faults"])
    combined = selected_by_market["aces"] + selected_by_market["double_faults"]
    combined.sort(key=lambda row: float(row.get("projection_score") or 0.0), reverse=True)
    combined = combined[: max(0, int(total_limit))]
    df_gate_counts["selected"] = sum(row.get("market") == "double_faults" for row in combined)
    df_gate_counts["combined_limit"] = len(selected_by_market["double_faults"]) - df_gate_counts["selected"]
    for row in combined:
        row.pop("projection_score", None)

    return combined, {
        "schema": 4,
        "model": "ace-count-projection-v4",
        "cutoff_utc": cutoff.isoformat(),
        "projection_only": True,
        "odds_backed": False,
        "settlement_enabled": True,
        "eligible_upcoming_matches": eligible_matches,
        "aces_gate_counts": ace_gate_counts,
        "df_gate_counts": df_gate_counts,
        "df_gate_policy": {"main_draw_enabled": os.getenv("TBT_DF_ATP_WTA_ENABLED", "").lower() == "true",
                           "minimum_stat_matches": minimum_stat_matches(), "market_gate_active": available_markets_by_event is not None,
                           "shadow": shadow},
        "history_matches_with_aces": stat_matches["aces"],
        "history_matches_with_double_faults": stat_matches["double_faults"],
        "baseline_aces": round(baselines["aces"], 3),
        "baseline_double_faults": round(baselines["double_faults"], 3),
        "aces_selected": sum(row.get("market") == "aces" for row in combined),
        "double_faults_selected": sum(row.get("market") == "double_faults" for row in combined),
        "selected": len(combined),
        "per_market_limit": int(per_market_limit),
        "total_limit": int(total_limit),
        "target_count": int(target_count),
        "target_count_per_market": per_market_target,
        "candidate_cards": {market: len(by_market[market]) for market in ("aces", "double_faults")},
        "adaptive_confidence_floor": applied_floors,
        "adaptive_tier_counts": tier_counts_by_market,
        "confidence_caps": {"aces": 0.93, "double_faults": 0.88},
        "uncertainty_model": "future_count_predictive_variance",
        "empirical_calibration": calibration,
        "fill_policy": "independent_market_fill_evidence_adjusted_hard_floor_0.60",
        "aces_preferred_gap": preferred_gap,
    }


def select_ace_winner_picks(
    history,
    predictions: list[dict[str, Any]],
    *,
    now: datetime,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Independent point-in-time Most Aces offer, without an O/U odds gate.

    Reuse the existing two-player serve projection and its quality/calibration
    guards; never infer a bookmaker probability or odds for this market.
    """
    universe = max(1, len(predictions))
    candidates, report = select_ace_picks(
        history, predictions, now=now, per_market_limit=universe,
        total_limit=2 * universe, target_count=universe,
        available_markets_by_event=None, allow_local_aces_fallback=False,
    )
    winners = []
    for card in candidates:
        if card.get("market") != "aces":
            continue
        row = deepcopy(card)
        row.update(
            market="most_aces",
            market_type="Most Aces",
            projection_metric="most_aces",
            projection_kind="player_most_aces",
            projection_label="Hráč · Viac es než súper",
            price_contract="player_superiority",
            price_status="projection_only",
            odds=None,
            probability=None,
            edge=None,
            expected_value=None,
        )
        winners.append(row)
    return winners, {**report, "most_aces_selected": len(winners),
                     "selection_policy": "independent_pre_match_player_superiority"}
