"""TT and handball test tips: excluded from Results only, reversible, separate from tennis."""
from copy import deepcopy
from datetime import datetime, timezone
import json

import azure.functions as func
import pytest

import function_app
from tbt.services import handball_board, result_exclusions, sport_exclusions, tt_board
from test_results_archive_runtime import Table

NOW = datetime(2026, 12, 23, 20, tzinfo=timezone.utc)


def tip(day, hour, players=("A", "B"), side=0, score=None, **extra):
    return {"start": f"2026-12-{day}T{hour:02}:00:00+00:00", "players": list(players), "side": side, "score": score, "rank": 1, **extra}


TT = {"day": "2026-12-23", "generated": "x",
      "items": [tip(23, 10, score=[3, 1], price=1.5), tip(23, 19, price=1.6)],
      "history": {"2026-12-22": [tip(22, 10, score=[1, 3], price=1.7), tip(22, 11, excluded=True, price=1.8)]},
      "winners": {"2026-12-23": [tip(23, 10, score=[3, 1], books=[{"book": "Niké SK", "price": 1.4}, {"book": "Fortuna SK", "price": 1.6}])]}}
HB = {"day": "2026-12-23", "generated": "x", "cards": {
    "winner": {"2026-12-23": [tip(23, 10, score=[28, 28], price=None, league="de-hbl")]},
    "goals": {"2026-12-22": [tip(22, 10, side=1, score=[31, 25], price=1.9, line=57.5, league="de-hbl")]}}}


def test_every_settled_tip_is_listed_once_with_its_public_outcome():
    rows = sport_exclusions.candidates(TT, "tt")
    assert [(r["section"], r["status"], r["odds"]) for r in rows if r["scheduled_at"].startswith("2026-12-22")] == [
        ("daily", "void", 1.8), ("daily", "loss", 1.7)]
    assert sorted((r["section"], r["status"], r["odds"]) for r in rows if "12-23" in r["scheduled_at"]) == [
        ("daily", "win", 1.5), ("winner", "win", 1.5)]
    assert rows[-1]["scheduled_at"] == "2026-12-22T11:00:00+01:00" and len({r["id"] for r in rows}) == 4
    draw, goals = sport_exclusions.candidates(HB, "hb")
    assert (draw["status"], draw["odds"]) == ("loss", None)
    assert (goals["status"], goals["selection"], goals["tour"]) == ("win", "Menej ako 57.5", "de-hbl")
    assert sport_exclusions.candidates(None, "tt") == sport_exclusions.candidates(None, "hb") == []


def test_results_lose_only_the_excluded_tip_and_the_board_stays():
    original = deepcopy(TT)
    winner = next(r["id"] for r in sport_exclusions.candidates(TT, "tt") if r["section"] == "winner")
    view = tt_board.results_view(sport_exclusions.without(TT, "tt", {winner}), NOW, None)
    assert len(view["items"]) == 4 and view["winners"] == [] and TT == original
    goals = sport_exclusions.candidates(HB, "hb")[1]["id"]
    view = handball_board.results_view(sport_exclusions.without(HB, "hb", {goals}), dict.fromkeys(handball_board.CARDS, "all"), NOW, None)
    assert view["cards"]["goals"] == [] and len(view["cards"]["winner"]) == 1


@pytest.fixture
def api(monkeypatch):
    table = Table()
    monkeypatch.setattr(result_exclusions, "_table", lambda name: table)
    monkeypatch.setattr(function_app, "_admin_user", lambda req: ({"id": "admin"}, None))
    monkeypatch.setattr(tt_board, "snapshot", lambda incoming=None, results=False: deepcopy(TT))
    monkeypatch.setattr(handball_board, "snapshot", lambda incoming=None: deepcopy(HB))

    def call(sport, body=None):
        reply = function_app.admin_result_test_exclusions(func.HttpRequest(
            method="POST" if body else "GET", url="/", params={"sport": sport}, body=json.dumps(body or {}).encode()))
        return reply.status_code, json.loads(reply.get_body())
    return call


def test_admin_excludes_and_restores_in_one_sport_only(api):
    key = api("tt")[1]["items"][0]["id"]
    assert api("tt", {"ids": [key], "excluded": True})[1]["excluded_total"] == 1
    data = api("tt")[1]
    assert data["excluded_total"] == 1 and [r["id"] for r in data["items"] if r["excluded"]] == [key]
    assert api("hb")[1]["excluded_total"] == 0 and result_exclusions.load_result_exclusions() == set()
    assert api("hb", {"ids": [key], "excluded": True})[0] == 409
    assert api("golf")[0] == 400
    assert api("tt", {"ids": [key], "excluded": False})[1]["excluded_total"] == 0


def test_member_results_drop_the_tip_and_stay_closed_without_the_storage(api, monkeypatch):
    monkeypatch.setattr(function_app, "_verified_user", lambda req: {"id": "u", "email_verified": True})
    monkeypatch.setattr(function_app, "is_suspended", lambda user: False)
    monkeypatch.setattr(function_app, "_profile_for", lambda user, **k: {})
    monkeypatch.setattr(function_app, "public_account", lambda user, **k: {"status": "active", "plan": "goat"})
    monkeypatch.setattr(function_app, "load_runtime_ui_config", lambda: {"dashboard": {"handball_hub": {"enabled": True}}})
    from tbt.services import entitlements
    monkeypatch.setattr(entitlements, "_results_access_allowed", lambda ui, plan: True)
    monkeypatch.setattr(entitlements, "_results_history_hours", lambda ui, plan: None)
    request = func.HttpRequest(method="GET", url="/", params={"results": "1"}, body=b"")
    read = lambda handler: json.loads(handler(request).get_body())
    before = len(read(function_app.tt_board)["winners"])
    for sport, section in (("tt", "winner"), ("hb", "winner")):
        key = next(r["id"] for r in api(sport)[1]["items"] if r["section"] == section)
        assert api(sport, {"ids": [key], "excluded": True})[0] == 200
    assert len(read(function_app.tt_board)["winners"]) == before - 1 == 0
    assert read(function_app.handball_board)["cards"]["winner"] == []

    def broken(name):
        raise result_exclusions.AdminStorageUnavailable("down")
    monkeypatch.setattr(result_exclusions, "_table", broken)
    assert function_app.tt_board(request).status_code == function_app.handball_board(request).status_code == 503
