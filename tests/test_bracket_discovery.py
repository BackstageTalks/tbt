"""Offline bracket discovery: calendars, fairness and immutable observation time."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json

import pytest

from tbt.providers.shared_budget import SharedBudgetExhausted, SharedBudgetUnavailable
from tbt.services import bracket
from tbt.services.bracket_discovery import discover_bracket_events
from tbt.services.bracket_observations import ObservedBracketEvents, collect_bracket_events
from tbt.services.match_status import scan_match_statuses


NOW = datetime(2026, 11, 29, 23, 30, tzinfo=timezone.utc)
START = datetime(2026, 11, 30, 9, tzinfo=timezone.utc)
DAY = START.date()
EDITION = "12:34"


def feed_row(eid="900", scheduled=START):
    return {"event_id": eid, "scheduled_at": scheduled.isoformat(), "winner_id": "10",
            "player1": {"id": "10"}, "player2": {"id": "20"}}


def provider_event(eid="900", scheduled=START, **changes):
    return {"id": int(eid), "scheduled_at": scheduled.isoformat(), "status": {"type": "notstarted"},
            "homeTeam": {"id": 10, "name": "Fixture One"}, "awayTeam": {"id": 20, "name": "Fixture Two"},
            "tournament": {"id": 120, "name": "Fixture Singles", "category": {"name": "ATP"},
                           "uniqueTournament": {"id": 12, "name": "Fixture Open"}},
            "season": {"id": 34}, "roundInfo": {"name": "Final"},
            "groundType": "Hard", "bestOf": 3, **changes}


class Provider:
    """Same public methods/cache shapes as the real per-worker provider client."""
    request_limit = 24

    def __init__(self, categories=(1, 2), responses=None):
        self.categories = categories
        self.responses = responses or {}
        self.calls = []
        self.request_count = 0
        self._category_cache, self._event_cache = {}, {}

    def calendar_categories(self, day):
        self.calls.append(("calendar", day))
        if day not in self._category_cache:
            self.request_count += 1
            self._category_cache[day] = [{"category": {"id": cid}} for cid in self.categories]
        return deepcopy(self._category_cache[day])

    def category_events(self, cid, day):
        self.calls.append(("category", cid, day))
        key = (day, cid)
        if key not in self._event_cache:
            self.request_count += 1
            result = self.responses.get(key, self.responses.get(cid, []))
            if isinstance(result, Exception):
                raise result
            self._event_cache[key] = result
        return deepcopy(self._event_cache[key])

    def live_events(self):
        raise AssertionError("The already-settled cohort must not need a provider lookup")


def discover(feed=None, previous=None, events=None, provider=None, can_request=lambda: True, **kwargs):
    return discover_bracket_events(
        {"upcoming": [feed_row()]} if feed is None else feed,
        {} if previous is None else previous,
        ObservedBracketEvents(lambda: NOW) if events is None else events,
        NOW, Provider() if provider is None else provider, can_request, **kwargs,
    )


def test_calendar_midnight_targets_future_local_day_without_betting_day_filter():
    provider = Provider(categories=(1,), responses={1: [provider_event("900"), provider_event("901", NOW + timedelta(minutes=15))]})
    feed = {"upcoming": [feed_row(), feed_row("901", NOW + timedelta(minutes=15)),
                         feed_row("902", NOW - timedelta(minutes=1)),
                         feed_row("903", START + timedelta(days=1))],
            "top_daily_picks": []}
    events = ObservedBracketEvents(lambda: NOW)
    report = discover(feed=feed, provider=provider, events=events)
    assert NOW.date() != DAY
    assert (report["future_targets"], report["targets"], report["target_days"], report["matched"]) == (2, 2, 1, 2)
    assert report["status"] == "complete"
    assert provider.calls == [("calendar", DAY), ("category", 1, DAY)]
    assert set(events) == {"900", "901"}


@pytest.mark.parametrize("mode", ["empty", "observed", "unavailable"])
def test_no_target_or_same_stage_reuse_or_missing_methods_never_calls_provider(mode):
    provider = Provider()
    events = ObservedBracketEvents(lambda: NOW)
    previous = {"discovery_state": {"day_cursor": "2026-11-29", "category_cursors": {}}}
    original = deepcopy(previous)
    if mode == "observed":
        collect_bracket_events(events, [provider_event()])
    report = discover(feed={} if mode == "empty" else None, previous=previous, events=events,
                      provider=object() if mode == "unavailable" else provider,
                      can_request=lambda: pytest.fail("A skip needs no request permission"))
    assert report["status"] == {"empty": "no_targets", "observed": "already_observed", "unavailable": "unavailable"}[mode]
    assert provider.calls == [] and previous == original


def test_category_cursor_rotates_beyond_first_two_and_build_preserves_state():
    previous = {}
    first = Provider(categories=(1, 2, 3, 4, 5))
    report = discover(previous=previous, provider=first)
    assert report["category_attempts"] == 2
    assert previous["discovery_state"]["category_cursors"][DAY.isoformat()] == "2"
    rebuilt, _ = bracket.build_feed({}, {}, previous, DAY, lambda *_: pytest.fail("No cup request"), 0)
    assert rebuilt["discovery_state"] == previous["discovery_state"]
    assert rebuilt["discovery_state"] is not previous["discovery_state"]
    second = Provider(categories=(1, 2, 3, 4, 5), responses={3: [provider_event()]})
    report = discover(previous=rebuilt, provider=second)
    assert report["status"] == "complete"
    assert second.calls == [("calendar", DAY), ("category", 3, DAY)]
    assert rebuilt["discovery_state"]["category_cursors"][DAY.isoformat()] == "3"


@pytest.mark.parametrize("incomplete", [
    {"id": 900},
    provider_event(season={}),
    provider_event(tournament={"uniqueTournament": {}}),
    provider_event(awayTeam={"id": 10, "name": "Same player"}),
    provider_event(awayTeam={"id": 20}),
])
def test_fresh_receipt_without_usable_fixture_identity_does_not_suppress_discovery(incomplete):
    events = ObservedBracketEvents(lambda: NOW)
    events["900"] = incomplete
    assert events.get_observed_at("900") == NOW
    provider = Provider(categories=(1,), responses={1: [provider_event()]})
    report = discover(events=events, provider=provider)
    assert report["reused"] == 0 and report["calendar_attempts"] == 1
    assert report["status"] == "complete" and report["matched"] == 1
    assert events["900"] == provider_event()


def test_day_cursor_rotates_between_future_and_pending_archived_results_without_double_count():
    old_start = NOW - timedelta(days=2)
    pending = {"event_id": "800", "scheduled_at": old_start.isoformat(),
               "frozen_at": (old_start - timedelta(hours=1)).isoformat(), "outcome": "pending"}
    records = {"800:10:20": pending,
               "801:10:20": {**pending, "event_id": "801", "outcome": "correct"},
               "802:10:20": {**pending, "event_id": "802", "scheduled_at": (NOW - timedelta(days=8)).isoformat()}}
    archive = {"id": EDITION, "predictions": records}
    previous = {"prediction_history": {EDITION: archive}, "tournaments": [deepcopy(archive)]}
    old_day = old_start.astimezone(bracket.BRATISLAVA).date()
    first = Provider(categories=(1, 2, 3))
    report = discover(previous=previous, provider=first)
    assert (report["pending_targets"], report["future_targets"], report["targets"], report["target_days"]) == (1, 1, 2, 2)
    assert first.calls[0] == ("calendar", old_day)
    second = Provider(categories=(1, 2, 3))
    discover(previous=previous, provider=second)
    assert second.calls[0] == ("calendar", DAY)
    third = Provider(categories=(1, 2, 3))
    discover(previous=previous, provider=third)
    assert third.calls[:2] == [("calendar", old_day), ("category", 3, old_day)]
    assert records["800:10:20"] == pending, "Discovery cannot settle or rewrite a saved prediction"


def test_permission_checked_before_each_call_and_cursor_does_not_advance_on_skip():
    previous = {}
    checks = iter([True, True, False])
    provider = Provider(categories=(1, 2, 3))
    report = discover(previous=previous, provider=provider, can_request=lambda: next(checks))
    assert report["status"] == "budget_skipped" and report["budget_skipped"] is True
    assert provider.calls == [("calendar", DAY), ("category", 1, DAY)]
    assert previous["discovery_state"]["category_cursors"][DAY.isoformat()] == "1"
    unchanged = deepcopy(previous)
    empty = Provider()
    report = discover(previous=previous, provider=empty, can_request=lambda: False)
    assert report["calendar_attempts"] == report["category_attempts"] == 0
    assert empty.calls == [] and previous == unchanged


def test_configured_category_limit_cannot_raise_the_two_call_ceiling():
    provider = Provider(categories=range(1, 20))
    report = discover(provider=provider, max_category_requests=50)
    assert report["calendar_attempts"] == 1 and report["category_attempts"] == 2
    assert provider.request_count == 3


def test_existing_provider_cache_is_reused_through_public_methods():
    provider = Provider(responses={2: [provider_event()]})
    provider.calendar_categories(DAY)
    provider.category_events(1, DAY)
    before = provider.request_count
    report = discover(provider=provider)
    assert report["status"] == "complete"
    assert provider.request_count - before == 1


def test_category_failure_is_sanitized_and_does_not_starve_later_categories():
    previous = {}
    first = Provider(categories=(1, 2, 3), responses={1: ValueError("secret-token Fixture One event900")})
    report = discover(previous=previous, provider=first)
    assert report["errors"] == {"ValueError": 1} and report["category_attempts"] == 2
    assert not any(value in json.dumps(report) for value in ("secret-token", "Fixture One", "event900"))
    second = Provider(categories=(1, 2, 3), responses={3: [provider_event()]})
    assert discover(previous=previous, provider=second)["status"] == "complete"
    assert second.calls[1] == ("category", 3, DAY)


@pytest.mark.parametrize("failure", [SharedBudgetExhausted("private"), SharedBudgetUnavailable("private")])
def test_shared_budget_failure_stops_further_provider_calls(failure):
    provider = Provider(categories=(1, 2, 3), responses={1: failure})
    report = discover(provider=provider)
    assert report["status"] == "budget_paused" and report["budget_skipped"] is True
    assert report["errors"] == {type(failure).__name__: 1}
    assert provider.calls == [("calendar", DAY), ("category", 1, DAY)]


def test_conflicting_duplicate_cannot_leave_payload_or_provenance_or_be_readded():
    moment = [NOW]
    events = ObservedBracketEvents(lambda: moment[0])
    original = provider_event()
    collect_bracket_events(events, [original, deepcopy(original)])
    assert events.get_observed_at("900") == NOW
    moment[0] += timedelta(seconds=1)
    conflict = {**original, "awayTeam": {"id": 99, "name": "Different"}}
    result = collect_bracket_events(events, [original, conflict])
    assert result["conflicts"] == 1
    assert "900" not in events and events.get_observed_at("900") is None
    assert "900" not in events._observations
    collect_bracket_events(events, [original])
    events["900"] = original
    assert "900" not in events and events.get_observed_at("900") is None
    assert original["awayTeam"]["id"] == 20


def test_discovery_quarantines_conflicting_duplicates_across_category_responses():
    # Target remains absent, so both categories are visited; a different
    # incidental event appears with contradictory identity in those responses.
    events = ObservedBracketEvents(lambda: NOW)
    first = provider_event("901")
    second = {**first, "homeTeam": {"id": 99, "name": "Changed"}}
    provider = Provider(responses={1: [first], 2: [second]})
    report = discover(provider=provider, events=events)
    assert report["conflicts"] == 1 and report["observed"] == 0
    assert not events and events.get_observed_at("901") is None


def test_real_cold_start_chain_eight_terminal_picks_and_future_generic_reaches_inference():
    published = [feed_row(str(i), NOW - timedelta(hours=9)) for i in range(1, 9)]
    feed = {"top_daily_picks": published, "upcoming": [feed_row()]}
    prior_status = {"statuses": {str(i): {"status": "win", "winner_id": "10", "provider_home_id": "10",
                                         "provider_away_id": "20", "provider_status": "finished"}
                                 for i in range(1, 9)}}
    provider = Provider(categories=(1,), responses={1: [provider_event()]})
    events = ObservedBracketEvents(lambda: NOW)
    status = scan_match_statuses(feed, provider, prior_status, now=NOW, max_wall_seconds=22, bracket_events=events)
    assert status["tracked"] == status["terminal"] == 8 and status["due"] == 0
    assert not events and provider.request_count == 0
    previous = {}
    report = discover(feed=feed, previous=previous, events=events, provider=provider)
    assert report["status"] == "complete"
    snapshot, built = bracket.build_feed(feed, {"events": list(events.values())}, previous, DAY, lambda *_: {}, 0)
    assert built["unresolved_offer_rows"] == 0
    attempts = []

    def predict(pair, context):
        attempts.append((pair, context))
        return {"predicted_winner_id": "10", "probability": .63, "source": "comparator", "model_version": "fixture",
                "generated_at": NOW.isoformat(),
                "artifact": {"generated_at": (NOW - timedelta(hours=1)).isoformat(),
                             "cutoff_utc": NOW.replace(hour=0, minute=0).isoformat()}}

    keys = bracket.update_bracket_predictions(snapshot, feed, events, status["statuses"], predict,
                                               lambda: NOW, lambda: True)
    assert len(attempts) == 1 and keys == {(EDITION, "900:10:20")}
    frozen = snapshot["prediction_history"][EDITION]["predictions"]["900:10:20"]
    assert frozen["outcome"] == "pending" and "prematch_confirmation" not in frozen
    assert "first_persisted_at" not in frozen, "Discovery must not fabricate durable publication proof"
    assert status["statuses"] == prior_status["statuses"]


def test_archived_generic_prediction_receives_finished_evidence_without_an_issued_cohort():
    started = NOW - timedelta(hours=2)
    frozen_at = started - timedelta(hours=1)
    event = provider_event("800", scheduled=started)
    match = {"id": "800", "event_id": "800", "parent_id": "", "winner_id": "",
             "players": [{"id": "10", "name": "Fixture One"}, {"id": "20", "name": "Fixture Two"}]}
    previous = {"tournaments": [{"id": EDITION, "name": "Fixture Open", "draws": [
        {"id": "fixture", "rounds": [{"name": "Final", "matches": [match]}]},
    ]}]}

    def prediction(*_):
        return {"predicted_winner_id": "10", "probability": .63, "source": "comparator", "model_version": "fixture",
                "generated_at": frozen_at.isoformat(),
                "artifact": {"generated_at": frozen_at.isoformat(),
                             "cutoff_utc": frozen_at.replace(hour=0, minute=0).isoformat()}}

    bracket.update_bracket_predictions(previous, {}, {"800": event}, {}, prediction, lambda: frozen_at, lambda: True)
    bracket._bind_persistence_receipts(previous, frozen_at + timedelta(seconds=1), '"archived-fixture-etag"')
    previous["tournaments"] = []  # Presentation can disappear before the result arrives.
    events = ObservedBracketEvents(lambda: NOW)
    finished = {**event, "status": {"type": "finished"}, "winnerCode": 1, "actual_started_at": started.isoformat()}
    provider = Provider(categories=(1,), responses={1: [finished]})
    report = discover(feed={}, previous=previous, events=events, provider=provider)
    assert (report["pending_targets"], report["future_targets"], report["matched"]) == (1, 0, 1)
    bracket.update_bracket_predictions(previous, {}, events, {},
        lambda *_: pytest.fail("An archived pick must never be inferred again"), lambda: NOW, lambda: False)
    archived = previous["prediction_history"][EDITION]
    assert archived["predictions"]["800:10:20"]["outcome"] == "correct"
    assert bracket.prediction_summary(archived, [])["evaluated"] == 1
    assert previous["tournaments"] == []

def test_qualifier_without_daily_offer_is_discovered_from_draw():
    ev = provider_event()
    observed = bracket.observed_match(ev)
    previous = {"tournaments": [{"id": EDITION, "draws": [], "observed_matches": {"900": observed}}]}
    provider = Provider(responses={1: [ev]})
    report = discover_bracket_events({}, previous, ObservedBracketEvents(lambda: NOW), NOW, provider, lambda: True)
    assert report["future_targets"] == report["matched"] == 1
