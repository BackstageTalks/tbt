"""Offline evidence gates for the bracket's separate prediction measurement."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import json
from types import SimpleNamespace

import pytest

from tbt.services import bracket
from tbt.services.bracket_observations import ObservedBracketEvents


NOW = datetime(2026, 11, 25, 10, tzinfo=timezone.utc)
START = NOW + timedelta(hours=1)
END = NOW + timedelta(hours=2)
EDITION = "12:34"


def fixture(count=1):
    matches = [{"id": str(i), "event_id": str(i), "parent_id": "", "winner_id": "",
                "players": [{"id": "10", "name": "A", "score": ""},
                            {"id": "20", "name": "B", "score": ""}],
                "analysis_context": {"tour": "atp", "surface": "hard", "best_of": 3}}
               for i in range(1, count + 1)]
    entry = {"id": EDITION, "name": "Fixture Open", "last_seen": NOW.date().isoformat(),
             "seen_rounds": [],
             "draws": [{"id": "main", "rounds": [{"name": "Final", "matches": matches}]}]}
    events = {str(i): {"id": i, "homeTeam": {"id": 10}, "awayTeam": {"id": 20},
                       "tournament": {"uniqueTournament": {"id": 12}}, "season": {"id": 34},
                       "scheduled_at": START.isoformat(), "status": {"type": "notstarted"}}
              for i in range(1, count + 1)}
    return {"tournaments": [entry]}, events


def forecast(**changes):
    return {"predicted_winner_id": "10", "probability": .62, "model_version": "existing-model",
            "quality": {"band": "medium"}, "source": "comparator",
            "generated_at": (NOW - timedelta(seconds=1)).isoformat(),
            "artifact": {"generated_at": (NOW - timedelta(hours=1)).isoformat(),
                         "cutoff_utc": NOW.replace(hour=0).isoformat()}, **changes}


def update(snapshot, events=None, statuses=None, *, at=NOW, prediction=None, feed=None):
    bracket.update_bracket_predictions(snapshot, feed or {}, events or {}, statuses or {},
                                       lambda *_: forecast(**(prediction or {})), lambda: at, lambda: True)


def record(snapshot, event="1"):
    return snapshot["tournaments"][0]["predictions"][f"{event}:10:20"]


def terminal(winner="10", *, actual=True, status="win"):
    result = {"status": status, "winner_id": winner, "provider_home_id": "10", "provider_away_id": "20"}
    if actual:
        result["actual_started_at"] = START.isoformat()
    return result


def visible(snapshot):
    return bracket.public_brackets(snapshot, NOW.date(), analysis_allowed=True)["tournaments"][0]


def receipt_fixture(snapshot, modified=NOW, etag='"fixture-etag"'):
    """Explicit fake Azure receipt; preparation itself must never create one."""
    bracket._bind_persistence_receipts(snapshot, modified, etag)


@pytest.fixture
def azure_store(monkeypatch):
    """An in-memory blob with independent reader metadata; no network or disk."""
    state = {"encoded": None, "modified": NOW, "etag": '"blob-0"', "writes": 0, "reads": 0}

    class Blob:
        def upload_blob(self, encoded, **options):
            state["writes"] += 1
            state["encoded"] = encoded
            state["etag"] = f'"blob-{state["writes"]}"'
            state["options"] = options

        def download_blob(self):
            state["reads"] += 1
            encoded = state["encoded"]
            return SimpleNamespace(
                properties=SimpleNamespace(last_modified=state["modified"], etag=state["etag"]),
                readall=lambda: encoded.encode("utf-8"),
            )

    class Store:
        def get_blob_client(self, *args):
            assert args[-1] == "feeds/bracket.json"
            return Blob()

    @contextmanager
    def storage():
        yield Store()

    monkeypatch.setattr(bracket, "_container", storage)
    monkeypatch.setattr(bracket, "_blob_service", storage)
    monkeypatch.setattr(bracket, "_container_name", lambda: "offline-tests")
    return state


def test_new_freeze_has_bound_v2_evidence_and_never_regenerates_the_contract():
    snapshot, events = fixture()
    calls = []

    def predict(*_):
        calls.append(True)
        return forecast()

    bracket.update_bracket_predictions(snapshot, {}, events, {}, predict, lambda: NOW, lambda: True)
    frozen = deepcopy(record(snapshot))
    assert frozen["audit_version"] == 2
    assert frozen["generated_at"] < frozen["frozen_at"] < frozen["scheduled_at"]
    assert frozen["prematch_evidence"] == {
        "event_id": "1", "edition_id": EDITION, "player_ids": ["10", "20"], "status": "notstarted",
        "snapshot_checked_at": NOW.isoformat(), "scheduled_at": START.isoformat(),
    }
    assert "observed_at" not in frozen["prematch_evidence"]
    bracket.update_bracket_predictions(snapshot, {}, events, {}, predict, lambda: NOW + timedelta(minutes=1), lambda: True)
    assert len(calls) == 1
    assert record(snapshot) == frozen
    assert snapshot["prediction_history"][EDITION]["predictions"]["1:10:20"] is record(snapshot)


@pytest.mark.parametrize("change", [
    {"probability": float("nan")}, {"probability": float("inf")}, {"probability": True},
    {"probability": 1.1}, {"predicted_winner_id": "99"}, {"model_version": ""},
    {"artifact": None},
    {"generated_at": (START + timedelta(minutes=1)).isoformat()},
    {"artifact": {"generated_at": END.isoformat(), "cutoff_utc": NOW.isoformat()}},
])
def test_invalid_or_future_predictions_are_not_frozen(change):
    snapshot, events = fixture()
    update(snapshot, events, prediction=change)
    assert snapshot["tournaments"][0]["predictions"] == {}


@pytest.mark.parametrize("change", [
    {"id": 999}, {"season": {"id": 999}}, {"awayTeam": {"id": 99}},
    {"status": {"type": "finished"}, "winnerCode": 1}, {"winnerCode": 1},
    {"scheduled_at": NOW.isoformat()}, {"actual_started_at": (NOW - timedelta(minutes=1)).isoformat()},
    {"actual_started_at": "invalid"},
])
def test_wrong_identity_started_or_postmatch_events_cannot_generate_predictions(change):
    snapshot, events = fixture()
    events["1"].update(change)
    update(snapshot, events)
    assert snapshot["tournaments"][0]["predictions"] == {}


def test_published_offer_with_unknown_quality_is_preserved_and_known_samples_follow_player_ids():
    snapshot, events = fixture()
    row = {"event_id": "1", "publication_status": "published", "issued_at": NOW.isoformat(),
           "player1": {"id": "20"}, "player2": {"id": "10"}, "winner_id": "20",
           "blinq_probability": .64, "model_version": "issued-model", "odds": 1.8}
    bracket.update_bracket_predictions(snapshot, {"top_daily_picks": [row]}, events, {},
                                       lambda *_: pytest.fail("A valid published offer must take precedence"),
                                       lambda: NOW, lambda: True)
    stored = record(snapshot)
    assert stored["source"] == "offer" and stored["quality"] == {"band": "unknown"}
    assert stored["generated_at_basis"] == "publication_upper_bound"
    assert stored["issued_at"] == row["issued_at"]
    assert visible(snapshot)["draws"][0]["rounds"][0]["matches"][0]["prediction"].get("odds") == stored.get("odds")

    with_samples, events = fixture()
    row["quality"] = {"player1": {"matches": 40, "surface_matches": 20},
                      "player2": {"matches": 10, "surface_matches": 4}}
    update(with_samples, events, feed={"top_daily_picks": [row]})
    stored = record(with_samples)
    assert stored["player_ids"] == ["10", "20"]
    assert [stored["quality"][key] for key in ("player1_matches", "player2_matches",
                                              "player1_surface_matches", "player2_surface_matches")] == [10, 40, 4, 20]


def test_summary_is_full_edition_and_deduplicates_visible_matches_without_hiding_exclusions():
    snapshot, events = fixture(7)
    del events["7"]
    update(snapshot, events)
    receipt_fixture(snapshot)
    statuses = {str(i): terminal() for i in (1, 2, 3)}
    statuses.update({"4": terminal("20", status="loss"), "5": terminal(actual=False, status="void")})
    update(snapshot, statuses=statuses, at=END)
    matches = snapshot["tournaments"][0]["draws"][0]["rounds"][0]["matches"]
    matches.extend([deepcopy(matches[0]), {"event_id": "", "players": [], "pending_slot": True}])
    result = visible(snapshot)
    summary = result["prediction_summary"]
    assert summary == {"correct": 3, "incorrect": 1, "evaluated": 4, "pending": 1, "excluded": 1,
                       "recorded": 6, "without_prediction": 1, "rate": .75, "yield_units": None, "yield_sample": 0}
    # Internal freeze times stay private (owner 2026-12-08, #2202).
    shown = [m["prediction"] for d in result["draws"] for r in d["rounds"] for m in r["matches"] if m.get("prediction")]
    assert shown and all(set(p) <= {"event_id", "edition_id", "player_ids", "predicted_winner_id", "probability",
                                    "outcome", "outcome_reason", "odds", "player_prices", "odds_kind",
                                    "forecast_context"} for p in shown)
    assert result["tournament_stats"][0]["items"][0]["value"] == "75,0 %"
    del matches[:4]
    assert visible(snapshot)["prediction_summary"] == summary
    hidden = bracket.public_brackets(snapshot, NOW.date())["tournaments"][0]
    assert "prediction_summary" not in hidden and "tournament_stats" not in hidden
    assert all("prediction" not in match for match in hidden["draws"][0]["rounds"][0]["matches"])


def test_invalid_stored_record_never_improves_accuracy():
    snapshot, events = fixture(2)
    update(snapshot, events)
    receipt_fixture(snapshot)
    update(snapshot, statuses={"1": terminal(), "2": terminal()}, at=END)
    record(snapshot, "2")["probability"] = float("nan")
    summary = visible(snapshot)["prediction_summary"]
    assert (summary["correct"], summary["evaluated"], summary["excluded"], summary["recorded"]) == (1, 1, 1, 2)
    assert "prediction" not in visible(snapshot)["draws"][0]["rounds"][0]["matches"][1]


def test_history_survives_seven_day_draw_pruning_and_settles_without_current_draws_or_provider_calls():
    snapshot, events = fixture()
    update(snapshot, events)
    receipt_fixture(snapshot)
    later = NOW.date() + timedelta(days=9)
    pruned, _ = bracket.build_feed({}, {}, snapshot, later,
                                  lambda *_: pytest.fail("No provider request is authorized"), 0)
    assert pruned["tournaments"] == []
    assert "1:10:20" in pruned["prediction_history"][EDITION]["predictions"]
    update(pruned, statuses={"1": terminal()}, at=END + timedelta(days=9))
    archived = pruned["prediction_history"][EDITION]
    assert bracket.prediction_summary(archived, [])["correct"] == 1
    assert archived["predictions"]["1:10:20"]["frozen_at"] == NOW.isoformat()
    pruned["tournaments"] = [{"id": EDITION, "name": "Fixture Open", "last_seen": later.isoformat(), "draws": []}]
    reopened = bracket.public_brackets(pruned, later, analysis_allowed=True)["tournaments"][0]
    assert reopened["prediction_summary"]["correct"] == 1
    assert reopened["prediction_summary"]["without_prediction"] == 0


def test_completed_match_without_actual_start_or_later_witness_stays_explicitly_pending():
    snapshot, events = fixture()
    update(snapshot, events)
    receipt_fixture(snapshot)
    update(snapshot, statuses={"1": terminal(actual=False)}, at=END)
    assert record(snapshot)["outcome"] == "pending"
    assert record(snapshot)["outcome_reason"] == "awaiting_start_evidence"
    summary = visible(snapshot)["prediction_summary"]
    assert summary["rate"] is None and summary["evaluated"] == 0
    for actual, reason in ((NOW.isoformat(), "late_freeze"), ((END + timedelta(hours=1)).isoformat(), "invalid_start_evidence")):
        separate, events = fixture()
        update(separate, events)
        receipt_fixture(separate)
        update(separate, statuses={"1": {**terminal(), "actual_started_at": actual}}, at=END)
        assert record(separate)["outcome_reason"] == reason
        assert visible(separate)["prediction_summary"]["evaluated"] == 0


def test_only_a_later_fresh_notstarted_observation_can_supply_alternative_prematch_proof():
    snapshot, raw = fixture()
    initial = ObservedBracketEvents(lambda: NOW - timedelta(minutes=1))
    initial.update(raw)
    update(snapshot, initial)
    receipt_fixture(snapshot)
    assert "prematch_confirmation" not in record(snapshot)
    update(snapshot, initial, at=NOW + timedelta(minutes=2))
    assert "prematch_confirmation" not in record(snapshot), "A reused response must not gain a later observation time"

    observed_at = NOW + timedelta(minutes=5)
    later = ObservedBracketEvents(lambda: observed_at)
    later.update(raw)
    update(snapshot, later, at=NOW + timedelta(minutes=6))
    witness = record(snapshot)["prematch_confirmation"]
    assert witness["observed_at"] == observed_at.isoformat()
    assert witness["capture_started_at"] == observed_at.isoformat()
    assert witness["event_id"] == "1" and witness["edition_id"] == EDITION
    update(snapshot, statuses={"1": terminal(actual=False)}, at=END)
    assert record(snapshot)["outcome"] == "correct"
    assert record(snapshot)["settlement_evidence"]["prematch_basis"] == "later_notstarted_observation"
    assert visible(snapshot)["prediction_summary"]["rate"] == 1.0
    # Positive actual-start evidence cannot be overridden by the alternative.
    update(snapshot, statuses={"1": {**terminal(), "actual_started_at": (NOW - timedelta(seconds=1)).isoformat()}}, at=END)
    assert record(snapshot)["outcome_reason"] == "late_freeze"
    assert visible(snapshot)["prediction_summary"]["evaluated"] == 0


def test_batch_started_before_freeze_cannot_be_used_as_a_later_witness():
    snapshot, raw = fixture()
    update(snapshot, raw)
    receipt_fixture(snapshot)
    current = [NOW - timedelta(seconds=10)]
    collector = ObservedBracketEvents(lambda: current[0])
    current[0] = NOW + timedelta(seconds=20)
    collector.update(raw)
    update(snapshot, collector, at=NOW + timedelta(minutes=1))
    assert "prematch_confirmation" not in record(snapshot)
    update(snapshot, statuses={"1": terminal(actual=False)}, at=END)
    assert record(snapshot)["outcome_reason"] == "awaiting_start_evidence"


def test_repeated_terminal_tick_preserves_prediction_and_first_confirmed_result():
    snapshot, events = fixture()
    update(snapshot, events)
    receipt_fixture(snapshot)
    update(snapshot, statuses={"1": terminal()}, at=END)
    first = deepcopy(record(snapshot))
    assert first["outcome"] == "correct"
    bracket.update_bracket_predictions(snapshot, {}, {}, {"1": terminal()},
                                       lambda *_: pytest.fail("An existing prediction cannot be regenerated"),
                                       lambda: END + timedelta(hours=1), lambda: True)
    assert record(snapshot) == first


@pytest.mark.parametrize("mutate", [
    lambda events: events["1"]["awayTeam"].update(id=99),
    lambda events: events["1"].update(actual_started_at=NOW.isoformat()),
    lambda events: events["1"].update(winnerCode=1),
])
def test_mutated_or_started_provider_observations_cannot_confirm_an_old_prediction(mutate):
    snapshot, raw = fixture()
    update(snapshot, raw)
    receipt_fixture(snapshot)
    later = ObservedBracketEvents(lambda: NOW + timedelta(minutes=5))
    later.update(raw)
    mutate(later)
    update(snapshot, later, at=NOW + timedelta(minutes=6))
    assert "prematch_confirmation" not in record(snapshot)


def test_legacy_record_is_not_given_reconstructed_v2_evidence():
    snapshot, raw = fixture()
    update(snapshot, raw)
    stored = record(snapshot)
    for field in ("audit_version", "generated_at", "generated_at_basis", "scheduled_at", "prematch_evidence", "artifact", "edition_id"):
        stored.pop(field, None)
    receipt_fixture(snapshot)
    assert "first_persisted_at" not in stored
    later = ObservedBracketEvents(lambda: NOW + timedelta(minutes=5))
    later.update(raw)
    update(snapshot, later, at=NOW + timedelta(minutes=6))
    update(snapshot, statuses={"1": terminal(actual=False)}, at=END)
    assert stored["outcome"] == "pending"
    assert "prematch_confirmation" not in stored and "generated_at" not in stored
    update(snapshot, statuses={"1": terminal()}, at=END)
    assert stored["outcome"] == "correct"


def test_conflicting_active_copy_cannot_replace_archived_prediction():
    snapshot, events = fixture()
    update(snapshot, events)
    original = record(snapshot)
    altered = deepcopy(original)
    altered["predicted_winner_id"] = "20"
    snapshot["tournaments"][0]["predictions"] = {"1:10:20": altered}
    update(snapshot, statuses={"1": terminal("20")}, at=END)
    stored = record(snapshot)
    assert stored["predicted_winner_id"] == "10"
    assert stored["outcome_reason"] == "conflicting_prediction_record"
    assert visible(snapshot)["prediction_summary"]["evaluated"] == 0


def test_conflicting_confirmed_winner_is_excluded_without_rewriting_the_first_result():
    snapshot, events = fixture()
    update(snapshot, events)
    receipt_fixture(snapshot)
    update(snapshot, statuses={"1": terminal()}, at=END)
    first_evidence = deepcopy(record(snapshot)["settlement_evidence"])
    update(snapshot, statuses={"1": terminal("20", status="loss")}, at=END + timedelta(minutes=1))
    stored = record(snapshot)
    assert stored["predicted_winner_id"] == "10"
    assert stored["outcome_reason"] == "conflicting_result_evidence"
    assert stored["settlement_evidence"] == first_evidence
    assert stored["conflicting_result_evidence"]["winner_id"] == "20"
    update(snapshot, statuses={"1": terminal()}, at=END + timedelta(minutes=2))
    assert stored["outcome"] == "excluded"
    assert visible(snapshot)["prediction_summary"]["evaluated"] == 0


def test_bounded_fallback_rotation_reaches_fifth_pair_and_never_skips_issued_offers():
    snapshot, events = fixture(6)
    matches = snapshot["tournaments"][0]["draws"][0]["rounds"][0]["matches"]
    for i, match in enumerate(matches, 1):
        left, right = str(i * 10), str(i * 10 + 1)
        match["players"][0]["id"], match["players"][1]["id"] = left, right
        events[str(i)]["homeTeam"]["id"], events[str(i)]["awayTeam"]["id"] = int(left), int(right)
    offer = {"event_id": "6", "publication_status": "published", "issued_at": NOW.isoformat(),
             "player1": {"id": "60"}, "player2": {"id": "61"}, "winner_id": "60",
             "blinq_probability": .7, "model_version": "issued-model"}
    attempts = []

    def predict(pair, _):
        attempts.append(tuple(pair))
        return forecast(predicted_winner_id=pair[0]) if pair == ["50", "51"] else None

    bracket.update_bracket_predictions(snapshot, {"top_daily_picks": [offer]}, events, {}, predict,
                                       lambda: NOW, lambda: len(attempts) < 4)
    assert len(attempts) == 4 and ("50", "51") not in attempts
    assert set(snapshot["tournaments"][0]["predictions"]) == {"6:60:61"}
    first_cursor = snapshot["prediction_cursor"]
    # Persisted JSON and a normal build keep the attempt position.
    snapshot, _ = bracket.build_feed({}, {}, json.loads(json.dumps(snapshot)), NOW.date(),
                                    lambda *_: pytest.fail("No extra provider calls"), 0)
    assert snapshot["prediction_cursor"] == first_cursor
    attempts.clear()
    bracket.update_bracket_predictions(snapshot, {"top_daily_picks": [offer]}, events, {}, predict,
                                       lambda: NOW + timedelta(minutes=1), lambda: len(attempts) < 4)
    assert attempts[0] == ("50", "51") and len(attempts) == 4
    assert set(snapshot["tournaments"][0]["predictions"]) == {"5:50:51", "6:60:61"}
    cursor = snapshot["prediction_cursor"]
    bracket.update_bracket_predictions(snapshot, {}, events, {},
                                       lambda *_: pytest.fail("Settlement-only pass must not infer"),
                                       lambda: NOW + timedelta(minutes=2), lambda: False)
    assert snapshot["prediction_cursor"] == cursor


@pytest.mark.parametrize("allowed", [False, True])
def test_stale_prediction_embedded_in_draw_is_not_public_evidence(allowed):
    snapshot, _ = fixture()
    snapshot["tournaments"][0]["draws"][0]["rounds"][0]["matches"][0]["prediction"] = {
        "predicted_winner_id": "20", "probability": .99, "outcome": "correct", "odds": 9,
    }
    result = bracket.public_brackets(snapshot, NOW.date(), analysis_allowed=allowed)["tournaments"][0]
    assert "prediction" not in result["draws"][0]["rounds"][0]["matches"][0]
    if allowed:
        assert result["prediction_summary"]["without_prediction"] == 1
        assert result["prediction_summary"]["evaluated"] == 0


@pytest.mark.parametrize("revision", [None, '"previous-etag"'])
def test_snapshot_save_requires_independent_exact_readback_and_keeps_etag_guard(monkeypatch, revision):
    snapshot, events = fixture()
    update(snapshot, events)
    calls = []
    uploaded = {}

    class Blob:
        def upload_blob(self, encoded, **options):
            calls.append("upload")
            uploaded.update(payload=json.loads(encoded), options=options)

    class Container:
        def get_blob_client(self, name):
            assert name == "feeds/bracket.json"
            return Blob()

    @contextmanager
    def container():
        yield Container()

    def readback(*, bind_persistence=True):
        assert bind_persistence is False, "Exact byte comparison must precede receipt enrichment"
        calls.append("readback")
        return deepcopy(uploaded["payload"])

    monkeypatch.setattr(bracket, "_container", container)
    monkeypatch.setattr(bracket, "load_bracket_snapshot", readback)
    result = bracket.save_bracket_snapshot(snapshot, revision=revision)
    assert result == {"persisted": True, "readback_verified": True, "recorded": 1, "editions": 1,
                      "discarded_late": 0}
    assert calls == ["upload", "readback"]
    assert uploaded["options"]["overwrite"] is (revision is not None)
    if revision is not None:
        assert uploaded["options"]["etag"] == revision
        assert "match_condition" in uploaded["options"]
    monkeypatch.setattr(bracket, "load_bracket_snapshot", lambda **_: {"tournaments": []})
    with pytest.raises(ValueError, match="read-back mismatch"):
        bracket.save_bracket_snapshot(snapshot, revision=revision)


def test_v2_decision_in_memory_cannot_score_or_confirm_without_durable_receipt():
    snapshot, raw = fixture()
    update(snapshot, raw)
    assert "first_persisted_at" not in record(snapshot)
    later = ObservedBracketEvents(lambda: NOW + timedelta(minutes=5))
    later.update(raw)
    update(snapshot, later, at=NOW + timedelta(minutes=6))
    assert "prematch_confirmation" not in record(snapshot)
    update(snapshot, statuses={"1": terminal()}, at=END)
    assert record(snapshot)["outcome"] == "pending"
    assert record(snapshot)["outcome_reason"] == "awaiting_persistence_evidence"
    assert visible(snapshot)["prediction_summary"]["evaluated"] == 0


def test_loader_binds_real_blob_receipt_once_and_later_cas_preserves_it(azure_store):
    snapshot, events = fixture()
    keys = bracket.update_bracket_predictions(snapshot, {}, events, {}, lambda *_: forecast(), lambda: NOW, lambda: True)
    assert keys == {(EDITION, "1:10:20")}
    azure_store["modified"] = NOW + timedelta(seconds=2)
    bracket.save_bracket_snapshot(snapshot, revision=None, new_prediction_keys=keys, clock=lambda: NOW)
    assert "first_persisted_at" not in record(snapshot), "Upload must not pretend a receipt existed at preparation"
    raw = bracket.load_bracket_snapshot(bind_persistence=False)
    assert "first_persisted_at" not in record(raw)
    loaded, revision = bracket.load_bracket_snapshot(with_revision=True)
    first_receipt = record(loaded)["first_persisted_at"]
    first_evidence = deepcopy(record(loaded)["persistence_evidence"])
    assert first_receipt == (NOW + timedelta(seconds=3)).isoformat()
    assert first_evidence == {"source": "azure_blob_readback",
                              "blob_last_modified": (NOW + timedelta(seconds=2)).isoformat(), "etag": revision}
    update(loaded, statuses={"1": terminal()}, at=END)
    assert record(loaded)["outcome"] == "correct"
    azure_store["modified"] = END
    bracket.save_bracket_snapshot(loaded, revision=revision, clock=lambda: END)
    reread = bracket.load_bracket_snapshot()
    assert record(reread)["first_persisted_at"] == first_receipt
    assert record(reread)["persistence_evidence"] == first_evidence
    assert visible(reread)["prediction_summary"]["correct"] == 1
    assert visible(reread)["prediction_summary"]["recorded"] == 1
    assert azure_store["writes"] == 2


def test_upload_crossing_schedule_is_excluded_even_if_preupload_gate_was_timely(azure_store):
    snapshot, events = fixture()
    keys = bracket.update_bracket_predictions(snapshot, {}, events, {}, lambda *_: forecast(), lambda: NOW, lambda: True)
    azure_store["modified"] = START + timedelta(seconds=2)
    publication = bracket.save_bracket_snapshot(snapshot, revision=None, new_prediction_keys=keys,
                                                clock=lambda: START - timedelta(seconds=1))
    assert publication["discarded_late"] == 0, "The fake upload itself crosses the deadline"
    loaded = bracket.load_bracket_snapshot()
    public = visible(loaded)
    assert public["prediction_summary"]["excluded"] == 1
    assert public["prediction_summary"]["evaluated"] == 0
    assert public["draws"][0]["rounds"][0]["matches"][0]["prediction"]["outcome_reason"] == "late_publication"
    update(loaded, statuses={"1": terminal()}, at=END)
    assert record(loaded)["frozen_at"] == NOW.isoformat()
    assert record(loaded)["outcome_reason"] == "late_publication"


def test_actual_start_after_decision_but_before_blob_receipt_cannot_count_as_prematch():
    snapshot, events = fixture()
    update(snapshot, events)
    receipt_fixture(snapshot, NOW + timedelta(seconds=20))
    actual = NOW + timedelta(seconds=10)
    update(snapshot, statuses={"1": {**terminal(), "actual_started_at": actual.isoformat()}}, at=END)
    assert NOW < actual < START
    assert record(snapshot)["outcome_reason"] == "late_publication"
    assert visible(snapshot)["prediction_summary"]["evaluated"] == 0


def test_observation_after_decision_but_before_persistence_cannot_confirm_prematch():
    snapshot, raw = fixture()
    update(snapshot, raw)
    receipt_fixture(snapshot, NOW + timedelta(seconds=30))
    early = ObservedBracketEvents(lambda: NOW + timedelta(seconds=20))
    early.update(raw)
    update(snapshot, early, at=NOW + timedelta(seconds=40))
    assert "prematch_confirmation" not in record(snapshot)
    later = ObservedBracketEvents(lambda: NOW + timedelta(minutes=1))
    later.update(raw)
    update(snapshot, later, at=NOW + timedelta(minutes=2))
    assert record(snapshot)["prematch_confirmation"]["capture_started_at"] == (NOW + timedelta(minutes=1)).isoformat()
    update(snapshot, statuses={"1": terminal(actual=False)}, at=END)
    assert record(snapshot)["outcome"] == "correct"


def test_invalid_receipt_cannot_be_replaced_or_improve_accuracy():
    snapshot, raw = fixture()
    update(snapshot, raw)
    receipt_fixture(snapshot)
    record(snapshot)["first_persisted_at"] = NOW.isoformat()  # Does not match the conservative blob receipt.
    receipt_fixture(snapshot, NOW + timedelta(minutes=1), '"later-etag"')
    assert record(snapshot)["first_persisted_at"] == NOW.isoformat()
    update(snapshot, statuses={"1": terminal()}, at=END)
    assert record(snapshot)["outcome_reason"] == "invalid_prediction_record"
    assert visible(snapshot)["prediction_summary"]["excluded"] == 1
    assert visible(snapshot)["prediction_summary"]["evaluated"] == 0

def test_tournament_yield_freezes_selected_side_and_uses_only_priced_settlements():
    snapshot, events = fixture(4)
    feed = {"upcoming": [{"event_id": str(i), "player1": {"id": "20"}, "player2": {"id": "10"},
                          "match_winner_market": {"player1_odds": 1.4, "player2_odds": 2.6,
                                                  "odds_price_at": NOW.isoformat(), "odds_price_latest_at": NOW.isoformat()}} for i in (1, 2, 4)]}
    update(snapshot, events, feed=feed)
    receipt_fixture(snapshot)
    update(snapshot, statuses={"1": terminal(), "2": terminal("20", status="loss"), "3": terminal()}, at=END)
    summary = visible(snapshot)["prediction_summary"]
    assert summary["evaluated"] == 3 and summary["pending"] == 1
    assert summary["yield_sample"] == 2 and summary["yield_units"] == .6

def test_archived_publication_prices_existing_tip_only_before_freeze():
    snapshot, events = fixture(2)
    update(snapshot, events)
    receipt_fixture(snapshot)
    results = [{"event_id": str(i), "player1": {"id": "20"}, "player2": {"id": "10"},
                "market_publications": [{"market": "match_winner", "selection_id": "10", "odds": 2.4,
                                         "issued_at": (NOW + timedelta(hours=offset)).isoformat()}]}
               for i, offset in [(1, -1), (2, 1)]]
    update(snapshot, statuses={"1": terminal(), "2": terminal()}, feed={"results": results}, at=END)
    summary = visible(snapshot)["prediction_summary"]
    assert summary["evaluated"] == 2
    assert summary["yield_sample"] == 1
    assert summary["yield_units"] == 1.4

def test_imminent_qualifier_gets_only_slot_and_both_propline_prices():
    snapshot, events = fixture(2)
    events["1"]["scheduled_at"] = (NOW + timedelta(hours=5)).isoformat()
    events["2"]["scheduled_at"] = (NOW + timedelta(minutes=20)).isoformat()
    row = {"event_id": "2", "fixture": {"player1": {"id": "20"}, "player2": {"id": "10"}},
           "match_winner_market": {"source": "propline", "player1_odds": 1.65,
                                   "player2_odds": 2.4, "odds_price_at": NOW.isoformat(), "odds_price_latest_at": NOW.isoformat()}}
    remaining = iter([True, False])
    bracket.update_bracket_predictions(snapshot, {"upcoming": [row]}, events, {},
                                       lambda *_: forecast(), lambda: NOW, lambda: next(remaining))
    saved = record(snapshot, "2")
    assert saved["odds"] == 2.4
    assert saved["player_prices"] == {"10": 2.4, "20": 1.65}

@pytest.mark.parametrize("price", [None, 2.25])
def test_draw_only_prediction_with_optional_provider_quote(price):
    snapshot, events = fixture()
    calls = []

    def fetch(eid, event):
        calls.append(eid)
        if price:
            return {"player1": event["homeTeam"], "player2": event["awayTeam"],
                    "match_winner_market": {"player1_odds": price, "player2_odds": 1.7,
                                            "odds_price_at": NOW.isoformat(), "odds_price_latest_at": NOW.isoformat()}}

    bracket.update_bracket_predictions(snapshot, {}, events, {}, lambda *_: forecast(),
                                       lambda: NOW, lambda: True, fetch_prices=fetch)
    assert calls == ["1"]
    assert record(snapshot)["predicted_winner_id"] == "10"
    assert record(snapshot).get("odds") == price


@pytest.mark.parametrize("market_time", [
    {"captured_at": NOW.isoformat()},  # request time only, no source price time
    {"odds_price_at": (NOW - timedelta(hours=7)).isoformat()},  # older than max age
    {"odds_price_at": (NOW + timedelta(minutes=1)).isoformat()},  # after cutoff
    {},
])
def test_market_price_without_verified_fresh_source_time_is_not_used(market_time):
    snapshot, events = fixture()

    def fetch(eid, event):
        return {"player1": event["homeTeam"], "player2": event["awayTeam"],
                "match_winner_market": {"player1_odds": 2.25, "player2_odds": 1.7, **market_time}}

    bracket.update_bracket_predictions(snapshot, {}, events, {}, lambda *_: forecast(),
                                       lambda: NOW, lambda: True, fetch_prices=fetch)
    assert record(snapshot)["predicted_winner_id"] == "10"
    assert record(snapshot).get("odds") is None
    assert "player_prices" not in record(snapshot)


def test_retry_existing_pick_on_next_propline_board_then_settle_with_later_price():
    from retry_bracket_prices import retry
    snapshot, events = fixture()
    update(snapshot, events)
    receipt_fixture(snapshot)
    match = snapshot["tournaments"][0]["draws"][0]["rounds"][0]["matches"][0]
    for player, name in zip(match["players"], ["Alpha First", "Beta Second"]):
        player["name"] = name
    later = NOW + timedelta(minutes=5)
    quoted = (NOW + timedelta(minutes=4)).isoformat()
    board = [{"id": "999", "home_team": "Beta Second", "away_team": "Alpha First",
              "commence_time": START.isoformat(), "bookmakers": [{"key": "pinnacle", "markets": [
                  {"key": "h2h", "outcomes": [{"name": "Beta Second", "price": 1.65, "updated_at": quoted},
                                               {"name": "Alpha First", "price": 2.4, "updated_at": quoted}]}]}]}]

    class Client:
        def get(self, path, params):
            assert params == {"markets": "h2h"}
            return self.board

    client = Client()
    client.board = []
    assert retry(snapshot, client, lambda: later)["added"] == 0
    client.board = board
    assert retry(snapshot, client, lambda: later)["added"] == 1
    assert retry(snapshot, client, lambda: later)["added"] == 0
    assert record(snapshot).get("odds") is None
    assert bracket.prediction_price(record(snapshot)) == 2.4
    update(snapshot, statuses={"1": terminal()}, at=END)
    assert visible(snapshot)["prediction_summary"]["yield_units"] == 1.4
    record(snapshot)["settlement_evidence"]["actual_started_at"] = later.isoformat()
    assert bracket.prediction_price(record(snapshot)) is None


def _price_row(**market):
    return {"event_id": "1", "player1": {"id": "20"}, "player2": {"id": "10"},
            "match_winner_market": {"player1_odds": 1.7, "player2_odds": 2.25, **market}}


@pytest.mark.parametrize("stamp,expected", [
    (NOW - timedelta(hours=6), 2.25),  # exact max-age boundary is accepted
    (NOW - timedelta(hours=6, seconds=1), None),
    (NOW, 2.25),  # exact cutoff is accepted
    (NOW + timedelta(seconds=1), None),
])
def test_market_price_age_and_cutoff_boundaries(stamp, expected):
    row = _price_row(odds_price_at=stamp.isoformat(), odds_price_latest_at=stamp.isoformat())
    assert bracket._fixture_price([row], ["10", "20"], "10", NOW) == expected


def test_naive_source_time_is_rejected():
    row = _price_row(odds_price_at=NOW.replace(tzinfo=None).isoformat())
    assert bracket._fixture_price([row], ["10", "20"], "10", NOW) is None


def test_stale_quote_is_ignored_when_a_fresh_one_exists():
    old, new = (NOW - timedelta(hours=8)).isoformat(), (NOW - timedelta(hours=1)).isoformat()
    stale = _price_row(odds_price_at=old, odds_price_latest_at=old, player2_odds=3.0)
    fresh = _price_row(odds_price_at=new, odds_price_latest_at=new)
    assert bracket._fixture_price([stale, fresh], ["10", "20"], "10", NOW) == 2.25


def test_publication_issued_after_cutoff_cannot_price():
    row = {"event_id": "1", "player1": {"id": "20"}, "player2": {"id": "10"},
           "market_publications": [{"market": "match_winner", "selection_id": "10", "odds": 2.4,
                                    "issued_at": (NOW + timedelta(minutes=1)).isoformat()}]}
    assert bracket._fixture_price([row], ["10", "20"], "10", NOW) is None


def test_one_side_after_cutoff_rejects_the_pair():
    row = _price_row(odds_price_at=(NOW - timedelta(hours=1)).isoformat(),
                     odds_price_latest_at=(NOW + timedelta(seconds=1)).isoformat())
    assert bracket._fixture_price([row], ["10", "20"], "10", NOW) is None
    assert bracket._paired_market([row], ["10", "20"], NOW) is None


def test_player_prices_come_from_one_observation_only():
    t = (NOW - timedelta(hours=1)).isoformat()
    full = _price_row(odds_price_at=t, odds_price_latest_at=t)
    paired = bracket._paired_market([full], ["10", "20"], NOW)
    assert paired["prices"] == {"20": 1.7, "10": 2.25}
    half = _price_row(odds_price_at=t, odds_price_latest_at=t, player1_odds=None)
    assert bracket._paired_market([half], ["10", "20"], NOW) is None


@pytest.mark.parametrize("quote,expected", [
    ({"captured_at": NOW.isoformat(), "prices": {"10": 2.4}}, None),  # legacy retry, no source time
    ({"captured_at": NOW.isoformat(), "prices": {"10": 2.4},
      "odds_price_at": (NOW - timedelta(hours=7)).isoformat(),
      "odds_price_latest_at": (NOW - timedelta(hours=1)).isoformat()}, None),  # one side too old
    ({"captured_at": NOW.isoformat(), "prices": {"10": 2.4},
      "odds_price_at": (NOW - timedelta(hours=1)).isoformat(),
      "odds_price_latest_at": (NOW - timedelta(minutes=1)).isoformat()}, 2.4),
])
def test_stored_retry_quote_needs_source_times_and_is_not_rewritten(quote, expected):
    rec = {"predicted_winner_id": "10", "scheduled_at": START.isoformat(), "prematch_quote": dict(quote)}
    assert bracket.prediction_price(rec) == expected
    assert rec["prematch_quote"] == quote


def test_retry_without_source_time_keeps_result_but_adds_no_yield():
    from retry_bracket_prices import retry
    snapshot, events = fixture()
    update(snapshot, events)
    receipt_fixture(snapshot)
    match = snapshot["tournaments"][0]["draws"][0]["rounds"][0]["matches"][0]
    for player, name in zip(match["players"], ["Alpha First", "Beta Second"]):
        player["name"] = name
    board = [{"id": "999", "home_team": "Beta Second", "away_team": "Alpha First",
              "commence_time": START.isoformat(), "bookmakers": [{"key": "pinnacle", "markets": [
                  {"key": "h2h", "outcomes": [{"name": "Beta Second", "price": 1.65},
                                               {"name": "Alpha First", "price": 2.4}]}]}]}]

    class Client:
        def get(self, path, params):
            return board

    retry(snapshot, Client(), lambda: NOW + timedelta(minutes=5))
    assert bracket.prediction_price(record(snapshot)) is None
    update(snapshot, statuses={"1": terminal()}, at=END)
    summary = visible(snapshot)["prediction_summary"]
    assert summary["evaluated"] == 1 and summary["yield_sample"] == 0


def _retry_setup(outcome_time):
    snapshot, events = fixture()
    update(snapshot, events)
    receipt_fixture(snapshot)
    match = snapshot["tournaments"][0]["draws"][0]["rounds"][0]["matches"][0]
    for player, name in zip(match["players"], ["Alpha First", "Beta Second"]):
        player["name"] = name
    extra = {"updated_at": outcome_time} if outcome_time else {}
    board = [{"id": "999", "home_team": "Beta Second", "away_team": "Alpha First",
              "commence_time": START.isoformat(), "bookmakers": [{"key": "pinnacle", "markets": [
                  {"key": "h2h", "outcomes": [{"name": "Beta Second", "price": 1.65, **extra},
                                               {"name": "Alpha First", "price": 2.4, **extra}]}]}]}]

    class Client:
        calls = 0

        def get(self, path, params):
            Client.calls += 1
            return board
    return snapshot, Client()


@pytest.mark.parametrize("quoted", [None, (NOW - timedelta(hours=7)).isoformat()])
def test_retry_without_valid_source_time_writes_nothing_in_two_cycles(quoted):
    from retry_bracket_prices import retry
    snapshot, client = _retry_setup(quoted)
    later = NOW + timedelta(minutes=5)
    for _ in range(2):
        report = retry(snapshot, client, lambda: later)
        assert report["added"] == 0 and report["no_verified_source_time"] == 1
    assert "prematch_quote" not in record(snapshot)


def test_retry_with_valid_time_writes_once_then_stops_querying():
    from retry_bracket_prices import retry
    snapshot, client = _retry_setup((NOW + timedelta(minutes=4)).isoformat())
    later = NOW + timedelta(minutes=5)
    assert retry(snapshot, client, lambda: later)["added"] == 1
    calls = client.calls
    assert retry(snapshot, client, lambda: later)["added"] == 0
    assert client.calls == calls
    assert bracket.prediction_price(record(snapshot)) == 2.4


def test_public_issued_price_is_not_paired_even_with_equal_value():
    snapshot, events = fixture()
    update(snapshot, events)
    receipt_fixture(snapshot)
    rec = record(snapshot)
    rec["odds"] = 2.25
    rec["player_prices"] = {"10": 2.25, "20": 1.7}  # other observation, same value on picked side
    match = visible(snapshot)["draws"][0]["rounds"][0]["matches"][0]
    assert match["prediction"]["odds"] == 2.25
    assert "player_prices" not in match["prediction"]


def test_retry_report_separates_retained_unverified_legacy_quote():
    from retry_bracket_prices import retry
    snapshot, client = _retry_setup(None)
    record(snapshot)["prematch_quote"] = {"captured_at": NOW.isoformat(), "prices": {"10": 2.4}}
    report = retry(snapshot, client, lambda: NOW + timedelta(minutes=5))
    assert report["previously_priced"] == 0 and report["retained_unverified"] == 1
    assert client.calls == 0


def test_stored_slovak_price_comes_first_and_needs_no_provider_call():
    from retry_bracket_prices import retry
    later = NOW + timedelta(minutes=5)

    def prepared():
        snapshot, events = fixture()
        update(snapshot, events)
        receipt_fixture(snapshot)
        match = snapshot["tournaments"][0]["draws"][0]["rounds"][0]["matches"][0]
        for player, name in zip(match["players"], ["Alpha First", "Beta Second"]):
            player["name"] = name
        return snapshot

    def event(book, pair, **changes):
        return {"book": book, "event_id": book, "players": ["Beta Second", "Alpha First"],
                "scheduled_at": START.isoformat(), "captured_at": NOW.isoformat(),
                "source_updated_at": NOW.isoformat(), "winner": {"0": pair[0], "1": pair[1]}, **changes}

    offer = [event("nike-sk", (1.6, 2.3)), event("tipsport", (1.55, 2.4))]
    snapshot = prepared()
    unused = SimpleNamespace(get=lambda *_: pytest.fail("No provider call for a priced tip"))
    report = retry(snapshot, unused, lambda: later, offer)
    assert report["added"] == report["added_slovak"] == 1
    quote = record(snapshot)["prematch_quote"]
    # Both sides from the one bookmaker that is best for the predicted player.
    assert quote["prices"] == {"10": 2.4, "20": 1.55} and quote["odds_bookmaker"] == "Tipsport"
    assert bracket.prediction_price(record(snapshot)) == 2.4
    # A stored quote is never overwritten.
    assert retry(snapshot, unused, lambda: later, [event("nike-sk", (1.2, 4.0))])["added"] == 0
    assert record(snapshot)["prematch_quote"] == quote

    # Another player, a price older than six hours or no winner price: the ordinary board is still asked.
    for bad in (event("nike-sk", (1.6, 2.3), players=["Beta Second", "Gama Third"]),
                event("nike-sk", (1.6, 2.3), captured_at=(later - timedelta(hours=7)).isoformat(),
                      source_updated_at=(later - timedelta(hours=7, minutes=5)).isoformat()),
                {key: value for key, value in event("nike-sk", (1.6, 2.3)).items() if key != "source_updated_at"},
                {key: value for key, value in event("nike-sk", (1.6, 2.3)).items() if key != "winner"}):
        snapshot, calls = prepared(), []
        client = SimpleNamespace(get=lambda *_: calls.append(True) or [])
        assert retry(snapshot, client, lambda: later, [bad])["added"] == 0
        assert calls and "prematch_quote" not in record(snapshot)
