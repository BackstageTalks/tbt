from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
import morning_recovery as recovery


@pytest.mark.parametrize("live,candidate,expected", [
    ("fresh", "old", "published"), ("unconfirmed", "fresh", "deploy-current"),
    ("old", "old", "force-refresh"), ("old", "future", "force-refresh"),
])
def test_late_start(monkeypatch, live, candidate, expected):
    now = datetime(2026, 11, 29, 6, 51, tzinfo=recovery.ZONE)
    def snapshot(state):
        stamp = now if state in ("fresh", "unconfirmed") else now + timedelta(days=1 if state == "future" else -1)
        return {"ready": True, "generated_at": stamp.isoformat(), "betting_day": now.date().isoformat(), "stale": False,
                "visible_counts": {"top_daily_picks": 2}, "offer_authority_keys": {"top": [] if state == "unconfirmed" else ["pick"]}}
    assert recovery.action(now.replace(minute=49), {}, {}) == "wait"
    monkeypatch.setattr(recovery, "datetime", type("Clock", (datetime,), {"now": classmethod(lambda cls, z: now)}))
    monkeypatch.setattr(recovery, "live_readback", lambda: snapshot(live))
    monkeypatch.setattr(recovery, "cached_readback", lambda _: snapshot(candidate))
    alerts, calls = [], []
    monkeypatch.setattr(recovery, "alert", lambda *args: alerts.append(args))
    monkeypatch.setattr(recovery, "dispatch", lambda *args: calls.append(args))
    recovery.watchdog()
    if expected == "published":
        assert not alerts and not calls
    else:
        assert alerts == [("06:50 watchdog", expected)]
        assert ("mode=deploy-current" if expected == "deploy-current" else "force=true") in calls[0][2]


@pytest.mark.parametrize("status,attempts", [(409, 3), (422, 3), (503, 3), (403, 1)])
def test_dispatch_cap(monkeypatch, status, attempts):
    monkeypatch.setenv("GITHUB_REPOSITORY", "test/repo")
    monkeypatch.setattr(recovery, "runs", lambda _: [])
    monkeypatch.setattr(recovery.time, "sleep", lambda _: None)
    calls = []
    def post(*args, **kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=1, stderr=f"HTTP {status}")
    monkeypatch.setattr(recovery.subprocess, "run", post)
    with pytest.raises(RuntimeError):
        recovery.dispatch("data.yml", "test", [])
    assert len(calls) == attempts


def test_failed_recovery_requests_admin_intervention(monkeypatch):
    alerts = []
    monkeypatch.setattr(recovery, "alert", lambda *args: alerts.append(args))
    def unavailable(**kwargs):
        raise OSError("private detail")
    monkeypatch.setattr(recovery, "watchdog", unavailable)
    with pytest.raises(RuntimeError, match="Morning recovery failed: OSError"):
        recovery.supervise(deadline=True)
    assert alerts == [("07:30 deadline", "manual recovery required")]


def test_ambiguous_dispatch_acknowledged_once(monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "test/repo")
    checks = iter([[], [{"id": 12, "display_title": "today"}]])
    monkeypatch.setattr(recovery, "runs", lambda _: next(checks))
    monkeypatch.setattr(recovery.time, "sleep", lambda _: None)
    posts = []
    def accepted(*args, **kwargs):
        posts.append(args)
        return SimpleNamespace(returncode=1, stderr="HTTP 503")
    monkeypatch.setattr(recovery.subprocess, "run", accepted)
    recovery.dispatch("data.yml", "today", [])
    assert len(posts) == 1


@pytest.mark.parametrize("code", [409, 422, 503])
def test_asset_upload_has_three_attempts(monkeypatch, code):
    import release_store
    posts = []
    def fail(command, **kwargs):
        posts.append(command)
        return SimpleNamespace(returncode=1, stderr=f"HTTP {code}")
    monkeypatch.setattr(release_store.subprocess, "run", fail)
    monkeypatch.setattr(release_store.time, "sleep", lambda _: None)
    with pytest.raises(RuntimeError):
        release_store.gh("release", "upload", "tag", "file")
    assert len(posts) == 3


def test_empty_confirmed_generation_does_not_force_paid_run(monkeypatch):
    now = datetime(2026, 11, 29, 6, 55, tzinfo=recovery.ZONE)
    digest = "a" * 64
    live = {"file_sha256": digest, "generated_at": now.isoformat(), "ready": True, "stale": False,
            "betting_day": now.date().isoformat(), "offer_authority_keys": {}}
    monkeypatch.setenv("GITHUB_REPOSITORY", "test/repo")
    monkeypatch.setattr(recovery, "runs", lambda _: [{"display_title": "BlinQ morning refresh 123",
                        "id": 123, "run_attempt": 1, "created_at": now.isoformat()}])
    monkeypatch.setattr(recovery.subprocess, "check_output", lambda *a, **k: recovery.json.dumps(
        {"artifacts": [{"name": f"morning-confirmed-{digest}-1", "expired": False}]}))
    assert recovery.confirmed_run(live, now)


@pytest.mark.parametrize("case", ["ok", "expired", "different", "earlier", "unknown", "missing", "nonempty"])
def test_empty_intraday_needs_both_receipts(monkeypatch, case):
    now = datetime(2026, 12, 21, 17, tzinfo=recovery.ZONE)
    digest = "a" * 64
    live = {"file_sha256": digest, "generated_at": now.isoformat(), "ready": True, "stale": False,
            "betting_day": now.date().isoformat(),
            "visible_counts": {"top_daily_picks": int(case == "nonempty"), "value_picks": 0, "ace_picks": 0}}
    monkeypatch.setenv("GITHUB_REPOSITORY", "test/repo")
    runs = [{"display_title": title, "id": i, "run_attempt": 1, "created_at": "2026-12-21T04:00:00Z"}
            for i, title in enumerate(["BlinQ morning refresh 123", "Tennis data and predictions"], 1)]
    monkeypatch.setattr(recovery, "runs", lambda _: runs)
    morning = {"name": "morning-confirmed-" + "b"*64 + "-1", "expired": case == "missing",
               "created_at": "2026-12-21T05:30:00Z"}
    later = {"name": "intraday-confirmed-" + ("b"*64 if case == "different" else digest) + "-1",
             "expired": case == "expired", "workflow_run": {"id": 3 if case == "unknown" else 2},
             "created_at": "2026-12-21T04:30:00Z" if case == "earlier" else "2026-12-21T15:00:00Z"}

    def fetch(args, **kwargs):
        return recovery.json.dumps({"artifacts": [morning if "/runs/1/" in args[-1] else later]})

    monkeypatch.setattr(recovery.subprocess, "check_output", fetch)
    assert recovery.confirmed_run(live, now) is (case == "ok")
