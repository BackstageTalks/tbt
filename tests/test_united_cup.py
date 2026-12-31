"""United Cup has its own provider category (1705) that names no tour; its singles belong to the offer."""
from copy import deepcopy
from datetime import date, datetime, timezone

import pytest

from tbt.providers.rapidapi import RapidTennisClient
from tbt.services.top_policy import competition_group
from tbt.tour_scope import doubles_scope, is_250_plus, is_match_winner_offer_scope

DAY = date(2027, 1, 1)


def side(ident, name, **extra):
    return {"id": ident, "name": name, "type": 1, **extra}


def event(ident, home, away, **extra):
    return {"id": ident, "startTimestamp": int(datetime(2027, 1, 1, 9, tzinfo=timezone.utc).timestamp()),
            "tournament": {"id": 5, "name": "United Cup, Group E", "category": {"id": 1705, "name": "United Cup"},
                           "uniqueTournament": {"id": 19728, "name": "United Cup"}},
            "groundType": "Hardcourt outdoor", "status": {"type": "notstarted"},
            "homeTeam": home, "awayTeam": away, **extra}


def client(rows, tours=None):
    result = object.__new__(RapidTennisClient)
    result._category_cache = {DAY.isoformat(): [{"id": 1705, "name": "United Cup"}]}
    result._event_cache = {(DAY.isoformat(), 1705): rows}
    result._get = lambda *a, **k: pytest.fail("Unexpected network request")
    if tours is not None:
        result.player_tours = tours
    return result


MEN = event(1, side(11, "Hubert Hurkacz", gender="M"), side(12, "Jerome Kym", gender="M"))
WOMEN = event(2, side(21, "Maja Chwalinska", gender="F"), side(22, "Belinda Bencic", gender="F"))
REFUSED = [
    event(3, {"id": 90, "name": "Poland", "national": True, "type": 1}, {"id": 91, "name": "Switzerland", "national": True, "type": 1}),
    event(4, side(31, "Chwalinska M / Hurkacz H", gender="X"), side(32, "Bencic B / Kym J", gender="X")),
    event(5, side(11, "Hubert Hurkacz", gender="M"), side(22, "Belinda Bencic", gender="F")),
    event(6, side(41, "Nobody Known"), side(42, "Someone Else")),
]


def test_singles_reach_their_tour_and_everything_else_stays_out():
    api = client([MEN, WOMEN, *REFUSED], {})
    for tour, row in (("atp", MEN), ("wta", WOMEN)):
        found = api.upcoming(tour, DAY)
        assert [m.player1_id for m in found] == [str(row["homeTeam"]["id"])]
        assert found[0].tour == tour and found[0].surface == "hard"
        assert competition_group({"competition": found[0].tournament_level, "tournament": found[0].tournament,
                                  "tour": tour.upper()}) == tour.upper()


def test_missing_gender_uses_known_players_of_one_tour_only():
    row = event(7, side(11, "Hubert Hurkacz"), side(12, "Jerome Kym"))
    assert len(client([row], {"11": "atp", "12": "atp"}).upcoming("atp", DAY)) == 1
    for tours in (None, {}, {"11": "atp"}, {"11": "atp", "12": "wta"}):
        api = client([row], tours)
        assert not api.upcoming("atp", DAY) and not api.upcoming("wta", DAY)


def test_finished_rubbers_come_back_so_issued_picks_settle():
    done = deepcopy(WOMEN)
    done.update(status={"type": "finished", "code": 100}, winnerCode=2,
                homeScore={"current": 0, "period1": 3, "period2": 4}, awayScore={"current": 2, "period1": 6, "period2": 6})
    before = client([WOMEN]).upcoming("wta", DAY)[0]
    after = [m for m in client([done, REFUSED[0]]).matches_for_day("wta", DAY, historical=True) if m.is_completed]
    assert [(m.match_id, m.winner_id) for m in after] == [(before.match_id, "22")]


def test_scope_and_classification():
    for tour in ("atp", "wta"):
        assert is_match_winner_offer_scope(tour, category_id=1705, labels=("United Cup",))
        assert not is_250_plus(tour, category_id=1705, labels=("United Cup",))
        assert doubles_scope(tour, category_id=1705, labels=("United Cup", "doubles")) is None
    assert not is_match_winner_offer_scope("atp", category_id=1705, labels=("United Cup Juniors",))
    assert competition_group({"tournament": "United Cup", "tour": ""}) == "unknown"
