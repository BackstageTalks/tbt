"""TT board accepts later picks and several bookmakers, and still rejects bad rows."""
from datetime import datetime, timezone

import pytest

from tbt.services.tt_board import validate

NOW = datetime(2026,12,22,12,tzinfo=timezone.utc)


def row(rank=1, **extra):
    return dict(players=["a","b"],rank=rank,side=1,price=1.6,probability=.65,score=None,
                start="2026-12-22T15:00:00Z",observed="2026-12-22T08:00:00Z",book="Niké SK",**extra)


def board(*items):
    return dict(day="2026-12-22",generated=NOW.isoformat(),items=list(items),history={})


def books(a, b, second="Fortuna SK"):
    return [{"book":"Niké SK","price":a},{"book":second,"price":b}]


def test_old_and_new_rows_are_accepted():
    b = board(row(),row(2,added=True,books=books(1.62,1.58)))
    assert validate(b,NOW)==b
    assert validate(board(*(row(i) for i in range(1,101))),NOW)


@pytest.mark.parametrize("bad",[
    dict(added=1),dict(books=[]),dict(books=books(1.62,1.62)),dict(books=books(1.6,1.6,"Niké SK")),
    dict(books=books(1.6,1.6,"X")),dict(books=[{"book":"Fortuna SK","price":1.6}]),
    dict(books=books(float("nan"),1.6)),dict(books=[{"book":"Niké SK","price":1.6,"url":"x"}])])
def test_bad_rows_are_rejected(bad):
    with pytest.raises(ValueError):
        validate(board(row(**bad)),NOW)


def test_daily_limit():
    with pytest.raises(ValueError):
        validate(board(*(row(i) for i in range(1,102))),NOW)


def test_lowest_price():
    low = {**row(),"price":1.40}
    assert validate(board(low),NOW)
    with pytest.raises(ValueError):
        validate(board({**low,"price":1.39}),NOW)


def test_league_of_a_pick():
    for league in ("Czech Liga Pro","TT Cup","Setka Cup"):
        assert validate(board(row(league=league)),NOW)
    for league in ("Unknown League","",None,1):
        with pytest.raises(ValueError):
            validate(board(row(league=league)),NOW)
