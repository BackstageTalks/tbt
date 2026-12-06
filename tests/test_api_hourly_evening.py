"""Network-free post-reset quota window regression tests."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from scripts.api_hourly_evening import (
    collection_window, hourly_wait_window_open, completed_history_end,
    next_provider_reset, external_clock_gapfill_decision,
)


def at(iso):
    return datetime.fromisoformat(iso + "+00:00")


@pytest.mark.parametrize("night,close,morning", [
    ("2026-01-12T22:30:00", "2026-01-13T03:00:00", "2026-01-13T04:15:00"),
    ("2026-07-12T22:30:00", "2026-07-13T02:00:00", "2026-07-13T03:15:00"),
])
def test_night_is_fixed_utc_at_start_and_keeps_morning_protection_in_both_seasons(night, close, morning):
    launch, stop, morning = map(at, (night, close, morning))
    assert collection_window(launch-timedelta(seconds=1)) is None
    window = collection_window(launch)
    assert window.phase == "night" and window.cutoff == stop
    assert next_provider_reset(launch) == window.provider_start + timedelta(days=1)
    assert collection_window(stop-timedelta(seconds=1)) == window
    assert collection_window(stop) is None
    assert collection_window(morning-timedelta(seconds=1)) is None
    assert collection_window(morning).phase == "day"
    assert collection_window(morning).cutoff == morning.replace(hour=21, minute=30)
    assert hourly_wait_window_open(stop-timedelta(minutes=16))
    assert not hourly_wait_window_open(stop-timedelta(minutes=15))


def test_external_clock_always_rejects_protected_or_imminent_cutoff():
    assert not external_clock_gapfill_decision(at("2026-11-11T03:30:00"), [])[0]
    assert not external_clock_gapfill_decision(at("2026-11-11T22:09:00"), [])[0]
    assert not external_clock_gapfill_decision(at("2026-11-11T22:29:00"), [])[0]
    assert external_clock_gapfill_decision(at("2026-11-11T22:30:00"), [])[0]
    for day, closeout in (("2026-11-11", "20:30:00"), ("2026-07-11", "19:30:00")):
        direct = at(f"{day}T{closeout}")
        assert external_clock_gapfill_decision(direct - timedelta(seconds=1), [])[0]
        assert external_clock_gapfill_decision(direct, []) == (
            False, "existing_closeout_owns_last_day_slot", ""
        )
        assert hourly_wait_window_open(direct)  # Existing direct Auto API job not blocked.
    assert not external_clock_gapfill_decision(at("2026-11-11T21:15:00"), [])[0]
    assert not external_clock_gapfill_decision(at("2026-11-11T21:30:00"), [])[0]


def test_wait_window_rejects_unknown_timezone():
    with pytest.raises(ValueError, match="timezone-aware"):
        hourly_wait_window_open(datetime(2026, 11, 13, 16, 51))


def test_operator_one_off_500_smoke_is_fresh_and_only_restrictive(tmp_path):
    import json
    from scripts.api_hourly_evening import operator_smoke_request_cap

    now = datetime(2026, 11, 10, 17, 15, tzinfo=timezone.utc)
    tick = tmp_path / "tick.json"
    request = {
        "schema": 1, "source": "operator-approved-500-statistics-smoke",
        "max_requests": 500, "requested_utc": "2026-11-10T17:10:00Z",
    }
    tick.write_text(json.dumps(request))
    assert operator_smoke_request_cap(tick, enabled=True, now=now) == 500
    assert operator_smoke_request_cap(tick, enabled=False, now=now) is None
    for smaller in [300, 100, 1]:
        tick.write_text(json.dumps({**request, "max_requests": smaller}))
        assert operator_smoke_request_cap(tick, enabled=True, now=now) == smaller
    for invalid in [0, 501, -1, True, 300.0, "300", "500"]:
        tick.write_text(json.dumps({**request, "max_requests": invalid}))
        with pytest.raises(ValueError, match="Invalid operator smoke request cap"):
            operator_smoke_request_cap(tick, enabled=True, now=now)

    tick.write_text(json.dumps({**request, "source": "untrusted-test-source"}))
    with pytest.raises(ValueError, match="Invalid operator smoke request source"):
        operator_smoke_request_cap(tick, enabled=True, now=now)

    tick.write_text(json.dumps(request))
    with pytest.raises(ValueError, match="expired"):
        operator_smoke_request_cap(tick, enabled=True,
                                   now=now + timedelta(minutes=26))
    tick.write_text(json.dumps({**request, "requested_utc": "2026-11-10T17:16:00Z"}))
    with pytest.raises(ValueError, match="expired"):
        operator_smoke_request_cap(tick, enabled=True, now=now)


def test_workflow_operator_smoke_cap_never_increases_proposed_allowance():
    workflow = (Path(__file__).resolve().parents[1] /
                ".github/workflows/data-hourly-quota-gapfill.yml").read_text()
    assert workflow.count("tick_cap = operator_smoke_request_cap(") == 1
    assert workflow.count("proposed = min(proposed, tick_cap)") == 1
    assert "TICK_500_SMOKE:" in workflow
    assert "[api-autofill-full-20261122]" not in workflow


def test_external_clock_prevents_duplicate_and_active_writer_orchestrator():
    now = datetime(2026, 11, 11, 10, 30, tzinfo=timezone.utc)

    def run(at, status, conclusion=None, event="workflow_dispatch"):
        return {
            "created_at": at.isoformat().replace("+00:00", "Z"),
            "status": status, "conclusion": conclusion, "event": event,
        }

    assert external_clock_gapfill_decision(
        now, [run(now - timedelta(minutes=40), "in_progress")])[1] == "orchestrator_already_active"
    assert external_clock_gapfill_decision(
        now, [run(now - timedelta(minutes=20), "completed", "success")])[1] == "already_dispatched_this_slot"
    assert external_clock_gapfill_decision(
        now, [run(now - timedelta(minutes=8), "completed", "failure")])[1] == "retry_cooldown"
    assert external_clock_gapfill_decision(
        now, [run(now - timedelta(minutes=18), "completed", "failure")])[0] is True
    assert external_clock_gapfill_decision(
        now, [run(now - timedelta(minutes=18), "completed", "failure"),
              run(now - timedelta(minutes=28), "completed", "failure")])[1] == (
                  "repeated_guard_failures_need_diagnosis"
              )
    assert external_clock_gapfill_decision(
        now, [run(now - timedelta(minutes=20), "completed", "success", event="schedule")])[0] is True
    assert external_clock_gapfill_decision(
        now, [run(now - timedelta(hours=7), "in_progress")])[0] is True

    night = at("2026-11-11T22:30:00")
    after_midnight = at("2026-11-12T02:00:00")
    assert external_clock_gapfill_decision(
        night, [run(now, "completed", "success")]) == (True, "eligible_external_clock_tick", "2026-11-11:night")
    assert external_clock_gapfill_decision(
        after_midnight, [run(night, "completed", "success")]) == (
            False, "already_dispatched_this_slot", "2026-11-11:night"
        )


def test_external_clock_invalid_metadata_fails_closed():
    from scripts.api_hourly_evening import external_clock_gapfill_decision

    now = datetime(2026, 11, 11, 10, 0, tzinfo=timezone.utc)
    with pytest.raises(ValueError, match="timezone-aware"):
        external_clock_gapfill_decision(now.replace(tzinfo=None), [])
    with pytest.raises(ValueError, match="Ambiguous"):
        external_clock_gapfill_decision(now, [
            {"event": "workflow_dispatch", "created_at": "2026-11-11T09:00:00"}
        ])
    with pytest.raises(ValueError, match="Future"):
        external_clock_gapfill_decision(now, [{
            "event": "workflow_dispatch", "created_at": "2026-11-11T11:00:00Z"
        }])


def test_external_cron_handoff_uses_only_existing_protected_orchestrator():
    import yaml

    source = (Path(__file__).resolve().parents[1] /
              ".github/workflows/match-status.yml").read_text()
    workflow = yaml.safe_load(source)
    name = "Dispatch guarded CDB API gapfill from existing external clock"
    matching_steps = [
        (job_id, step)
        for job_id, job in workflow["jobs"].items()
        for step in job.get("steps", [])
        if step.get("name") == name
    ]
    assert len(matching_steps) == 1
    job_id, step = matching_steps[0]
    assert job_id == "match-status"
    assert step["if"] == "always() && github.event_name == 'workflow_dispatch'"
    assert "continue-on-error" not in step
    command = step["run"]
    assert "gh workflow run data-hourly-quota-gapfill.yml" in command
    assert "from scripts.api_hourly_evening import external_clock_gapfill_decision" in command
    assert "CDB_API_GAPFILL_ORCHESTRATOR_DISPATCH_VERIFIED" in command
    assert "jq -e '.total_count <= 100" in command
    # No new native cron or direct CDB import/writer in match-status.
    assert "cron: '0,15,30,45 * * * *'" in source
    assert "download_tennis_history.py" not in source
    assert "cdb_global_writer_lock.py" not in source


@pytest.mark.parametrize("instant,expected", [
    ("2026-11-12T23:02:00+00:00", "2026-11-11"),
    ("2026-07-12T22:02:00+00:00", "2026-07-11"),
    ("2026-11-13T00:02:00+00:00", "2026-11-12"),
    ("2026-07-13T00:02:00+00:00", "2026-07-12"),
    ("2026-11-13T16:30:00+00:00", "2026-11-12"),
    ("2026-07-13T16:30:00+00:00", "2026-07-12"),
])
def test_history_end_is_complete_in_both_utc_and_local_day(instant, expected):
    from datetime import date
    observed = completed_history_end(datetime.fromisoformat(instant))
    assert observed == date.fromisoformat(expected)
    assert observed < datetime.fromisoformat(instant).astimezone(timezone.utc).date()


def test_history_end_fails_closed_for_naive_clock_and_workflow_uses_helper():
    with pytest.raises(ValueError, match="aware dispatch"):
        completed_history_end(datetime(2026, 11, 12, 23, 2))
    workflow = (Path(__file__).resolve().parents[1] /
                ".github/workflows/data-hourly-quota-gapfill.yml").read_text()
    assert "last_complete = completed_history_end(now)" in workflow
    assert "last_complete = local.date() - timedelta(days=1)" not in workflow
    assert "collection_window, completed_history_end" in workflow
    assert '\"end\": last_complete.isoformat()' in workflow

