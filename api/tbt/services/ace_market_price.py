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
