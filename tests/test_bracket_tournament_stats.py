from copy import deepcopy
from datetime import date, datetime, timezone

from tbt.services.bracket import public_brackets, update_bracket_predictions


DAY = date(2026, 11, 25)


def test_tournament_accuracy_dedup_and_exclude_walkover_and_late_freeze():
    now = datetime(2026, 11, 25, 10, tzinfo=timezone.utc)
    start = "2026-11-25T11:00:00+00:00"
    matches = [
        {"event_id": str(i), "players": [{"id": "10"}, {"id": "20"}],
         "analysis_context": {"scheduled_at": start}} for i in range(1, 7)
    ]
    entry = {"id": "12:34", "name": "Test", "last_seen": DAY.isoformat(),
             "draws": [{"rounds": [{"name": "Final", "matches": matches}]}]}
    snapshot = {"tournaments": [entry]}
    events = {str(i): {"id": i, "homeTeam": {"id": 10}, "awayTeam": {"id": 20},
                       "tournament": {"uniqueTournament": {"id": 12}}, "season": {"id": 34},
                       "scheduled_at": start, "status": {"type": "notstarted"}} for i in (1, 2, 3, 4, 6)}
    def predict(pair, context):
        return {"predicted_winner_id": "10", "probability": .6, "quality": {"band": "medium"},
                "model_version": "fixture", "source": "comparator", "generated_at": now.isoformat(),
                "artifact": {"generated_at": now.replace(hour=9).isoformat(),
                             "cutoff_utc": now.replace(hour=0).isoformat()}}
    for _ in range(2):
        update_bracket_predictions(snapshot, {}, events, {}, predict, lambda: now, lambda: True)
    assert len(entry["predictions"]) == 5
    from tbt.services.bracket import _bind_persistence_receipts
    _bind_persistence_receipts(snapshot, now, '"fixture-etag"')
    witness = {"provider_home_id": "10", "provider_away_id": "20", "actual_started_at": start}
    statuses = {
        "1": {**witness, "status": "win", "winner_id": "10"},
        "2": {**witness, "status": "loss", "winner_id": "20"},
        "4": {**witness, "status": "void"},
        "6": {**witness, "actual_started_at": now.isoformat(), "status": "win", "winner_id": "10"},
    }
    ended = datetime(2026, 11, 25, 12, tzinfo=timezone.utc)
    update_bracket_predictions(snapshot, {}, {}, statuses, predict, lambda: ended, lambda: True)
    result = public_brackets(snapshot, DAY, analysis_allowed=True)["tournaments"][0]["tournament_stats"]
    assert result[0]["items"][0]["value"] == "50,0 %"
    assert result[0]["items"][0]["hint"] == "1 z 2 vyhodnotených"
    assert [item["value"] for item in result[1]["items"]] == [1, 1, 1]
    assert result[2]["items"][0]["counts"] == {"correct": 1, "incorrect": 1, "pending": 1, "excluded": 2}
    assert "tournament_stats" not in public_brackets(snapshot, DAY)["tournaments"][0]




def test_round_stats_cover_archived_records_and_distinguish_zero_hits_from_no_sample():
    edition = "12:34"
    def record(event_id, name, outcome):
        return {"event_id": event_id, "player_ids": ["10", "20"], "predicted_winner_id": "10",
                "probability": .6, "model_version": "fixture", "source": "comparator",
                "frozen_at": "2026-11-25T10:00:00+00:00", "round": name, "outcome": outcome}

    active = record("4", "SF", "correct")
    snapshot = {"tournaments": [{"id": edition, "name": "Test", "last_seen": DAY.isoformat(),
                                "draws": [], "predictions": {"4:10:20": active}}],
                "prediction_history": {edition: {"predictions": {
                    "1:10:20": record("1", "Final", "pending"),
                    "2:10:20": record("2", "Qualifying Round 2", "incorrect"),
                    "3:10:20": record("3", "Round of 16", "excluded"),
                    "4:10:20": dict(active),
                    "5:10:20": record("5", "Semi-finals", "incorrect"),
                    "6:10:20": {"invalid": True},
                }}}}
    before = deepcopy(snapshot)
    visible = public_brackets(snapshot, DAY, analysis_allowed=True)["tournaments"][0]
    stats = next(section for section in visible["tournament_stats"] if section["id"] == "rounds")
    assert stats["round_counts_version"] == 1
    items = stats["items"]
    assert [item["label"] for item in items] == [
        "Qualification Round 2", "Round of 16", "Semifinals", "Final", None]
    assert [item["value"] for item in items] == ["0 z 1", "—", "1 z 2", "—", "—"]
    assert items[-2]["counts"]["pending"] == 1
    assert items[-1]["counts"]["excluded"] == 1
    for status in ("correct", "incorrect", "pending", "excluded"):
        assert sum(item["counts"][status] for item in items) == visible["prediction_summary"][status]
    assert visible["prediction_summary"]["rate"] == 1 / 3
    assert "tournament_stats" not in public_brackets(snapshot, DAY)["tournaments"][0]
    assert snapshot == before


