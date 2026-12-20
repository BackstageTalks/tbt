"""Owner-gated market blend for Match Winner probabilities. OFF by default.

Coefficients are frozen from ``scripts/blend_shadow_config.json`` (registered
2026-12-04, fitted on data through 2026-10-15) and are never refitted here.
Used only inside the selector for TOP and LOCKS (see ``blend_gate_view``).
Predictions, VALUE, the ledger and every shadow keep the champion's numbers.
"""
from __future__ import annotations

from copy import deepcopy
import math
import os

from .market_anchored_rank import _num

VERSION = "blinq-logit-blend-2026-12-04-v1"
W_MODEL, W_MARKET, INTERCEPT, EPS = 0.26, 1.01, -0.09, 1e-6
ENV = "TBT_MARKET_BLEND"


def enabled(env=None):
    return str((os.environ if env is None else env).get(ENV, "")).strip().lower() == "true"


def blend(model, market):
    """Probability of the model's pick, both inputs oriented to that pick."""
    def logit(p):
        p = min(1 - EPS, max(EPS, p))
        return math.log(p / (1 - p))
    return 1 / (1 + math.exp(-(W_MODEL * logit(model) + W_MARKET * logit(market) + INTERCEPT)))


def blend_gate_view(card, env=None):
    """(card, gate) for TOP and LOCKS. ``gate`` None removes the match from both.

    The blend can only make TOP and LOCKS stricter: the gate uses the lower of
    the champion and blended probabilities of the champion's own pick, so the
    issued card, its price and every existing invariant stay unchanged.
    The card gains ``blend_probability`` for ranking.
    """
    if not enabled(env):
        return card, card
    betting = card.get("betting") if isinstance(card.get("betting"), dict) else {}
    model, fair = _num(betting.get("model_probability")), _num(betting.get("fair_implied_probability"))
    if model is None or fair is None or not (0.5 <= model < 1 and 0 < fair < 1):
        return card, card                       # no usable price: champion only
    p = blend(model, fair)
    if p < 0.5:
        return card, None
    ranked = deepcopy(card)
    ranked["blend_probability"] = p
    if p >= model:
        return ranked, ranked
    gate = deepcopy(ranked)
    depth = _num(gate.get("data_depth"))
    depth = 1.0 if depth is None else depth
    shrunk = 0.5 + (p - 0.5) * depth
    side = "player1" if str((gate.get("player1") or {}).get("id")) == str(betting.get("selection_id")) else "player2"
    other = "player2" if side == "player1" else "player1"
    gate[side]["probability"], gate[other]["probability"] = p, 1 - p
    gate["confidence"] = gate["raw_model_confidence"] = p
    gate["probability"] = gate["blinq_probability"] = shrunk
    gate["betting"] = {**betting, "model_probability": p, "blinq_probability": shrunk}
    return ranked, gate
