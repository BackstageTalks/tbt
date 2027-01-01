from datetime import datetime, timedelta, timezone
from unittest.mock import Mock
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

import cdb_fill_proof as proof
import cron_health as health


def test_expected_clocks_and_missing_dispatch():
    end = datetime(2026, 12, 31, 13, 12, tzinfo=timezone.utc)
    slots = list(health.slots(end, 24))
    assert len(health.PLANS) == 21
    assert len(slots) == len(set(slots)) == 627
    tick = end.replace(hour=9, minute=45)
    assert ("TTBT2", "hourly", tick) in slots
    assert health.match([], tick, end)[0] == "missing"
    run = dict(created_at=tick.isoformat(), status="completed", conclusion="failure")
    assert health.match([run], tick, end)[0] == "failure"
    assert health.match([run, run], tick, end)[0] == "multiple"
    run["status"] = "in_progress"
    assert health.match([run], tick, end)[0] == "stalled"
    assert health.match([run], tick, tick + timedelta(minutes=5))[0] == "pending"


def test_storage_and_zero_picks(monkeypatch):
    now = datetime(2027, 1, 1, 10, tzinfo=timezone.utc)
    feed = dict(generated_at=now.isoformat(), prime_picks=[])
    assert not health.feed_ok(feed, now)
    feed["prime_picks"] = [{}]
    assert health.feed_ok(feed, now)
    assert not health.feed_ok(feed, now + timedelta(days=1))
    monkeypatch.setattr(health, "directory", lambda _: {"1000.reserved"})
    run = dict(id=1, run_attempt=1)
    assert not health.proof("odds-snapshot", now, run)
    assert health.proof("odds-snapshot", now.replace(hour=5), run)
    monkeypatch.setattr(health, "get", lambda *a, **k: b"{}")
    with pytest.raises(ValueError):
        health.asset(dict(assets=[dict(id=1, size=2, digest="wrong", name="a")]), "a")


def test_proof_delayed_visibility_only_one_create(tmp_path, monkeypatch):
    for name in proof.FILES:
        (tmp_path / name).write_bytes(b"{}")
    meta = dict(immutable=True, draft=False, tag_name="test", assets=[
        dict(name=name, digest="sha256:" + hashlib.sha256(b"{}").hexdigest()) for name in proof.FILES])
    def fake(*args):
        if args[:2] == ("release", "create"):
            raise subprocess.TimeoutExpired("gh", 45)
        if args[0] == "api":
            return json.dumps(meta)
        for name in proof.FILES:
            (Path(args[-1]) / name).write_bytes(b"{}")
    run = Mock(side_effect=fake)
    monkeypatch.setattr(proof, "run", run)
    monkeypatch.setattr(proof.time, "sleep", lambda _: None)
    proof.publish("test", tmp_path)
    assert run.call_count == 3
    meta["immutable"] = False
    with pytest.raises(RuntimeError):
        proof.publish("test", tmp_path)
    assert run.call_count == 8
    meta["immutable"] = True
    def corrupt(*args):
        if args[0] == "api":
            return json.dumps(meta)
        fake(*args)
        (Path(args[-1]) / "summary.json").write_bytes(b"corrupt")
    monkeypatch.setattr(proof, "run", corrupt)
    with pytest.raises(ValueError, match="bytes differ"):
        proof.verify("test", tmp_path)


def test_summer_fixed_reset_and_protected_skip(monkeypatch):
    end = datetime(2027, 7, 2, 1, tzinfo=timezone.utc)
    assert [t.hour for _, w, t in health.slots(end, 24) if w == "api-yield-daily"] == [22]
    steps = [
        dict(name="Check provider window and morning publication", conclusion="success"),
        dict(name="Report skipped collection", conclusion="success"),
        dict(name="Collect and verify under the canonical writer lock", conclusion="skipped"),
    ]
    monkeypatch.setattr(health, "get", lambda *args: dict(jobs=[
        dict(name="auto", conclusion="success", steps=steps)]))
    run = dict(id=9, run_attempt=2)
    assert health.protected_skip(run)
    steps[-1]["conclusion"] = "success"
    assert not health.protected_skip(run)
    steps.clear()
    assert not health.protected_skip(run)


def test_live_dispatch_age_before_post():
    script = Path(".github/workflows/live-radar.yml").read_text()
    assert script.index("--jq .created_at") < script.index("age >= 285") < script.index("-X POST")
    assert "age=$(( $(date -u +%s) - dispatched ))" in script
