"""Network-free admission, race and drain checks for scheduled auto collection."""
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import json

import pytest

import cdb_fill_priority as priority
from api_hourly_evening import BRATISLAVA, collection_window, TENNIS_REFRESH_SK


def at(day, hour, minute, second=0):
    return datetime.fromisoformat(day).replace(hour=hour, minute=minute, second=second,
                                               tzinfo=BRATISLAVA).astimezone(timezone.utc)


@pytest.mark.parametrize("day", ["2026-12-31", "2026-07-01", "2026-03-29", "2026-10-25"])
def test_full_day(day):
    start = at(day, 0, 5)
    end = at(day, 23, 59)
    refresh = [at(day, slot.hour, slot.minute) for slot in TENNIS_REFRESH_SK]
    assert len(refresh) == 5
    eligible = skipped = 0
    tick = start
    while tick < end:
        if collection_window(tick):
            eligible += 1
            if priority.protected(tick):
                skipped += 1
            else:
                assert not any(tick <= r <= tick + timedelta(minutes=40) for r in refresh)
                # Even an overrun drains ten minutes before the next dispatch.
                for r in refresh:
                    if tick < r:
                        assert priority.protected(r - timedelta(minutes=10), collecting=True)
        tick += timedelta(hours=1)
    assert skipped == 5
    print(day, eligible, eligible - skipped)


def test_december_queue_and_second_fill(monkeypatch):
    now = [at("2026-12-31", 14, 33)]
    monkeypatch.setattr(priority, "datetime", type("Clock", (datetime,), {"now": lambda tz: now[0]}))
    monkeypatch.setattr(priority, "active", lambda: False)
    monkeypatch.setattr(priority.lock, "_remote_lock", lambda *a, **kw: {"sha": "first"})
    create = Mock()
    monkeypatch.setattr(priority.lock, "acquire", create)
    def delayed(_):
        now[0] = at("2026-12-31", 15, 23, 15)
    monkeypatch.setattr(priority.time, "sleep", delayed)
    assert not priority.admit(3600)
    assert priority.protected(now[0] + timedelta(seconds=4))
    create.assert_not_called()


@pytest.mark.parametrize("status", ["in_progress", "queued", "waiting", "pending", "requested"])
def test_data_has_priority_even_outside_slot(monkeypatch, status):
    monkeypatch.setenv("NIGHT_PUBLIC_GH_TOKEN", "test")
    def response(cmd, **kwargs):
        assert cmd[-1].endswith("runs?per_page=20")
        return json.dumps({"total_count": 1, "workflow_runs": [{"status": status}]})
    monkeypatch.setattr(priority.subprocess, "check_output", response)
    assert priority.active()


@pytest.mark.parametrize("reply", [None, {}, {"total_count": 1, "workflow_runs": []},
                                   {"total_count": 1, "workflow_runs": [{}]},
                                   {"total_count": 0, "workflow_runs": None}])
def test_unknown_state_defers(monkeypatch, reply):
    monkeypatch.setenv("NIGHT_PUBLIC_GH_TOKEN", "test")
    monkeypatch.setattr(priority.subprocess, "check_output", Mock(return_value=json.dumps(reply)))
    assert priority.active()


def test_hourly_request_budget(monkeypatch):
    clock = [0]
    monkeypatch.setattr(priority.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(priority.time, "sleep", lambda delay: clock.__setitem__(0, clock[0] + delay))
    monkeypatch.setattr(priority, "protected", lambda *a, **kw: False)
    monkeypatch.setenv("NIGHT_PUBLIC_GH_TOKEN", "test")
    runs = [{"status": "completed"}] * 20
    query = Mock(return_value=json.dumps({"total_count": 234, "workflow_runs": runs}))
    monkeypatch.setattr(priority.subprocess, "check_output", query)
    busy = Mock(return_value={"sha": "another"})
    monkeypatch.setattr(priority.lock, "_remote_lock", busy)
    assert not priority.admit(3600)
    assert busy.call_count == 60
    query.assert_not_called()
    busy.return_value = None
    monkeypatch.setattr(priority.lock, "acquire", Mock())
    assert priority.admit(3600)
    assert query.call_count == 2
    guard = priority.RefreshGuard()
    for _ in range(3600):
        guard.check()
        clock[0] += 1
    assert 2 < query.call_count <= 100


def test_dispatch_during_acquisition_and_ambiguous_state(monkeypatch):
    monkeypatch.setattr(priority, "protected", lambda *a, **kw: False)
    monkeypatch.setattr(priority.lock, "_remote_lock", lambda *a, **kw: None)
    monkeypatch.setattr(priority.lock, "acquire", Mock())
    monkeypatch.setattr(priority, "active", Mock(side_effect=[False, True, OSError()]))
    assert not priority.admit(600)
    assert not priority.admit(600)
    priority.lock.acquire.assert_called_once()


def test_running_writer_stops_and_does_not_resume(monkeypatch):
    clock = [10.]
    monkeypatch.setattr(priority.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(priority, "defer", Mock(side_effect=[False, True]))
    guard = priority.RefreshGuard()
    guard.check()
    clock[0] += 46
    for _ in range(2):
        with pytest.raises(priority.RequestBudgetExceeded, match="yielding"):
            guard.check()


def test_deferred_fill_is_a_skipped_collection_not_a_missing_receipt():
    from pathlib import Path
    import yaml
    steps = yaml.safe_load((Path(__file__).parents[1] / ".github/workflows/cdb-fill.yml").read_text(
        encoding="utf-8"))["jobs"]["auto"]["steps"]
    names = {s["name"]: s for s in steps if "name" in s}
    admission = next(s for s in steps if s.get("id") == "admission")
    skip = names["Report skipped collection"]
    collect = names["Collect and verify under the canonical writer lock"]
    assert steps.index(admission) < steps.index(skip) < steps.index(collect)
    assert admission["run"].index("cdb_fill_priority.py") < admission["run"].index('echo "cutoff=')
    assert "steps.admission.outputs.cutoff == ''" in skip["if"]
    assert "steps.admission.outputs.cutoff != ''" in collect["if"]
    assert collect["run"].index("cdb_global_writer_lock.py verify") < collect["run"].index("download_tennis_history.py")
    assert "always()" in names["Release owned canonical writer lock"]["if"]
