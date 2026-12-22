"""Cross-repository, fail-closed single-writer lock for BlinQ canonical CDB.

GitHub Actions concurrency groups DO NOT serialize different repositories.
An annotated tag ref in the PRIVATE data repository is created atomically.
Only the run that owns its exact tag-object SHA may verify/release it.

A canceled runner may leave a stale lock: intentionally never steal or
time-expire it automatically. Operator must inspect the owning run first.
"""
from __future__ import annotations

import argparse
import json
import math
import re
from email.utils import parsedate_to_datetime
import os
from pathlib import Path
import subprocess
import time

LOCK_REF = "refs/tags/blinq-cdb-global-writer"
LOCK_GET = "git/ref/tags/blinq-cdb-global-writer"
DEFAULT_REPOSITORY = "BackstageTalks/tbt-data"
DEFAULT_STATE = ".cdb-global-writer-lock.json"


class LockRefNotVisible(RuntimeError):
    """A newly created lock ref has not become readable yet; never imply ownership."""


RATE_LIMIT_MAX_WAIT = 600
RATE_LIMIT_FALLBACK = 60


def _split_http_response(stdout: str) -> tuple[int | None, dict[str, str], str]:
    """Strip gh api --include headers without changing the response body."""
    match = re.match(r"^HTTP/\S+\s+(\d{3})[^\r\n]*\r?\n", stdout)
    if not match:
        return None, {}, stdout
    separator = re.search(r"\r?\n\r?\n", stdout)
    if not separator:
        return int(match.group(1)), {}, ""
    headers = {}
    for line in stdout[match.end():separator.start()].splitlines():
        key, colon, value = line.partition(":")
        if colon:
            headers[key.strip().lower()] = value.strip()
    return int(match.group(1)), headers, stdout[separator.end():]


def _rate_limit_delay(status: int | None, headers: dict[str, str], error: str) -> int | None:
    """Only explicit GitHub 403/429 throttling is eligible for rate retries."""
    if status is None:
        match = re.search(r"\bHTTP\s+(403|429|401|404)\b", error, re.I)
        status = int(match.group(1)) if match else None
    if status not in (403, 429):
        return None
    for key in ("retry-after", "x-ratelimit-remaining", "x-ratelimit-reset"):
        match = re.search(r"(?im)^\s*" + key + r"\s*:\s*([^\r\n]+)", error)
        if match and key not in headers:
            headers[key] = match.group(1).strip()
    if not re.search(r"rate[\s-]+limit", error, re.I) and headers.get("x-ratelimit-remaining") != "0":
        return None
    try:
        retry_after = headers.get("retry-after")
        if retry_after is not None:
            try:
                return max(1, math.ceil(float(retry_after)))
            except ValueError:
                return max(1, math.ceil(parsedate_to_datetime(retry_after).timestamp() - time.time()))
        if headers.get("x-ratelimit-remaining") == "0" and "x-ratelimit-reset" in headers:
            return max(1, math.ceil(float(headers["x-ratelimit-reset"]) - time.time()) + 1)
    except (ValueError, TypeError, OverflowError):
        pass
    return RATE_LIMIT_FALLBACK


class GitHubRateLimitError(RuntimeError):
    """A definite GitHub rate-limit refusal, not an ambiguous transport failure."""


def _api(repository: str, endpoint: str, *, method: str = "GET",
         data: dict | None = None, retry_deadline: float | None = None,
         delete_state: dict | None = None) -> dict:
    if not os.environ.get("GH_TOKEN"):
        raise RuntimeError("GH_TOKEN required for cross-repository CDB lock")
    command = ["gh", "api", "--include", "--method", method, f"repos/{repository}/{endpoint}"]
    if data is not None:
        command += ["--input", "-"]
    deadline = retry_deadline if retry_deadline is not None else time.monotonic() + RATE_LIMIT_MAX_WAIT
    while True:
        result = subprocess.run(
            command, input=json.dumps(data) if data is not None else None,
            text=True, capture_output=True,
        )
        status, headers, body = _split_http_response(result.stdout or "")
        if not result.returncode:
            return json.loads(body) if body.strip() else {}
        error = (result.stderr or "") + "\n" + body
        delay = _rate_limit_delay(status, headers, error)
        message = f"GitHub {method} {endpoint} failed: " + (
            f"HTTP {status}: " if status is not None else ""
        ) + (result.stderr or "")[:400]
        if delay is None:
            raise RuntimeError(message)
        # No blind DELETE retry, including callers outside release().
        if method == "DELETE" and (
            delete_state is None or endpoint != "git/refs/tags/blinq-cdb-global-writer"
        ):
            raise GitHubRateLimitError(message)
        if time.monotonic() + delay >= deadline:
            raise GitHubRateLimitError(message + " (rate-limit retry budget exhausted)")
        print(f"GitHub rate limit; waiting {delay}s", flush=True)
        time.sleep(delay)
        if method == "DELETE":
            # Use the same deadline for the ownership reads. The exact
            # ref and immutable owner tag must still match after the wait.
            _assert_ownership(repository, delete_state, retry_deadline=deadline)
            remote = _remote_lock(repository, retry_deadline=deadline)
            if not remote or remote.get("object", {}).get("sha") != delete_state["tag_sha"]:
                raise RuntimeError("CDB lock missing or owned by a different writer")
        if time.monotonic() >= deadline:
            raise GitHubRateLimitError(message + " (rate-limit retry budget exhausted)")


def _remote_lock(repository: str, *, retry_deadline: float | None = None) -> dict | None:
    try:
        options = {} if retry_deadline is None else {"retry_deadline": retry_deadline}
        return _api(repository, LOCK_GET, **options)
    except RuntimeError as exc:
        # Treat only a positive HTTP 404 as absent; authorization or transport
        # failures must not be mistaken for an unlocked resource.
        if "HTTP 404" in str(exc):
            return None
        raise


