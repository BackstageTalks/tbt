"""Winner prices of a whole day from one provider call instead of one call a match.

Measured on 12 to 28 December 2026: 64 of 64 primary prices equalled the daily board captured within half an
hour, and 9,310 single requests for matches or markets missing from it brought one more match. The board is
handed over as the payload cache of the ordinary enrichment, so every check of a price stays the same.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from ..errors import ProviderError
from ..providers.rapidapi import RequestBudgetExceeded

TZ = ZoneInfo("Europe/Bratislava")
WINDOW = timedelta(hours=36)    # the betting day and the night after it


def full_market_payloads(rows: list[dict], payloads: dict, from_board: set) -> dict:
    """Payloads that already answer the set, game and ace markets.

    The board holds winners only. ATP and WTA matches can have more, so they keep their single request.
    """
    from .top_policy import competition_group
    main = {str(row.get("event_id") or "") for row in rows if competition_group(row) in {"ATP", "WTA"}}
    return {event: payload for event, payload in payloads.items() if event not in from_board or event not in main}


def _start(row):
    try:
        when = datetime.fromisoformat(str(row.get("scheduled_at") or row.get("date")).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return when.replace(tzinfo=timezone.utc) if when.tzinfo is None else when.astimezone(timezone.utc)


def prefetch(provider: Any, rows: list[dict], *, now: datetime, payloads: dict, captured: dict,
             clock=lambda: datetime.now(timezone.utc)) -> dict:
    """Fill payloads and captured for upcoming matches. What stays open is asked one by one as before.

    A match counts as unpriced only when the boards of all its dates arrived and priced other matches of ours.
    """
    upcoming = {}
    for row in rows:
        event, when = str(row.get("event_id") or "").strip(), _start(row)
        if event and event not in payloads and when is not None and now < when <= now + WINDOW:
            upcoming[event] = {when.date(), when.astimezone(TZ).date()}
    report = dict(matches=len(upcoming), boards=0, boards_failed=0, priced=0, unpriced=0, left_to_single_calls=0)
    usable = set()
    for day in sorted(set().union(*upcoming.values())) if upcoming else ():
        try:
            board = provider.events_with_odds_for_status_day(day)
        except RequestBudgetExceeded:
            break
        except ProviderError:
            report["boards_failed"] += 1
            continue
        at = clock()
        closed = isinstance(board, dict) and any(board.get(flag, False) is not False for flag in ("suspended", "isLive"))
        markets = board.get("odds") if isinstance(board, dict) and not closed else None
        found = 0
        for event in upcoming if isinstance(markets, dict) else ():
            market = markets.get(event)
            if event not in payloads and isinstance(market, dict) and str(market.get("marketId")) == "1":
                payloads[event], captured[event] = {"eventId": event, "markets": [market]}, at
                found += 1
        if found:
            usable.add(day)
            report["boards"] += 1
            report["priced"] += found
        else:
            report["boards_failed"] += 1
    for event, days in upcoming.items():
        if event in payloads:
            continue
        if days <= usable:
            payloads[event], captured[event] = {"eventId": event, "markets": []}, clock()
            report["unpriced"] += 1
        else:
            report["left_to_single_calls"] += 1
    return report
