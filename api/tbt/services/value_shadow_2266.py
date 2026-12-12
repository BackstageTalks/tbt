"""Private, prospective VALUE comparison. Never feed rows back to publication."""
from copy import deepcopy
import json
import math
import os

from .market_selection import _belongs_to_public_offer_day, select_market_sections
from .offer_shadow import _ts, _num, category, _digest


def calibrated_copy(row):
    """Fixed pre-13 September Platt transform, evaluated only on live VALUE."""
    p = row["probability"]
    z = 1.0287202144971186 * math.log(p / (1 - p)) - 0.09253905718209153
    q = 1 / (1 + math.exp(-z))
    # Keep betting as original immutable evidence for price comparisons.
    return dict(deepcopy(row), variant="calibrated", calibration="platt_20260912_v1",
                original_probability=p, original_edge=row["edge"], probability=q,
                edge=row["edge"] + q - p, positive_ev=q * row["odds"] > 1)


def capture(history, predictions, live, *, now, day):
    if not day or not _ts(now):
        return None
    seen = set()
    for snapshot in history["snapshots"]:
        prior = snapshot.get("shadow_2266")
        if prior:
            if prior["sha256"] != _digest(prior):
                raise ValueError("unverified prior shadow")
            seen.update((r["variant"], r["event_id"]) for r in prior["rows"])
    slate = []
    for source in predictions:
        start = _ts(source.get("scheduled_at"))
        if start and start > now and _belongs_to_public_offer_day(source, day):
            slate.append(deepcopy(source))
    if not slate:
        return None
    shadow = select_market_sections(slate, public_offer_day=day, _shadow_2266=True)
    rows = []
    for variant, picks in (("live", live), ("shadow_2266", shadow["value_picks"])):
        for card in picks:
            b = card.get("betting") or {}
            event = str(card.get("event_id") or "")
            selected = str(b.get("selection_id") or "")
            players = [str((card.get(k) or {}).get("id") or "") for k in ("player1", "player2")]
            quote = _ts(b.get("captured_at"))
            start = _ts(card.get("scheduled_at"))
            odds, prob, edge = [_num(b.get(k)) for k in ("odds", "model_probability", "edge")]
            if (not event or (variant, event) in seen or not all(players)
                    or players[0] == players[1] or selected not in players
                    or not start or not quote or not quote <= now < start
                    or not _belongs_to_public_offer_day(card, day)
                    or odds is None or odds <= 1 or prob is None or not 0 < prob < 1 or edge is None):
                continue
            seen.add((variant, event))
            rows.append(dict(variant=variant, event_id=event, match_id=card.get("id"),
                             player_ids=players, selection_id=selected, scheduled_at=start.isoformat(),
                             odds=odds, probability=prob, edge=edge, competition=category(card),
                             serve_return_edge=card.get("serve_return_edge"), tour=card.get("tour"),
                             model_version=card.get("model_version"), created_at=card.get("created_at"),
                             quote_at=quote.isoformat(), provider_id=b.get("provider_id"),
                             betting=deepcopy(b), market=deepcopy(card.get("match_winner_market")),
                             depth=card.get("data_depth"), quality=deepcopy(card.get("quality")),
                             blinq_probability=card.get("blinq_probability")))
            if variant == "live" and ("calibrated", event) not in seen:
                rows.append(calibrated_copy(rows[-1]))
                seen.add(("calibrated", event))
    if not rows:
        return None
    batch = dict(schema=1, public_offer_day=day, captured_at=now.isoformat(), rows=rows,
                 live_sr=os.getenv("TBT_VALUE_SERVE_RETURN", "").strip().lower() in {"1","true","on","yes"},
                 levels=os.getenv("TBT_VALUE_LEVELS", ""), sr_min=os.getenv("TBT_VALUE_SERVE_RETURN_MIN", "0.06"))
    json.dumps(batch, allow_nan=False)
    batch["sha256"] = _digest(batch)
    return batch
