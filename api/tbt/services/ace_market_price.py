"""Which settled ace picks carry a price somebody could really bet at.

BlinQ's own ace prices (the 1.50-1.70 confidence band for More aces, the hashed
1.60-1.80 price for player totals) and DFS pick'em multipliers are not bookmaker
odds. Such picks count in the hit rate, never in average odds, units or ROI.
Mirrors aceWithoutMarketOdds in web/app.js.
"""
from __future__ import annotations

from typing import Any, Mapping

from .projection_odds import _is_dfs_book

ACE_MARKETS = ("aces", "most_aces")


def ace_without_market_odds(publication: Mapping[str, Any]) -> bool:
    market = str(publication.get("market") or "").strip().lower()
    if market not in ACE_MARKETS:
        return False
    if (publication.get("price_status") != "priced_projection" or not publication.get("captured_at")
            or not publication.get("provider_id") or _is_dfs_book(publication.get("odds_bookmaker"))):
        return True
    if market == "most_aces":
        return publication.get("odds_source") == "blinq_statistical"
    # 2.00 is the known upstream placeholder of the ace feed.
    return (publication.get("odds_contract_version") != "ace_df_real_api_v1"
            or (publication.get("odds") in (2, "2", "2.0", "2.00")
                and publication.get("odds_source") != "fortuna_sk"))


def _unpriced(row: Any) -> bool:
    return isinstance(row, Mapping) and ace_without_market_odds(row)


def priced_candidates(rows, issued_event_ids=()):
    """Owner rule of 2 January 2027: aces are offered only at a real price.

    A match already issued today keeps its row, because publication never drops one.
    """
    return [row for row in rows or [] if not _unpriced(row) or str(row.get("event_id")) in issued_event_ids]


def offer_with_real_ace_prices(feed: dict) -> dict:
    """Current offer without unpriced ace picks; results and the ledger are not touched."""
    rows = feed.get("ace_picks") if isinstance(feed, dict) else None
    if not isinstance(rows, list) or not any(_unpriced(row) for row in rows):
        return feed
    return {**feed, "ace_picks": [row for row in rows if not _unpriced(row)]}
