"""Default-off TOP blend ranking and separate immutable late-price budget."""
from datetime import datetime
import os

from .winner_wave import identity, number, model_for
from .match_winner_quote import aware_time

ENV = "TBT_TOP_BLEND_SELECT"
ADDED_TOP_LIMIT = 5
POLICY = "top_blend_no_model_floor_v1"


def enabled():
    return os.getenv(ENV, "").strip().lower() == "true"


def late_context(prior_feed, ledger, day, *, morning):
    """Only proven first-price arrivals can claim additional TOP slots."""
    occupied, added, morning_ids = set(), set(), set()
    for row in ledger or []:
        event = str(row.get("event_id") or "")
        for pub in row.get("market_publications") or []:
            if (pub.get("market") == "match_winner" and pub.get("betting_day") == day
                    and pub.get("issued_at") and pub.get("publication_status") == "published"):
                occupied.add(event)
                if pub.get("section") == "top_daily":
                    (added if pub.get("added") is True else morning_ids).add(event)
    if morning and not occupied:
        return None
    prior = {}
    for row in (prior_feed or {}).get("upcoming") or []:
        wave = row.get("winner_wave") or {}
        key = str(row.get("event_id") or "")
        seen = aware_time(wave.get("first_seen_at"))
        if key and wave and wave.get("issued_odds") is None and seen is not None:
            evidence = (frozenset(identity(row)), str(row.get("winner_id") or ""),
                        number(wave.get("model_probability")), seen, row.get("scheduled_at"))
            if key in prior:
                prior[key] = None  # duplicate observation cannot prove identity
            else:
                prior[key] = evidence
    return {"remaining": max(0, ADDED_TOP_LIMIT-len(added)), "occupied": occupied,
            "prior": prior, "morning_count": len(morning_ids)}


def late_eligible(card, context):
    event = str(card.get("event_id") or "")
    old = context["prior"].get(event)
    if not old or event in context["occupied"]:
        return False
    bet = card.get("betting") or {}
    captured = aware_time(bet.get("captured_at"))
    ids, winner, model, observed, schedule = old
    return bool(bet.get("provider_id") == 5 and captured and captured > observed
                and ids == frozenset(identity(card)) and winner == str(card.get("winner_id"))
                and model == model_for(card) and schedule == card.get("scheduled_at"))


def ranked(cards, *, limit, late=None):
    seen = set()
    selected = []
    if late is not None:
        limit = min(late["remaining"], ADDED_TOP_LIMIT)
    for row in sorted(cards, key=lambda x: (-float(x["blend_probability"]), str(x["event_id"]))):
        event = str(row["event_id"])
        if not event or event in seen or (limit is not None and len(selected) >= limit):
            continue
        if late is not None and not late_eligible(row, late):
            continue
        selected.append({**row, "selection_tier": "blend_ranked", "added": late is not None})
        seen.add(event)
    return selected
