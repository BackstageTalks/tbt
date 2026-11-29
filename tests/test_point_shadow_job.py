import gzip
import json
from datetime import datetime, timedelta, timezone
from dataclasses import replace
from unittest.mock import MagicMock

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
    blob = MagicMock()
    blob.upload_blob.side_effect = lambda src, **kw: transfer.write_bytes(src.read())
    blob.download_blob.return_value.readinto.side_effect = lambda out: out.write(transfer.read_bytes())
    monkeypatch.setattr(job, "blob", lambda: blob)
    published = {}
    monkeypatch.setattr(point_shadow_blob, "publish", published.update)
    job.stage([fixture], [row], [unrelated, history], None, {}, MODEL_SHA)
    with gzip.open(transfer, "rt") as stream:
        assert [json.loads(line)["match_id"] for line in list(stream)[1:]] == ["past"]
    assert job.run()["computed_before_start"] == 1
    assert published["offer"]["schema"] == 3
