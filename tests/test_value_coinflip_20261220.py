"""Owner 2026-12-20: VALUE only for coin flips, at most 3 a day. Owner 2026-12-22: odds gap at most 5 %."""
from tbt.services import market_selection as ms


def test_value_rule_constants():
    assert ms.VALUE_MAX_ODDS_DIFFERENCE == 0.05 and ms.VALUE_LIMIT == 3
    assert ms.VALUE_MIN_PROBABILITY >= 0.60


def test_gap_boundary():
    def row(o1, o2):
        return {"match_winner_market": {"player1_odds": o1, "player2_odds": o2}}
    assert ms._is_close_odds_value(row(1.85, 1.85))
    assert ms._is_close_odds_value(row(1.83, 1.88))       # 2.7 %
    assert ms._is_close_odds_value(row(1.82, 1.91))       # 4.8 %, allowed since 2026-12-22
    assert not ms._is_close_odds_value(row(1.80, 1.90))   # 5.4 %
    assert not ms._is_close_odds_value(row(1.80, 2.00))
