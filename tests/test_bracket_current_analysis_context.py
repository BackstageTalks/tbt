"""Current analysis can reuse fixture metadata without issuing an old prediction."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from tbt.providers.rapidapi import RapidTennisClient
from tbt.services import bracket


NOW = datetime(2026, 11, 30, 10, tzinfo=timezone.utc)
EDITION = "12:34"


def fixture(*, finished=True):
    start = NOW + timedelta(hours=4) if not finished else NOW - timedelta(hours=2)
    event = {
        "id": 900, "homeTeam": {"id": 10, "name": "Fixture One"},
        "awayTeam": {"id": 20, "name": "Fixture Two"},
        "tournament": {
            "id": 120, "name": "Fixture Open, Qualifying", "category": {"name": "ITF Men"},
            "uniqueTournament": {"id": 12, "name": "Fixture Open"},
        },
        "season": {"id": 34}, "roundInfo": {"name": "Qualification Round 1"},
        "groundType": "Clay", "startTimestamp": int(start.timestamp()),
        "status": {"type": "finished" if finished else "notstarted"},
    }
    if finished:
        event.update(winnerCode=1, homeScore={"period1": 6, "period2": 6},
                     awayScore={"period1": 2, "period2": 2})
    row = {
        "event_id": "900", "scheduled_at": start.isoformat(), "player1": {"id": "10"},
        "player2": {"id": "20"}, "tour": "ATP", "surface": "clay", "best_of": 3,
        "best_of_source": "inferred_atp_standard", "tournament": "Fixture Open, Qualifying",
        "tournament_logo_id": "12", "competition": "ITF Men", "round": "Qualification Round 1",
    }
    return event, row


def snapshot(event, row):
    return bracket.build_feed(
        {"upcoming": [row]}, {"events": [event]}, {}, NOW.date(),
        lambda *_: pytest.fail("No provider request is needed"), 0,
    )[0]


def match_for(event):
    return bracket.observed_match(event)[3]


def context_for(event, rows=()):
    original, _ = fixture()
    return bracket._current_analysis_context(rows, event, EDITION, match_for(original), NOW)


def test_finished_fixture_without_issued_prediction_has_bound_current_analysis(monkeypatch):
    monkeypatch.setattr(RapidTennisClient, "__init__", lambda *a, **k: pytest.fail("No provider client"))
    event, row = fixture()
    # A minimal offer can identify the edition; all analysis facts come from
    # the already observed event, not from a surviving historical offer.
    saved = snapshot(event, {key: row[key] for key in ("event_id", "scheduled_at")})
    match = saved["tournaments"][0]["observed_matches"]["900"][3]
    assert "analysis_context" not in match  # Existing forecasting input stays strict.
    assert match["current_analysis_context"] == {
        "event_id": "900", "edition_id": EDITION, "player_ids": ["10", "20"],
        "tour": "atp", "surface": "clay", "best_of": 3,
        "best_of_source": "structured_finished_score", "source": "normalized_provider_event",
    }
    allowed = bracket.public_brackets(saved, NOW.date(), analysis_allowed=True)
    public = next(bracket.draw_matches(allowed["tournaments"][0]["draws"]))
    assert public["current_analysis_context"] == match["current_analysis_context"]
    assert "prediction" not in public
    assert allowed["tournaments"][0]["prediction_summary"]["recorded"] == 0
    assert allowed["tournaments"][0]["prediction_summary"]["without_prediction"] == 1


@pytest.mark.parametrize("change", [
    {"id": 901}, {"awayTeam": {"id": 99, "name": "Other"}}, {"season": {"id": 99}},
])
def test_current_context_requires_exact_fixture_participants_and_edition(change):
    event, _ = fixture()
    event.update(change)
    assert context_for(event) is None


@pytest.mark.parametrize("change", [
    {"status": {"type": "finished", "description": "Retired"}},
    {"status": {"type": "finished", "description": "Walkover"}},
    {"bestOf": 5},
])
def test_retirement_void_or_explicit_format_conflict_cannot_prove_bo3(change):
    event, _ = fixture()
    event.update(change)
    assert context_for(event) is None


def test_live_score_never_becomes_finished_score_format_evidence():
    event, _ = fixture()
    event["status"] = {"type": "inprogress"}
    current = context_for(event)
    assert current["best_of_source"] == "inferred_atp_standard"


def test_three_verified_set_wins_prove_completed_bo5():
    event, _ = fixture()
    event["homeScore"]["period3"] = 6
    event["awayScore"]["period3"] = 2
    current = context_for(event)
    assert (current["best_of"], current["best_of_source"]) == (5, "structured_finished_score")


@pytest.mark.parametrize("change", [
    {"winnerCode": 2}, {"winnerCode": None},
    {"homeScore": {"period1": 6, "period2": 3}, "awayScore": {"period1": 2, "period2": 2}},
])
def test_incomplete_or_contradictory_result_does_not_prove_format(change):
    event, _ = fixture()
    event.update(change)
    current = context_for(event)
    assert current is None or current["best_of_source"] != "structured_finished_score"


@pytest.mark.parametrize("name", ["Fixture Doubles", "Next Gen ATP Finals", "Fast4 Fixture"])
def test_unsupported_formats_do_not_receive_automatic_context(name):
    event, _ = fixture()
    event["tournament"]["name"] = name
    event["bestOf"] = 3
    assert context_for(event) is None


@pytest.mark.parametrize("change", [
    {"player2": {"id": "99"}}, {"edition_id": "12:99"}, {"tournament_logo_id": "99"},
    {"surface": "hard"}, {"best_of_source": "inferred_wta_standard"},
])
def test_conflicting_feed_metadata_is_not_hidden_by_provider_fallback(change):
    event, row = fixture()
    row.update(change)
    assert context_for(event, [row]) is None


def test_known_normalized_feed_is_available_when_raw_metadata_is_partial():
    event, row = fixture(finished=False)
    event.pop("groundType")
    event["tournament"].pop("category")
    current = context_for(event, [row])
    assert current["source"] == "normalized_feed_fixture"
    assert (current["tour"], current["surface"], current["best_of"]) == ("atp", "clay", 3)


def test_slam_qualifying_and_main_draw_keep_their_own_existing_format_rules():
    for label, expected in (("Qualification Round 1", 3), ("Final", 5)):
        event, _ = fixture(finished=False)
        event["tournament"]["name"] = "Australian Open"
        event["tournament"]["category"] = {"name": "ATP"}
        event["roundInfo"] = {"name": label}
        current = context_for(event)
        assert current["best_of"] == expected
    event, row = fixture(finished=False)
    event["tournament"]["name"] = row["tournament"] = "Australian Open"
    event["tournament"]["category"] = {"name": "ATP"}
    row.update(round="Final", best_of=5, best_of_source="inferred_atp_grand_slam_main")
    assert context_for(event, [row]) is None  # Stale main-draw metadata, fresh qualifier.


def test_missing_surface_and_unknown_tour_remain_unavailable():
    event, _ = fixture()
    event.pop("groundType")
    assert context_for(event) is None
    event, _ = fixture()
    event["tournament"]["category"] = {"name": "Unknown"}
    assert context_for(event) is None


def test_public_projection_retains_context_for_same_draw_only_and_hides_it_without_access():
    event, row = fixture()
    saved = snapshot(event, row)
    entry = saved["tournaments"][0]
    node = deepcopy(entry["observed_matches"]["900"][3])
    node.pop("current_analysis_context")
    entry["draws"] = [{"id": "cup", "name": "Singles", "rounds": [{"name": "Qualification", "matches": [node]}]}]
    before = deepcopy(saved)
    allowed = bracket.public_brackets(saved, NOW.date(), analysis_allowed=True)
    assert next(bracket.draw_matches(allowed["tournaments"][0]["draws"]))["current_analysis_context"]
    denied = bracket.public_brackets(saved, NOW.date(), analysis_allowed=False)
    assert "current_analysis_context" not in next(bracket.draw_matches(denied["tournaments"][0]["draws"]))
    assert saved == before  # Public reads do not alter persisted evidence.
    node["players"][1]["id"] = "99"
    allowed = bracket.public_brackets(saved, NOW.date(), analysis_allowed=True)
    assert "current_analysis_context" not in next(bracket.draw_matches(allowed["tournaments"][0]["draws"]))


def test_conflicting_fresh_observations_clear_previously_resolved_context():
    event, row = fixture()
    saved = snapshot(event, row)
    conflict = {**event, "groundType": "Hard"}
    refreshed, _ = bracket.build_feed(
        {"upcoming": [row]}, {"events": [event, conflict]}, saved, NOW.date(),
        lambda *_: pytest.fail("No provider request"), 0,
    )
    match = refreshed["tournaments"][0]["observed_matches"]["900"][3]
    assert "current_analysis_context" not in match


@pytest.mark.parametrize("change", [
    {"edition_id": "12:99"}, {"event_id": "901"}, {"player_ids": ["10", "99"]},
])
def test_public_projection_discards_context_bound_to_another_match(change):
    event, row = fixture()
    saved = snapshot(event, row)
    saved["tournaments"][0]["observed_matches"]["900"][3]["current_analysis_context"].update(change)
    allowed = bracket.public_brackets(saved, NOW.date(), analysis_allowed=True)
    assert "current_analysis_context" not in next(bracket.draw_matches(allowed["tournaments"][0]["draws"]))


def test_current_analysis_does_not_change_frozen_predictions_or_measured_statistics():
    event, row = fixture(finished=False)
    enriched = snapshot(event, row)
    plain = deepcopy(enriched)
    plain["tournaments"][0]["observed_matches"]["900"][3].pop("current_analysis_context")

    def predict(pair, context):
        return {"predicted_winner_id": "10", "probability": .63, "source": "comparator",
                "model_version": "same-model", "generated_at": NOW.isoformat(),
                "artifact": {"generated_at": (NOW - timedelta(minutes=30)).isoformat(),
                             "cutoff_utc": NOW.replace(hour=0).isoformat()}}

    reports = []
    for state in (plain, enriched):
        diagnostics = {}
        keys = bracket.update_bracket_predictions(
            state, {"upcoming": [row]}, {"900": event}, {}, predict,
            lambda: NOW, lambda: True, diagnostics=diagnostics,
        )
        reports.append((keys, diagnostics, deepcopy(state["prediction_history"])))
    assert reports[0] == reports[1]
    assert reports[0][0] == {(EDITION, "900:10:20")}
    assert reports[0][1]["normalized_context"] == 1
    finals = []
    for state in (plain, enriched):
        public = bracket.public_brackets(state, NOW.date(), analysis_allowed=True)["tournaments"][0]
        finals.append((public["prediction_summary"], public["tournament_stats"]))
    assert finals[0] == finals[1]


def test_completed_context_cannot_create_a_retrospective_prediction():
    event, row = fixture()
    saved = snapshot(event, row)
    diagnostics = {}
    keys = bracket.update_bracket_predictions(
        saved, {"upcoming": [row]}, {"900": event}, {},
        lambda *_: pytest.fail("A completed match must not be predicted retrospectively"),
        lambda: NOW, lambda: True, diagnostics=diagnostics,
    )
    assert not keys and diagnostics["terminal_or_started"] == 1
    assert not saved["prediction_history"]


@pytest.mark.parametrize("first,final", [
    ("Qualification Round 1", "Qualification Final"),
    ("Qualifying Round 1", "Qualifying Final"),
])
def test_observed_qualifying_rounds_are_chronological_without_invented_links(first, final):
    event, _ = fixture()
    event["roundInfo"]["name"] = final
    other = deepcopy(event)
    other.update(id=901, roundInfo={"name": first})
    observed = {"900": bracket.observed_match(event), "901": bracket.observed_match(other)}
    draw = bracket.observed_draws(observed)[0]
    assert [stage["name"] for stage in draw["rounds"]] == [first, final]
    assert all(not match["parent_id"] for match in bracket.draw_matches([draw]))
