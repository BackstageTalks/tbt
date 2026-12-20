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
    """(card, gate) for TOP and LOCKS. Owner 2026-12-20: keep 3-5 TOP a day.

    The blend never removes or adds a pick and never changes a gate: it only
    orders the already eligible TOP and LOCKS candidates via
    ``blend_probability``. The issued card keeps the champion's numbers.
    """
    if not enabled(env):
        return card, card
    betting = card.get("betting") if isinstance(card.get("betting"), dict) else {}
    model, fair = _num(betting.get("model_probability")), _num(betting.get("fair_implied_probability"))
    if model is None or fair is None or not (0.5 <= model < 1 and 0 < fair < 1):
        return card, card
    ranked = deepcopy(card)
    ranked["blend_probability"] = blend(model, fair)
    return ranked, card
