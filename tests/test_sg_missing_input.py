import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

import pipeline
import health_morning
import point_shadow_job


def test_missing_candidate_never_signals_ready(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("BLINQ_POINT_MODEL_SHADOW", "true")
    monkeypatch.setattr(pipeline, "_optional_allowed", lambda phase: True)
    stage = Mock()
    monkeypatch.setattr(point_shadow_job, "stage", stage)
    champion = tmp_path / "champion"
    champion.write_bytes(b"other")
    pipeline._point_shadow_after_offer([], [], [], champion, tmp_path / "missing", [])
    stage.assert_not_called()
    report = capsys.readouterr().out.strip()
    assert json.loads(report)["error_type"] == "MissingCandidatePredictions"


def test_daytime_refresh_hands_over_and_health_reads_the_stored_result(monkeypatch):
    now = datetime(2026, 12, 19, 7, 15, tzinfo=timezone.utc)  # 08:15 Bratislava
    monkeypatch.setattr(pipeline, "_available_mib", lambda: 2000)
    assert pipeline._late_point_shadow(now, False)
    assert not pipeline._late_point_shadow(now, True)  # the morning path has its own call
    # 12:15 with the noon Slovak prices, even when it gets here after 13:00.
    assert pipeline._late_point_shadow(now + timedelta(hours=4), False)
    assert pipeline._late_point_shadow(now + timedelta(hours=5), False)
    assert not pipeline._late_point_shadow(now + timedelta(hours=6), False)
    assert not pipeline._late_point_shadow(now - timedelta(hours=1), False)
    monkeypatch.setattr(pipeline, "_available_mib", lambda: 900)
    assert not pipeline._late_point_shadow(now, False)

    cards = {"m": {"frozen_at": "2026-12-18T08:10:00+00:00"}}
    audit = datetime(2026, 12, 19, 6, 1, tzinfo=timezone.utc)
    assert health_morning.shadow_recent(cards, audit)
    assert not health_morning.shadow_recent(cards, audit + timedelta(days=1))
    assert not health_morning.shadow_recent({}, audit)


def test_shadow_job_starts_only_after_a_real_handoff():
    workflow = Path(".github/workflows/data.yml").read_text(encoding="utf-8")
    gate = workflow.split("  point_shadow:", 1)[1].split("runs-on:", 1)[0]
    assert "point_input_attempt != ''" in gate and "morning_refresh" not in gate
