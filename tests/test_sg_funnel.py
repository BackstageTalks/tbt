from datetime import datetime, timedelta, timezone
import json

from build_point_model_shadow import _freeze_sg
from pipeline import _sg_selection_counts


def test_paused_pool_is_separate_from_live_and_unknown_is_not_zero():
    sets = {"market": "sets", "event_id": "private"}
    games = {"market": "games", "odds": 99.22}
    report = {"sets_suspended": True, "games_suspended": False,
              "candidate_cards": {"sets": 3, "games": 1, "private": 9}}
    result = _sg_selection_counts(report, [sets, games], [games], [sets] * 3)
    assert result["live_before_pricing"] == {"sets": 0, "games": 1}
    assert result["passed_confidence_before_pause"] == {"sets": 1, "games": 1}
    assert result["shadow_only_pool"] == {"sets": 3, "games": 0}
    assert result["suspended"] == {"sets": True, "games": False}
    assert result["price_rejected"] is result["value_rejected"] is None
    assert "private" not in json.dumps(result) and "99.22" not in json.dumps(result)
    assert _sg_selection_counts({}, [], [], [])["candidates"]["sets"] is None


def test_shadow_accounting_is_independent_and_no_rows_are_published(monkeypatch):
    from tbt.services import point_sg
    now = datetime.now(timezone.utc)
    card = {"event_id": "private", "scheduled_at": (now + timedelta(hours=1)).isoformat()}
    cards = {"key": card}
    rows = [{"market": "sets", "event_id": "private", "selection_id": n} for n in range(4)]
    rows[0]["event_id"] = "missing"
    rows[2].update(price_status="priced_projection", odds=1.8, odds_source="rapidapi")
    rows.append({"market": "games", "event_id": "private", "selection_id": 4})
    monkeypatch.setattr(point_sg, "freeze", lambda c, r, *args:
                        {"market": "sets"} if r["selection_id"] == 3 else None)
    assert _freeze_sg(cards, None, now) is None
    empty = _freeze_sg(cards, ([], [], {}, {}, {}), now)
    assert empty["sets"]["offered"] == 0
    counts = _freeze_sg(cards, (rows, rows[2:], {}, {}, {"sets": .6}), now)
    assert counts["sets"] == dict(offered=4, no_card=1, no_receipt=1, no_floor=0,
                                  unpriced=0, unsupported_source=0, contract_rejected=1, started=0, prepared=1)
    assert counts["games"]["no_floor"] == 1
    assert list(card["sg_shadow"]) == ["sets"]
    assert "private" not in json.dumps(counts)


def test_handoff_excludes_events_without_point_predictions(monkeypatch, capsys):
    import point_shadow_job
    from unittest.mock import MagicMock
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.setattr(point_shadow_job, "blob", MagicMock())
    rows = [{"market": "sets", "event_id": "private"}]
    point_shadow_job.stage([], [], [], (rows, rows, {}, {}, {}), {}, "dummy")
    report = json.loads(capsys.readouterr().out.removeprefix("BLINQ_SG_HANDOFF "))
    assert report == {"sets": {"offered": 1, "matched_event": 0},
                      "games": {"offered": 0, "matched_event": 0}}


def test_freeze_distinguishes_unpriced_sk_and_other_rejections():
    now = datetime.now(timezone.utc)
    card = {"event_id": "private", "players": ["a", "b"], "competition": "ATP",
            "scheduled_at": (now + timedelta(hours=2)).isoformat()}
    base = {"event_id": "private", "market": "sets", "player1": {"id": "a"},
            "player2": {"id": "b"}, "scheduled_at": card["scheduled_at"],
            "captured_at": now.isoformat(), "odds": 1.8, "price_status": "priced_projection"}
    rows = [dict(base, odds=None), dict(base, odds_source="pulse_sk", provider_id=5), dict(base, odds_source="unknown"),
            dict(base, odds_source="rapidapi", provider_id=2)]
    counts = _freeze_sg({"key": card}, (rows, rows, {}, {}, {"sets": .6}), now)
    assert counts["sets"]["unpriced"] == 1
    assert counts["sets"]["unsupported_source"] == 1
    assert counts["sets"]["contract_rejected"] == 2
    assert counts["sets"]["prepared"] == 0
    assert "sg_shadow" not in card


def test_handoff_exit_reasons_are_private_and_machine_readable(monkeypatch, tmp_path, capsys):
    import pipeline
    path = tmp_path / "private"
    monkeypatch.setenv("BLINQ_POINT_MODEL_SHADOW", "false")
    pipeline._point_shadow_after_offer([], [], [], path, path, [])
    monkeypatch.setenv("BLINQ_POINT_MODEL_SHADOW", "true")
    monkeypatch.setattr(pipeline, "_optional_allowed", lambda phase: False)
    pipeline._point_shadow_after_offer([], [], [], path, path, [])
    monkeypatch.setattr(pipeline, "_optional_allowed", lambda phase: True)
    pipeline._point_shadow_after_offer([], [], [], path, path, [])
    path.write_bytes(b"other")
    pipeline._point_shadow_after_offer([], [], [], path, path, [])
    monkeypatch.setattr(pipeline, "_available_mib", lambda: 10)
    assert not pipeline._late_point_shadow(datetime(2026, 12, 21, 8, tzinfo=timezone.utc), False)
    output = capsys.readouterr().out
    assert "private" not in output
    assert [json.loads(line)["BLINQ_SG_HANDOFF"]["reason"] for line in output.splitlines()] == [
        "disabled", "memory_gate", "FileNotFoundError", "MissingCandidatePredictions", "low_memory"]


def test_preselection_log_allowlists_funnel_and_distinguishes_unavailable():
    raw = {"preselection_funnel": {
        "input": {"input_rows": 4, "itf_excluded": 4, "eligible": 0,
                  "secret_player": "PRIVATE", "missing_best_of": True, "missing_baseline": -1},
        "markets": {"sets": {"candidate_before_limit": 0, "private_event": "PRIVATE",
                             "projection_rejected": -4},
                    "games": {"candidate_before_limit": "4"},
                    "other": {"private": "PRIVATE"}},
        "board": {"market_board_supplied": True, "line_board_supplied": 3},
        "mode": {"sets": "slovak_only", "games": "PRIVATE"},
    }}
    result = _sg_selection_counts(raw, [], [], [])["preselection_funnel"]
    assert result["input"]["itf_excluded"] == 4 and result["input"]["eligible"] == 0
    assert result["input"]["missing_best_of"] is result["input"]["missing_baseline"] is None
    assert result["markets"]["sets"]["candidate_before_limit"] == 0
    assert result["markets"]["sets"]["projection_rejected"] is None
    assert result["markets"]["games"]["candidate_before_limit"] is None
    assert result["board"] == {"market_board_supplied": True, "line_board_supplied": None}
    assert result["mode"] == {"sets": "slovak_only", "games": None}
    assert "PRIVATE" not in json.dumps(result) and "other" not in json.dumps(result)
    old = _sg_selection_counts({}, [], [], [])["preselection_funnel"]
    assert all(v is None for v in old["input"].values())
    assert all(v is None for values in old["markets"].values() for v in values.values())
