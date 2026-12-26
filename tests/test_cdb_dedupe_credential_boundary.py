"""Offline contract for the dedicated dedupe workflow credential boundary."""
import os
import itertools
import re
from pathlib import Path
import subprocess

import yaml


WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/cdb-dedupe-hist-js.yml"
CANONICAL_CONDITION = (
    "github.repository == 'BackstageTalks/tbt' && "
    "github.ref == 'refs/heads/main' && "
    "github.event_name == 'workflow_dispatch' && "
    "vars.CDB_DEDUPE_CANONICAL_ENABLED == 'true'"
)
READ_TOKEN = "${{ steps.read_token.outputs.token }}"
WRITE_TOKEN = "${{ secrets.CDB_DEDUPE_MAIN_WRITE_TOKEN }}"
READ_STEPS = {
    "Verify private repository visibility",
    "Download one coherent checksum-verified canonical snapshot",
    "Independently re-download and verify every canonical match",
}
WRITE_STEPS = {
    "Require protected main writer token for approved write",
    "Acquire global canonical writer lock",
    "Create immutable prewrite backup and independently verify checksum",
    "Persist exact prewrite batch evidence in private data release",
    "Publish audited changes only if base manifest remains identical",
    "Release global canonical writer lock",
}


def workflow():
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def test_pr_offline_job_never_receives_private_credentials():
    wf = workflow()
    jobs = wf["jobs"]
    assert set(jobs) == {"pr-offline", "enrich"}
    offline = jobs["pr-offline"]
    assert offline["if"] == "github.event_name == 'pull_request'"
    assert offline["permissions"] == {"contents": "read"}
    assert "environment" not in offline
    assert "env" not in offline
    encoded = yaml.safe_dump(offline)
    for forbidden in ("secrets.", "GH_TOKEN", "create-github-app-token", "private-data", "upload-artifact", "gh release", "download_stable_cdb.py --", "--mode write"):
        assert forbidden not in encoded
    checkout = offline["steps"][0]
    assert checkout["uses"] == "actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683"
    assert checkout["with"] == {"persist-credentials": False}


def test_trusted_main_and_step_scoped_read_write_tokens():
    wf = workflow()
    triggers = wf.get("on", wf.get(True))
    assert set(triggers) == {"pull_request", "push", "workflow_dispatch"}
    assert triggers["push"] == {"branches": ["main"], "paths": [".github/cdb-dedupe-request.json"]}
    job = wf["jobs"]["enrich"]
    assert job["if"].strip() == CANONICAL_CONDITION
    assert job["environment"] == "cdb-dedupe-trusted-main"
    assert job["permissions"] == {"contents": "read"}
    assert "GH_TOKEN" not in job["env"]
    assert "secrets." not in yaml.safe_dump(job["env"])
    checkout = job["steps"][0]
    assert checkout["with"] == {"persist-credentials": False}
    named = {step.get("name"): step for step in job["steps"]}
    scoped = {name: step["env"]["GH_TOKEN"] for name, step in named.items()
              if "GH_TOKEN" in step.get("env", {})}
    assert scoped == {**dict.fromkeys(READ_STEPS, READ_TOKEN), **dict.fromkeys(WRITE_STEPS, WRITE_TOKEN)}
    for name in WRITE_STEPS:
        assert "steps.request.outputs.mode == 'write'" in named[name]["if"]
    assert named["Release global canonical writer lock"]["if"].startswith("always()")
    mint = named["Mint private data read-only App token"]
    assert mint["uses"] == "actions/create-github-app-token@fee1f7d63c2ff003460e3d139729b119787bc349"
    assert mint["with"]["owner"] == "BackstageTalks"
    assert mint["with"]["repositories"] == "tbt-data"
    assert mint["with"]["permission-contents"] == "read"
    assert mint["with"]["private-key"] == "${{ secrets.CDB_DEDUPE_MAIN_READ_APP_KEY }}"
    assert "skip-token-revoke" not in mint["with"]
    assert "git ls-remote --exit-code origin refs/heads/main" in named["Require exact current trusted main"]["run"]
    assert "secrets.TBT_DATA_GH_TOKEN" not in WORKFLOW.read_text(encoding="utf-8")
    assert not any(step.get("uses", "").startswith("actions/upload-artifact") for step in job["steps"])


