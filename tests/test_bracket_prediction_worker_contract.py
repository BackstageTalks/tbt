"""Offline worker integration: frozen provenance, receipt times and publication proof."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace

import azure.functions as func
import pytest

import function_app as app
from tbt.services.bracket_observations import ObservedBracketEvents
from tbt.services import bracket as bracket_service, match_status, point_model_shadow


NOW = datetime(2026, 11, 29, 10, tzinfo=timezone.utc)
EVENT = {
    "id": 7, "homeTeam": {"id": 10}, "awayTeam": {"id": 20},
    "tournament": {"uniqueTournament": {"id": 12}}, "season": {"id": 34},
    "scheduled_at": (NOW + timedelta(hours=1)).isoformat(),
    "status": {"type": "notstarted"},
}
COMPARED = {
    "winner": {"player_id": "10"}, "confidence": {"model_probability": .67},
    "quality": {"band": "high", "player1_matches": 40, "player2_matches": 35,
                "player1_surface_matches": 20, "player2_surface_matches": 15},
    "model_version": "test-frozen-model", "generated_at": NOW.isoformat(),
    "artifact": {"generated_at": (NOW - timedelta(hours=1)).isoformat(),
                 "cutoff_utc": NOW.replace(hour=0).isoformat()},
}


def test_receipt_times_cover_assign_and_both_update_forms_without_payload_mutation():
    tick = [NOW]
    events = ObservedBracketEvents(lambda: tick[0])
    assert events.capture_started_at == NOW
    source = deepcopy(EVENT)
    events["7"] = source
    tick[0] += timedelta(seconds=1)
    events.update({"8": {**EVENT, "id": 8}})
    tick[0] += timedelta(seconds=1)
    events.update([("9", {**EVENT, "id": 9})])
    assert events.get_observed_at("7") == NOW
    assert events.get_observed_at("8") == NOW + timedelta(seconds=1)
    assert events.get_observed_at("9") == NOW + timedelta(seconds=2)
    assert source == EVENT
    assert json.loads(json.dumps(events))["7"] == EVENT
    source["status"]["type"] = "finished"
    assert events["7"]["status"]["type"] == "notstarted"
    assert events.get_observed_at("7") == NOW


def test_cached_response_keeps_first_receipt_but_new_evidence_gets_new_time():
    tick = [NOW]
    events = ObservedBracketEvents(lambda: tick[0])
    events["7"] = EVENT
    tick[0] += timedelta(seconds=10)
    events.update({"7": deepcopy(EVENT)})
    assert events.get_observed_at("7") == NOW
    events["7"] = {**EVENT, "status": {"type": "inprogress"}}
    assert events.get_observed_at("7") == tick[0]


def test_observation_cannot_attest_mutated_or_wrong_identity_payload():
    events = ObservedBracketEvents(lambda: NOW)
    events["7"] = EVENT
    events["8"] = EVENT
    assert events.get_observed_at("8") is None
    events["7"]["homeTeam"]["id"] = 99
    assert events.get_observed_at("7") is None
    events["bad-id"] = {**EVENT, "id": "bad-id"}
    assert events.get_observed_at("bad-id") is None
    assert events.get_observed_at("missing") is None


def test_observation_requires_aware_time_and_normalizes_to_utc():
    naive = ObservedBracketEvents(lambda: NOW.replace(tzinfo=None))
    naive["7"] = EVENT
    assert naive.capture_started_at is None
    assert naive.get_observed_at("7") is None
    offset = ObservedBracketEvents(lambda: NOW.astimezone(timezone(timedelta(hours=2))))
    offset["7"] = EVENT
    assert offset.get_observed_at("7") == NOW
    assert offset.get_observed_at("7").tzinfo == timezone.utc


def test_batch_capture_bound_is_immutable_and_clock_rollback_cannot_refresh_it():
    tick = [NOW]
    events = ObservedBracketEvents(lambda: tick[0])
    tick[0] += timedelta(seconds=20)
    events["7"] = EVENT
    assert events.capture_started_at == NOW
    assert events.get_observed_at("7") == NOW + timedelta(seconds=20)
    with pytest.raises(AttributeError):
        events.capture_started_at = tick[0]
    tick[0] = NOW - timedelta(seconds=1)
    events["8"] = {**EVENT, "id": 8}
    assert events.get_observed_at("8") is None


@pytest.fixture
def worker(monkeypatch):
    """Run the actual HTTP worker with every storage/provider boundary replaced."""
    calls = {"compared": 0, "saves": [], "client": None, "scan": None, "order": []}
    stored_status = {}
    model_result = deepcopy(COMPARED)
    clock = [NOW]

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock[0].astimezone(tz) if tz is not None else clock[0].replace(tzinfo=None)

    class Provider:
        def __init__(self, *args, **kwargs):
            self.request_count = 0
            self.client = SimpleNamespace(timeout=None)
            self.closed = False
            calls["client"] = self

        def close(self):
            self.closed = True

        def tournament_cup_trees(self, *args):
            raise AssertionError("Worker contract tests cannot call a provider")

    def scan(*args, **kwargs):
        calls["order"].append("scan")
        calls["scan"] = kwargs
        kwargs["bracket_events"]["7"] = deepcopy(EVENT)
        return {"statuses": {}, "schedule_updates": {}, "provider_requests": 0}

    def bracket(*args):
        calls["order"].append("build")
        return {"tournaments": [{
            "id": "12:34", "name": "Fixture Open", "last_seen": NOW.date().isoformat(),
            "draws": [{"id": "main", "rounds": [{"name": "Final", "matches": [{
                "id": "f", "event_id": "7", "parent_id": "", "winner_id": "",
                "players": [{"id": "10", "name": "One"}, {"id": "20", "name": "Two"}],
                "analysis_context": {"tour": "atp", "surface": "hard", "best_of": 3},
            }]}]}],
        }]}, {"cup_tree_attempts": 0, "cup_tree_errors": 0, "unresolved_offer_rows": 0}

    def save_status(snapshot):
        calls["order"].append("status_upload")
        stored_status.clear()
        stored_status.update(deepcopy(snapshot))
        return deepcopy(snapshot)

    def read_status():
        calls["order"].append("status_readback" if stored_status else "status_initial_read")
        return deepcopy(stored_status)

    def save_bracket(snapshot, *, revision, new_prediction_keys=(), clock=None):
        calls["order"].append("bracket_upload")
        calls["saves"].append(deepcopy(snapshot))
        records = sum(len(entry.get("predictions", {})) for entry in snapshot["tournaments"])
        return {"persisted": True, "readback_verified": True,
                "recorded": records, "editions": len(snapshot["tournaments"])}

    def compare(*args, **kwargs):
        calls["order"].append("inference")
        calls["compared"] += 1
        return deepcopy(model_result)

    monkeypatch.setenv("BLINQ_LIVE_WORKER_TOKEN", "offline-worker-test")
    monkeypatch.setattr(app, "_live_worker_token_ok", lambda req: True)
    monkeypatch.setattr(app, "datetime", FrozenDateTime)
    monkeypatch.setattr(app, "time", SimpleNamespace(monotonic=lambda: 0))
    monkeypatch.setattr(app, "_read_feed_with_confirmed_aces_ou", lambda: {})
    monkeypatch.setattr(app, "load_authority", lambda day: None)
    monkeypatch.setattr(app, "confirmed_rollover_rows", lambda *args: [])
    monkeypatch.setattr(app, "feed_with_issued_rollover", lambda feed, rows: feed)
    monkeypatch.setattr(app, "RapidTennisClient", Provider)
    monkeypatch.setattr(app, "scan_match_statuses", scan)
    monkeypatch.setattr(point_model_shadow, "enabled", lambda: False)
    monkeypatch.setattr(app, "published_ace_statistic_targets", lambda feed: {})
    monkeypatch.setattr(app, "load_match_status_snapshot", read_status)
    monkeypatch.setattr(app, "save_match_status_snapshot", save_status)
    monkeypatch.setattr(app, "load_bracket_snapshot", lambda **kwargs: ({}, "etag-before"))
    monkeypatch.setattr(app, "build_bracket_feed", bracket)
    monkeypatch.setattr(app, "save_bracket_snapshot", save_bracket)
    monkeypatch.setattr(app, "settled_archive_candidates", lambda *args: [])
    monkeypatch.setattr(app, "save_settled_results_archive", lambda rows: {"saved": 0})
    monkeypatch.setattr(app, "load_settled_results_archive", lambda: {})
    monkeypatch.setattr(app, "read_only_archive_category_counts", lambda archive: {})
    monkeypatch.setattr(app, "settle_radar_results", lambda events: {"saved": 0, "comeback": 0, "set2": 0})
    monkeypatch.setattr(app, "_load_comparator_players", lambda: {})
    monkeypatch.setattr(app, "load_pair_artifact", lambda *args, **kwargs: {})
    monkeypatch.setattr(app, "compare_from_artifact", compare)

    def run():
        request = func.HttpRequest(method="POST", url="http://offline/api/v1/internal/match-status-worker", body=b"")
        result = app.internal_match_status_worker.build().get_user_function()(request)
        return result.status_code, json.loads(result.get_body())

    return SimpleNamespace(run=run, calls=calls, compared=model_result, clock=clock, status=stored_status)


def real_bracket_storage(worker, monkeypatch):
    """Exercise the real publication gate and loader with only Azure IO replaced."""
    state = {"data": b"{}", "etag": "etag-before", "last_modified": NOW - timedelta(days=1),
             "uploads": 0, "readbacks": 0}

    class Blob:
        def upload_blob(self, data, **options):
            from azure.core import MatchConditions
            assert options == {"overwrite": True, "etag": state["etag"],
                               "match_condition": MatchConditions.IfNotModified}
            worker.calls["order"].append("bracket_upload")
            state["uploads"] += 1
            state["data"] = data.encode() if isinstance(data, str) else data
            state["etag"] = f'"offline-bracket-{state["uploads"]}"'
            state["last_modified"] = worker.clock[0].replace(microsecond=0)
            worker.calls["saves"].append(json.loads(state["data"]))
            return {"etag": state["etag"], "last_modified": state["last_modified"]}

        def download_blob(self):
            worker.calls["order"].append("bracket_readback")
            state["readbacks"] += 1
            data = state["data"]
            return SimpleNamespace(
                readall=lambda: data,
                properties=SimpleNamespace(etag=state["etag"], last_modified=state["last_modified"]),
            )

    blob = Blob()

    @contextmanager
    def container():
        yield SimpleNamespace(get_blob_client=lambda name: blob)

    @contextmanager
    def service():
        yield SimpleNamespace(get_blob_client=lambda container_name, name: blob)

    monkeypatch.setattr(bracket_service, "_container", container)
    monkeypatch.setattr(bracket_service, "_blob_service", service)
    monkeypatch.setattr(bracket_service, "_container_name", lambda: "offline-container")
    monkeypatch.setattr(app, "save_bracket_snapshot", bracket_service.save_bracket_snapshot)
    return state


@pytest.fixture
def calendar_worker(worker, monkeypatch):
    """Real scan/build/prediction/publication for the midnight, terminal-offer gap."""
    now = NOW.replace(hour=23, minute=30)  # 00:30 next calendar day in Bratislava.
    worker.clock[0] = now
    worker.compared["generated_at"] = now.isoformat()
    upcoming_at = (NOW + timedelta(days=1, hours=2)).isoformat()
    upcoming = [{
        "event_id": str(7 + index), "scheduled_at": upcoming_at,
        "player1": {"id": str(10 + index * 2), "name": f"Upcoming A {index}"},
        "player2": {"id": str(20 + index * 2), "name": f"Upcoming B {index}"},
        "tour": "atp", "surface": "hard", "round_name": "Final",
    } for index in range(79)]
    issued = [{
        "event_id": str(201 + index), "market": "match_winner", "publication_status": "published",
        "scheduled_at": NOW.replace(hour=17).isoformat(),
        "issued_at": NOW.replace(hour=7).isoformat(),
        "player1": {"id": str(301 + index * 2), "name": f"Issued A {index}"},
        "player2": {"id": str(302 + index * 2), "name": f"Issued B {index}"},
        "winner_id": str(301 + index * 2), "selection_id": str(301 + index * 2),
    } for index in range(8)]
    feed = {"date": NOW.date().isoformat(), "top_daily_picks": issued, "upcoming": upcoming}
    terminal = {row["event_id"]: {
        "status": "win", "winner_id": row["winner_id"], "provider_status": "finished",
        "provider_home_id": row["player1"]["id"], "provider_away_id": row["player2"]["id"],
        "checked_at": NOW.replace(hour=20).isoformat(), "profit_units": .8,
    } for row in issued}
    worker.status.update({"statuses": deepcopy(terminal), "schedule_updates": {}})

    def event(row):
        return {
            "id": int(row["event_id"]), "homeTeam": deepcopy(row["player1"]),
            "awayTeam": deepcopy(row["player2"]), "status": {"type": "notstarted"},
            "scheduled_at": row["scheduled_at"], "groundType": "Hardcourt outdoor", "bestOf": 3,
            "tournament": {"id": 1200, "name": "Offline Calendar Open",
                           "uniqueTournament": {"id": 12, "name": "Offline Calendar Open"},
                           "category": {"id": 1, "name": "ATP"}},
            "season": {"id": 34}, "roundInfo": {"name": "Final"},
        }

    state = {"feed": feed, "event": event, "events": [event(upcoming[0])], "daily_events": [],
             "elapsed": 0.0, "after_scan_elapsed": 0.0, "scan_spent": 0,
             "after_calendar_elapsed": None, "after_category_elapsed": None,
             "budget_paused": False}
    base_provider = app.RapidTennisClient

    class CalendarProvider(base_provider):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.calendar_calls, self.category_calls, self.cup_calls, self.daily_calls = [], [], [], []

        def request(self, name):
            assert self.request_count < self.request_limit, "Provider headroom exceeded"
            if name != "issued_calendar":
                assert state["elapsed"] < 11.0, "A request started after the discovery deadline"
            self.request_count += 1
            worker.calls["order"].append(name)

        def calendar_categories(self, day):
            self.request("calendar")
            self.calendar_calls.append(day)
            if state["after_calendar_elapsed"] is not None:
                state["elapsed"] = state["after_calendar_elapsed"]
            return [{"id": 1, "name": "ATP"}, {"id": 2, "name": "WTA"}]

        def category_events(self, category_id, day):
            self.request("category")
            self.category_calls.append((category_id, day))
            if state["after_category_elapsed"] is not None:
                state["elapsed"] = state["after_category_elapsed"]
            return deepcopy(state["events"] if category_id == 1 else [])

        def tournament_cup_trees(self, tournament, season):
            self.request("cup")
            self.cup_calls.append((tournament, season))
            return {}  # Partial draw uses only observed, identified provider matches.

        def events_for_status_day(self, day, **kwargs):
            self.request("issued_calendar")
            self.daily_calls.append((day, kwargs))
            return deepcopy(state["daily_events"])

    def real_scan(feed, provider, previous, **kwargs):
        worker.calls["order"].append("scan")
        worker.calls["scan"] = kwargs
        result = match_status.scan_match_statuses(feed, provider, previous, now=worker.clock[0], **kwargs)
        state["elapsed"] = state["after_scan_elapsed"]
        provider.request_count += state["scan_spent"]
        result["provider_requests"] += state["scan_spent"]
        result["budget_paused"] = state["budget_paused"] or result["budget_paused"]
        return result

    def real_build(*args):
        worker.calls["order"].append("build")
        return bracket_service.build_feed(*args)

    monkeypatch.setattr(app, "time", SimpleNamespace(monotonic=lambda: state["elapsed"]))
    monkeypatch.setattr(app, "RapidTennisClient", CalendarProvider)
    monkeypatch.setattr(app, "scan_match_statuses", real_scan)
    monkeypatch.setattr(app, "build_bracket_feed", real_build)
    monkeypatch.setattr(app, "_read_feed_with_confirmed_aces_ou", lambda: state["feed"])
    state["storage"] = real_bracket_storage(worker, monkeypatch)
    return SimpleNamespace(worker=worker, state=state, terminal=terminal)


def test_worker_preserves_prediction_and_artifact_times_and_reports_verified_counts(worker):
    code, payload = worker.run()
    assert code == 200
    assert worker.calls["compared"] == 1
    record = worker.calls["saves"][0]["tournaments"][0]["predictions"]["7:10:20"]
    assert record["generated_at"] == COMPARED["generated_at"]
    assert record["artifact"] == COMPARED["artifact"]
    assert record["outcome"] == "pending"
    assert payload["brackets"]["status"] == "verified"
    assert payload["brackets"]["recorded"] == 1
    assert payload["brackets"]["editions"] == 1
    assert payload["brackets"]["inference_attempts"] == 1
    diagnostics = payload["brackets"]["prediction_diagnostics"]
    assert diagnostics["can_compare_calls"] == 1
    assert diagnostics["budget_stop_reason"] is None
    assert diagnostics["preparation_elapsed_ms"] == 0
    assert payload["brackets_readback_verified"] is True
    observed = worker.calls["scan"]["bracket_events"]
    assert isinstance(observed, ObservedBracketEvents)
    assert observed.get_observed_at("7") == NOW
    assert observed.capture_started_at == NOW
    assert worker.calls["client"].closed is True
    assert worker.calls["client"].request_count == 0


@pytest.mark.parametrize("field", ["generated_at", "artifact_generated_at", "cutoff_utc"])
def test_worker_keeps_future_provenance_so_validator_rejects_it(worker, field):
    future = (NOW + timedelta(minutes=1)).isoformat()
    if field == "generated_at":
        worker.compared["generated_at"] = future
    elif field == "artifact_generated_at":
        worker.compared["artifact"]["generated_at"] = future
    else:
        worker.compared["artifact"]["cutoff_utc"] = future
    code, payload = worker.run()
    assert code == 200
    assert worker.calls["compared"] == 1
    assert payload["brackets"]["readback_verified"] is True
    assert payload["brackets"]["recorded"] == 0


@pytest.mark.parametrize("failure", [ValueError("readback mismatch"), OSError("storage unavailable")])
def test_bracket_publication_failure_is_visible_without_blocking_other_settlements(worker, monkeypatch, failure):
    def fail(*args, **kwargs):
        raise failure
    monkeypatch.setattr(app, "save_bracket_snapshot", fail)
    code, payload = worker.run()
    assert code == 200  # Existing Telegram/results workflows still receive their successful status.
    assert payload["schedule_readback_verified"] is True
    assert payload["brackets_readback_verified"] is False
    assert payload["brackets"]["status"] == "error"
    assert payload["brackets"]["phase"] == "publish"
    assert payload["brackets"]["error"] == type(failure).__name__
    assert payload["brackets"]["readback_verified"] is False
    assert "recorded" not in payload["brackets"]


def test_upload_without_readback_receipt_cannot_be_reported_verified(worker, monkeypatch):
    monkeypatch.setattr(app, "save_bracket_snapshot", lambda *args, **kwargs: None)
    code, payload = worker.run()
    assert code == 200
    assert payload["brackets"]["status"] == "error"
    assert payload["brackets_readback_verified"] is False


def test_bracket_refresh_failure_is_not_silently_omitted(worker, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("offline fixture refresh error")
    monkeypatch.setattr(app, "build_bracket_feed", fail)
    code, payload = worker.run()
    assert code == 200
    assert payload["brackets"]["status"] == "error"
    assert payload["brackets"]["phase"] == "refresh"
    assert payload["brackets_readback_verified"] is False
    assert worker.calls["compared"] == 0
    assert not worker.calls["saves"]


def test_preparation_failure_does_not_publish_a_partially_prepared_snapshot(worker, monkeypatch):
    def fail(*args, **kwargs):
        raise ValueError("offline preparation error")
    monkeypatch.setattr(app, "update_bracket_predictions", fail)
    code, payload = worker.run()
    assert code == 200
    assert payload["schedule_readback_verified"] is True
    assert payload["brackets"]["phase"] == "prepare"
    assert payload["brackets"]["status"] == "error"
    assert payload["brackets_readback_verified"] is False
    assert not worker.calls["saves"]


def test_slow_archive_cannot_starve_predictions_prepared_before_storage(worker, monkeypatch):
    elapsed = [0]
    monkeypatch.setattr(app, "time", SimpleNamespace(monotonic=lambda: elapsed[0]))
    storage = real_bracket_storage(worker, monkeypatch)

    def slow_archive(rows):
        worker.calls["order"].append("slow_archive")
        elapsed[0] = 30
        worker.clock[0] = NOW + timedelta(seconds=30)
        return {"saved": 0}

    monkeypatch.setattr(app, "save_settled_results_archive", slow_archive)
    code, payload = worker.run()
    assert code == 200
    order = worker.calls["order"]
    assert order.index("scan") < order.index("build") < order.index("inference")
    assert order.index("inference") < order.index("status_upload") < order.index("status_readback")
    assert order.index("status_readback") < order.index("slow_archive") < order.index("bracket_upload")
    assert worker.calls["compared"] == 1, "Reconciliation after storage must not infer a second time"
    assert payload["brackets"]["recorded"] == 1
    assert payload["brackets"]["discarded_late"] == 0
    assert payload["brackets_readback_verified"] is True
    assert storage["uploads"] == 1 and storage["readbacks"] >= 1
    persisted = bracket_service.load_bracket_snapshot()
    record = persisted["prediction_history"]["12:34"]["predictions"]["7:10:20"]
    assert record["frozen_at"] == NOW.isoformat()
    assert datetime.fromisoformat(record["first_persisted_at"]) == storage["last_modified"] + timedelta(seconds=1)
    assert datetime.fromisoformat(record["first_persisted_at"]) < datetime.fromisoformat(EVENT["scheduled_at"])


def test_archive_crossing_start_discards_new_unpublished_comparator_prediction(worker, monkeypatch):
    storage = real_bracket_storage(worker, monkeypatch)

    def slow_archive(rows):
        worker.calls["order"].append("slow_archive")
        worker.clock[0] = NOW + timedelta(hours=1, seconds=1)
        return {"saved": 0}

    monkeypatch.setattr(app, "save_settled_results_archive", slow_archive)
    code, payload = worker.run()
    assert code == 200
    order = worker.calls["order"]
    assert order.index("inference") < order.index("slow_archive") < order.index("bracket_upload")
    assert worker.calls["compared"] == 1
    assert payload["brackets"]["status"] == "verified"
    assert payload["brackets"]["discarded_late"] == 1
    assert payload["brackets"]["recorded"] == 0
    assert payload["brackets_readback_verified"] is True
    assert storage["uploads"] == 1 and storage["readbacks"] >= 1
    persisted = bracket_service.load_bracket_snapshot()
    assert not persisted["tournaments"][0]["predictions"]
    assert not persisted["prediction_history"]["12:34"]["predictions"]
    public = bracket_service.public_brackets(persisted, worker.clock[0].date(), analysis_allowed=True)
    summary = public["tournaments"][0]["prediction_summary"]
    assert (summary["recorded"], summary["evaluated"], summary["pending"], summary["without_prediction"]) == (0, 0, 0, 1)
    match = public["tournaments"][0]["draws"][0]["rounds"][0]["matches"][0]
    assert "prediction" not in match


def test_failed_status_readback_never_publishes_prepared_bracket_predictions(worker, monkeypatch):
    monkeypatch.setattr(app, "load_match_status_snapshot", lambda: {})
    code, payload = worker.run()
    assert code == 503
    assert payload["error"] == "match_status_storage_unavailable"
    assert worker.calls["compared"] == 1  # Prepared in memory only.
    assert not worker.calls["saves"]


def test_preparation_still_caps_inference_at_ten_pairs(worker, monkeypatch):
    original_build = app.build_bracket_feed
    original_scan = app.scan_match_statuses

    def build(*args):
        snapshot, report = original_build(*args)
        matches = snapshot["tournaments"][0]["draws"][0]["rounds"][0]["matches"]
        first = matches[0]
        matches[:] = [{**deepcopy(first), "id": str(eid), "event_id": str(eid)} for eid in range(7, 21)]
        return snapshot, report

    def scan(*args, **kwargs):
        snapshot = original_scan(*args, **kwargs)
        kwargs["bracket_events"].update({str(eid): {**EVENT, "id": eid} for eid in range(8, 21)})
        return snapshot

    monkeypatch.setattr(app, "build_bracket_feed", build)
    monkeypatch.setattr(app, "scan_match_statuses", scan)
    code, payload = worker.run()
    assert code == 200
    assert worker.calls["compared"] == 10
    assert payload["brackets"]["inference_attempts"] == 10
    assert payload["brackets"]["recorded"] == 10
    assert payload["brackets"]["prediction_diagnostics"]["budget_stop_reason"] == "pair_limit"


def test_inference_keeps_existing_wall_and_provider_limits(worker, monkeypatch):
    ticks = iter([0])
    monkeypatch.setattr(app, "time", SimpleNamespace(monotonic=lambda: next(ticks, 20)))
    code, payload = worker.run()
    assert code == 200
    assert worker.calls["compared"] == 0
    assert payload["brackets"]["recorded"] == 0
    assert payload["brackets"]["inference_attempts"] == 0
    assert payload["brackets"]["prediction_diagnostics"]["budget_stop_reason"] == "worker_deadline"
    assert worker.calls["scan"]["max_wall_seconds"] == 22.0
    assert worker.calls["scan"]["max_near_checks"] == 20
    client = worker.calls["client"]
    assert (client.request_limit, client.retry_attempts, client.client.timeout) == (24, 1, 4.0)


def test_prediction_diagnostics_distinguish_local_preparation_deadline(worker, monkeypatch):
    elapsed = [0.0]
    original = app.update_bracket_predictions

    def update(*args, **kwargs):
        elapsed[0] = 5.1
        return original(*args, **kwargs)

    monkeypatch.setattr(app, "time", SimpleNamespace(monotonic=lambda: elapsed[0]))
    monkeypatch.setattr(app, "update_bracket_predictions", update)
    code, payload = worker.run()
    assert code == 200 and worker.calls["compared"] == 0
    diagnostics = payload["brackets"]["prediction_diagnostics"]
    assert diagnostics["can_compare_calls"] == 1
    assert diagnostics["budget_stop_reason"] == "preparation_deadline"
    assert diagnostics["preparation_elapsed_ms"] == 5100


def test_no_prediction_context_is_distinct_from_exhausted_inference_budget(worker, monkeypatch):
    original = app.build_bracket_feed

    def build(*args):
        snapshot, report = original(*args)
        snapshot["tournaments"][0]["draws"][0]["rounds"][0]["matches"][0].pop("analysis_context")
        return snapshot, report

    monkeypatch.setattr(app, "build_bracket_feed", build)
    code, payload = worker.run()
    assert code == 200 and worker.calls["compared"] == 0
    diagnostics = payload["brackets"]["prediction_diagnostics"]
    assert diagnostics["can_compare_calls"] == 0
    assert diagnostics["budget_stop_reason"] is None
    assert payload["brackets"]["recorded"] == 0


@pytest.mark.parametrize("category,tour", [("ITF Men", "atp"), ("ITF Women", "wta")])
def test_normalized_feed_context_reaches_persisted_forecast_without_changing_issued_cohort(
        calendar_worker, monkeypatch, category, tour):
    worker, state = calendar_worker.worker, calendar_worker.state
    event = state["events"][0]
    event.pop("bestOf")
    event["tournament"]["category"]["name"] = category
    row = state["feed"]["upcoming"][0]
    row.update(tour=tour.upper(), tournament="Offline Calendar Open", tournament_logo_id="12",
               competition="ITF", round="Final", best_of=3, best_of_source=f"inferred_{tour}_standard")
    before = deepcopy(state["feed"])
    compare = app.compare_from_artifact

    def checked_compare(*args, **kwargs):
        assert kwargs["tour"] == tour and kwargs["best_of"] == 3 and kwargs["surface"] == "hard"
        return compare(*args, **kwargs)

    monkeypatch.setattr(app, "compare_from_artifact", checked_compare)
    code, payload = worker.run()
    assert code == 200 and payload["brackets"]["recorded"] == 1
    assert payload["brackets"]["inference_attempts"] == worker.calls["compared"] == 1
    assert payload["brackets"]["prediction_diagnostics"]["budget_stop_reason"] is None
    assert payload["brackets_readback_verified"] is True
    assert payload["tracked"] == payload["terminal"] == 8
    assert payload["statuses"] == calendar_worker.terminal and state["feed"] == before
    record = bracket_service.load_bracket_snapshot()["prediction_history"]["12:34"]["predictions"]["7:10:20"]
    assert record["source"] == "comparator" and record["probability"] == .67
    assert record["outcome"] == "pending"


def test_generic_upcoming_gets_persisted_prediction_when_all_eight_issued_picks_are_terminal(calendar_worker):
    worker, state = calendar_worker.worker, calendar_worker.state
    original_feed = deepcopy(state["feed"])
    assert len(match_status.prediction_rows(state["feed"], now=worker.clock[0])) == 8
    code, payload = worker.run()
    assert code == 200
    assert payload["tracked"] == payload["terminal"] == 8
    assert payload["due"] == payload["newly_resolved"] == 0
    assert payload["statuses"] == calendar_worker.terminal
    assert state["feed"] == original_feed, "Bracket discovery cannot change issued offers or their KPI cohort"
    discovery = payload["brackets"]["discovery"]
    client = worker.calls["client"]
    assert discovery["future_targets"] == 79
    assert discovery["matched"] == discovery["observed"] == 1
    assert discovery["calendar_attempts"] == len(client.calendar_calls) == 1
    assert discovery["category_attempts"] == len(client.category_calls) == 2
    assert client.calendar_calls == [worker.clock[0].astimezone(bracket_service.BRATISLAVA).date()]
    assert client.daily_calls == []
    assert payload["provider_requests"] == client.request_count == 4  # Calendar + two categories + one draw.
    assert payload["brackets"]["inference_attempts"] == worker.calls["compared"] == 1
    assert payload["brackets"]["recorded"] == 1
    assert payload["brackets_readback_verified"] is True
    assert state["storage"]["uploads"] == 1 and state["storage"]["readbacks"] >= 1
    persisted = bracket_service.load_bracket_snapshot()
    record = persisted["prediction_history"]["12:34"]["predictions"]["7:10:20"]
    assert record["source"] == "comparator" and record["probability"] == .67
    assert record["outcome"] == "pending"
    assert datetime.fromisoformat(record["first_persisted_at"]) < datetime.fromisoformat(record["scheduled_at"])
    assert persisted["discovery_state"]


@pytest.mark.parametrize("category,tour", [("ITF Men", "atp"), ("ITF Women", "wta"), ("ATP Challenger", "atp")])
def test_extra_observed_future_match_without_feed_row_reaches_persisted_forecast(calendar_worker, category, tour):
    worker, state = calendar_worker.worker, calendar_worker.state
    # The category response also contains a new fixture absent from the issued
    # and upcoming feed. Its edition is already identified by the original row.
    event = deepcopy(state["events"][0])
    event.update(id=900, homeTeam={"id": 910, "name": "Discovered One"},
                 awayTeam={"id": 920, "name": "Discovered Two"})
    event.pop("bestOf")
    event["tournament"]["category"]["name"] = category
    state["events"][0].update(status={"type": "finished"}, winnerCode=1)
    state["events"][0].pop("bestOf")  # No explicit edition context to inherit.
    state["events"].append(event)
    worker.compared["winner"]["player_id"] = "910"
    before = deepcopy(state["feed"])
    assert all(row["event_id"] != "900" for row in state["feed"]["upcoming"])

    code, payload = worker.run()
    assert code == 200 and payload["brackets"]["recorded"] == 1
    assert payload["brackets"]["inference_attempts"] == worker.calls["compared"] == 1
    assert payload["brackets"]["prediction_diagnostics"]["normalized_prematch_context"] == 1
    assert payload["brackets_readback_verified"] is True
    assert payload["provider_requests"] == worker.calls["client"].request_count == 4
    assert payload["tracked"] == payload["terminal"] == 8
    assert payload["statuses"] == calendar_worker.terminal and state["feed"] == before
    record = bracket_service.load_bracket_snapshot()["prediction_history"]["12:34"]["predictions"]["900:910:920"]
    assert record["source"] == "comparator" and record["probability"] == .67 and record["outcome"] == "pending"
    assert record["forecast_context"]["source"] == "normalized_prematch_event"
    assert record["forecast_context"]["tour"] == tour and record["forecast_context"]["best_of"] == 3
    assert datetime.fromisoformat(record["first_persisted_at"]) < datetime.fromisoformat(record["scheduled_at"])


@pytest.mark.parametrize("gate", ["deadline", "request_cap", "shared_budget"])
def test_discovery_budget_skip_does_not_claim_generated_predictions(calendar_worker, gate):
    worker, state = calendar_worker.worker, calendar_worker.state
    if gate == "deadline":
        state["after_scan_elapsed"] = 11.0
    elif gate == "request_cap":
        state["scan_spent"] = 24
    else:
        state["budget_paused"] = True
    code, payload = worker.run()
    assert code == 200
    client = worker.calls["client"]
    assert client.calendar_calls == client.category_calls == client.cup_calls == []
    assert payload["brackets"]["discovery"]["status"] == "budget_skipped"
    assert payload["brackets"]["discovery"]["budget_skipped"] is True
    assert payload["brackets"]["inference_attempts"] == worker.calls["compared"] == 0
    assert payload["brackets"]["recorded"] == 0
    assert payload["provider_requests"] == state["scan_spent"]
    assert payload["tracked"] == payload["terminal"] == 8
    assert payload["statuses"] == calendar_worker.terminal


def test_discovery_last_request_slot_does_not_overrun_into_category_or_cup_fetch(calendar_worker):
    worker, state = calendar_worker.worker, calendar_worker.state
    state["scan_spent"] = 23
    code, payload = worker.run()
    assert code == 200
    client = worker.calls["client"]
    assert len(client.calendar_calls) == 1
    assert client.category_calls == client.cup_calls == []
    assert payload["provider_requests"] == client.request_count == 24
    assert payload["brackets"]["discovery"]["budget_skipped"] is True
    assert payload["brackets"]["inference_attempts"] == payload["brackets"]["recorded"] == 0


def test_discovery_stops_requests_at_deadline_but_keeps_observed_prediction_within_inference_window(calendar_worker):
    worker, state = calendar_worker.worker, calendar_worker.state
    state["after_scan_elapsed"] = 10.0
    state["after_category_elapsed"] = 14.0  # Existing four-second provider timeout budget.
    code, payload = worker.run()
    assert code == 200
    client = worker.calls["client"]
    assert len(client.calendar_calls) == len(client.category_calls) == 1
    assert client.cup_calls == []
    assert payload["provider_requests"] == client.request_count == 2
    assert payload["brackets"]["discovery"]["budget_skipped"] is True
    assert payload["brackets"]["inference_attempts"] == payload["brackets"]["recorded"] == 1
    assert payload["brackets_readback_verified"] is True


def test_issued_prestart_calendar_shares_generic_event_without_extra_discovery_requests(calendar_worker):
    worker, state = calendar_worker.worker, calendar_worker.state
    generic = deepcopy(state["feed"]["upcoming"][0])
    issued = {
        **deepcopy(generic), "event_id": "107", "market": "match_winner", "publication_status": "published",
        "scheduled_at": (worker.clock[0] + timedelta(minutes=30)).isoformat(),
        "player1": {"id": "30", "name": "Issued Upcoming A"},
        "player2": {"id": "40", "name": "Issued Upcoming B"},
        "winner_id": "30", "selection_id": "30", "model_version": "issued-model", "blinq_probability": .64,
        "generated_at": (worker.clock[0] - timedelta(minutes=20)).isoformat(),
        "issued_at": (worker.clock[0] - timedelta(minutes=15)).isoformat(),
    }
    state["feed"] = {"top_daily_picks": [issued], "upcoming": [generic]}
    state["daily_events"] = [state["event"](issued), state["event"](generic)]
    worker.status.clear()
    worker.status.update({"statuses": {}, "schedule_updates": {}})
    code, payload = worker.run()
    assert code == 200
    assert payload["tracked"] == payload["prestart_verified"] == 1
    assert payload["terminal"] == payload["due"] == 0
    assert set(payload["schedule_updates"]) == {"107"}
    assert payload["statuses"] == {}
    client = worker.calls["client"]
    assert len(client.daily_calls) == 1
    assert client.calendar_calls == client.category_calls == []
    discovery = payload["brackets"]["discovery"]
    assert discovery["status"] == "already_observed"
    assert discovery["calendar_attempts"] == discovery["category_attempts"] == 0
    observed = worker.calls["scan"]["bracket_events"]
    assert set(observed) == {"7", "107"}
    assert observed.get_observed_at("7") == observed.get_observed_at("107") == worker.clock[0]
    assert payload["provider_requests"] == client.request_count == 2  # Existing issued calendar + one cup tree.
    assert worker.calls["compared"] == 1
    assert payload["brackets"]["recorded"] == 2
    assert payload["brackets_readback_verified"] is True
    persisted = bracket_service.load_bracket_snapshot()
    records = persisted["prediction_history"]["12:34"]["predictions"]
    assert records["7:10:20"]["source"] == "comparator"
    assert records["107:30:40"]["source"] == "offer"


@pytest.fixture
def readback(monkeypatch):
    """Use the real worker-token gate and prohibit mutation or calculation."""
    state = {"loads": 0, "snapshot": {}}
    monkeypatch.setenv("BLINQ_LIVE_WORKER_TOKEN", "offline-readback-token")

    def load():
        state["loads"] += 1
        return state["snapshot"]

    def forbidden(*args, **kwargs):
        raise AssertionError("Readback cannot write, infer or call a provider")

    monkeypatch.setattr(app, "load_bracket_snapshot", load)
    for name in ("save_bracket_snapshot", "update_bracket_predictions", "build_bracket_feed",
                 "RapidTennisClient", "compare_from_artifact", "_load_comparator_players",
                 "save_match_status_snapshot", "save_settled_results_archive"):
        monkeypatch.setattr(app, name, forbidden)
    monkeypatch.setattr(bracket_service, "_container", forbidden)

    def run(token="offline-readback-token"):
        headers = {"X-Blinq-Worker-Token": token} if token else {}
        request = func.HttpRequest(method="GET", url="http://offline/api/v1/internal/bracket-readback",
                                  headers=headers, body=b"")
        result = app.internal_bracket_readback.build().get_user_function()(request)
        return result.status_code, json.loads(result.get_body())

    return SimpleNamespace(run=run, state=state)


def test_bracket_readback_missing_configuration_fails_before_storage(readback, monkeypatch):
    monkeypatch.delenv("BLINQ_LIVE_WORKER_TOKEN")
    code, payload = readback.run()
    assert (code, payload) == (503, {"error": "live_worker_not_configured"})
    assert readback.state["loads"] == 0


@pytest.mark.parametrize("token", ["", "incorrect-token"])
def test_bracket_readback_rejects_missing_or_wrong_token_before_storage(readback, token):
    code, payload = readback.run(token)
    assert (code, payload) == (403, {"error": "forbidden"})
    assert readback.state["loads"] == 0


def test_bracket_readback_reports_only_validated_typed_aggregates_without_writes(readback):
    snapshot = {
        "schema": 1, "date": NOW.date().isoformat(), "tournaments": [],
        "prediction_history": {
            "private-edition-id": {"name": "Private Player Name", "predictions": {
                "private-match-id": {"outcome": "correct", "event_id": "private-event-id"},
            }},
        },
    }
    readback.state["snapshot"] = snapshot
    original = deepcopy(snapshot)
    code, payload = readback.run()
    assert code == 200
    assert payload == {
        "ok": True, "implementation": "frozen_tracking_v2_context", "snapshot_available": True,
        "date": NOW.date().isoformat(), "editions": 1, "recorded": 1,
        "summary": {"correct": 0, "incorrect": 0, "evaluated": 0, "pending": 0, "excluded": 1},
    }
    assert all(type(value) is int for value in payload["summary"].values())
    assert readback.state["loads"] == 1 and snapshot == original
    serialized = json.dumps(payload)
    assert "private-" not in serialized and "Private Player Name" not in serialized
    assert "offline-readback-token" not in serialized


def test_bracket_readback_empty_snapshot_proves_runtime_without_claiming_predictions(readback):
    code, payload = readback.run()
    assert code == 200
    assert payload["implementation"] == "frozen_tracking_v2_context"
    assert payload["snapshot_available"] is False and payload["date"] is None
    assert payload["editions"] == payload["recorded"] == 0
    assert payload["summary"] == {"correct": 0, "incorrect": 0, "evaluated": 0, "pending": 0, "excluded": 0}


def test_bracket_readback_storage_failure_is_not_reported_as_empty_success(readback, monkeypatch):
    def failed_load():
        raise OSError("offline storage failure")
    monkeypatch.setattr(app, "load_bracket_snapshot", failed_load)
    code, payload = readback.run()
    assert (code, payload) == (503, {"error": "bracket_readback_unavailable"})


def test_systemic_index_error_stops_after_first_pair_and_is_reported(worker, monkeypatch):
    original_build = app.build_bracket_feed
    original_scan = app.scan_match_statuses

    def build(*args):
        snapshot, report = original_build(*args)
        matches = snapshot["tournaments"][0]["draws"][0]["rounds"][0]["matches"]
        first = matches[0]
        matches[:] = [{**deepcopy(first), "id": str(eid), "event_id": str(eid)} for eid in range(7, 13)]
        return snapshot, report

    def scan(*args, **kwargs):
        snapshot = original_scan(*args, **kwargs)
        kwargs["bracket_events"].update({str(eid): {**EVENT, "id": eid} for eid in range(8, 13)})
        return snapshot

    def broken(*args, **kwargs):
        raise app.ComparatorIndexError("comparator index / directory mismatch")

    monkeypatch.setattr(app, "build_bracket_feed", build)
    monkeypatch.setattr(app, "scan_match_statuses", scan)
    monkeypatch.setattr(app, "load_pair_artifact", broken)
    code, payload = worker.run()
    assert code == 200
    diagnostics = payload["brackets"]["prediction_diagnostics"]
    assert payload["brackets"]["inference_attempts"] == 1
    assert diagnostics["budget_stop_reason"] == "index_unavailable"
    assert diagnostics["inference_errors"] == {"ComparatorIndexError:comparator index / directory mismatch": 1}
