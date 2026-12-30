"""Handball page: off until Admin turns it on, access per level, board format and notices."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from tbt.services import handball_board as hb, tt_push
from tbt.services.push_notifications import PUSH_CHANNELS

NOW = datetime(2027, 2, 10, 12, tzinfo=timezone.utc)


def row(rank=1, hours=5, **extra):
    return dict(start=(NOW + timedelta(hours=hours)).isoformat(), league="de-hbl", players=["THW Kiel", "SC Magdeburg"],
                side=0, probability=.74, price=1.4, rank=rank, observed=(NOW - timedelta(hours=2)).isoformat(), score=None) | extra


def board():
    old = dict(row(hours=-19), observed=(NOW - timedelta(hours=30)).isoformat(), score=[30, 30])
    return dict(day="2027-02-10", generated=NOW.isoformat(), cards={
        "winner": {"2027-02-10": [row(), row(2, players=["Kolding", "Aalborg"], league="dk-herreligaen", side=1, price=None)],
                   "2027-02-09": [old]},
        "goals": {"2027-02-10": [row(line=57.5, side=1)]}})


def ui(**hub):
    return {"dashboard": {"handball_hub": hub}}


def test_off_by_default_and_visible_to_the_admin():
    for config in (None, ui(), ui(enabled=False)):
        assert [hb.card_rule(config, "winner", p) for p in ("goat", "expired", "admin")] == ["hidden", "hidden", "all"]
    assert hb.card_rule(ui(enabled=True), "winner", "rookie") == "all"


def test_access_of_each_level():
    config = ui(enabled=True, access={"rookie": False}, tabs={"winner": {"plans": {"pro": 1, "elite": "hidden"}}, "goals": {"enabled": False}})
    hb.validate_cards(config["dashboard"]["handball_hub"])
    assert [hb.card_rule(config, "winner", p) for p in ("expired", "rookie", "pro", "elite", "goat")] == ["locked", "locked", 1, "hidden", "all"]
    assert hb.card_rule(config, "goals", "admin") == "hidden"


@pytest.mark.parametrize("hub", [[], {"enabled": 1}, {"x": 1}, {"tabs": {"sets": {}}}, {"tabs": {"results": {"plans": {"pro": 3}}}},
    {"tabs": {"winner": {"plans": {"pro": True}}}}, {"tabs": {"winner": {"label": "x" * 25}}}, {"access": {"gold": True}},
    {"history": {"pro": "5d"}}, {"fourth_card": 1}, {"kpi_captions": [True]}, {"kpi_cards": [{"metric": "roi", "period": "5"}] * 4}])
def test_invalid_settings(hub):
    with pytest.raises(ValueError):
        hb.validate_cards(hub)


def test_offer_reveals_only_the_number_of_locked_rows():
    view = hb.offer_view(hb.validate(board(), NOW), {"winner": 1, "daily": "all", "goals": "locked"}, NOW)
    assert [len(view["cards"][c]["items"]) for c in ("winner", "goals")] == [1, 0]
    assert [view["cards"][c]["locked"] for c in ("winner", "goals")] == [1, 1]
    assert view["total"] == 2 and "daily" not in view["cards"]  # each match once, unpublished card absent
    assert hb.offer_view(board(), dict.fromkeys(hb.PICKS, "hidden"), NOW)["cards"] == {}
    assert hb.offer_view(None, dict.fromkeys(hb.PICKS, "all"), NOW)["total"] == 0
    assert hb.offer_view(board(), dict.fromkeys(hb.PICKS, "all"), NOW + timedelta(days=1))["cards"]["winner"]["items"] == []


def test_results_keep_open_picks_from_limited_levels():
    rules = {"winner": 1, "daily": "all", "goals": "all"}
    view = hb.results_view(board(), rules, NOW, None)
    assert [r["score"] for r in view["cards"]["winner"]] == [[30, 30]] and len(view["cards"]["goals"]) == 1
    assert hb.results_view(board(), rules, NOW, 24)["cards"]["winner"] == []
    config = ui(history={"pro": "24h"})
    assert [hb.history_hours(config, p, 72) for p in ("pro", "elite", "admin")] == [24, 72, 72]


def test_optional_bookmaker():
    for book in ("Niké SK", "Fortuna SK", "Tipsport"):
        good = board()
        good["cards"]["winner"]["2027-02-10"][0]["book"] = book
        assert hb.offer_view(hb.validate(good, NOW), dict.fromkeys(hb.PICKS, "all"), NOW)["cards"]["winner"]["items"][0]["book"] == book


@pytest.mark.parametrize("change", [
    {"book": "Niké"}, {"book": None}, {"book": "Niké SK", "price": None}, {"rank": 2}, {"side": 2}, {"side": True}, {"price": 1}, {"probability": 1.2}, {"probability": float("nan")}, {"league": "HBL!"}, {"players": ["Kiel"]},
    {"score": [30]}, {"score": [30.5, 20]}, {"observed": (NOW + timedelta(hours=1)).isoformat()}, {"start": NOW.isoformat().replace("+00:00", "")}, {"line": 57.5}, {"tip": 1}])
def test_invalid_row(change):
    bad = board()
    bad["cards"]["winner"]["2027-02-10"][0].update(change)
    with pytest.raises(ValueError):
        hb.validate(bad, NOW)


def test_invalid_board():
    good = board()
    whole = deepcopy(good)
    whole["cards"]["goals"]["2027-02-10"][0]["line"] = 57
    unpriced = deepcopy(good)
    unpriced["cards"]["goals"]["2027-02-10"][0]["price"] = None
    for bad in (whole, unpriced, {**good, "day": "2027-02-09"}, {**good, "cards": {"sets": {}}}, {**good, "x": 1},
                {**good, "generated": (NOW + timedelta(hours=1)).isoformat()}):
        with pytest.raises(ValueError):
            hb.validate(bad, NOW)


def test_notice_is_separate_from_tt():
    b = board()
    b["cards"]["winner"]["2027-02-10"][0]["added"] = True
    rows = hb.added_board(b, NOW)
    assert len(rows["items"]) == 3 and len(tt_push.due(rows, NOW)) == 1
    body = tt_push.payload(rows["day"], rows["items"][0], "hb")
    assert body["url"] == "/#handball" and body["body"] == "18:00 · THW Kiel – SC Magdeburg" and body["tag"].startswith("blinq-hb-")
    assert PUSH_CHANNELS["hb"] == tt_push.HANDBALL
