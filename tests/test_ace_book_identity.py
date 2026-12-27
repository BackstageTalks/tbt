import unittest
from tbt.services.ace_market_price import ace_without_market_odds


class BookIdentity(unittest.TestCase):
    def test_sportsbook_and_dfs(self):
        quote = dict(market="aces", price_status="priced_projection", provider_id="propline",
                     captured_at="2026-12-26T09:00:00Z", odds=1.85, odds_contract_version="ace_df_real_api_v1")
        for book in ("BetRivers", "BETRIVERS US", "Bet Rivers"):
            self.assertFalse(ace_without_market_odds(dict(quote, odds_bookmaker=book)))
        for book in ("Betr", "Betr Picks", "betr-picks", "PrizePicks"):
            self.assertTrue(ace_without_market_odds(dict(quote, odds_bookmaker=book)))