def _owner() -> str:
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    run = os.environ.get("GITHUB_RUN_ID", "").strip()
    attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "").strip()
    if not repo or not run or not attempt:
        raise RuntimeError("GitHub owner identity (repo/run/attempt) missing")
    return f"{repo}/actions/runs/{run}/attempts/{attempt}"


def _assert_ownership(repository: str, state: dict, *, retry_deadline: float | None = None) -> None:
    if state.get("repository") != repository or state.get("owner") != _owner():
        raise RuntimeError("CDB lock state belongs to a different repository/run")
    options = {} if retry_deadline is None else {"retry_deadline": retry_deadline}
    remote = _remote_lock(repository, **options)
    if remote is None:
        raise LockRefNotVisible("CDB lock ref not visible after creation")
    sha = remote.get("object", {}).get("sha")
    if not sha or sha != state.get("tag_sha"):
        raise RuntimeError("CDB lock missing or owned by a different writer")
    tag = _api(repository, f"git/tags/{sha}", **options)
    if tag.get("message") != f"owner={state['owner']}":
        raise RuntimeError("CDB lock owner identity mismatch")


def acquire(repository: str, state_file: Path, *, wait_seconds: int = 1800,
            interval_seconds: int = 20) -> dict:
    if state_file.exists():
        raise RuntimeError("Refusing to overwrite existing local CDB lock state")
    owner = _owner()
    base = _api(repository, "git/ref/heads/main")
    main_sha = base.get("object", {}).get("sha")
    if not main_sha:
        raise RuntimeError("Cannot resolve canonical repository main for lock")
    tag = _api(repository, "git/tags", method="POST", data={
        "tag": "blinq-cdb-global-writer", "message": f"owner={owner}",
        "object": main_sha, "type": "commit",
    })
    tag_sha = tag.get("sha")
    if not tag_sha:
        raise RuntimeError("Cannot create independently owned CDB lock tag")
    deadline = time.monotonic() + max(0, wait_seconds)
    while True:
        try:
            _api(repository, "git/refs", method="POST",
                 data={"ref": LOCK_REF, "sha": tag_sha})
        except RuntimeError as exc:
            if "HTTP 422" not in str(exc):
                raise
            remote = _remote_lock(repository)
            if remote is None:
                # A failed create not explained by an existing lock is fatal.
                raise
            if time.monotonic() >= deadline:
                raise RuntimeError(
                    "CDB global writer busy; refusing concurrent release writes. "
                    "Inspect the lock tag and owner before manual cleanup."
                )
            time.sleep(max(1, interval_seconds))
            continue
        state = {"schema": 1, "repository": repository,
                 "owner": owner, "tag_sha": tag_sha}
        state_file.parent.mkdir(parents=True, exist_ok=True)
        state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")
        # Verification failure after acquisition is fatal, not a reason to
        # retry creation against our own lock.
        # GitHub can briefly return 404 immediately after an atomic ref create.
        # Only a truly absent ref may be re-read; a different/corrupt owner or
        # an API authorization error MUST fail closed without any retry.
        for attempt in range(4):
            try:
                _assert_ownership(repository, state)
            except LockRefNotVisible:
                if attempt == 3:
                    raise
                time.sleep(1)
            else:
                break
        print(f"CDB global lock acquired: {owner}", flush=True)
        return state


def wait_until_free(repository: str, *, wait_seconds: int, interval_seconds: int = 60) -> str:
    """Read-only wait before a job joins the production deploy queue.

    Never creates, verifies or removes a lock. Advisory only: the caller still
    has to acquire the lock, so an unreadable state just hands over to that step.
    """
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


def verify(repository: str, state_file: Path, *, retry_deadline: float | None = None) -> dict:
    if not state_file.is_file():
        raise RuntimeError("Canonical CDB mutation blocked: global writer lock not acquired")
    state = json.loads(state_file.read_text(encoding="utf-8"))
    _assert_ownership(repository, state, retry_deadline=retry_deadline)
    return state


def release(repository: str, state_file: Path, *, if_held: bool = False) -> None:
    if if_held and not state_file.exists():
        return
    deadline = time.monotonic() + RATE_LIMIT_MAX_WAIT
    state = verify(repository, state_file, retry_deadline=deadline)
    if time.monotonic() >= deadline:
        raise GitHubRateLimitError("CDB lock release retry budget exhausted")
    _api(repository, "git/refs/tags/blinq-cdb-global-writer", method="DELETE",
         retry_deadline=deadline, delete_state=state)
    state_file.unlink()
    print(f"CDB global lock released: {state['owner']}", flush=True)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("acquire", "verify", "release", "wait-free"))
    p.add_argument("--repository", default=os.environ.get("TBT_DATA_REPOSITORY", DEFAULT_REPOSITORY))
    p.add_argument("--state-file", type=Path, default=Path(DEFAULT_STATE))
    p.add_argument("--wait-seconds", type=int, default=1800)
    p.add_argument("--if-held", action="store_true")
    args = p.parse_args()
    if args.repository != DEFAULT_REPOSITORY:
        raise SystemExit("CDB global lock repository must be BackstageTalks/tbt-data")
    if args.action == "acquire":
        acquire(args.repository, args.state_file, wait_seconds=args.wait_seconds)
    elif args.action == "wait-free":
        print(json.dumps({"cdb_writer_prewait": wait_until_free(
            args.repository, wait_seconds=args.wait_seconds)}), flush=True)
    elif args.action == "verify":
        verify(args.repository, args.state_file)
        print("CDB global writer ownership verified", flush=True)
    else:
        release(args.repository, args.state_file, if_held=args.if_held)


if __name__ == "__main__":
    main()
