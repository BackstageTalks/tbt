"""Owner rule of 28 December 2026: only the surest aces and most aces of a day. Both settings are off by default.

Applied right before publication, so prices, projections and the 60 % floor stay as they are. Every candidate
keeps being recorded privately by offer_shadow, also those that are not published.
"""
import os

from .publication import (PUBLICATION_CUTOFF_MINUTES, _immutable_issued_betting_day, _market_row_before_cutoff,
                          _row_betting_day, daily_telegram_offer_locked, intraday_append_settings)

LIMIT = "TBT_ACES_DAILY_LIMIT"       # picks a betting day in each of the two markets, 0 = no limit
MIN_GAP = "TBT_MOST_ACES_MIN_GAP"    # aces between the two players, 0 = as before
MARKETS = ("aces", "most_aces")


def _setting(name, env):
    try:
        value = float((os.environ if env is None else env).get(name) or 0)
    except (TypeError, ValueError):
        return 0.0
    return value if 0 < value < 100 else 0.0


def _published(ledger, market, day):
    """Matches of the day that already have a public pick in this market."""
    return {str(row.get("event_id")) for row in ledger or [] if isinstance(row, dict)
            for item in row.get("market_publications") or []
            if isinstance(item, dict) and item.get("market") == market and item.get("issued_at")
            and item.get("publication_status") == "published"
            and (_immutable_issued_betting_day(item, timezone_name="Europe/Bratislava", start_hour=6)
                 or _row_betting_day(row)) == day}


def _order(row):
    def number(key):
        value = row.get(key)
        return float(value) if type(value) in (int, float) else 0.0
    return -number("projection_confidence"), -number("projection_gap"), str(row.get("event_id"))


def cutoff_minutes(ledger, now):
    """The start limit that publication will use for a new pick: larger once the morning offer is out."""
    return intraday_append_settings()[1] if daily_telegram_offer_locked(ledger or [], now=now) else PUBLICATION_CUTOFF_MINUTES


def apply(rows, market, ledger, day, now, env=None):
    """(rows to publish in their order, counts). Rows of other markets and other days are not touched."""
    limit, gap = int(_setting(LIMIT, env)), _setting(MIN_GAP, env) if market == "most_aces" else 0.0
    mine = [row for row in rows if row.get("market") == market and _row_betting_day(row) == day]
    if not (limit or gap) or not mine:
        return list(rows), {"candidates": len(mine), "published_before": 0, "kept": len(mine)}
    # A match issued earlier today stays: publication never replaces or drops it.
    issued = _published(ledger, market, day)
    # A match too close to its start would be left out later and must not take a place.
    cutoff = cutoff_minutes(ledger, now)
    fresh = sorted((row for row in mine if str(row.get("event_id")) not in issued
                    and _market_row_before_cutoff(row, now, cutoff)
                    and (not gap or float(row.get("projection_gap") or 0) >= gap)), key=_order)
    if limit:
        fresh = fresh[:max(0, limit - len(issued))]
    keep = {id(row) for row in fresh} | {id(row) for row in mine if str(row.get("event_id")) in issued}
    kept = [row for row in rows if id(row) in keep or not any(row is own for own in mine)]
    return kept, {"candidates": len(mine), "published_before": len(issued), "kept": len(keep)}
