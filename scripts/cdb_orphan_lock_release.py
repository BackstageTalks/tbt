#!/usr/bin/env python3
"""Release THIS run's own orphaned CDB lock after a lost runner (fail closed).

Kept separate so cdb_global_writer_lock.py stays byte-identical to the
private-data repository copy.
"""
from __future__ import annotations

import hashlib
import json
import time
import subprocess

from cdb_global_writer_lock import (DEFAULT_REPOSITORY, _api, _owner, _remote_lock,
                                    _rate_limit_delay, _split_http_response)


class _ManifestThrottled(Exception):
    pass


def _bundle_consistent(repository: str, *, retry_deadline: float) -> tuple[bool, str]:
    """Every file in the CDB bundle manifest matches its release asset digest."""
    release = _api(repository, "releases/tags/tbt-data-v1", retry_deadline=retry_deadline)
    assets = {a["name"]: a for a in release.get("assets", [])}
    meta = assets.get("_tbt_bundle_manifest.json")
    if not meta:
        return False, "bundle manifest asset missing"
    raw = subprocess.run(
        ["gh", "api", "--include", "-H", "Accept: application/octet-stream",
         f"repos/{repository}/releases/assets/{meta['id']}"],
        capture_output=True, timeout=60)
    # latin-1 preserves every response byte for the manifest digest.
    status, headers, body = _split_http_response(raw.stdout.decode("latin-1"))
    if raw.returncode:
        delay = _rate_limit_delay(status, headers, raw.stderr.decode("utf-8", "replace") + body)
        if delay is None or time.monotonic() + delay >= retry_deadline:
            return False, "bundle manifest unreadable"
        raise _ManifestThrottled(delay)
    payload = body.encode("latin-1")
    if meta.get("digest") != "sha256:" + hashlib.sha256(payload).hexdigest():
        return False, "bundle manifest digest mismatch"
    files = json.loads(payload).get("files")
    items = files.items() if isinstance(files, dict) else [(f.get("name"), f) for f in files or []]
    checked = 0
    for name, info in items:
        asset = assets.get(name)
        if asset is None:
            return False, f"missing asset {name}"
        digest, size = info.get("sha256"), info.get("bytes") or info.get("size")
        if not digest or asset.get("digest") != "sha256:" + digest:
            return False, f"digest mismatch {name}"
        if size is None or size != asset.get("size"):
            return False, f"size mismatch {name}"
        checked += 1
    if not checked:
        return False, "empty bundle manifest"
    return True, f"{checked} files consistent"


def release_orphan(repository: str) -> str:
    """Release a lock left by THIS run after its runner died.

    Only the exact owner string of the current run/attempt is ever deleted,
    and only when the published CDB bundle is self-consistent; otherwise the
    lock stays for the operator (fail closed).
    """
    # The normal 10-minute budget cannot span a fresh hourly quota window.
    # All API calls share one deadline. No retries for ambiguous DELETEs.
    deadline = time.monotonic() + 65 * 60
    owner = _owner()
    remote = _remote_lock(repository, retry_deadline=deadline)
    if remote is None:
        return "no lock"
    sha = remote.get("object", {}).get("sha")
    tag = _api(repository, f"git/tags/{sha}", retry_deadline=deadline) if sha else {}
    if tag.get("message") != f"owner={owner}":
        return "lock held by another run; untouched"
    while True:
        try:
            ok, detail = _bundle_consistent(repository, retry_deadline=deadline)
            break
        except _ManifestThrottled as exc:
            delay = exc.args[0]
            print(f"Manifest rate limit; waiting {delay}s", flush=True)
            time.sleep(delay)
            current = _remote_lock(repository, retry_deadline=deadline)
            if not current or current.get("object", {}).get("sha") != sha:
                raise RuntimeError("CDB lock changed during manifest retry")
            if time.monotonic() >= deadline:
                raise RuntimeError("CDB recovery deadline exceeded")
            # Restart from release metadata, never mix generations.
    if not ok:
        raise RuntimeError("Orphaned own CDB lock kept: bundle inconsistent (" + detail + ")")
    current = _remote_lock(repository, retry_deadline=deadline)
    if not current or current.get("object", {}).get("sha") != sha:
        raise RuntimeError("CDB lock changed during verification")
    if time.monotonic() >= deadline:
        raise RuntimeError("CDB recovery deadline exceeded")
    state = {"repository": repository, "owner": owner, "tag_sha": sha}
    _api(repository, "git/refs/tags/blinq-cdb-global-writer", method="DELETE",
         retry_deadline=deadline, delete_state=state)
    after = _remote_lock(repository, retry_deadline=deadline)
    if after and after.get("object", {}).get("sha") == sha:
        raise RuntimeError("CDB lock release not confirmed")
    return "released orphaned own lock; " + detail



if __name__ == "__main__":
    print(release_orphan(DEFAULT_REPOSITORY), flush=True)
