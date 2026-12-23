"""Bounded, read-only proof of a deployment for the exact watchdog revision."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import re
import time
from urllib.request import HTTPRedirectHandler, Request, build_opener

_SHA = re.compile(r"[0-9a-f]{40}")
_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
CI = ".github/workflows/ci.yml"
CHECKS = "checks"
PUBLISHERS = {
    CI: ("deploy", "Deploy BlinQ to Azure Static Web Apps"),
    ".github/workflows/data.yml": ("Deploy current prediction generation", "Deploy refreshed feed and application"),
    ".github/workflows/ui-hotfix-deploy.yml": ("deploy", "Deploy current UI/API to Azure"),
}
# Deliberately recognize only the authoritative predicate this proof knows.
# A changed workflow automatically drops queued/running checks grace.
_CI_PREDICATE = """  deploy:
    needs: checks
    if: >-
      github.event_name == 'workflow_dispatch' ||
      (github.event_name == 'push' &&
       !contains(github.event.head_commit.message, '[audit-only]') &&
       (vars.TBT_DEPLOY_ENABLED == 'true' ||
        contains(github.event.head_commit.message, '[deploy-current]') ||
        needs.checks.outputs.pending_match_status_deploy == 'true'))
"""
MAX_CI_GRACE = timedelta(minutes=12)
MAX_ACTIVE_UPLOAD = timedelta(minutes=5)
# A deploy waits for the production lock, which a prediction refresh can hold for 40 minutes.
MAX_DEPLOY_QUEUE = timedelta(minutes=90)
_ACTIVE = {"queued", "in_progress"}
_WAITING = _ACTIVE | {"pending", "requested", "waiting"}
_BAD = {"failure", "cancelled", "timed_out", "action_required", "stale", "startup_failure"}


@dataclass(frozen=True)
class DeployProof:
    run_id: int
    deadline: datetime
    phase: str


def explicit_main_push_deploy(workflow_source, commit_message):
    message = commit_message.casefold()
    return (
        workflow_source.count("\n  deploy:\n") == 1 and _CI_PREDICATE in workflow_source
        and "[deploy-current]" in message and "[audit-only]" not in message
    )


def _clock(value):
    try:
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return instant.astimezone(timezone.utc) if instant.utcoffset() is not None else None
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None


def _job_ok(job, expected_sha, run_id, now, *, may_be_queued=False):
    if not isinstance(job, dict) or job.get("head_sha") != expected_sha or job.get("run_id") != run_id:
        return False
    status, conclusion = job.get("status"), job.get("conclusion")
    if status == "completed":
        if conclusion != "success":
            return False
    elif status == "queued" and may_be_queued:
        if conclusion is not None:
            return False
    elif status != "in_progress" or conclusion is not None:
        return False
    steps = job.get("steps")
    if not isinstance(steps, list) or any(
        not isinstance(step, dict) or step.get("conclusion") in _BAD for step in steps
    ):
        return False
    if status == "queued":
        return True
    started = _clock(job.get("started_at"))
    done = _clock(job.get("completed_at"))
    return started is not None and started <= now and (
        started <= done <= now if status == "completed" and done is not None
        else status != "completed" and done is None
    )


def evaluate_proof(run, jobs, *, repo, expected_sha, explicit_ci, now):
    """Verify exact publisher identity and first-attempt clocks from Actions."""
    if not isinstance(run, dict) or not isinstance(jobs, list):
        return None
    run_id, path = run.get("id"), run.get("path")
    created = _clock(run.get("created_at"))
    head_repo = run.get("head_repository")
    if (
        type(run_id) is not int or run_id <= 0 or path not in PUBLISHERS
        or not isinstance(head_repo, dict) or str(head_repo.get("full_name", "")).casefold() != repo.casefold()
        or run.get("head_branch") != "main" or run.get("head_sha") != expected_sha
        or type(run.get("run_attempt")) is not int or run["run_attempt"] != 1
        or run.get("event") not in {"push", "workflow_dispatch"}
        or run.get("status") not in _ACTIVE or run.get("conclusion") is not None
        or created is None or created > now
    ):
        return None
    if any(not isinstance(job, dict) for job in jobs):
        return None
    deploy_name, upload_name = PUBLISHERS[path]
    candidates = [job for job in jobs if job.get("name") == deploy_name]
    checks = [job for job in jobs if job.get("name") == CHECKS]
    if len(candidates) > 1 or len(checks) > 1:
        return None

    ci_push = path == CI and run.get("event") == "push"
    ci_deadline = created + MAX_CI_GRACE
    if ci_push:
        commit = run.get("head_commit")
        committed = _clock(commit.get("timestamp")) if isinstance(commit, dict) else None
        if committed is None or commit.get("id") != expected_sha or not committed <= created:
            return None
        # A second push of an identical SHA cannot restart the original window.
        ci_deadline = min(ci_deadline, committed + MAX_CI_GRACE)
    # CI checks are a required prerequisite, never masked by a deploy job.
    if path == CI and (
        len(checks) != 1
        or not _job_ok(checks[0], expected_sha, run_id, now, may_be_queued=True)
    ):
        return None
    if candidates and not _job_ok(candidates[0], expected_sha, run_id, now, may_be_queued=True):
        return None
    if candidates and candidates[0].get("status") == "completed":
        return None

    if candidates and candidates[0].get("status") == "in_progress" and run.get("status") == "in_progress":
        deploy = candidates[0]
        matching = [step for step in deploy["steps"] if step.get("name") == upload_name]
        if len(matching) != 1:
            return None
        step = matching[0]
        status = step.get("status")
        started, completed = _clock(step.get("started_at")), _clock(step.get("completed_at"))
        if status in {"in_progress", "completed"}:
            if started is None or not created <= started <= now:
                return None
            if (status == "completed" and (
                    step.get("conclusion") != "success" or completed is None or not started <= completed <= now
                )) or (status == "in_progress" and (step.get("conclusion") is not None or completed is not None)):
                return None
            deadline = min(started + MAX_ACTIVE_UPLOAD, ci_deadline) if ci_push else started + MAX_ACTIVE_UPLOAD
            return DeployProof(run_id, deadline, "exact_upload") if now < deadline else None
        if status not in {"queued", "pending"} or step.get("conclusion") is not None:
            return None

    if ci_push and explicit_ci and now < ci_deadline:
        return DeployProof(run_id, ci_deadline, "explicit_main_push_ci")
    return None


def ancestor_verified(read, live_sha, expected_sha):
    if not _SHA.fullmatch(live_sha) or not _SHA.fullmatch(expected_sha) or live_sha == expected_sha:
        return False
    result = read(f"compare/{live_sha}...{expected_sha}?per_page=1")
    if not isinstance(result, dict):
        return False
    base = result.get("base_commit")
    ancestor = result.get("merge_base_commit")
    return (
        result.get("status") == "ahead" and type(result.get("behind_by")) is int and result["behind_by"] == 0
        and type(result.get("ahead_by")) is int and result["ahead_by"] > 0
        and isinstance(base, dict) and base.get("sha") == live_sha
        and isinstance(ancestor, dict) and ancestor.get("sha") == live_sha
    )


def queued_deploy(read, *, live_sha, expected_sha, now):
    """CI run of this exact main commit that is still on its way to production, else None.

    The limit counts from the oldest commit missing in production, so further
    merges cannot postpone the alarm.
    """
    if not ancestor_verified(read, live_sha, expected_sha):
        return None
    commits = read(f"compare/{live_sha}...{expected_sha}?per_page=1").get("commits")
    if not isinstance(commits, list) or not commits:
        return None
    oldest = _clock(commits[0]["commit"]["committer"]["date"])
    if oldest is None or not oldest <= now < oldest + MAX_DEPLOY_QUEUE:
        return None
    payload = read(f"actions/workflows/ci.yml/runs?head_sha={expected_sha}&branch=main&per_page=5")
    for run in payload.get("workflow_runs") or []:
        if (run.get("head_sha") != expected_sha or run.get("event") not in {"push", "workflow_dispatch"}
                or run.get("status") not in _WAITING):
            continue
        message = str((run.get("head_commit") or {}).get("message") or "").casefold()
        if run["event"] == "push" and "[audit-only]" in message:
            continue  # ci.yml never deploys it
        jobs = read(f"actions/runs/{run['id']}/jobs?per_page=100").get("jobs")
        if isinstance(jobs, list) and not any(
                job.get("conclusion") in _BAD or (job.get("name") == "deploy" and job.get("status") == "completed")
                for job in jobs):
            return run["id"]
    return None


def exact_deploy(read, *, repo, expected_sha, explicit_ci, now, previous_run=None):
    if previous_run is not None:
        runs = [read(f"actions/runs/{previous_run}")]
    else:
        payload = read(f"actions/runs?head_sha={expected_sha}&branch=main&per_page=30")
        runs = payload.get("workflow_runs") if isinstance(payload, dict) else None
        if not isinstance(runs, list):
            return None
        runs = [
            run for run in runs if isinstance(run, dict)
            and run.get("path") in PUBLISHERS
            and run.get("head_sha") == expected_sha and run.get("status") in _ACTIVE
            and type(run.get("id")) is int and run["id"] > 0
        ]
    if len(runs) > 3:
        return None  # Many overlapping writers are not unambiguous evidence.
    proofs = []
    for run in runs:
        if not isinstance(run, dict) or type(run.get("id")) is not int or run["id"] <= 0:
            return None
        if previous_run is not None and run["id"] != previous_run:
            return None
        payload = read(f"actions/runs/{run['id']}/jobs?per_page=100")
        jobs = payload.get("jobs") if isinstance(payload, dict) else None
        proof = evaluate_proof(run, jobs, repo=repo, expected_sha=expected_sha, explicit_ci=explicit_ci, now=now)
        if proof:
            proofs.append(proof)
    return proofs[0] if len(proofs) == 1 else None


def read_api(repo, token, remaining):
    if not _REPO.fullmatch(repo) or not token:
        raise ValueError("A read-only Actions identity is required")

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    opener = build_opener(NoRedirect())

    def read(path):
        allowance = remaining()
        if allowance <= 0:
            raise TimeoutError("Fixed watchdog grace expired")
        request = Request(
            f"https://api.github.com/repos/{repo}/{path}",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28"},
        )
        with opener.open(request, timeout=min(6, allowance)) as result:
            raw = result.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError("Oversized deployment proof response")
        return json.loads(raw)
    return read


def wait_for_exact_deploy(*, live_sha, expected_sha, repo, explicit_ci, read, probe,
                          monotonic=time.monotonic, clock=lambda: datetime.now(timezone.utc),
                          pause=time.sleep, wait_seconds=600, poll_seconds=15):
    """Return only after another full successful verification; otherwise fail closed.

    New Actions polls cannot replace the original run, extend its original
    deadline or defer a newly failed integrity check.
    """
    hard_end = monotonic() + wait_seconds
    if not ancestor_verified(read, live_sha, expected_sha):
        return "stale"
    proof = exact_deploy(read, repo=repo, expected_sha=expected_sha, explicit_ci=explicit_ci, now=clock())
    if not proof:
        return "stale"
    deadline = proof.deadline
    while True:
        remaining = min(hard_end - monotonic(), (deadline - clock()).total_seconds())
        if remaining <= 0:
            return "stale"
        pause(min(poll_seconds, remaining))
        remaining = min(hard_end - monotonic(), (deadline - clock()).total_seconds())
        if remaining <= 0:
            return "stale"
        result, seen_sha = probe(remaining)
        if result not in {"current", "stale", "timeout"}:
            return "unverified"
        if monotonic() >= hard_end or clock() >= deadline:
            return "stale"
        if result == "current":
            return "current"
        if result == "timeout" or seen_sha != live_sha:
            return "stale"
        active = exact_deploy(
            read, repo=repo, expected_sha=expected_sha, explicit_ci=explicit_ci,
            now=clock(), previous_run=proof.run_id,
        )
        if not active:
            return "stale"
        deadline = min(deadline, active.deadline)
