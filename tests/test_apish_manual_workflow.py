"""Offline tests through the manual API.SH workflow's actual shell entry points."""
import os
from itertools import product, takewhile
from pathlib import Path
import subprocess

import pytest

WORKFLOW = (Path(__file__).resolve().parents[1] / ".github/workflows/apish-manual-collect.yml").read_text()


def shell_step(step):
    body = WORKFLOW.split(f"      - name: {step}\n", 1)[1].split("        run: |\n", 1)[1]
    return "\n".join(line[10:] for line in takewhile(lambda line: line.startswith("          "), body.splitlines()))

DISPATCH_INPUTS = {
    "ACCOUNT": "account", "MAX_REQUESTS": "max_requests", "TARGET_YEAR": "target_year",
    "QUOTA_PROOF": "quota_proof", "FREE_ONLY_CONFIRMED": "free_only_confirmed",
    "CHECK_ONLY": "check_only",
}


def shell_env(**overrides):
    """Treat the shell steps as independent of the test runner's dispatch context."""
    return {**{k: v for k, v in os.environ.items() if k not in DISPATCH_INPUTS}, **overrides}


def validate_args(env):
    return subprocess.run(["bash", "-c", shell_step("Validate manual inputs")], env=env)


def collect_args(env):
    # The actual shell step runs with a shell function in place of Python.
    # No provider process, files or credentials are required.
    command = 'python() { printf "%s\\n" "$@"; }\n' + shell_step("Check or collect into private archive")
    output = subprocess.run(["bash", "-c", command], env={**env, "GITHUB_STEP_SUMMARY": os.devnull},
                            capture_output=True, text=True, check=True)
    return output.stdout.splitlines()


@pytest.mark.parametrize("account,count,ok", [
    ("ash:main", "1", True), ("ash:B", "30", True), ("ash:BT", "12", True),
    ("ash:D", "2", True), ("ash:M", "9", True), ("raptor:main", "5", False),
    ("ash:K", "5", False), ("ash:main", "0", False), ("ash:main", "31", False),
    ("ash:main", "3.5", False), ("ash:B", "1; true", False), ("ash:B", "", False),
])
def test_input_validation(account, count, ok):
    result = validate_args(shell_env(ACCOUNT=account, MAX_REQUESTS=count))
    assert (result.returncode == 0) == ok


@pytest.mark.parametrize("mode,check", [("true", True), ("false", False), ("", True)])
def test_collect_invocation(mode, check):
    expected = ["scripts/tennis_collect.py", "--history", ".cache/tennis/cdb",
                "--manual", "ash:B", "--max-requests", "7"]
    assert collect_args(shell_env(ACCOUNT="ash:B", MAX_REQUESTS="7", CHECK_ONLY=mode)) == (
        expected + (["--check"] if check else []))


def test_dispatch_inputs_are_step_scoped():
    # Keep environment bindings out of the Offline tests and all other unrelated steps.
    job_env = WORKFLOW.split("    env:\n", 1)[1].split("    steps:\n", 1)[0]
    assert "inputs." not in job_env
    offline = WORKFLOW.split("      - name: Offline tests\n", 1)[1].split("\n      - ", 1)[0]
    assert "inputs." not in offline
    for var, input_name in DISPATCH_INPUTS.items():
        binding = "          " + var + ": ${{ inputs." + input_name + " }}"
        assert WORKFLOW.count(binding) == 2
        for step in ("Validate manual inputs", "Check or collect into private archive"):
            section = WORKFLOW.split(f"      - name: {step}\n", 1)[1].split("\n      - ", 1)[0]
            assert binding in section.split("        run: |", 1)[0]


@pytest.mark.parametrize("account,year,check,proof,confirmation", product(
    ("ash:B", "ash:BT"), ("all", "2026"), ("true", "false"), ("true", "false"), ("true", "false")))
def test_dispatch_matrix(account, year, check, proof, confirmation):
    env = shell_env(ACCOUNT=account, MAX_REQUESTS="7", TARGET_YEAR=year, CHECK_ONLY=check,
                    QUOTA_PROOF=proof, FREE_ONLY_CONFIRMED=confirmation)
    if year == "all":
        valid = proof == confirmation == "false"
    elif account != "ash:B":
        valid = False
    elif proof == "true":
        valid = check == confirmation == "false"
    elif check == "true":
        valid = confirmation == "false"
    else:
        valid = confirmation == "true"
    assert (validate_args(env).returncode == 0) == valid
    if not valid:
        return
    expected = ["scripts/tennis_collect.py", "--history", ".cache/tennis/cdb",
                "--manual", account, "--max-requests", "7"]
    if year == "2026":
        expected += ["--target-year", "2026"]
    if proof == "true":
        expected += ["--quota-proof"]
    elif check == "true":
        expected += ["--check"]
    elif confirmation == "true":
        expected += ["--free-only-confirmed"]
    assert collect_args(env) == expected


def test_offline_tests_ignore_ambient_targeted_dispatch(monkeypatch):
    for var, value in {"ACCOUNT": "ash:B", "MAX_REQUESTS": "30", "TARGET_YEAR": "2026",
                       "CHECK_ONLY": "false", "QUOTA_PROOF": "false",
                       "FREE_ONLY_CONFIRMED": "true"}.items():
        monkeypatch.setenv(var, value)
    test_input_validation("ash:BT", "12", True)
    test_collect_invocation("true", True)
    test_collect_invocation("false", False)
    assert not set(shell_env()).intersection(DISPATCH_INPUTS)


def test_archive_only_and_schedule_isolation():
    assert "workflow_dispatch:" in WORKFLOW and "schedule:" not in WORKFLOW
    assert "group: blinq-tennis-nightly" in WORKFLOW
    assert "actions: write" not in WORKFLOW and "contents: write" not in WORKFLOW
    assert "apish-cdb-import.yml" not in WORKFLOW and "cdb-staged-stats-import.yml" not in WORKFLOW
    assert "RAPIDAPI_KEY" not in WORKFLOW
    assert "default: true" in WORKFLOW
