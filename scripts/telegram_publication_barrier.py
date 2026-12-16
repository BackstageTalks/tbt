"""Read-only final-publication barrier for BlinQ's morning Telegram delivery.

The current website generation is NOT a finality certificate while a related
production deploy is running. The barrier requires a successful deployment of
that generation and refuses active/failed newer production publications.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import re
from urllib.request import Request, urlopen

PRODUCTION_JOBS = {
    "data.yml": "Deploy current prediction generation",
    "ci.yml": "deploy",
}
ACTIVE = {"queued", "pending", "requested", "waiting", "in_progress"}


def _stamp(value):
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Deployment audit timestamps must be timezone-aware")
    return parsed.astimezone(timezone.utc)


def assess_publication_deployment(runs_and_jobs, feed_generated_at):
    """Pure fail-closed check of recent production writer jobs and final success."""
    feed_at = _stamp(feed_generated_at)
    jobs = []
    for workflow, records in runs_and_jobs.items():
        if workflow not in PRODUCTION_JOBS or not isinstance(records, list):
            raise ValueError("Unexpected publication job audit shape")
        for item in records:
            if not isinstance(item, dict):
                raise ValueError("Invalid publishing run")
            run = item.get("run") or {}
            if run.get("head_branch") != "main":
                continue
            created = _stamp(run["created_at"])
            if created < feed_at - timedelta(hours=3):
                continue
            publishes = [
                j for j in item.get("jobs", []) or []
                if isinstance(j, dict)
                and j.get("name") == PRODUCTION_JOBS[workflow]
            ]
            if not publishes and run.get("status") in ACTIVE:
                # A queued CI deploy job may not exist in the Jobs API until
                # its checks finish. Do not treat an unfinished workflow as a
                # non-publisher merely because that job is not listed yet.
                raise RuntimeError("Final offer not ready: active workflow may still deploy")
            for job in publishes:
                status, conclusion = str(job.get("status") or ""), str(job.get("conclusion") or "")
                if status in ACTIVE:
                    raise RuntimeError("Final offer not ready: related production deployment still running")
                if status != "completed":
                    raise RuntimeError("Final offer not ready: unknown publication job status")
                if conclusion == "skipped":
                    continue
                if conclusion == "success":
                    completed = _stamp(job["completed_at"])
                    if completed >= feed_at:
                        jobs.append((created, "success", workflow, run.get("id")))
                else:
                    jobs.append((created, "failed", workflow, run.get("id")))
    jobs.sort(key=lambda r: r[0], reverse=True)
    if not jobs or jobs[0][1] != "success":
        raise RuntimeError("Final offer not ready: no successful latest production publication")
    return {"status": "final_deployment_verified",
            "workflow": jobs[0][2], "run_id": jobs[0][3],
            "feed_generated_at": feed_at.isoformat()}


def verify_final_offer_snapshot(source, now, *, activation_day="2026-11-18"):
    """Require one manifest-verified, explicitly finalized private daily offer."""
    from telegram_offer_publisher import day
    from tbt.services.publication import final_offer_digest

    if day(now) < activation_day:
        return {"status": "legacy_day"}
    if (not isinstance(source, dict) or source.get("schema") != 1
            or source.get("confirmed_only") is not True
            or source.get("betting_day") != day(now)):
        raise RuntimeError("Final offer unavailable: wrong day or unconfirmed release")
    certificate = source.get("final_offer")
    if (not isinstance(certificate, dict) or certificate.get("schema") != 1
            or certificate.get("status") != "final"
            or certificate.get("betting_day") != day(now)
            or certificate.get("confirmed_at") != source.get("generated_at")
            or certificate.get("premium_sha256") != final_offer_digest(source)
            or type(certificate.get("issuer_run_id")) is not int
            or certificate["issuer_run_id"] <= 0):
        raise RuntimeError("Final offer certificate missing or changed")
    confirmed_at = _stamp(source["generated_at"])
    feed_at = _stamp(source["source_feed_generated_at"])
    if feed_at > confirmed_at or confirmed_at > now + timedelta(minutes=5):
        raise RuntimeError("Invalid final offer confirmation clock")
    sections = (
        "top_daily_picks", "value_picks", "ace_picks",
        "prime_picks", "sg_picks", "doubles_picks",
    )
    totals = source.get("totals")
    if not isinstance(totals, dict):
        raise RuntimeError("Final offer category totals missing")
    for section in sections:
        rows = source.get(section)
        if (not isinstance(rows, list) or type(totals.get(section)) is not int
                or totals[section] != len(rows)):
            raise RuntimeError("Final offer section is incomplete: " + section)
    if source["top_daily_picks"] and not str(
        ((source.get("market_selection") or {}).get("top_daily_rule") or {}).get("policy") or ""
    ).strip():
        raise RuntimeError("Final TOP selector policy missing")
    return {
        "status": "final_private_offer_verified",
        "betting_day": day(now),
        "premium_sha256": certificate["premium_sha256"],
    }


def _failed_readonly_snapshot_preflight(workflow, job):
    """Recognize only known jobs that stopped before every publication write."""
    if job.get("conclusion") != "failure" or workflow not in ("data.yml", "ci.yml"):
        return False
    steps = job.get("steps")
    if not isinstance(steps, list):
        return False
    required = {
        "Prepare immutable serving snapshot": "failure",
        "Freeze immutable issuance evidence before deploy": "skipped",
        "Deploy refreshed feed and application": "skipped",
        "Confirm exactly deployed prediction publication": "skipped",
    } if workflow == "data.yml" else {
        "Reconcile explicitly pinned already-issued TOP offer": "skipped",
        "Prepare private serving feed": "failure",
        "Deploy BlinQ to Azure Static Web Apps": "skipped",
        "Confirm deployed prediction publication": "skipped",
    }
    for name, conclusion in required.items():
        matches = [step for step in steps if isinstance(step, dict) and step.get("name") == name]
        if (len(matches) != 1 or matches[0].get("status") != "completed"
                or matches[0].get("conclusion") != conclusion):
            return False
    return True


def assess_final_offer_writers(runs_and_jobs, source):
    """A finalized snapshot is sufficient; no live website readback required.

    A concurrent or subsequently started publishing run invalidates readiness.
    Only a new confirmed private release may establish another final offer.
    """
    feed_at = _stamp(source["source_feed_generated_at"])
    confirmed_at = _stamp(source["generated_at"])
    issuer_run_id = (source.get("final_offer") or {}).get("issuer_run_id")
    if type(issuer_run_id) is not int or issuer_run_id <= 0:
        raise RuntimeError("Final offer is missing its confirming publication run")
    for workflow, records in runs_and_jobs.items():
        if workflow not in PRODUCTION_JOBS or not isinstance(records, list):
            raise ValueError("Unexpected final offer writer audit shape")
        for item in records:
            if not isinstance(item, dict):
                raise ValueError("Invalid publishing run")
            run = item.get("run") or {}
            if run.get("head_branch") != "main":
                continue
            created = _stamp(run["created_at"])
            if created < feed_at - timedelta(hours=3):
                continue
            publishing = [
                j for j in item.get("jobs", []) or []
                if isinstance(j, dict) and j.get("name") == PRODUCTION_JOBS[workflow]
            ]
            if not publishing and run.get("status") in ACTIVE:
                raise RuntimeError("Final offer not ready: possible publisher still running")
            for job in publishing:
                if job.get("status") in ACTIVE:
                    raise RuntimeError("Final offer not ready: publisher still running")
                if job.get("status") != "completed":
                    raise RuntimeError("Final offer not ready: unknown publisher status")
                if job.get("conclusion") == "skipped":
                    continue
                if job.get("conclusion") not in ("success", "failure", "cancelled"):
                    raise RuntimeError("Final offer not ready: unknown publication outcome")
                if int(run.get("id") or 0) != issuer_run_id:
                    # An explicitly proven read-only rejection did not replace
                    # the prior issuer's sealed snapshot or publish to the web.
                    # Any missing/unknown step or later failure still fences.
                    if _failed_readonly_snapshot_preflight(workflow, job):
                        continue
                    completed_at = job.get("completed_at")
                    if not completed_at:
                        raise RuntimeError("Final offer not ready: missing publisher completion evidence")
                    if created >= confirmed_at or _stamp(completed_at) >= confirmed_at:
                        raise RuntimeError("Final offer not ready: newer publication requires confirmation")
    return {
        "status": "final_private_offer_writers_idle",
        "betting_day": source["betting_day"],
        "confirmed_at": confirmed_at.isoformat(),
    }


def verify_live_publication_barrier(source, *, token, repository, now=None,
                                    activation_day="2026-11-18", reader=None,
                                    final_offer_only=False):
    """Use the existing GitHub Actions read API; no provider requests or writes."""
    from telegram_offer_publisher import day
    now = now or datetime.now(timezone.utc)
    if day(now) < activation_day:
        return {"status": "legacy_day"}
    if final_offer_only:
        verify_final_offer_snapshot(source, now, activation_day=activation_day)
    if (not token or not re.fullmatch(r"[\w.-]+/[\w.-]+", str(repository or ""))
            or not isinstance(source, dict)
            or not source.get("source_feed_generated_at")):
        raise RuntimeError("Final deployment verification requires trusted source and Actions credentials")

    def api(path):
        if reader is not None:
            return reader(path)
        request = Request("https://api.github.com/repos/" + repository + "/" + path,
                          headers={"Authorization": "Bearer " + token,
                                   "Accept": "application/vnd.github+json",
                                   "X-GitHub-Api-Version": "2022-11-28"})
        with urlopen(request, timeout=15) as response:
            blob = response.read(500001)
        if len(blob) > 500000:
            raise RuntimeError("Publishing workflow verification response exceeds limit")
        return json.loads(blob)

    data = {}
    for workflow in PRODUCTION_JOBS:
        value = api("actions/workflows/" + workflow + "/runs?per_page=30")
        records = value.get("workflow_runs")
        if not isinstance(records, list):
            raise RuntimeError("Final deployment verification missing workflow history")
        matched = []
        feed_at = _stamp(source["source_feed_generated_at"])
        for run in records:
            if not isinstance(run, dict) or run.get("head_branch") != "main":
                continue
            if _stamp(run["created_at"]) < feed_at - timedelta(hours=3):
                continue
            if len(matched) >= 15:
                raise RuntimeError("Too many concurrent publication runs for bounded finality check")
            job_response = api("actions/runs/" + str(int(run["id"])) + "/jobs?per_page=100")
            if not isinstance(job_response.get("jobs"), list):
                raise RuntimeError("Final deployment verification missing job history")
            matched.append({"run": run, "jobs": job_response["jobs"]})
        data[workflow] = matched
    if final_offer_only:
        return assess_final_offer_writers(data, source)
    return assess_publication_deployment(data, source["source_feed_generated_at"])