def test_manual_dispatch_never_writes_and_all_legacy_pushes_are_refused():
    request = next(step["run"] for step in workflow()["jobs"]["enrich"]["steps"]
                   if step.get("id") == "request")
    fake_jq = r"""
jq() {
  case "$*" in
    *'.mode // '*) printf '%s\n' "$TEST_MODE";;
    *'.approved_by_operator // '*) printf '%s\n' "$TEST_APPROVAL";;
    *'.workflow // '*) printf '%s\n' "$TEST_WORKFLOW";;
    *) return 9;;
  esac
}
"""
    cases = (
        ("workflow_dispatch", "write", "true", "cdb-dedupe-hist-js.yml", 0, "dry-run"),
        ("push", "dry-run", "false", "other.yml", 1, None),
        ("push", "write", "true", "cdb-dedupe-hist-js.yml", 1, None),
        ("push", "write", "false", "cdb-dedupe-hist-js.yml", 1, None),
        ("push", "write", "true", "other.yml", 1, None),
        ("push", "other", "true", "cdb-dedupe-hist-js.yml", 1, None),
    )
    for event, mode, approval, wf, status, expected in cases:
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
               "GITHUB_EVENT_NAME": event, "GITHUB_OUTPUT": os.devnull,
               "TBT_DATA_REPOSITORY": "BackstageTalks/tbt-data",
               "TEST_MODE": mode, "TEST_APPROVAL": approval, "TEST_WORKFLOW": wf}
        result = subprocess.run(["bash", "-c", fake_jq + request], env=env, text=True, capture_output=True)
        assert result.returncode == status
        if expected is not None:
            assert f"Staged stats import mode: {expected}" in result.stdout


def test_54_event_repo_ref_switch_combinations_and_legacy_approved_push():
    # Parse the actual job if-expression, not a duplicated allowlist.
    expression = workflow()["jobs"]["enrich"]["if"].strip()
    clauses = []
    for raw in expression.split(" && "):
        match = re.fullmatch(r"([a-zA-Z0-9_.]+) == '([^']+)'", raw)
        assert match, raw
        clauses.append(match.groups())
    assert len(clauses) == 4
    cases = itertools.product(
        ("pull_request", "push", "workflow_dispatch"),
        ("BackstageTalks/tbt", "other/tbt"),
        ("refs/heads/main", "refs/heads/feature", "refs/pull/42/merge"),
        ("true", "false", ""),
    )
    count = 0
    for event, repo, ref, enabled in cases:
        context = {
            "github.event_name": event,
            "github.repository": repo,
            "github.ref": ref,
            "vars.CDB_DEDUPE_CANONICAL_ENABLED": enabled,
        }
        admitted = all(context[key] == expected for key, expected in clauses)
        assert admitted == (
            event == "workflow_dispatch" and repo == "BackstageTalks/tbt"
            and ref == "refs/heads/main" and enabled == "true"
        )
        count += 1
    assert count == 54

    # Current main's historical request is mode=write/approved_by_operator=true.
    # No value in that request or enabling switch may make a push eligible.
    legacy_marker = {"mode": "write", "approved_by_operator": True,
                     "workflow": "cdb-dedupe-hist-js.yml"}
    assert legacy_marker["mode"] == "write" and legacy_marker["approved_by_operator"]
    context = {"github.event_name": "push", "github.repository": "BackstageTalks/tbt",
               "github.ref": "refs/heads/main", "vars.CDB_DEDUPE_CANONICAL_ENABLED": "true"}
    assert not all(context[key] == expected for key, expected in clauses)
