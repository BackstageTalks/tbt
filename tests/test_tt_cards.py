"""Admin access rules of the TT page: validation and the server side cut."""
import pytest
from datetime import datetime, timezone
from tbt.services.tt_board import card_rule, limited, results_view, validate_cards

UI = {"dashboard": {"tt_hub": {"tabs": {
    "daily": {"enabled": True, "label": "TOP", "plans": {"rookie": 1, "pro": "locked", "elite": "hidden"}},
    "results": {"enabled": False}}}}}
BOARD = {"day": "2026-12-22", "items": [{"rank": 1}, {"rank": 2}, {"rank": 3}]}


def test_rules():
    validate_cards(UI["dashboard"]["tt_hub"])
    assert [card_rule(UI, "daily", p) for p in ("rookie", "pro", "elite", "goat", "admin")] == [1, "locked", "hidden", "all", "all"]
    assert card_rule(UI, "results", "admin") == "hidden" and card_rule(None, "daily", "rookie") == "all"


def test_one_level_opens_the_whole_page():
    hub = {"tabs": {"daily": {"plans": {"rookie": "hidden", "legend": 3}}}, "min_plan": "elite"}
    validate_cards(hub)
    ui = {"dashboard": {"tt_hub": hub}}
    assert [card_rule(ui, "daily", p) for p in ("rookie", "pro", "elite", "legend", "goat", "admin", "expired")] == [
        "hidden", "locked", "all", 3, "all", "all", "locked"]
    assert [card_rule(ui, "results", p) for p in ("pro", "elite")] == ["locked", "all"]
    with pytest.raises(ValueError):
        validate_cards({**hub, "min_plan": "gold"})


def test_each_level_is_switched_on_its_own():
    hub = {"tabs": {"daily": {"plans": {"pro": "hidden", "legend": 3}}}, "min_plan": "goat",
           "access": {"rookie": False, "pro": False, "elite": True, "legend": True, "goat": False}}
    validate_cards(hub)
    ui = {"dashboard": {"tt_hub": hub}}  # the switches replace the older "from this level up"
    assert [card_rule(ui, "daily", p) for p in ("rookie", "pro", "elite", "legend", "goat", "admin", "expired")] == [
        "locked", "hidden", "all", 3, "locked", "all", "locked"]
    assert [card_rule(ui, "results", p) for p in ("rookie", "elite", "goat")] == ["locked", "all", "locked"]
    assert card_rule({"dashboard": {"tt_hub": {"tabs": {}, "access": {"goat": False}}}}, "daily", "pro") == "all"
    for bad in ({"gold": True}, {"pro": 1}, {"pro": "true"}, []):
        with pytest.raises(ValueError):
            validate_cards({**hub, "access": bad})


def test_offer_never_sends_locked_rows():
    assert limited(BOARD, "all") is BOARD
    assert limited(BOARD, 1) == {**BOARD, "items": [{"rank": 1}], "locked": 2}
    assert limited(BOARD, "locked") == {**BOARD, "items": [], "locked": 3}
    assert limited(BOARD, "hidden") == {**BOARD, "items": [], "locked": 0}
    assert limited({"items": []}, 0) == {"items": [], "locked": 0}


def test_results_do_not_reveal_open_picks_of_a_limited_plan():
    now = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)
    row = lambda score, **o: {"start": "2026-12-22T10:00:00+00:00", "score": score, **o}
    board = {"day": "2026-12-22", "items": [row([3, 1]), row(None), row(None, excluded=True)]}
    assert len(results_view(board, now, None)["items"]) == 3
    assert len(results_view(board, now, None, False)["items"]) == 2


def test_betting_day_runs_from_six_to_six():
    from tbt.services.tt_board import betting_day
    at = lambda text: str(betting_day(datetime.fromisoformat(text)))
    assert at("2026-12-23T04:59:00+00:00") == "2026-12-22" and at("2026-12-23T05:00:00+00:00") == "2026-12-23"
    assert at("2026-07-23T03:59:00+00:00") == "2026-07-22"
    validate_cards({"tabs": {}, "kpi_days": "7"})
    with pytest.raises(ValueError):
        validate_cards({"tabs": {}, "kpi_days": "5"})


