"""Private create-only transfer receipt archiver and pinned offline reader.

No provider calls, no public artifact, no upload unless the existing main-line
workflow is explicitly enabled. The protected worker response input is local.
"""
import argparse
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess

from _bootstrap import ROOT  # noqa: F401
from tbt.services.actual_start_archive import ArchiveEvidence, canonical, envelope, validate

DATA_REPOSITORY = "BackstageTalks/tbt-data"
PREFIX = "data/odds-snapshot/v1/clv/actual-start/v1"


def archive_path(record):
    updated, _ = validate(record)
    return (f"{PREFIX}/{updated:%Y/%m/%d}/{updated:%H%M%S%f}-"
            f"{record['attestation']['snapshot']['sha256']}.json.gz")


MAX_ARCHIVE_BYTES = 2_000_000


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key in private archive")
        result[key] = value
    return result


def _json(raw):
    return json.loads(raw, object_pairs_hook=_unique_pairs)


def _blob_digest(raw):
    return hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()


def verify_private_destination(*, run=subprocess.run):
    """Check the actual repository metadata with the existing configured scope."""
    try:
        result = run(["gh", "api", "repos/" + DATA_REPOSITORY],
                     capture_output=True, text=True, timeout=15, check=True)
        info = _json(result.stdout)
        return bool(not result.returncode and isinstance(info, dict)
                    and info.get("full_name") == DATA_REPOSITORY
                    and info.get("private") is True and info.get("visibility") == "private")
    except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError):
        return False


def archive_worker_response(response, *, put_new, remote_sha, check_private, capacity_check=None):
    """Reuse the existing private append-only archive writer; exact duplicate readback."""
    record = envelope(response)
    raw = gzip.compress(canonical(record), mtime=0)
    path, expected = archive_path(record), _blob_digest(raw)
    if check_private() is not True:
        raise ValueError("Private actual-start destination not verified")
    if capacity_check is not None:
        capacity_check()
        # Metadata is rechecked immediately before the create-only operation.
        if check_private() is not True:
            raise ValueError("Private actual-start destination not verified")
    created = put_new(DATA_REPOSITORY, path, raw)
    # The existing put_new verifies new uploads; verify immutable duplicate
    # content too, rather than considering any occupied path a successful retry.
    persisted = remote_sha(DATA_REPOSITORY, path)
    if persisted.returncode or persisted.stdout.strip() != expected:
        raise ValueError("Private actual-start archive readback mismatch")
    return {"created": bool(created), "readback_verified": True}


def load_pinned_archive(path, *, manifest_sha256, private_commit):
    """Offline readback of an independently authorized private archive manifest.

    The caller must pin the manifest to the private repository source commit;
    this function verifies local bytes/paths/Git blobs and the semantic chain.
    """
    path = Path(path).resolve()
    data = path.read_bytes()
    if (not re.fullmatch(r"[a-f0-9]{64}", str(manifest_sha256)) or
            hashlib.sha256(data).hexdigest() != manifest_sha256 or
            not re.fullmatch(r"[a-f0-9]{40}", str(private_commit))):
        raise ValueError("Invalid actual-start archive manifest pin")
    doc = _json(data)
    if (not isinstance(doc, dict) or type(doc.get("schema")) is not int or doc["schema"] != 1
            or doc.get("repository") != DATA_REPOSITORY or doc.get("commit_sha") != private_commit
            or not isinstance(doc.get("records"), list) or not doc["records"]):
        raise ValueError("Invalid private actual-start archive manifest")
    paths = set()
    def records():
        for item in doc["records"]:
            rel = Path(str(item.get("file") or ""))
            source = (path.parent / rel).resolve()
            if rel.is_absolute() or not source.is_relative_to(path.parent) or not source.is_file():
                raise ValueError("Invalid private archive file location")
            raw = source.read_bytes()
            if (hashlib.sha256(raw).hexdigest() != item.get("sha256") or
                    _blob_digest(raw) != item.get("git_blob_sha")):
                raise ValueError("Private actual-start archive file digest mismatch")
            if len(raw) > MAX_ARCHIVE_BYTES:
                raise ValueError("Private actual-start archive exceeds bounded size")
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
                uncompressed = stream.read(MAX_ARCHIVE_BYTES + 1)
            if len(uncompressed) > MAX_ARCHIVE_BYTES:
                raise ValueError("Private actual-start archive exceeds bounded size")
            record = _json(uncompressed)
            claimed = item.get("archive_path")
            if claimed != archive_path(record) or claimed in paths:
                raise ValueError("Duplicate or wrong private actual-start archive path")
            paths.add(claimed)
            yield record
    return ArchiveEvidence(records(), expected_predecessor=doc.get("previous_anchor"))


class _PrivateArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's default error echoes unrecognized arguments and filenames.
        raise ValueError("Invalid private actual-start archive arguments")


def cli():
    p = _PrivateArgumentParser(prog="actual-start-archive", description=__doc__, allow_abbrev=False)
    p.add_argument("--private-worker-response", required=True, type=Path)
    args = p.parse_args()
    if (os.getenv("GITHUB_REPOSITORY") != "BackstageTalks/tbt" or os.getenv("GITHUB_REF") != "refs/heads/main"
            or os.getenv("GITHUB_WORKFLOW_REF") != "BackstageTalks/tbt/.github/workflows/match-status.yml@refs/heads/main"
            or os.getenv("BLINQ_ACTUAL_START_ARCHIVE_ENABLED") != "true" or not os.getenv("GH_TOKEN")):
        raise ValueError("Private actual-start archive is not activated")
    runner_temp = os.getenv("RUNNER_TEMP")
    if (not runner_temp or args.private_worker_response.is_symlink()
            or args.private_worker_response.resolve() != (Path(runner_temp).resolve() / "match-status.json")
            or not args.private_worker_response.is_file()):
        raise ValueError("Only the protected worker response file is permitted")
    from odds_snapshot import put_new, remote_sha, require_archive_capacity
    result = archive_worker_response(_json(args.private_worker_response.read_bytes()),
                                     put_new=put_new, remote_sha=remote_sha,
                                     check_private=verify_private_destination,
                                     capacity_check=require_archive_capacity)
    # Only the readback booleans. Never output identifiers, private paths or rows.
    print(json.dumps(result))


if __name__ == "__main__":
    try:
        cli()
    except Exception:
        raise SystemExit("Private actual-start archive unavailable") from None
