from copy import deepcopy
from tbt.services.market_selection import winner_input_audit, _belongs_to_public_offer_day


def test_new_year_slate_conservation():
    day = "2027-01-01"
    rows = [None, {"prediction_family": "doubles"}, {"scheduled_at": "2027-01-01T10:00"},
            {"scheduled_at": "2026-12-31T22:59Z"}, {"start_at": "2026-12-31T23:00Z"},
            {"start_at": "2027-01-01T04:59Z"}, {"date": "2027-01-01T05:00Z"},
            {"scheduled_at": "2027-01-01T22:59Z", "betting": {"market": "match_winner", "odds": 1.65}},
            {"scheduled_at": "2027-01-01T23:00Z"}, {"scheduled_at": "2027-01-02T04:59Z"},
            {"scheduled_at": "2027-01-02T05:00Z"}]
    original = deepcopy(rows)
    counts = winner_input_audit(rows, day)
    assert counts == dict(invalid_row=1, doubles=1, invalid_start=1, other_date=2,
                          before_open=2, eligible_with_odds=1, eligible_without_odds=3)
    assert sum(counts.values()) == len(rows)
    assert [i for i, row in enumerate(rows) if row and _belongs_to_public_offer_day(row, day)] == [6, 7, 8, 9]
    assert winner_input_audit(rows, None)["eligible_without_odds"] == 8
    assert rows == original
