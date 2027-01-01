"""Cooperative priority for the low-priority auto writer only."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

from api_hourly_evening import BRATISLAVA, TENNIS_REFRESH_SK
import cdb_global_writer_lock as lock
from tbt.providers.budget import RequestBudgetExceeded


def protected(now, *, collecting=False):
    if now.utcoffset() is None:
        raise ValueError("aware clock required")
    local = now.astimezone(BRATISLAVA)
    # Reserve 30 min collection + 10 min finalization on admission.
    # An existing collector drains early even if dispatch is delayed.
    lead = timedelta(minutes=10 if collecting else 40)
    return any(-timedelta(minutes=25) <= datetime.combine(local.date(), slot, BRATISLAVA) - local <= lead
               for slot in TENNIS_REFRESH_SK)


def active():
    # Protect all data.yml modes. Titles alone cannot distinguish refreshes.
    # Never use the private data token to inspect public workflow state.
    env = dict(os.environ, GH_TOKEN=os.environ["NIGHT_PUBLIC_GH_TOKEN"])
    url = "repos/BackstageTalks/tbt/actions/workflows/data.yml/runs?per_page=20"
    result = json.loads(subprocess.check_output(
        ["gh", "api", url], env=env, timeout=6, stderr=subprocess.DEVNULL))
    if not isinstance(result, dict):
        return True
    total, runs = result.get("total_count"), result.get("workflow_runs")
    if (type(total) is not int or total < 0 or not isinstance(runs, list)
            or len(runs) != min(total, 20)):
        return True
    return any(not isinstance(run, dict) or run.get("status") != "completed" for run in runs)


def defer(collecting=False):
    try:
        # Re-read wall time after API latency and every wait for the writer.
        return (protected(datetime.now(timezone.utc), collecting=collecting)
                or active() or protected(datetime.now(timezone.utc), collecting=collecting))
    except (OSError, KeyError, ValueError, subprocess.SubprocessError):
        print("::warning::Cannot confirm refresh status; deferring auto fill", flush=True)
        return True


def admit(wait_seconds):
    repo, path = lock.DEFAULT_REPOSITORY, Path(lock.DEFAULT_STATE)
    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        if protected(datetime.now(timezone.utc)):
            return False
        if lock._remote_lock(repo, retry_deadline=deadline) is None:
            if defer() or time.monotonic() >= deadline:
                return False
            # A competing atomic create must not silently queue behind a refresh.
            try:
                lock.acquire(repo, path, wait_seconds=0)
            except RuntimeError as exc:
                if str(exc).startswith("CDB global writer busy;"):
                    return False
                raise
            # Cover dispatch during tag creation. The workflow's always step
            # releases only our verified tag, including after this early exit.
            return not defer() and time.monotonic() < deadline
        time.sleep(min(60, max(0, deadline - time.monotonic())))
    return False


class RefreshGuard:
    def __init__(self):
        self.next_check = 0
        self.stopped = False

    def check(self):
        if not self.stopped and time.monotonic() >= self.next_check:
            self.stopped = defer(collecting=True)
            self.next_check = time.monotonic() + 45
        if self.stopped:
            # Follow the same final checkpoint and independent readback as
            # reaching the scheduled quota cutoff. Never interrupt publication.
            raise RequestBudgetExceeded("Auto fill yielding to prediction refresh")


if __name__ == "__main__":
    if not admit(int(sys.argv[1])):
        print("Auto fill deferred for writer availability or prediction priority")
        sys.exit(75)
