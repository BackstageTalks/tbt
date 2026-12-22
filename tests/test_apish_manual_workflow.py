"""Offline tests through the manual API.SH workflow's actual shell entry points."""
import os
from itertools import takewhile
from pathlib import Path
import subprocess

import pytest

WORKFLOW = (Path(__file__).resolve().parents[1] / ".github/workflows/apish-manual-collect.yml").read_text()


def shell_step(step):
    body = WORKFLOW.split(f"      - name: {step}\n", 1)[1].split("        run: |\n", 1)[1]
    return "\n".join(line[10:] for line in takewhile(lambda line: line.startswith("          "), body.splitlines()))


@pytest.mark.parametrize("account,count,ok", [
    ("ash:main", "1", True), ("ash:B", "30", True), ("ash:BT", "12", True),
    ("ash:D", "2", True), ("ash:M", "9", True), ("raptor:main", "5", False),
    ("ash:K", "5", False), ("ash:main", "0", False), ("ash:main", "31", False),
    ("ash:main", "3.5", False), ("ash:B", "1; true", False), ("ash:B", "", False),
])
def test_input_validation(account, count, ok):
    result = subprocess.run(["bash", "-c", shell_step("Validate manual inputs")],
                            env={**os.environ, "ACCOUNT": account, "MAX_REQUESTS": count})
    assert (result.returncode == 0) == ok


@pytest.mark.parametrize("mode,check", [("true", True), ("false", False), ("", True)])
def test_collect_invocation(tmp_path, mode, check):
    fake = tmp_path / "python"
    fake.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\" > \"$ARGUMENTS\"\nprintf '{}\\n'\n")
    fake.chmod(0o755)
    output, summary = tmp_path / "args", tmp_path / "summary"
    subprocess.run(["bash", "-c", shell_step("Check or collect into private archive")],
                   env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "ACCOUNT": "ash:B",
                        "MAX_REQUESTS": "7", "CHECK_ONLY": mode, "ARGUMENTS": str(output),
                        "GITHUB_STEP_SUMMARY": str(summary)}, check=True)
    expected = ["scripts/tennis_collect.py", "--history", ".cache/tennis/cdb",
                "--manual", "ash:B", "--max-requests", "7"]
    assert output.read_text().splitlines() == expected + (["--check"] if check else [])


def test_archive_only_and_schedule_isolation():
    assert "workflow_dispatch:" in WORKFLOW and "schedule:" not in WORKFLOW
    assert "group: blinq-tennis-nightly" in WORKFLOW
    assert "actions: write" not in WORKFLOW and "contents: write" not in WORKFLOW
    assert "apish-cdb-import.yml" not in WORKFLOW and "cdb-staged-stats-import.yml" not in WORKFLOW
    assert "RAPIDAPI_KEY" not in WORKFLOW
    assert "default: true" in WORKFLOW
