"""Private, prospective VALUE comparison. Never feed rows back to publication."""
from copy import deepcopy
import json
import os

from .market_selection import _belongs_to_public_offer_day, select_market_sections
from .offer_shadow import _ts, _num, category, _digest


def capture(history, predictions, live, *, now, day, diagnostics=None):
    info = diagnostics if diagnostics is not None else {}
    info.update(status="invalid_clock", eligible=0, duplicate=0, rejected=0, recorded=0)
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
    info["status"] = "no_prematch_slate"
    if not slate:
        return None
    shadow = select_market_sections(slate, public_offer_day=day, _shadow_2266=True)
    info["eligible"] = len(shadow["value_picks"])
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
            if (variant, event) in seen:
                if variant == "shadow_2266":
                    info["duplicate"] += 1
                continue
            if (not event or not all(players)
                    or players[0] == players[1] or selected not in players
                    or not start or not quote or not quote <= now < start
                    or not _belongs_to_public_offer_day(card, day)
                    or odds is None or odds <= 1 or prob is None or not 0 < prob < 1 or edge is None):
                if variant == "shadow_2266":
                    info["rejected"] += 1
                continue
            if variant == "shadow_2266":
                info["recorded"] += 1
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
    info["status"] = ("recorded" if info["recorded"] else
                      "evidence_rejected" if info["rejected"] else
                      "already_recorded" if info["duplicate"] else "no_eligible_value")
    if not rows:
        return None
    batch = dict(schema=1, public_offer_day=day, captured_at=now.isoformat(), rows=rows,
                 live_sr=os.getenv("TBT_VALUE_SERVE_RETURN", "").strip().lower() in {"1","true","on","yes"},
                 levels=os.getenv("TBT_VALUE_LEVELS", ""), sr_min=os.getenv("TBT_VALUE_SERVE_RETURN_MIN", "0.06"))
    json.dumps(batch, allow_nan=False)
    batch["sha256"] = _digest(batch)
    return batch