def test_round_stats_explicitly_return_empty_list_for_no_records():
    snapshot = {"tournaments": [{"id": "12:34", "name": "Test", "last_seen": DAY.isoformat(), "draws": []}]}
    visible = public_brackets(snapshot, DAY, analysis_allowed=True)["tournaments"][0]
    rounds = next(section for section in visible["tournament_stats"] if section["id"] == "rounds")
    assert rounds == {"id": "rounds", "title": "Podľa kôl", "round_counts_version": 1, "items": []}
    assert visible["prediction_summary"]["rate"] is None


def test_standalone_fixture_uses_confirmed_offer_before_local_comparator():
    now = datetime(2026, 11, 25, 10, tzinfo=timezone.utc)
    start = "2026-11-25T11:00:00+00:00"
    match = {"event_id": "7", "players": [{"id": "10"}, {"id": "20"}]}
    entry = {"id": "12:34", "name": "Test", "last_seen": DAY.isoformat(),
             "draws": [{"rounds": [{"name": "Final", "matches": [match]}]}]}
    snapshot = {"tournaments": [entry]}
    event = {"id": 7, "homeTeam": {"id": 10}, "awayTeam": {"id": 20},
             "tournament": {"uniqueTournament": {"id": 12}}, "season": {"id": 34},
             "scheduled_at": start, "status": {"type": "notstarted"}}
    samples = {"matches": 30, "surface_matches": 15}
    feed = {"top_daily_picks": [{
        "event_id": 7, "issued_at": now.isoformat(), "publication_status": "published",
        "player1": {"id": "20"}, "player2": {"id": "10"}, "winner_id": "20",
        "blinq_probability": .62, "model_version": "fixture", "odds": 1.85,
        "quality": {"player1": samples, "player2": samples},
    }]}

    def predict(*_):
        raise AssertionError("confirmed offer takes precedence")

    # A stale notstarted status plus a positive kickoff witness cannot freeze.
    update_bracket_predictions(snapshot, feed, {"7": {**event, "actual_started_at": now.isoformat()}},
                               {}, predict, lambda: now, lambda: True)
    assert not entry["predictions"]
    update_bracket_predictions(snapshot, feed, {"7": event}, {}, predict, lambda: now, lambda: True)
    frozen = entry["predictions"]["7:10:20"]
    assert (frozen["source"], frozen["predicted_winner_id"], frozen["odds"]) == ("offer", "20", 1.85)
    from tbt.services.bracket import _bind_persistence_receipts
    _bind_persistence_receipts(snapshot, now, '"fixture-etag"')

    # A scheduled timestamp in a terminal payload is insufficient to score.
    finished = {**event, "status": {"type": "finished"}, "winnerCode": 2}
    ended = datetime(2026, 11, 25, 12, tzinfo=timezone.utc)
    update_bracket_predictions(snapshot, feed, {"7": finished}, {}, predict, lambda: ended, lambda: True)
    assert frozen["outcome"] == "pending"
    finished["actual_started_at"] = start
    update_bracket_predictions(snapshot, feed, {"7": finished}, {}, predict, lambda: ended, lambda: True)
    assert frozen["outcome"] == "correct"
    visible = public_brackets(snapshot, DAY, analysis_allowed=True)["tournaments"][0]
    hidden = public_brackets(snapshot, DAY)["tournaments"][0]
    assert visible["draws"][0]["rounds"][0]["matches"][0]["prediction"].get("odds") == frozen.get("odds")
    assert "prediction" not in hidden["draws"][0]["rounds"][0]["matches"][0]