def test_kpi_cards():
    cards = [{"metric": "today_picks", "period": "today"}] + [{"metric": m, "period": p} for m, p in (("success", "7"), ("units", "auto"), ("roi", "all"))]
    validate_cards({"tabs": {}, "kpi_cards": cards, "kpi_captions": [True, False, True, True], "fourth_card": False})
    for bad in ({"kpi_cards": cards[:3]}, {"kpi_cards": cards[:3] + [{"metric": "roi", "period": "5"}]}, {"kpi_cards": cards[1:] + [{"metric": "today_picks", "period": "7"}]},
                {"kpi_captions": [1, 1, 1, 1]}, {"fourth_card": "no"}):
        with pytest.raises(ValueError):
            validate_cards({"tabs": {}, **bad})


@pytest.mark.parametrize("hub", [
    [], {"tabs": {"x": {}}}, {"tabs": {}, "x": 1}, {"tabs": {"daily": {"enabled": 1}}}, {"tabs": {"daily": {"label": "x" * 25}}},
    {"tabs": {"daily": {"plans": {"rookie": True}}}}, {"tabs": {"daily": {"plans": {"rookie": 101}}}},
    {"tabs": {"points": {"plans": {"rookie": 3}}}}, {"tabs": {"daily": {"plans": {"rookie": "x"}}}}, {"tabs": {"daily": {"plans": {"vip": "all"}}}}])
def test_invalid(hub):
    with pytest.raises(ValueError):
        validate_cards(hub)


def test_results_history_is_set_for_each_level_and_follows_tennis_otherwise():
    from tbt.services import tt_board
    from tbt.services.entitlements import _results_history_hours
    history_hours = lambda ui, plan: tt_board.history_hours(ui, plan, _results_history_hours(ui, plan))
    hub = {"tabs": {}, "history": {"rookie": "24h", "elite": "all"}}
    validate_cards(hub)
    ui = {"dashboard": {"results_history_window": {"rookie": "7d", "pro": "48h", "elite": "3d"}, "tt_hub": hub}}
    assert [history_hours(ui, p) for p in ("rookie", "trial", "pro", "elite", "admin")] == [24, 24, 48, None, None]
    tennis = {"dashboard": {"results_history_window": {"rookie": "7d", "elite": "3d"}}}
    assert [history_hours(tennis, p) for p in ("rookie", "elite", "goat")] == [168, 72, None]
    for bad in ({"gold": "24h"}, {"pro": "5d"}, {"pro": 24}, {"pro": ["24h"]}, []):
        with pytest.raises(ValueError):
            validate_cards({"tabs": {}, "history": bad})


def test_a_day_of_history_ends_with_the_betting_day():
    now = datetime(2026, 12, 23, 9, tzinfo=timezone.utc)
    row = {"start": "2026-12-22T10:00:00+00:00", "score": [3, 1]}
    board = {"day": "2026-12-23", "items": [{**row, "start": "2026-12-23T08:00:00+00:00"}], "history": {"2026-12-22": [row]}}
    assert [len(results_view(board, now, h)["items"]) for h in (24, 48, None)] == [1, 2, 2]


def test_locks_first_morning_issue_is_the_base_offer():
    from tbt.services.tt_board import mark_added
    row = lambda at: {"observed": f"2026-12-28T{at}:00+00:00"}
    marks = lambda *at: [r.get("added", False) for r in mark_added([row(a) for a in at])]
    assert marks("05:20", "05:20", "06:30") == [False, False, True]   # 06:20 and 07:30 Bratislava
    assert marks("08:00", "09:00") == [True, True]                    # the first issue came after 09:00
    assert mark_added([]) == []


def test_excluding_the_first_issue_keeps_later_locks_added():
    from tbt.services import sport_exclusions
    from tbt.services.tt_board import with_added
    row = lambda n, at: {"start": f"2026-12-28T1{n}:00:00+00:00", "players": ["A", f"B{n}"], "side": 0, "score": [3, 1], "rank": n, "books": [], "observed": at}
    board = {"day": "2026-12-28", "generated": "x", "items": [], "history": {},
             "winners": {"2026-12-28": [row(1, "2026-12-28T05:20:00+00:00"), row(2, "2026-12-28T06:30:00+00:00")]}}
    key = next(r["id"] for r in sport_exclusions.candidates(board, "tt") if r["selection"] and "B1" in str(r))
    marked = with_added(board)
    assert next(r["id"] for r in sport_exclusions.candidates(marked, "tt") if "B1" in str(r)) == key
    left, = sport_exclusions.without(marked, "tt", {key})["winners"]["2026-12-28"]
    assert left["rank"] == 2 and left["added"] is True
