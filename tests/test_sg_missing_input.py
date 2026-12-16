import json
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
    log = "pipeline\tExecute\t2026-12-16T04:34:05Z " + report
    findings = health_morning.morning_findings(log, [], "2026-12-16")
    assert "SG shadow job" in findings
    assert "SG shadow: chýbajú predikcie zmrazeného kandidáta" in findings
