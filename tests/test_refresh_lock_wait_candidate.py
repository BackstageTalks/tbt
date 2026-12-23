"""A busy CDB or a failed evidence upload must not cost a prediction refresh."""
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

import cdb_global_writer_lock as lock
import cdb_writer_wait as wait_script
import pipeline

ROOT = Path(__file__).parents[1]
JOBS = yaml.safe_load((ROOT / ".github/workflows/data.yml").read_text(encoding="utf-8"))["jobs"]


@pytest.fixture
def clock(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(lock.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(lock.time, "sleep", lambda s: now.__setitem__(0, now[0] + s))
    return now


def test_waits_until_long_import_releases(clock, monkeypatch):
    monkeypatch.setattr(wait_script, "_remote_lock", lambda *a, **k: {"object": {}} if clock[0] < 1500 else None)
    assert wait_script.wait_until_free("r", wait_seconds=1800) == "free"
    assert clock[0] == 1500


def test_wait_is_bounded_and_read_only(clock, monkeypatch):
    calls = []

    def api(repository, endpoint, *, method="GET", **kwargs):
        calls.append(method)
        return {"object": {"sha": "x"}}

    monkeypatch.setattr(lock, "_api", api)
    assert wait_script.wait_until_free("r", wait_seconds=1800) == "busy"
    assert clock[0] <= 1800
    assert set(calls) == {"GET"} and len(calls) <= 31


def test_unreadable_lock_hands_over_to_acquire(clock, monkeypatch):
    monkeypatch.setattr(wait_script, "_remote_lock", Mock(side_effect=lock.GitHubRateLimitError("limit")))
    assert wait_script.wait_until_free("r", wait_seconds=1800) == "unknown"
    assert clock[0] == 0


def test_wait_does_not_hold_the_deploy_queue():
    wait = JOBS["writer_wait"]
    assert "concurrency" not in wait
    assert "if" not in wait  # skipping it would skip the deploy chain too
    assert all("refresh" in step["if"] for step in wait["steps"])
    assert JOBS["pipeline"]["needs"] == "writer_wait"
    acquire = [s for s in JOBS["pipeline"]["steps"] if s.get("name", "").startswith("Acquire global")]
    assert "acquire --wait-seconds 1200" in acquire[0]["run"]


def test_failed_upload_is_reported_without_raising(capsys):
    store = Mock()
    store.upload_bundle.side_effect = RuntimeError("HTTP 403 private detail")
    assert pipeline._persist_candidate_shadow(store, ["a"]) is False
    out = capsys.readouterr().out
    assert json.loads(out) == {"warning": "candidate_shadow_not_stored", "error_type": "RuntimeError"}
    store.upload_bundle.side_effect = None
    assert pipeline._persist_candidate_shadow(store, ["a"]) is True


def test_pipeline_routes_the_evidence_upload_through_the_guard():
    source = (ROOT / "scripts/pipeline.py").read_text(encoding="utf-8")
    block = source.split('_optional_allowed("challenger_capture")', 1)[1].split("challenger_capture_failed", 1)[0]
    assert "_persist_candidate_shadow(shadow_store" in block
    assert "shadow_store.upload_bundle" not in block
