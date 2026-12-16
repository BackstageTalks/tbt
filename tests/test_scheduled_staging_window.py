from pathlib import Path
import os
import subprocess

import pytest
import yaml


@pytest.mark.parametrize("reason,code", [("Protected morning/reset window", 0), ("unknown", 1)])
def test_protected_route(tmp_path, reason, code):
    wf = Path(__file__).resolve().parents[1] / ".github/workflows/cdb-staged-stats-import.yml"
    jobs = yaml.safe_load(wf.read_text())["jobs"]
    step = next(s for s in jobs["route"]["steps"] if s.get("id") == "request")
    output, summary = tmp_path / "out", tmp_path / "summary"
    env = dict(os.environ, **dict.fromkeys(step["env"], ""), GITHUB_EVENT_NAME="schedule",
               GITHUB_OUTPUT=str(output), GITHUB_STEP_SUMMARY=str(summary))
    stub = 'python() { echo "' + reason + '" >&2; return 1; }\n'
    result = subprocess.run(["bash", "-c", stub + step["run"]], env=env, cwd=tmp_path)
    assert result.returncode == code
    if not code:
        assert output.read_text().strip() == "source=protected-skip"
        assert reason in summary.read_text()
        assert "protected-skip" not in jobs["enrich"]["if"]
    assert "python scripts/itf_staging_auto.py window" in next(
        s["run"] for s in jobs["enrich"]["steps"] if s.get("id") == "request")
