"""A notice names only a match the member can open, once, also when it stands in more cards."""
from datetime import timedelta

import pytest

from test_handball_board import NOW as HB_NOW, board, row as hb_row, ui as hb_ui
from test_tt_push import NOW, Table, device, row
from tbt.services import handball_board, tt_board, tt_push


def notices(offer, now, sees, sport, table=None):
    sent, consented = [], (now - timedelta(days=1)).isoformat()
    tt_push.drain(table or Table(), offer, now=now, recipients=lambda: [dict(device(partition=sport), updated_at=consented)],
                  recheck=lambda d: {"endpoint": "x"}, send=lambda token, body, ttl: sent.append(body["body"]),
                  clock=lambda: now, sport=sport, sees=sees)
    return sent


@pytest.mark.parametrize("rule,count", [("all", 2), (1, 1), (0, 0), ("locked", 0), ("hidden", 0)])
def test_tt_limit(rule, count):
    ui = {"dashboard": {"tt_hub": {"tabs": {"daily": {"plans": {"pro": rule}}}}}}
    offer = {"day": "2026-12-22", "items": [row("Prvý", added=True, rank=1), row("Druhý", added=True, rank=2)]}
    sent = notices(offer, NOW, lambda d, r: tt_board.sees(ui, "pro", r), "tt")
    assert len(sent) == count == len(tt_board.limited(offer, tt_board.card_rule(ui, "daily", "pro"))["items"])
    assert not any("Druhý" in text for text in sent) or rule == "all"


def handball(cards, table=None, **hub):
    b = board()
    b["cards"] = {card: {"2027-02-10": rows} for card, rows in cards.items()}
    ui = hb_ui(enabled=True, **hub)
    return notices(handball_board.added_board(b, HB_NOW), HB_NOW, lambda d, r: handball_board.sees(ui, "pro", r), "hb", table)


def test_handball_locked_row_is_not_named():
    rows = [hb_row(added=True), hb_row(2, players=["Kolding", "Aalborg"], added=True)]
    assert len(handball({"winner": rows})) == 2
    assert handball({"winner": rows}, tabs={"winner": {"plans": {"pro": 1}}}) == ["18:00 · THW Kiel – SC Magdeburg"]
    assert handball({"winner": rows}, access={"pro": False}) == []


def test_handball_match_in_two_cards():
    first, second = hb_row(), hb_row(line=57.5, added=True)
    assert len(handball({"winner": [first], "goals": [second]})) == 1  # added only in the second card
    table = Table()
    both = {"winner": [hb_row(added=True)], "goals": [second]}
    assert len(handball(both, table)) == 1 and handball(both, table) == []
    # Locked in one card, open in the other: still announced. Added only where it is locked: not.
    assert len(handball(both, tabs={"winner": {"plans": {"pro": "locked"}}})) == 1
    assert handball({"winner": [first], "goals": [second]}, tabs={"goals": {"plans": {"pro": "locked"}}}) == []
