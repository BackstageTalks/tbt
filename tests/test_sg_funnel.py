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
    rows.append({"market": "games", "event_id": "private", "selection_id": 4})
    monkeypatch.setattr(point_sg, "freeze", lambda c, r, *args:
                        {"market": "sets"} if r["selection_id"] == 3 else None)
    assert _freeze_sg(cards, None, now) is None
    empty = _freeze_sg(cards, ([], [], {}, {}, {}), now)
    assert empty["sets"]["offered"] == 0
    counts = _freeze_sg(cards, (rows, rows[2:], {}, {}, {"sets": .6}), now)
    assert counts["sets"] == dict(offered=4, no_card=1, no_receipt=1, no_floor=0,
                                  contract_rejected=1, started=0, prepared=1)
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
