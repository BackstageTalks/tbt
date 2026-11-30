import gzip
import json
from datetime import datetime, timedelta, timezone
from dataclasses import replace
from unittest.mock import MagicMock

import pytest

import point_shadow_blob
import point_shadow_job as job
from tbt.models.point_anchor import MODEL_SHA
from tbt.schemas import MatchRecord


def test_private_job_reads_only_offered_players_and_freezes(monkeypatch, tmp_path):
    now = datetime.now(timezone.utc)
    fixture = MatchRecord("offer", "atp", now + timedelta(hours=3), "A", "Alpha", "B", "Beta",
                          tournament_level="ATP 250")
    row = {"id": "offer", "event_id": "offer", "scheduled_at": fixture.scheduled_at.isoformat(),
           "created_at": now.isoformat(), "player1": {"id": "A", "probability": .65},
           "player2": {"id": "B"}}
    history = replace(fixture, match_id="past", scheduled_at=now - timedelta(days=20),
                      winner_id="A", status="finished")
    unrelated = replace(history, match_id="other", player1_id="Z", player2_id="Y")
    transfer = tmp_path / "handoff"
    output = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("POINT_INPUT_ATTEMPT", "3")
    blob = MagicMock()

    def upload(src, **_):
        assert not output.exists()
        transfer.write_bytes(src.read())

    blob.upload_blob.side_effect = upload
    blob.download_blob.return_value.readinto.side_effect = lambda out: out.write(transfer.read_bytes())
    monkeypatch.setattr(job, "blob", lambda: blob)
    published = {}
    monkeypatch.setattr(point_shadow_blob, "publish", published.update)
    job.stage([fixture], [row], [unrelated, history], None, {}, MODEL_SHA)
    assert output.read_text() == "point_input_attempt=3\n"
    with gzip.open(transfer, "rt") as stream:
        assert [json.loads(line)["match_id"] for line in list(stream)[1:]] == ["past"]
    assert job.run()["computed_before_start"] == 1
    assert published["offer"]["schema"] == 3


def test_failed_upload_does_not_claim_handoff(tmp_path, monkeypatch):
    output = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("POINT_INPUT_ATTEMPT", "1")
    blob = MagicMock()
    blob.upload_blob.side_effect = OSError("upload failed")
    monkeypatch.setattr(job, "blob", lambda: blob)

    with pytest.raises(OSError, match="upload failed"):
        job.stage([], [], [], None, {}, MODEL_SHA)

    blob.upload_blob.assert_called_once()
    assert not output.exists()


def test_invalid_attempt_cannot_create_or_signal_a_handoff(tmp_path, monkeypatch):
    output = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("POINT_INPUT_ATTEMPT", "2\npoint_input_attempt=3")
    blob = MagicMock()
    monkeypatch.setattr(job, "blob", blob)

    with pytest.raises(ValueError, match="valid workflow run attempt"):
        job.stage([], [], [], None, {}, MODEL_SHA)

    blob.assert_not_called()
    assert not output.exists()
