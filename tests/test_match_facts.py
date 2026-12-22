from tbt.data.match_facts import KEY, compact_facts, facts_from_event
from tbt.data.provider_context import merge_provider_context, minimize_provider_payload

EVENT = {
    "id": 77, "status": {"type": "finished", "code": 92, "description": "Retired"},
    "homeScore": {"current": 1, "period1": 7, "period1TieBreak": 7, "period2": 2},
    "awayScore": {"current": 0, "period1": 6, "period1TieBreak": 4, "period2": 1},
    "time": {"period1": 3300, "period2": 900, "currentPeriodStartTimestamp": 1},
    "homeTeamSeed": "3", "awayTeamSeed": "q", "firstToServe": 2,
    "groundType": "Red clay", "season": {"id": 5},
    "tournament": {"uniqueTournament": {"tennisPoints": 250}},
}
EXPECTED = {
    "schema": 1, "set_seconds": [3300, 900], "set_games": [[7, 6], [2, 1]],
    "tiebreak_points": [[7, 4]], "home_seed": 3, "away_seed": "Q", "first_to_serve": 2,
    "status_code": 92, "status_text": "Retired", "ground_type": "Red clay",
    "tournament_points": 250, "season_id": 5,
}


def test_facts_survive_storage_unchanged():
    assert facts_from_event(EVENT) == EXPECTED
    stored = minimize_provider_payload(EVENT)
    assert stored[KEY] == EXPECTED
    assert minimize_provider_payload(stored)[KEY] == EXPECTED
    assert stored["_tbt_termination"]["reason"] == "retired"


def test_unfinished_empty_and_invalid_values_are_not_stored():
    assert facts_from_event({**EVENT, "status": {"type": "inprogress"}}) is None
    assert facts_from_event({"status": {"type": "finished", "code": 100}}) is None
    odd = {**EVENT, "firstToServe": 3, "homeTeamSeed": True, "time": {"period1": -5}, "homeScore": None}
    facts = facts_from_event(odd)
    assert not {"first_to_serve", "home_seed", "set_seconds", "set_games"} & set(facts)
    assert compact_facts({KEY: {"schema": 1, "set_games": "x", "extra": 1, "season_id": 5}}) == {
        "schema": 1, "season_id": 5}
    assert compact_facts({KEY: {"schema": 9, "season_id": 5}}) is None


def test_later_response_only_fills_missing_facts():
    first = {KEY: {"schema": 1, "season_id": 5}}
    merged = merge_provider_context(first, {**EVENT, "season": {"id": 6}})
    assert merged[KEY]["season_id"] == 5 and merged[KEY]["set_seconds"] == [3300, 900]
    assert merge_provider_context(merged, {"id": 77})[KEY] == merged[KEY]
