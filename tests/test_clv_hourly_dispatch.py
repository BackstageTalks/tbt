"""Run the workflow's real shell steps against deterministic Actions/clock fixtures."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "match-status.yml"
PROPLINE = "propline-clv-pilot.yml"
THE_ODDS = "the-odds-clv.yml"


@pytest.fixture
def runner(tmp_path):
    job = yaml.safe_load(WORKFLOW.read_text())["jobs"]["dispatch-hourly-clv"]
    steps = dict(zip((PROPLINE, THE_ODDS), (s["run"] for s in job["steps"] if "run" in s)))
    bin_path = tmp_path / "bin"
    bin_path.mkdir()
    state_path = tmp_path / "state.json"
    executable = '''
import json, os, sys
from pathlib import Path
state_path = Path(os.environ["TEST_STATE"])
state = json.loads(state_path.read_text())
name = Path(sys.argv[0]).name
args = sys.argv[1:]
if name == "sleep":
    sys.exit(0)
if name == "date":
    assert args == ["-u", "+%Y-%m-%dT%H %M"]
    clocks = state["clocks"]
    print(clocks.pop(0) if len(clocks) > 1 else clocks[0])
    state_path.write_text(json.dumps(state))
    sys.exit(0)
if args[:2] == ["api", "-X"]:
    assert args[:3] == ["api", "-X", "GET"]
    path = args[3].split("/")
    assert path[:5] == ["repos", "owner", "repo", "actions", "workflows"]
    assert path[6] == "runs"
    workflow = path[5]
    assert args[4:10] == ["-f", "event=workflow_dispatch", "-f", "branch=main", "-f", "per_page=1"]
    assert args[10] == "-f"
    expected_slot = state["slot"]
    assert args[11] == f"created={expected_slot}:00:00Z..{expected_slot}:59:59Z"
    state["lookups"].append(workflow)
    state_path.write_text(json.dumps(state))
    if state.get("lookup_failure"):
        sys.exit(1)
    if state.get("malformed_response"):
        print(json.dumps({"total_count": 1, "workflow_runs": []}))
    else:
        status = state["runs"].get(workflow)
        matches = [{"id": 99, "status": status}] if status else []
        print(json.dumps({"total_count": len(matches), "workflow_runs": matches}))
    sys.exit(0)
assert args[:2] == ["workflow", "run"]
workflow = args[2]
assert args[3:7] == ["--repo", "owner/repo", "--ref", "main"]
expected = "events_per_run=12" if workflow == "propline-clv-pilot.yml" else "reason=hourly"
assert args[7:] == ["-f", expected]
state["dispatches"].append(workflow)
if not state.get("hide_submission"):
    state["runs"][workflow] = "queued"
state_path.write_text(json.dumps(state))
'''
    for name in ("gh", "date", "sleep"):
        stub = bin_path / name
        stub.write_text(f"#!{sys.executable}\n" + executable)
        stub.chmod(0o755)
    state = {
        "clocks": ["2026-12-05T19 01"],
        "slot": "2026-12-05T19",
        "runs": {},
        "dispatches": [],
        "lookups": [],
    }

    def run(workflow, **overrides):
        state.update(overrides)
        state_path.write_text(json.dumps(state))
        result = subprocess.run(
            ["bash", "-c", steps[workflow]], cwd=ROOT, timeout=5,
            env={**os.environ, "GITHUB_REPOSITORY": "owner/repo", "TEST_STATE": str(state_path),
                 "PATH": f"{bin_path}{os.pathsep}{os.environ['PATH']}"},
            text=True, capture_output=True,
        )
        state.update(json.loads(state_path.read_text()))
        return result, state.copy()

    return run


@pytest.mark.parametrize("minute", ["00", "01", "09", "15", "19"])
def test_delayed_tick_captures_and_second_tick_cannot_redispatch(runner, minute):
    result, state = runner(PROPLINE, clocks=[f"2026-12-05T19 {minute}"])
    assert result.returncode == 0, result.stderr
    assert "capture not yet verified" in result.stdout
    assert state["dispatches"] == [PROPLINE]
    result, state = runner(PROPLINE)
    assert result.returncode == 0, result.stderr
    assert "already occupies" in result.stderr
    assert state["dispatches"] == [PROPLINE]


@pytest.mark.parametrize("minute", ["20", "30", "59"])
def test_outside_opening_window_never_looks_up_or_dispatches(runner, minute):
    result, state = runner(PROPLINE, clocks=[f"2026-12-05T19 {minute}"])
    assert result.returncode == 0, result.stderr
    assert not state["lookups"]
    assert not state["dispatches"]


@pytest.mark.parametrize("status", ["queued", "in_progress", "success", "failure", "cancelled", "skipped"])
def test_every_visible_dispatch_claims_its_provider_but_not_the_other_provider(runner, status):
    result, state = runner(PROPLINE, runs={PROPLINE: status})
    assert result.returncode == 0, result.stderr
    assert not state["dispatches"]
    result, state = runner(THE_ODDS)
    assert result.returncode == 0, result.stderr
    assert state["dispatches"] == [THE_ODDS]


@pytest.mark.parametrize("error", ["lookup_failure", "malformed_response"])
def test_unverifiable_history_fails_closed(runner, error):
    result, state = runner(THE_ODDS, **{error: True})
    assert result.returncode != 0
    assert not state["dispatches"]


@pytest.mark.parametrize("changed", ["2026-12-05T23 20", "2026-12-06T00 00"])
def test_window_or_utc_hour_change_during_lookup_does_not_dispatch(runner, changed):
    result, state = runner(THE_ODDS, clocks=["2026-12-05T23 19", changed], slot="2026-12-05T23")
    assert result.returncode == 0, result.stderr
    assert not state["dispatches"]


def test_new_utc_day_uses_its_own_hour(runner):
    result, state = runner(THE_ODDS, clocks=["2026-12-06T00 00"], slot="2026-12-06T00")
    assert result.returncode == 0, result.stderr
    assert state["dispatches"] == [THE_ODDS]


def test_unconfirmed_dispatch_is_not_retried_or_called_a_capture(runner):
    result, state = runner(THE_ODDS, hide_submission=True)
    assert result.returncode != 0
    assert "not yet independently visible" in result.stderr
    assert "capture not yet verified" not in result.stdout
    assert state["dispatches"] == [THE_ODDS]


def test_only_the_hourly_job_changes_the_scheduler_not_collectors_or_publication():
    source = yaml.safe_load(WORKFLOW.read_text())["jobs"]
    job = source["dispatch-hourly-clv"]
    assert job["needs"] == "match-status"
    assert job["concurrency"] == {"group": "blinq-hourly-clv-dispatch", "cancel-in-progress": False}
    assert source["match-status"]["concurrency"]["cancel-in-progress"] is True
    assert source["retry-bracket-prices"]["needs"] == "match-status"
    assert not any("clv_hourly_dispatch.sh" in s.get("run", "") for s in source["match-status"]["steps"])
