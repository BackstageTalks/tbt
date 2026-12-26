"""Exercise the actual resolved workflow gates, without provider or GitHub calls."""
import os
from pathlib import Path
import subprocess

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[1]
MAIN = "refs/heads/main"
REPO = "BackstageTalks/tbt"
POLICIES = [
    ("match-status.yml", "clv_actual_start_policy", "BLINQ_ACTUAL_START_ARCHIVE_ENABLED"),
    ("data.yml", "clv_issued_identity_policy", "BLINQ_ISSUED_IDENTITY_ARCHIVE_ENABLED"),
]


def steps(workflow):
    doc = yaml.safe_load((ROOT / ".github" / "workflows" / workflow).read_text())
    return [step for job in doc["jobs"].values() for step in job.get("steps", [])]


def policy(workflow, policy_id):
    return next(s for s in steps(workflow) if s.get("id") == policy_id)


def run_policy(workflow, policy_id, raw, ref=MAIN, repo=REPO):
    env = {"PATH": os.environ["PATH"], "GITHUB_REF": ref, "GITHUB_REPOSITORY": repo,
           "GITHUB_OUTPUT": "/dev/stdout"}
    if raw is not None:
        env["CLV_ARCHIVE_SETTING"] = raw
    result = subprocess.run(["bash", "-c", policy(workflow, policy_id)["run"]],
                            check=True, capture_output=True, text=True, env=env)
    assert not result.stderr
    assert result.stdout in {"enabled=true\n", "enabled=false\n"}
    return result.stdout.strip().split("=")[1]


@pytest.mark.parametrize("workflow,policy_id,setting", POLICIES)
@pytest.mark.parametrize("raw,expected", [
    (None, "true"), ("", "true"), ("true", "true"), ("false", "false"),
    ("TRUE", "false"), ("True", "false"), ("False", "false"),
    (" true", "false"), ("true ", "false"), ("true\n", "false"),
    ("invalid", "false"), ("$(echo true)", "false"),
])
@pytest.mark.parametrize("ref,repo", [(MAIN, REPO), ("refs/heads/topic", REPO), (MAIN, "Fork/tbt")])
def test_archive_policy_exact_default_and_fail_closed(workflow, policy_id, setting, raw,
                                                    expected, ref, repo):
    gate = policy(workflow, policy_id)
    assert gate["env"]["CLV_ARCHIVE_SETTING"] == "${{ vars." + setting + " }}"
    assert run_policy(workflow, policy_id, raw, ref, repo) == (
        expected if (ref, repo) == (MAIN, REPO) else "false")


def test_actual_start_consumers_share_one_resolved_flag_and_cleanup_always():
    workflow, policy_id, setting = POLICIES[0]
    jobs = steps(workflow)
    gate = policy(workflow, policy_id)
    reconcile = next(s for s in jobs if s.get("name", "").startswith("Reconcile upcoming"))
    archive = next(s for s in jobs if s.get("name") == "Archive independently verified actual-start receipts")
    cleanup = next(s for s in jobs if s.get("name") == "Remove protected match status response")
    resolved = "${{ steps." + policy_id + ".outputs.enabled }}"
    assert gate["run"] == policy(*POLICIES[1][:2])["run"]
    assert jobs.index(gate) < jobs.index(reconcile) < jobs.index(archive) < jobs.index(cleanup)
    assert reconcile["env"][setting] == archive["env"][setting] == resolved
    assert archive["if"] == ("always() && github.ref == 'refs/heads/main' && steps."
                             + policy_id + ".outputs.enabled == 'true'")
    assert archive["continue-on-error"] is True
    assert cleanup["if"] == "always()"
    assert archive["env"]["GH_TOKEN"] == "${{ secrets.TBT_DATA_GH_TOKEN }}"


@pytest.mark.parametrize("raw,ref", [(None, MAIN), ("true", MAIN), ("false", MAIN),
                                    ("TRUE", MAIN), ("invalid", MAIN), ("true", "refs/heads/topic")])
@pytest.mark.parametrize("morning,parent,early,deploy,checks", [
    ("true", "", "false", "false", True),
    ("false", "verified-parent", "false", "false", True),
    ("false", "", "true", "true", True),
    ("false", "", "true", "false", False),
    ("false", "", "false", "true", False),
    ("false", "", "false", "false", False),
])
def test_issued_identity_keeps_existing_morning_gate(raw, ref, morning, parent, early, deploy, checks):
    workflow, policy_id, setting = POLICIES[1]
    jobs = steps(workflow)
    gate = policy(workflow, policy_id)
    confirm = next(s for s in jobs if s.get("name") == "Confirm exactly deployed prediction publication")
    assert jobs.index(gate) < jobs.index(confirm)
    assert gate["if"] == confirm["if"] == "env.BLINQ_SKIP_STALE_DEPLOY != 'true'"
    assert confirm["env"][setting] == "${{ steps." + policy_id + ".outputs.enabled }}"
    enabled = run_policy(workflow, policy_id, raw, ref)
    # Execute the real workflow shell with a stand-in for the command; no write or provider call.
    result = subprocess.run(["bash", "-c", "python() { printf '%s\\n' \"$@\"; }\n" + confirm["run"]],
                            check=True, capture_output=True, text=True,
                            env={"PATH": os.environ["PATH"], setting: enabled, "GITHUB_REF": ref,
                                 "MORNING_REFRESH": morning, "MORNING_PARENT_RUN_ID": parent,
                                 "TBT_MORNING_EARLY_PUBLICATION": early, "DEPLOY_CURRENT": deploy,
                                 "TBT_DATA_REPOSITORY": "BackstageTalks/tbt-data"})
    args = result.stdout.splitlines()
    assert not result.stderr
    assert args[:7] == ["scripts/confirm_prediction_publication.py", "--data-repository",
                        "BackstageTalks/tbt-data", "--deployed-feed", "api/data/feed.json",
                        "--sync-serving-authority", "--require-prepared-evidence"]
    assert args[7:] == (["--check-offer-starts"]
                        + (["--archive-issued-identity"] if enabled == "true" else []) if checks else [])
