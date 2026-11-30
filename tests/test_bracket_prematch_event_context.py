"""Absent-feed forecasts use only already-observed, strictly prestart evidence."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from tbt.providers.rapidapi import RapidTennisClient
from tbt.services import bracket


NOW = datetime(2026, 11, 30, 1, tzinfo=timezone.utc)
START = NOW + timedelta(hours=5)
EDITION = "12:34"
KEY = "900:10:20"


@pytest.fixture(autouse=True)
def no_provider_client(monkeypatch):
    monkeypatch.setattr(RapidTennisClient, "__init__", lambda *a, **k: pytest.fail("No provider request is needed"))


def event_for(category="ITF Men"):
    return {
        "id": 900, "homeTeam": {"id": 10, "name": "Fixture One"},
        "awayTeam": {"id": 20, "name": "Fixture Two"},
        "tournament": {"id": 120, "name": "Fixture Singles", "category": {"name": category},
                       "uniqueTournament": {"id": 12, "name": "Fixture Open"}},
        "season": {"id": 34}, "roundInfo": {"name": "Final"}, "groundType": "Hard",
        "startTimestamp": int(START.timestamp()), "status": {"type": "notstarted"},
    }


def snapshot_for(event):
    # This edition was already discovered. There is deliberately no surviving
    # upcoming/canonical row for this raw event, just its observed draw node.
    previous = {"tournaments": [{"id": EDITION, "name": "Fixture Open", "last_seen": NOW.date().isoformat(),
                                 "draws": [], "seen_rounds": []}]}
    snapshot, _ = bracket.build_feed({}, {"events": [event]}, previous, NOW.date(),
                                      lambda *_: pytest.fail("No draw request is needed"), 0)
    return snapshot


def update(event, *, state=None, feed=None, allowed=True, clock=None, after_predict=None):
    state = snapshot_for(event) if state is None else state
    attempts, diagnostics = [], {}

    def predict(pair, context):
        attempts.append((deepcopy(pair), deepcopy(context)))
        if after_predict:
            after_predict()
        return {"predicted_winner_id": "10", "probability": .63, "source": "comparator", "model_version": "same-model",
                "generated_at": NOW.isoformat(), "artifact": {"generated_at": (NOW - timedelta(minutes=30)).isoformat(),
                                                              "cutoff_utc": NOW.replace(hour=0).isoformat()}}

    keys = bracket.update_bracket_predictions(state, feed or {}, {"900": event}, {}, predict,
                                               clock or (lambda: NOW), lambda: allowed, diagnostics=diagnostics)
    return state, attempts, diagnostics, keys


@pytest.mark.parametrize("category,tour,source", [
    ("ITF Men", "atp", "inferred_atp_standard"),
    ("ITF Women", "wta", "inferred_wta_standard"),
    ("ATP Challenger", "atp", "inferred_challenger_standard"),
])
def test_observed_future_match_without_any_feed_row_gets_immutable_forecast(category, tour, source):
    event = event_for(category)
    before = deepcopy(event)
    state, attempts, diagnostics, keys = update(event)
    assert keys == {(EDITION, KEY)} and len(attempts) == 1
    context = {"tour": tour, "surface": "hard", "best_of": 3,
               "source": "normalized_prematch_event", "best_of_source": source}
    assert attempts == [(["10", "20"], context)]
    record = state["prediction_history"][EDITION]["predictions"][KEY]
    assert record["forecast_context"] == context and record["event_id"] == "900"
    assert record["probability"] == .63 and record["outcome"] == "pending"
    assert diagnostics["normalized_prematch_context"] == diagnostics["fallback_frozen"] == 1
    assert diagnostics["normalized_context"] == 0 and event == before
    assert RapidTennisClient.normalize_match(event, tour, historical=False).match_id != "900"
    frozen = deepcopy(record)
    _, attempts, diagnostics, keys = update(event, state=state)
    assert not attempts and not keys and diagnostics["already_recorded"] == 1
    assert state["prediction_history"][EDITION]["predictions"][KEY] == frozen


@pytest.mark.parametrize("round_name,best_of,source", [
    ("Final", 5, "inferred_atp_grand_slam_main"),
    ("Qualification Round 1", 3, "inferred_atp_standard"),
])
def test_raw_slam_main_and_qualifying_keep_existing_formats(round_name, best_of, source):
    event = event_for("ATP")
    event["tournament"]["name"] = "Australian Open"
    event["roundInfo"]["name"] = round_name
    _, attempts, _, keys = update(event)
    assert keys and attempts[0][1]["best_of"] == best_of
    assert attempts[0][1]["best_of_source"] == source


@pytest.mark.parametrize("conflict", ["round_alias", "parent_qualifying"])
def test_slam_context_conflicts_remain_closed(conflict):
    event = event_for("ATP")
    event["tournament"]["name"] = "Australian Open"
    if conflict == "round_alias":
        event["round"] = "Final"
        event["roundInfo"]["name"] = "Qualification Round 1"
    else:
        event["tournament"]["uniqueTournament"]["name"] = "Australian Open Qualifying"
    _, attempts, diagnostics, keys = update(event)
    assert not keys and not attempts
    assert diagnostics["context_prematch_event_conflicting_live_context"] == 1


@pytest.mark.parametrize("change,reason", [
    ({"winnerCode": "home"}, "result_evidence"),
    ({"winner_code": "away"}, "result_evidence"),
    ({"homeScore": {"period1": 1}}, "score_evidence"),
    ({"awayScore": {"current": 1}}, "score_evidence"),
    ({"homeScore": {"point": "15"}}, "score_evidence"),
    ({"result": "6-2 6-2"}, "score_evidence"),
    ({"score": [1, 0]}, "score_evidence"),
    ({"finalScore": {"home": 2, "away": 0}}, "score_evidence"),
    ({"_tbt_score": {"best_of_source": "structured_finished_score", "status": "available"}}, "score_provenance"),
    ({"_tbt_match_format": {"status": "verified", "best_of": 3, "source": "structured_finished_score"}}, "format_provenance"),
    ({"_tbt_match_format": {"status": "inferred", "best_of": 5, "source": "structured_score_minimum"}}, "format_provenance"),
    ({"_tbt_match_format": {"status": "conflict", "best_of": 3, "source": "provider_payload"}}, "format_provenance"),
    ({"_tbt_match_format": {"status": "unknown", "best_of": 3, "source": "inferred_atp_standard"}}, "format_provenance"),
    ({"_tbt_match_format": {"status": "verified", "best_of": 3, "source": ["provider"]}}, "format_provenance"),
    ({"_tbt_match_format": ["provider"]}, "format_provenance"),
    ({"_tbt_match_format": {"status": "verified", "best_of": 5, "source": "provider_detail"}}, "conflicting_format"),
    ({"_tbt_match_format": {"status": "inferred", "best_of": 3, "source": "inferred_wta_standard"}}, "conflicting_format"),
])
def test_raw_result_or_provenance_cannot_be_erased_by_normalization(change, reason):
    event = event_for()
    event.update(change)
    _, attempts, diagnostics, keys = update(event)
    assert not keys and not attempts
    assert diagnostics["context_prematch_event_" + reason] == 1


def test_empty_zero_scores_and_compatible_prematch_marker_are_not_results():
    event = event_for()
    event.update(homeScore={"period1": 0, "current": "0", "point": None},
                 awayScore={"period1": 0.0, "current": 0, "point": ""},
                 score="0-0", result={}, finalScore=[], winner_code="0",
                 _tbt_match_format={"status": "inferred", "best_of": 3, "source": "inferred_atp_standard"})
    _, attempts, diagnostics, keys = update(event)
    assert keys and len(attempts) == diagnostics["normalized_prematch_context"] == 1


@pytest.mark.parametrize("case,reason", [
    ("unknown_tour", "unknown_tour"), ("unknown_surface", "invalid_normalized_context"),
    ("doubles", "unsupported_format"), ("fast4", "format_provenance"), ("wta_bo5", "unsupported_format"),
])
def test_raw_context_requires_supported_known_metadata(case, reason):
    event = event_for()
    if case == "unknown_tour":
        event["tournament"]["category"]["name"] = "Unknown"
    elif case == "unknown_surface":
        event.pop("groundType")
    elif case == "wta_bo5":
        event["tournament"]["category"]["name"] = "ITF Women"
        event["bestOf"] = 5
    else:
        event["tournament"]["name"] = "Fixture Doubles" if case == "doubles" else "Fast4 Fixture"
    _, attempts, diagnostics, keys = update(event)
    assert not keys and not attempts
    # The existing canonical validator rejects doubles before entering the new helper.
    prefix = "context_" if case == "doubles" else "context_prematch_event_"
    assert diagnostics[prefix + reason] == 1


@pytest.mark.parametrize("field,value,reason", [
    ("status", "finished", "result_evidence"),
    ("winner_id", "10", "result_evidence"),
    ("tour", "wta", "identity_mismatch"),
    ("player2_id", "99", "identity_mismatch"),
    ("scheduled_at", START + timedelta(seconds=1), "schedule_mismatch"),
    ("provider_payload", {"_tbt_match_format": {"status": "verified", "best_of": 3,
                                               "source": "structured_finished_score"}}, "format_provenance"),
    ("provider_payload", {"_tbt_match_format": {"status": "verified", "best_of": 3,
                                               "source": "inferred_atp_standard"}}, "format_provenance"),
    ("provider_payload", {"_tbt_match_format": {"status": "inferred", "best_of": 5,
                                               "source": "inferred_atp_standard"}}, "format_provenance"),
])
def test_normalized_evidence_must_match_raw_event(field, value, reason, monkeypatch):
    event = event_for()
    state = snapshot_for(event)
    normalized = RapidTennisClient.normalize_match(event, "atp", historical=False)
    setattr(normalized, field, value)
    monkeypatch.setattr(RapidTennisClient, "normalize_match", lambda *a, **k: normalized)
    _, attempts, diagnostics, keys = update(event, state=state)
    assert not keys and not attempts and diagnostics["context_prematch_event_" + reason] == 1


def test_normalizer_receives_a_copy_without_mutating_observed_evidence(monkeypatch):
    event = event_for()
    state, before = snapshot_for(event), deepcopy(event)
    normalize = RapidTennisClient.normalize_match

    def mutating_normalizer(raw, tour, *, historical):
        assert historical is False
        normalized = normalize(raw, tour, historical)
        raw["homeTeam"]["name"] = "Changed only inside normalization"
        return normalized

    monkeypatch.setattr(RapidTennisClient, "normalize_match", mutating_normalizer)
    _, attempts, _, keys = update(event, state=state)
    assert keys and attempts and event == before


@pytest.mark.parametrize("row", [
    {"event_id": "900"},
    {"event_id": "900", "fixture": {}},
    {"event_id": "900", "player1": {"id": "10"}, "player2": {"id": "20"}, "surface": "hard"},
])
def test_any_existing_incomplete_feed_row_prevents_raw_fallback(row, monkeypatch):
    event = event_for()
    state = snapshot_for(event)
    monkeypatch.setattr(bracket, "_prematch_event_prediction_context", lambda *a: pytest.fail("Feed evidence must not be bypassed"))
    _, attempts, diagnostics, keys = update(event, state=state, feed={"upcoming": [row]})
    assert not keys and not attempts and diagnostics["missing_context"] == 1
    assert diagnostics["normalized_prematch_context"] == 0


@pytest.mark.parametrize("change,reason", [
    ({"status": {"type": "finished"}}, "provider_not_notstarted"),
    ({"status": {"type": "inprogress"}}, "provider_not_notstarted"),
    ({"actualStartTimestamp": int(NOW.timestamp())}, "terminal_or_started"),
    ({"startTimestamp": int(NOW.timestamp())}, "schedule_not_future"),
    ({"startTimestamp": None}, "missing_schedule"),
])
def test_existing_future_gates_still_run_before_raw_fallback(change, reason, monkeypatch):
    event = event_for()
    state = snapshot_for(event)
    event.update(change)
    monkeypatch.setattr(bracket, "_prematch_event_prediction_context", lambda *a: pytest.fail("Not eligible for new forecasts"))
    _, attempts, diagnostics, keys = update(event, state=state)
    assert not keys and not attempts and diagnostics[reason] == 1
    assert diagnostics["eligible"] == 0


def test_raw_context_respects_existing_inference_budget_and_freeze_deadline():
    event = event_for()
    _, attempts, diagnostics, keys = update(event, allowed=False)
    assert not keys and not attempts and diagnostics["budget_skipped_candidates"] == 1
    tick = [NOW]
    _, attempts, diagnostics, keys = update(event, clock=lambda: tick[0], after_predict=lambda: tick.__setitem__(0, START))
    assert not keys and len(attempts) == diagnostics["fallback_invalid"] == 1


def test_current_analysis_cannot_supply_or_override_a_forecast():
    event = event_for()
    state = snapshot_for(event)
    match = state["tournaments"][0]["observed_matches"]["900"][3]
    match["current_analysis_context"].update(tour="wta", surface="grass", best_of=5,
                                              best_of_source="structured_finished_score")
    _, attempts, _, keys = update(event, state=deepcopy(state))
    assert keys and attempts[0][1]["tour"] == "atp" and attempts[0][1]["best_of"] == 3
    event.pop("groundType")
    _, attempts, diagnostics, keys = update(event, state=state)
    assert not keys and not attempts and diagnostics["missing_context"] == 1


def test_existing_strict_analysis_context_keeps_precedence(monkeypatch):
    event = event_for()
    state = snapshot_for(event)
    context = {"tour": "atp", "surface": "clay", "best_of": 3}
    state["tournaments"][0]["observed_matches"]["900"][3]["analysis_context"] = context
    monkeypatch.setattr(bracket, "_prematch_event_prediction_context", lambda *a: pytest.fail("Existing context has precedence"))
    _, attempts, diagnostics, keys = update(event, state=state)
    assert keys and attempts[0][1] == context and diagnostics["normalized_prematch_context"] == 0
