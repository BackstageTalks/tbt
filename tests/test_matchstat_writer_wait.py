from pathlib import Path
import shlex
import pytest
import yaml
import wait_for_cdb_writer_idle as gate


def test_matchstat_wait_keeps_atomic_lock_and_snapshot_fences():
    root = Path(__file__).resolve().parents[1]
    workflow = yaml.safe_load((root / ".github/workflows/cdb-staged-stats-import.yml").read_text())
    steps = workflow["jobs"]["enrich"]["steps"]
    idx, = [i for i, step in enumerate(steps) if "wait_for_cdb_writer_idle.py" in step.get("run", "")]
    preflight = steps[idx]
    assert preflight["if"] == "${{ steps.request.outputs.mode == 'write' && env.MATCHSTAT_SOURCE == 'matchstat' }}"
    assert "MATCHSTAT_DRY_RUN" in steps[idx-1]["run"]
    assert shlex.split(preflight["run"]) == [
        "python", "scripts/wait_for_cdb_writer_idle.py", "--max-seconds", "2400", "--interval-seconds", "90"]
    assert "cdb_global_writer_lock.py acquire" in steps[idx+1]["run"]
    assert "download_stable_cdb.py" in steps[idx+2]["run"]
    assert "cdb_matchstat_batch.py" in steps[idx+3]["run"]


@pytest.mark.parametrize("release_at", [1800, 3000])
def test_wait_across_long_refresh_or_stop_at_limit(release_at):
    elapsed = [0]
    def check():
        return "BUSY" if elapsed[0] < release_at else "FREE"
    def advance(delay):
        elapsed[0] += delay
    def run():
        gate.wait(2400, 90, inspect=check, clock=lambda: elapsed[0], sleep=advance)
    if release_at > 2400:
        with pytest.raises(gate.GateBlocked, match="remained busy"):
            run()
        assert elapsed[0] == 2400
    else:
        run()
        assert elapsed[0] == 1800
