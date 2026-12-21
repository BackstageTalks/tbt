"""The shared data token can hit GitHub's hourly limit; wait it out, never mask corruption."""
from pathlib import Path

import pytest

import download_stable_cdb as d


def run(errors, monkeypatch):
    calls, sleeps = [], []
    def fake(*a, **k):
        calls.append(1)
        if errors:
            raise errors.pop(0)
        return {"status": "verified"}
    monkeypatch.setattr(d, "download_stable", fake)
    return d.download_with_rate_limit_wait("r", "t", Path("x"), sleep=sleeps.append), calls, sleeps


def limited():
    return RuntimeError("Canonical snapshot unavailable: GitHub release lookup failed: gh: API rate limit exceeded")


def test_rate_limit_is_waited_out(monkeypatch):
    report, calls, sleeps = run([limited(), limited()], monkeypatch)
    assert report == {"status": "verified", "rate_limit_waits": 2}
    assert len(calls) == 3 and sleeps == [d.RATE_LIMIT_SLEEP] * 2


def test_waits_are_bounded(monkeypatch):
    with pytest.raises(RuntimeError, match="rate limit"):
        run([limited() for _ in range(d.RATE_LIMIT_WAITS + 1)], monkeypatch)


def test_integrity_failure_is_never_retried(monkeypatch):
    with pytest.raises(RuntimeError, match="checksum"):
        run([RuntimeError("Canonical snapshot unavailable: checksum mismatch")], monkeypatch)


def test_default_cli_does_not_wait_and_matchstat_build_opts_in():
    import inspect
    assert "default=0" in inspect.getsource(d.main)
    wf = (Path(__file__).resolve().parents[1] / ".github/workflows/matchstat-bulk-collect.yml").read_text()
    assert "--rate-limit-waits 3" in wf


def test_reviewed_import_waits_an_hour_for_the_writer_lock():
    wf = (Path(__file__).resolve().parents[1] / ".github/workflows/cdb-staged-stats-import.yml").read_text()
    assert "acquire --wait-seconds 3600" in wf and "--wait-seconds 1200" not in wf
