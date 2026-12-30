"""Deduplicate fixed GitHub annotations using read-only metadata, never private logs."""
import json
import os
import subprocess
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo


def api(path):
    response = subprocess.run(["gh", "api", "repos/" + os.environ["GITHUB_REPOSITORY"] + path],
                              check=True, capture_output=True, timeout=8)
    return json.loads(response.stdout)


def seen(workflow, marker, now, get=api):
    midnight = now.astimezone(ZoneInfo("Europe/Bratislava")).replace(
        hour=0, minute=0, second=0, microsecond=0)
    start = midnight.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    runs = get(f"/actions/workflows/{workflow}/runs?branch=main&created=%3E%3D{start}&per_page=100")
    deadline = time.monotonic() + 45
    for run in runs["workflow_runs"]:
        if run["status"] != "completed":
            continue
        if time.monotonic() >= deadline:
            return False
        jobs = get(f"/actions/runs/{int(run['id'])}/jobs")
        for job in jobs["jobs"]:
            if time.monotonic() >= deadline:
                return False
            check = int(job["check_run_url"].rsplit("/", 1)[1])
            notes = get(f"/check-runs/{check}/annotations?per_page=100")
            if any(note.get("message", "").strip() == marker for note in notes):
                return True
    return False


def alert(workflow, reason, level="error", lookup=seen):
    now = datetime.now(ZoneInfo("Europe/Bratislava"))
    marker = f"{workflow} {now.date()} {reason}"
    # No secrets, URLs, identifiers or exception strings in annotations.
    try:
        duplicate = lookup(workflow, marker, now)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        duplicate = False  # never lose an incident because metadata was unavailable
    if not duplicate:
        print(f"::{level}::{marker}", flush=True)
    else:
        print(f"Repeated incident: {marker}", flush=True)
