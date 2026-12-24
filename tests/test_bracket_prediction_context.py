"""Prediction-only reuse of canonical fixture context; no inference defaults."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from tbt.services import bracket
from tbt.services.match_status import bracket_fixture_context


NOW = datetime(2026, 11, 30, 1, tzinfo=timezone.utc)
START = NOW + timedelta(hours=5)
EDITION = "12:34"


def inputs(category="ITF Men", tour="ATP", source="inferred_atp_standard", best_of=3):
    event = {"id": 900, "homeTeam": {"id": 10, "name": "Fixture One"},
             "awayTeam": {"id": 20, "name": "Fixture Two"},
             "tournament": {"id": 120, "name": "Fixture Singles", "category": {"name": category},
                            "uniqueTournament": {"id": 12, "name": "Fixture Open"}},
             "season": {"id": 34}, "roundInfo": {"name": "Final"},
             "groundType": "Hard", "startTimestamp": int(START.timestamp()), "status": {"type": "notstarted"}}
    row = {"event_id": "900", "player1": {"id": "10"}, "player2": {"id": "20"},
           "scheduled_at": START.isoformat(), "tour": tour, "surface": "hard", "tournament": "Fixture Singles",
           "tournament_logo_id": "12", "competition": category, "round": "Final", "best_of": best_of, "best_of_source": source,
           "blinq_probability": .99, "winner_id": "20"}
    return event, row


def run(event=None, row=None, *, more_rows=(), allowed=True, offer=False):
    original, normalized = inputs()
    event, row = event if event is not None else original, row if row is not None else normalized
    feed = {"generated_at": (NOW - timedelta(hours=1)).isoformat(), "upcoming": [row, *more_rows]}
    if offer:
        feed["top_daily_picks"] = [{**row, "issued_at": NOW.isoformat(), "publication_status": "published", "model_version": "issued-model"}]
    snapshot, _ = bracket.build_feed(feed, {"events": [event]}, {}, NOW.date(), lambda *_: {}, 0)
    attempts, diagnostics = [], {"root_marker": "preserved"}

    def predict(pair, context):
        attempts.append((deepcopy(pair), deepcopy(context)))
        return {"predicted_winner_id": "10", "probability": .63, "source": "comparator", "model_version": "same-model",
                "generated_at": NOW.isoformat(), "artifact": {"generated_at": (NOW - timedelta(minutes=30)).isoformat(),
                                                              "cutoff_utc": NOW.replace(hour=0).isoformat()}}

    keys = bracket.update_bracket_predictions(snapshot, feed, {"900": event}, {}, predict,
                                               lambda: NOW, lambda: allowed, diagnostics=diagnostics)
    return snapshot, attempts, diagnostics, keys


@pytest.mark.parametrize("category,tour,source", [
    ("ITF Men", "ATP", "inferred_atp_standard"),
    ("ITF Women", "WTA", "inferred_wta_standard"),
    ("ATP Challenger", "ATP", "inferred_challenger_standard"),
    ("WTA", "WTA", "provider_payload"),
])
def test_bound_normalized_fixture_can_forecast_without_weakening_strict_analysis(category, tour, source):
    event, row = inputs(category, tour, source)
    snapshot, attempts, diagnostics, keys = run(event, row)
    assert len(attempts) == 1 and keys == {(EDITION, "900:10:20")}
    context = attempts[0][1]
    assert context == {"tour": tour.lower(), "surface": "hard", "best_of": 3,
                       "source": "normalized_feed_fixture", "best_of_source": source}
    match = snapshot["tournaments"][0]["observed_matches"]["900"][3]
    assert bracket_fixture_context(event, match, NOW) is None
    assert "analysis_context" not in match
    record = snapshot["prediction_history"][EDITION]["predictions"]["900:10:20"]
    assert record["probability"] == .63 and record["predicted_winner_id"] == "10"
    assert record["model_version"] == "same-model" and record["forecast_context"] == context
    assert "first_persisted_at" not in record and record["outcome"] == "pending"
    assert diagnostics["normalized_context"] == diagnostics["fallback_frozen"] == 1
    assert diagnostics["root_marker"] == "preserved"


@pytest.mark.parametrize("change,reason", [
    ({"best_of_source": ""}, "missing_format_source"),
    ({"best_of_source": "structured_finished_score"}, "missing_format_source"),
    ({"best_of_source": "inferred_wta_standard"}, "invalid_format_provenance"),
    ({"best_of": 5}, "invalid_format_provenance"),
    ({"best_of": 3.0}, "invalid_normalized_context"),
    ({"tour": "unknown"}, "invalid_normalized_context"),
    ({"surface": "unknown"}, "invalid_normalized_context"),
    ({"player2": {"id": "99"}}, "feed_identity_mismatch"),
    ({"edition_id": "12:99"}, "feed_edition_mismatch"),
    ({"season_id": "99"}, "feed_edition_mismatch"),
    ({"tournament_logo_id": "99"}, "feed_edition_mismatch"),
])
def test_incomplete_or_unbound_normalized_context_never_creates_a_guess(change, reason):
    event, row = inputs()
    row.update(change)
    _, attempts, diagnostics, keys = run(event, row)
    assert not attempts and not keys
    assert diagnostics["missing_context"] == 1 and diagnostics["context_" + reason] == 1


@pytest.mark.parametrize("change", [
    {"groundType": "Clay"},
    {"bestOf": 5},
    {"tournament": {"id": 120, "name": "Fixture Singles", "category": {"name": "ITF Women"},
                    "uniqueTournament": {"id": 12, "name": "Fixture Open"}}},
])
def test_live_provider_conflict_cannot_be_overridden_by_feed_context(change):
    event, row = inputs()
    event.update(change)
    _, attempts, diagnostics, keys = run(event, row)
    assert not attempts and not keys
    assert diagnostics["context_conflicting_live_context"] == 1


@pytest.mark.parametrize("name", ["Next Gen ATP Finals", "Fixture Doubles", "Fast4 Fixture"])
def test_unsupported_formats_remain_blocked_even_with_provider_source(name):
    event, row = inputs(source="provider_payload")
    row["tournament"] = name
    _, attempts, diagnostics, keys = run(event, row)
    assert not attempts and not keys
    assert diagnostics["context_unsupported_format"] == 1


def test_conflicting_normalized_copies_are_not_selected_by_feed_order():
    event, row = inputs(source="provider_payload")
    other = {**row, "best_of": 5}
    _, attempts, diagnostics, keys = run(event, row, more_rows=[other])
    assert not attempts and not keys
    assert diagnostics["context_conflicting_feed_context"] == 1


def test_normalized_atp_slam_format_keeps_canonical_bo5_provenance():
    event, row = inputs("ATP", source="inferred_atp_grand_slam_main", best_of=5)
    row["tournament"] = event["tournament"]["name"] = "Australian Open"
    _, attempts, _, keys = run(event, row)
    assert keys and attempts[0][1]["best_of"] == 5


@pytest.mark.parametrize("stored_round,stored_format,source,live_round,accepted", [
    ("Final", 5, "inferred_atp_grand_slam_main", "Qualification", False),
    ("Qualifying", 3, "inferred_atp_standard", "Final", False),
    ("Final", 5, "inferred_atp_grand_slam_main", "Quarterfinals", True),
    ("Qualifying", 3, "inferred_atp_standard", "Qualification Round 2", True),
])
def test_live_slam_round_must_not_contradict_stored_inferred_format(stored_round, stored_format, source, live_round, accepted):
    event, row = inputs("ATP", source=source, best_of=stored_format)
    row["tournament"] = event["tournament"]["name"] = "Australian Open"
    row["round"] = stored_round
    event["roundInfo"]["name"] = live_round
    _, attempts, diagnostics, keys = run(event, row)
    if accepted:
        assert keys and attempts[0][1]["best_of"] == stored_format
    else:
        assert not keys and not attempts
        assert diagnostics["context_conflicting_live_context"] == 1


@pytest.mark.parametrize("change,reason", [
    ({"status": {"type": "inprogress"}}, "provider_not_notstarted"),
    ({"actual_started_at": NOW.isoformat()}, "terminal_or_started"),
    ({"startTimestamp": int(NOW.timestamp())}, "schedule_not_future"),
])
def test_normalized_context_does_not_bypass_prestart_gates(change, reason):
    event, row = inputs()
    event.update(change)
    _, attempts, diagnostics, keys = run(event, row)
    assert not attempts and not keys
    assert diagnostics[reason] == 1
    assert diagnostics["eligible"] == 0


def test_budget_stop_reports_eligible_candidates_and_does_not_relabel_them_as_missing_context():
    _, attempts, diagnostics, keys = run(allowed=False)
    assert not attempts and not keys
    assert diagnostics["eligible"] == diagnostics["fallback_candidates"] == diagnostics["budget_skipped_candidates"] == 1
    assert diagnostics["missing_context"] == diagnostics["fallback_attempts"] == 0


def test_issued_offer_probability_keeps_existing_precedence_over_new_context_fallback():
    snapshot, attempts, diagnostics, keys = run(offer=True)
    assert not attempts and keys == {(EDITION, "900:10:20")}
    record = snapshot["prediction_history"][EDITION]["predictions"]["900:10:20"]
    assert record["source"] == "offer" and record["probability"] == .99 and record["predicted_winner_id"] == "20"
    assert diagnostics["offer_frozen"] == 1 and diagnostics["fallback_attempts"] == 0


@pytest.mark.parametrize("ground,surface,indoor", [
    ("Red clay indoor", "clay", True), ("Clay - I", "clay", True), ("Clay - O", "clay", None), ("Red clay", "clay", None),
    ("Hardcourt indoor", "indoor_hard", None), ("Hardcourt outdoor", "hard", None),
])
@pytest.mark.parametrize("explicit", [True, False])
def test_proven_clay_hall_reaches_the_forecast(ground, surface, indoor, explicit):
    event, row = inputs("ATP" if explicit else "ITF Men", source="provider_payload" if explicit else "inferred_atp_standard")
    event["groundType"], row["surface"] = ground, surface
    if explicit:
        event["bestOf"] = 3
    snapshot, attempts, _, keys = run(event, row)
    assert keys == {(EDITION, "900:10:20")}
    assert (attempts[0][1]["surface"], attempts[0][1].get("indoor")) == (surface, indoor)
    record = snapshot["tournaments"][0]["predictions"]["900:10:20"]
    assert record["forecast_context"].get("indoor") is indoor


def test_clay_hall_in_a_prematch_event_and_in_current_analysis():
    event, _ = inputs()
    event["groundType"] = "Red clay indoor"
    context, _ = bracket._prematch_event_prediction_context(event, EDITION, ["10", "20"], START)
    assert (context["surface"], context["indoor"]) == ("clay", True)
    current = bracket._current_analysis_context([], event, EDITION, bracket.observed_match(event)[3], NOW)
    assert (current["surface"], current["indoor"]) == ("clay", True)


@pytest.mark.parametrize("raw,ground,feed,hall", [
    (None, "Red clay indoor", None, True), (True, "Red clay", None, True), (None, "Red clay", True, True),
    (None, "Clay - I", False, None), (False, "Clay - I", None, None), (True, "Clay - O", None, None), (None, "Clay - O", True, None),
])
def test_contradicting_hall_witnesses_stay_unknown(raw, ground, feed, hall):
    event, row = inputs()
    event["groundType"], row["surface"], row["indoor"] = ground, "clay", feed
    if raw is not None:
        event["indoor"] = raw
    context, _ = bracket._normalized_prediction_context([row], event, EDITION, ["10", "20"])
    current = bracket._current_analysis_context([row], event, EDITION, bracket.observed_match(event)[3], NOW)
    assert context.get("indoor") is current.get("indoor") is hall


@pytest.mark.parametrize("ground,feed,hall", [("Clay - I", False, None), ("Clay - I", None, True), ("Clay - I", True, True), ("Clay", True, True)])
def test_explicit_context_is_weighed_with_the_feed_before_the_model(ground, feed, hall):
    event, row = inputs("ATP", source="provider_payload")
    event.update(groundType=ground, bestOf=3)
    row.update(surface="clay", indoor=feed)
    snapshot, attempts, _, _ = run(event, row)
    assert attempts[0][1]["surface"] == "clay" and attempts[0][1].get("indoor") is hall
    assert snapshot["tournaments"][0]["predictions"]["900:10:20"]["forecast_context"].get("indoor") is hall


@pytest.mark.parametrize("ground,feed,hall", [("Clay - O", False, None), ("Clay", None, None), ("Clay - I", None, True)])
def test_hall_is_never_inherited_from_another_match_of_the_edition(ground, feed, hall):
    first, first_row = inputs("ATP", source="provider_payload")
    first.update(groundType="Clay - I", bestOf=3)
    first_row.update(surface="clay", indoor=True)
    second, second_row = inputs("ATP")
    second.update(id=901, homeTeam={"id": 30, "name": "Fixture Three"}, awayTeam={"id": 40, "name": "Fixture Four"}, groundType=ground)
    second_row.update(event_id="901", player1={"id": "30"}, player2={"id": "40"}, winner_id="40", surface="clay", indoor=feed)
    payload = {"generated_at": (NOW - timedelta(hours=1)).isoformat(), "upcoming": [first_row, second_row]}
    snapshot, _ = bracket.build_feed(payload, {"events": [first, second]}, {}, NOW.date(), lambda *_: {}, 0)
    seen = {}
    bracket.update_bracket_predictions(snapshot, payload, {"900": first, "901": second}, {},
                                       lambda pair, context: seen.update({tuple(pair): context}), lambda: NOW, lambda: True)
    assert seen[("10", "20")]["indoor"] is True
    assert seen[("30", "40")]["surface"] == "clay" and seen[("30", "40")].get("indoor") is hall


@pytest.mark.parametrize("change,hall", [
    ({}, True), ({"edition_id": EDITION}, True), ({"edition_id": "12:99"}, None), ({"season_id": "99"}, None),
    ({"tournament_logo_id": "99"}, None), ({"surface": "indoor_hard"}, None), ({"surface": "hard"}, None),
])
@pytest.mark.parametrize("ground", ["Clay", "Clay - I"])
def test_only_a_feed_row_of_this_edition_and_court_can_prove_a_hall(change, hall, ground):
    event, row = inputs("ATP", source="provider_payload")
    event.update(groundType=ground, bestOf=3)
    row.update({"surface": "clay", "indoor": True, **change})
    _, attempts, _, _ = run(event, row)
    assert attempts[0][1]["surface"] == "clay" and attempts[0][1].get("indoor") is hall
