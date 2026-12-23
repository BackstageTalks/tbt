"""Flag-gated market-anchored Match Winner ordering. NEVER promotes a model.

Only ranks already-qualified TOP, PRIME and VALUE offers. The emergency TOP
fill is a separate, default-OFF product-policy experiment.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
import os
from typing import Any, Callable, Iterable

PARAMS_VERSION = "market_anchored_rank_v1_2026-11-21"
# Research-only ATP figures supplied with candidate ZIP; historical fit and
# point-in-time opener provenance NOT independently reproduced, WTA unverified.
CAL_SLOPE = 1.102
CAL_INTERCEPT = -0.009
W_MARKET = 0.8
CLIP_LO, CLIP_HI = 0.01, 0.99

MODE_MODEL = "model"
MODE_MARKET = "market_anchored"
ENV_RANK = "TBT_RANK_SOURCE"
ENV_FILL = "TBT_TOP_EMERGENCY_FILL"
ENV_TOP_SIDE = "TBT_TOP_REQUIRE_MARKET_SIDE"
ENV_TOP_MIN_PICKS = "TBT_TOP_MIN_PICKS"
# Supply fallback (owner-gated): only these SOFT rejections may be topped up.
EMERGENCY_SOFT_REASONS = frozenset({"probability_below_fixed_floor", "insufficient_surface_history"})
EMERGENCY_MIN_SURFACE_MATCHES = 3
TOP_MIN_PICKS_RANGE = (3, 10)
TOP_REJECT_REASON = "market_favours_opponent"
EMERGENCY_MIN_FAIR = 0.50
EMERGENCY_MIN_MODEL_NO_FAIR = 0.55
EMERGENCY_TIER = "emergency_fill"


def _num(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return out if math.isfinite(out) else None


def _logit(x: float) -> float:
    x = min(max(x, CLIP_LO), CLIP_HI)
    return math.log(x / (1.0 - x))


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1.0 + ez)


def _ts(value: Any) -> datetime | None:
    try:
        out = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except (TypeError, ValueError, OverflowError):
        return None
    if out.tzinfo is None:
        return None
    return out.astimezone(timezone.utc)


def rank_mode(env: dict[str, str] | None = None) -> str:
    """Default to the champion's unchanged model ordering."""
    raw = (os.environ if env is None else env).get(ENV_RANK, "")
    return MODE_MARKET if str(raw).strip().lower() == MODE_MARKET else MODE_MODEL


def emergency_fill_enabled(env: dict[str, str] | None = None) -> bool:
    raw = (os.environ if env is None else env).get(ENV_FILL, "")
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def top_min_picks(default: int, env: dict[str, str] | None = None) -> int:
    """Daily TOP minimum from TBT_TOP_MIN_PICKS in [3, 10]; else the champion default."""
    raw = str((os.environ if env is None else env).get(ENV_TOP_MIN_PICKS, "")).strip()
    try:
        value = int(raw)
    except ValueError:
        return int(default)
    lo, hi = TOP_MIN_PICKS_RANGE
    return value if lo <= value <= hi else int(default)


def emergency_pool_member(card: dict[str, Any], reasons: Iterable[str]) -> bool:
    """True when a card failed ONLY soft gates (model floor, thin surface history >= 3)."""
    reasons = set(reasons)
    if not reasons or not reasons <= EMERGENCY_SOFT_REASONS:
        return False
    if "insufficient_surface_history" in reasons:
        quality = card.get("quality") if isinstance(card.get("quality"), dict) else {}
        counts = []
        for side in ("player1", "player2"):
            block = quality.get(side) if isinstance(quality.get(side), dict) else {}
            counts.append(_num(block.get("surface_matches")))
        if any(n is None or n < EMERGENCY_MIN_SURFACE_MATCHES for n in counts):
            return False
    return True


def calibrated_market(fair: float) -> float:
    """Unverified ATP market-only research transform, never live model p."""
    return _sigmoid(CAL_SLOPE * _logit(fair) + CAL_INTERCEPT)


def valid_prestart_fair(card: dict[str, Any]) -> float | None:
    """Use market fair only when quote has independent pre-start capture time."""
    betting = card.get("betting") if isinstance(card.get("betting"), dict) else {}
    fair = _num(card.get("fair_implied_probability"))
    if fair is None:
        fair = _num(betting.get("fair_implied_probability"))
    if fair is None or not 0.0 < fair < 1.0:
        return None
    start = _ts(card.get("scheduled_at"))
    captured = _ts(betting.get("captured_at"))
    if start is None or captured is None or captured >= start:
        return None
    return fair


def compute_rank_probability(card: dict[str, Any]) -> tuple[float, str]:
    """(rank, source). Invalid market evidence gets pure model-p fallback."""
    model_p = _num(card.get("probability")) or 0.0
    fair = valid_prestart_fair(card)
    if fair is None or not 0.0 < model_p < 1.0:
        return model_p, "model_fallback"
    z = W_MARKET * _logit(calibrated_market(fair)) + (1.0 - W_MARKET) * _logit(model_p)
    return _sigmoid(z), "market_anchored"


def annotate_rank_probability(card: dict[str, Any]) -> dict[str, Any]:
    value, source = compute_rank_probability(card)
    card["rank_probability"] = value
    card["rank_source"] = source
    card["rank_params_version"] = PARAMS_VERSION
    return card


def rank_value(card: dict[str, Any]) -> float:
    """Use candidate score only when explicitly enabled and already annotated."""
    blended = _num(card.get("blend_probability"))
    if blended is not None:
        return blended
    if rank_mode() == MODE_MARKET:
        value = _num(card.get("rank_probability"))
        if value is not None:
            return value
    return _num(card.get("probability")) or 0.0


