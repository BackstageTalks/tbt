"""Owner-gated market blend for Match Winner probabilities. OFF by default.

Coefficients are frozen from ``scripts/blend_shadow_config.json`` (registered
2026-12-04, fitted on data through 2026-10-15) and are never refitted here.
Only rows with a complete two-way pre-start quote are touched. The champion
model itself is not changed and its own output is kept in ``market_blend``.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import math
import os

from .market_anchored_rank import _num, _ts
from .market_selection import attach_match_winner_market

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


def _inputs(row, now):
    """(pick side, model p, market p) or None when evidence is incomplete."""
    market, betting = row.get("match_winner_market"), row.get("betting")
    start = _ts(row.get("scheduled_at"))
    if (not isinstance(market, dict) or not isinstance(betting, dict)
            or betting.get("market") != "match_winner" or start is None or start <= now):
        return None
    captured = _ts(market.get("captured_at"))
    if captured is None or captured > now:
        return None
    ids = [str((row.get(side) or {}).get("id") or "") for side in ("player1", "player2")]
    winner = str(row.get("winner_id") or "")
    if not all(ids) or ids[0] == ids[1] or winner not in ids:
        return None
    if str(betting.get("selection_id") or "") != winner:
        return None
    fair = [_num(market.get(f"player{i}_implied_probability")) for i in (1, 2)]
    odds = [_num(market.get(f"player{i}_odds")) for i in (1, 2)]
    if (None in fair or None in odds or min(odds) <= 1 or not all(0 < p < 1 for p in fair)
            or abs(sum(fair) - 1) > 1e-4):
        return None
    pick = ids.index(winner)
    model = _num((row.get(f"player{pick + 1}") or {}).get("probability"))
    return (pick, model, fair[pick]) if model is not None and 0.5 <= model < 1 else None


def apply_market_blend(predictions, ledger, *, now=None):
    """Return (rows, aggregate report). Inputs are never mutated."""
    now = now or datetime.now(timezone.utc)
    issued = {str(r.get("event_id")): str(r.get("winner_id") or "")
              for r in ledger or [] if isinstance(r, dict) and r.get("issued_at")}
    report = {"version": VERSION, "rows": len(predictions), "blended": 0, "side_changed": 0,
              "issued_side_kept": 0, "model_only": 0}
    out = []
    for source in predictions:
        found = _inputs(source, now)
        if found is None:
            report["model_only"] += 1
            out.append(source)
            continue
        pick, model, fair = found
        p = blend(model, fair)
        if p < 0.5:
            pick, p = 1 - pick, 1 - p
        row = deepcopy(source)
        original = str(row["winner_id"])
        winner = str(row[f"player{pick + 1}"]["id"])
        row["market_blend"] = {"version": VERSION, "model_winner_id": original,
                               "model_probability": model, "market_probability": fair,
                               "blended_winner_id": winner, "blended_probability": p}
        if issued.get(str(row.get("event_id"))) not in (None, "", winner):
            # The public prediction is immutable. Do not contradict it and do
            # not issue a new priced tip that the blend no longer supports.
            row.pop("betting", None)
            row.pop("match_winner_market", None)
            report["issued_side_kept"] += 1
            out.append(row)
            continue
        report["blended"] += 1
        report["side_changed"] += winner != original
        row[f"player{pick + 1}"]["probability"] = p
        row[f"player{2 - pick}"]["probability"] = 1 - p
        row["winner_id"] = row[f"player{pick + 1}"]["id"]
        row["confidence"] = row["raw_model_confidence"] = p
        market = row["match_winner_market"]
        row = attach_match_winner_market(
            row, market, captured_at=_ts(market["captured_at"]),
            provider_id=int(market.get("provider_id") or 1), betting_day=market.get("betting_day"))
        # Keep the usual history-depth shrink of the public value: the TOP
        # consistency gate (top_policy) requires public = 0.5 + (raw - 0.5) * depth.
        row["blinq_probability"] = row["betting"]["blinq_probability"]
        out.append(row)
    return out, report
