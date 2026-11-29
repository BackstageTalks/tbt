from datetime import date, datetime, timezone

import pytest

from tbt.providers.rapidapi import RapidTennisClient
from tbt.tour_scope import is_match_winner_offer_scope, is_250_plus


@pytest.mark.parametrize("tour, category", [("atp", "Davis Cup"), ("wta", "BJK Cup"),
                                            ("wta", "Billie-Jean-King-Cup")])
def test_team_cup_cached_singles_only(monkeypatch, tour, category):
    day = date(2026, 11, 29)
    category_id = 99901  # synthetic category, not an asserted provider ID
    fixture = {"id": 1, "startTimestamp": int(datetime(2026, 11, 29, 12, tzinfo=timezone.utc).timestamp()),
               "tournament": {"id": 10, "name": category}, "status": {"type": "notstarted"}}
    country_a = {"id": 90, "name": "Country A", "national": True, "type": 2}
    country_b = {"id": 91, "name": "Country B", "national": True, "type": 2}
    p1 = {"id": 101, "name": "Player A", "type": 1, "playerTeamInfo": {"ranking": 10}}
    p2 = {"id": 102, "name": "Player B", "type": 1, "playerTeamInfo": {"ranking": 20}}
    rows = [
        dict(fixture, homeTeam=p1, awayTeam=p2),
        dict(fixture, id=2, homeTeam=country_a, awayTeam=country_b),
        dict(fixture, id=3, homeTeam={"name": "Missing", "type": 1}, awayTeam=p2),
        dict(fixture, id=4, homeTeam={"id": 200, "name": "A / B", "type": 2}, awayTeam=p2),
        dict(fixture, id=5, matchType="singles", homeTeamId=90, awayTeamId=91,
             homeTeam=country_a, awayTeam=country_b, player1=p1,
             player2={"id": 103, "name": "Player C"}),
    ]
    client = object.__new__(RapidTennisClient)
    client._category_cache = {day.isoformat(): [{"id": category_id, "name": category}]}
    client._event_cache = {(day.isoformat(), category_id): rows}
    def no_network(*args, **kwargs):
        pytest.fail("Unexpected network request")
    monkeypatch.setattr(client, "_get", no_network)
    assert is_match_winner_offer_scope(tour, category_id=category_id, labels=(category,))
    assert not is_250_plus(tour, category_id=category_id, labels=(category,))
    matches = client.upcoming(tour, day)
    assert {(m.player1_id, m.player2_id) for m in matches} == {("101", "102"), ("101", "103")}
    assert {m.provider_payload["_tbt_provider_event_id"] for m in matches} == {"1", "5"}
    assert client.doubles_upcoming(day) == []
    assert client.upcoming("wta" if tour == "atp" else "atp", day) == []
    # A cup under the main-tour category must also stay out of doubles.
    main_id = 3 if tour == "atp" else 6
    client._category_cache[day.isoformat()] = [{"id": main_id, "name": category}]
    client._event_cache[(day.isoformat(), main_id)] = [rows[3]]
    assert client.doubles_upcoming(day) == []
    assert rows[4]["homeTeamId"] == 90  # raw payload remains untouched


def test_cup_explicit_doubles_and_missing_individual_evidence():
    p1 = {"id": 101, "name": "A", "type": 1}
    p2 = {"id": 102, "name": "B", "type": 1}
    assert RapidTennisClient._cup_singles_players({"name": "Davis Cup Doubles", "homeTeam": p1, "awayTeam": p2}) is None
    assert RapidTennisClient._cup_singles_players({"homeTeam": {"id": 10, "name": "Country A"}, "awayTeam": p2}) is None
    assert RapidTennisClient._cup_singles_players({"matchType": "team", "player1": p1, "player2": p2}) is None
    assert RapidTennisClient._cup_singles_players({"player1": p1, "player2": p1}) is None