def emergency_eligible(card: dict[str, Any]) -> bool:
    """Independent TOP emergency-fill experiment (not approved for activation)."""
    model_p = _num(card.get("probability")) or 0.0
    fair = valid_prestart_fair(card)
    if fair is not None:
        return fair >= EMERGENCY_MIN_FAIR and model_p >= 0.5
    return model_p >= EMERGENCY_MIN_MODEL_NO_FAIR


def emergency_fill(
    selected: list[dict[str, Any]],
    pool: Iterable[dict[str, Any]],
    *,
    minimum: int,
    identity: Callable[[dict[str, Any]], str],
    rank_key: Callable[[dict[str, Any]], Any],
) -> list[dict[str, Any]]:
    """Optional TOP floor supplement; untouched when emergency flag is off."""
    out = list(selected)
    if not emergency_fill_enabled() or len(out) >= int(minimum):
        return out
    used = {identity(card) for card in out}
    for card in sorted((c for c in pool if emergency_eligible(c)),
                       key=rank_key, reverse=True):
        ident = identity(card)
        if not ident or ident in used:
            continue
        tagged = dict(card)
        tagged["selection_tier"] = EMERGENCY_TIER
        tagged["emergency_fill"] = True
        out.append(tagged)
        used.add(ident)
        if len(out) >= int(minimum):
            break
    return out

def top_require_market_side_enabled(env: dict[str, str] | None = None) -> bool:
    """Separate opt-in TOP market-side veto, default OFF."""
    raw = (os.environ if env is None else env).get(ENV_TOP_SIDE, "")
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


ENV_TOP_MAX_GAP = "TBT_TOP_MAX_MARKET_GAP"


def top_max_market_gap(env: dict[str, str] | None = None) -> float | None:
    """Optional cap on model-minus-fair probability for TOP, default OFF.

    25.11.2026 audit (149 settled TOP): gap >0.15 won 43 % vs 57 % below it.
    """
    raw = str((os.environ if env is None else env).get(ENV_TOP_MAX_GAP, "")).strip()
    try:
        value = float(raw.replace(",", "."))
    except ValueError:
        return None
    return value if 0.0 < value < 1.0 else None


def top_market_side_violation(card: dict[str, Any]) -> bool:
    """Veto only a TOP underdog supported by genuine pre-start fair.

    Missing/invalid quote cannot prove disagreement and never vetoes. This
    optional rule changes TOP eligibility; it is not part of rank ordering.
    """
    fair = valid_prestart_fair(card)
    if fair is None:
        return False
    if top_require_market_side_enabled() and fair < 0.5:
        return True
    if top_steam_violation(card, fair):
        return True
    gap = top_max_market_gap()
    if gap is not None:
        try:
            model = float(card.get("probability"))
        except (TypeError, ValueError):
            return False
        if model - fair > gap + 1e-12:
            return True
    return False


# 30.11.2026 "Istota" rule (shadow first). Market study, 790 ATP/WTA 2025-26:
# favourite 1.50-1.60 won 69 %, with opening->closing move toward it 74 %;
# above 1.60 only 57 %. All three keys are OFF by default (empty/0/false).
ENV_TOP_MAX_ODDS = "TBT_TOP_MAX_ODDS"
ENV_TOP_REQUIRE_STEAM = "TBT_TOP_REQUIRE_STEAM"
ENV_TOP_MIN_MARKET_GAP = "TBT_TOP_MIN_MARKET_GAP"
STEAM_MIN_DROP = 0.02  # decimal odds must shorten by >= 0.02 since opening


def _env_float(key: str, env: dict[str, str] | None = None) -> float | None:
    raw = str((os.environ if env is None else env).get(key, "")).strip()
    try:
        value = float(raw.replace(",", "."))
    except ValueError:
        return None
    return value if value > 0 else None


def selected_opening_odds(card: dict[str, Any]) -> tuple[float | None, float | None]:
    """(opening, current) decimal odds for the selected side, or Nones."""
    market = card.get("match_winner_market")
    current = _num(card.get("odds"))
    if not isinstance(market, dict) or current is None:
        return None, current
    best = None
    for side in (1, 2):
        now = _num(market.get(f"player{side}_odds"))
        if now is not None and (best is None or abs(now - current) < best[0]):
            best = (abs(now - current), side)
    if best is None or best[0] > 0.011:
        return None, current
    # Prefer the frozen ~24h-before quote (odds_t24); provider opening is fallback.
    opening = _num(market.get(f"player{best[1]}_t24_odds"))
    if opening is None:
        opening = _num(market.get(f"player{best[1]}_opening_odds"))
    return (opening if opening is not None and opening > 1.0 else None), current


def top_steam_violation(card: dict[str, Any], fair: float | None,
                        env: dict[str, str] | None = None) -> bool:
    """TOP-only veto for the 'Istota' rule; every key is opt-in."""
    max_odds = _env_float(ENV_TOP_MAX_ODDS, env)
    current = _num(card.get("odds"))
    if max_odds is not None and current is not None and current > max_odds + 1e-12:
        return True
    raw = str((os.environ if env is None else env).get(ENV_TOP_REQUIRE_STEAM, "")).strip().lower()
    if raw in {"1", "true", "yes", "on"}:
        opening, now = selected_opening_odds(card)
        # No opening quote = no evidence of a move: the strict rule vetoes.
        if opening is None or now is None or opening - now < STEAM_MIN_DROP - 1e-12:
            return True
    min_gap = _env_float(ENV_TOP_MIN_MARKET_GAP, env)
    if min_gap is not None:
        model = _num(card.get("probability"))
        if fair is None or model is None or model - fair < min_gap - 1e-12:
            return True
    return False
