"""Optional priced LOCKS receipt and sport-specific opt-in, not model selections."""
import copy
import pytest
from tbt.services import tt_board, handball_board
from test_tt_winners import row, board, NOW

BOOK = {"book":"Niké SK","price":1.4}
QUOTE = dict(BOOK, observed="2026-12-23T08:59:00Z")

def test_valid_receipt_survives_board_and_results():
    r=row(books=[BOOK],yield_quote=QUOTE,score=[1,3])
    original=board([r])
    assert tt_board.validate(copy.deepcopy(original),NOW)==original
    assert tt_board.results_view(original,NOW,None)["winners"][0]["yield_quote"]==QUOTE
    assert tt_board.validate(board([row(books=[BOOK])]),NOW)

@pytest.mark.parametrize("quote", [
    None, dict(QUOTE,price=1.5), dict(QUOTE,observed=row()["start"]),
    dict(QUOTE,observed="2026-12-23T08:49:59Z"),dict(QUOTE,observed="2026-12-23T08:59:00"),
    dict(QUOTE,book="Tipsport"),dict(QUOTE,source="https://example.invalid"),dict(QUOTE,price=float("nan")),
])
def test_bad_receipt_fails_closed(quote):
    with pytest.raises(ValueError):
        tt_board.validate(board([row(books=[BOOK],yield_quote=quote)]),NOW)

def test_first_price_after_issue_counts_until_kickoff():
    r=row(books=[BOOK],yield_quote=dict(QUOTE,observed="2026-12-23T09:00:01Z"),score=[1,3])
    assert r["observed"]<"2026-12-23T09:00:01"<r["start"]
    assert tt_board.validate(board([r]),NOW)

def test_separate_admin_switch_validation():
    for enable in (True,False):
        tt_board.validate_cards({"tabs":{},"verified_yield":enable})
        handball_board.validate_cards({"verified_yield":enable})
    for value in (1,"true",None):
        with pytest.raises(ValueError):
            tt_board.validate_cards({"tabs":{},"verified_yield":value})
        with pytest.raises(ValueError):
            handball_board.validate_cards({"verified_yield":value})

def test_quote_must_be_observed_by_board_generation():
    # The upload arrives an hour later. Compare instants even across UTC offsets.
    generated = "2026-12-23T11:00:00Z"
    exact = row(books=[BOOK],yield_quote=dict(QUOTE,observed="2026-12-23T12:00:00+01:00"))
    assert tt_board.validate(board([exact],generated=generated),NOW)
    future = row(books=[BOOK],yield_quote=dict(QUOTE,observed="2026-12-23T11:00:00.000001Z"))
    with pytest.raises(ValueError,match="winner"):
        tt_board.validate(board([future],generated=generated),NOW)

def test_quote_at_kickoff_is_invalid_even_on_a_later_board():
    kickoff = "2026-12-23T10:00:00Z"
    r = row(start=kickoff,books=[BOOK],yield_quote=dict(QUOTE,observed=kickoff))
    with pytest.raises(ValueError,match="winner"):
        tt_board.validate(board([r]),NOW)
