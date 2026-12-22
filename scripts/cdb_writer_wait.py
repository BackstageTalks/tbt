"""Read-only wait for the CDB writer before a job joins the deploy queue.

Kept apart from cdb_global_writer_lock.py, which must stay byte-identical with
its copy in tbt-data. Never creates, verifies or removes a lock.
"""
import argparse
import json
import os
import time

from cdb_global_writer_lock import DEFAULT_REPOSITORY, _remote_lock


def wait_until_free(repository: str, *, wait_seconds: int, interval_seconds: int = 60) -> str:
    """Advisory: the caller still has to acquire the lock itself."""
    deadline = time.monotonic() + max(0, wait_seconds)
    while True:
        try:
            # A long rate-limit pause belongs to acquire, not to this check.
            remote = _remote_lock(repository, retry_deadline=time.monotonic())
        except (RuntimeError, ValueError, OSError):
            return "unknown"
        if remote is None:
            return "free"
        if time.monotonic() + interval_seconds > deadline:
            return "busy"
        time.sleep(interval_seconds)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--wait-seconds", type=int, default=1800)
    repository = os.environ.get("TBT_DATA_REPOSITORY", DEFAULT_REPOSITORY)
    if repository != DEFAULT_REPOSITORY:
        raise SystemExit("CDB global lock repository must be BackstageTalks/tbt-data")
    print(json.dumps({"cdb_writer_prewait": wait_until_free(
        repository, wait_seconds=parser.parse_args().wait_seconds)}), flush=True)
