"""Create-only private Fortuna evidence archive with independent byte read-back.

This writer stores observations, including unavailable or truncated captures.
It does not validate prices for publication and never writes canonical CDB.
"""
from __future__ import annotations

import argparse
import base64
import binascii
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from fortuna_aces_bounds import MAX_ARCHIVE_BYTES


DATA_REPO = "BackstageTalks/tbt-data"
ARCHIVE_PREFIX = "research/fortuna-aces"
ARCHIVE_BRANCH = "main"
SOURCE = "public_fortuna_sk"
STATUSES = frozenset(("audited", "no_exact_aces_market_available", "source_unavailable"))


class ArchiveError(RuntimeError):
    """A safe diagnostic code that never includes provider data or credentials."""


def _positive_id(value, name):
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ArchiveError("invalid_" + name)
    value = str(value)
    if not re.fullmatch(r"[1-9][0-9]{0,23}", value):
        raise ArchiveError("invalid_" + name)
    return value


def _day(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ArchiveError("invalid_target_day")
    try:
        if date.fromisoformat(value).isoformat() != value:
            raise ValueError
    except ValueError:
        raise ArchiveError("invalid_target_day") from None
    return value


def _reject_constant(_value):
    raise ValueError("nonfinite_json")


def _unique_object(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate_json_key")
        result[key] = value
    return result


def _json(raw, error):
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="strict")
        if not isinstance(raw, str):
            raise ValueError
        result = json.loads(raw, parse_constant=_reject_constant, object_pairs_hook=_unique_object)
        if not isinstance(result, dict):
            raise ValueError
        return result
    except (UnicodeError, ValueError, TypeError, RecursionError):
        raise ArchiveError(error) from None


def _timestamp(value):
    try:
        stamp = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            raise ValueError
        return stamp.astimezone(timezone.utc)
    except (ValueError, TypeError, OverflowError):
        raise ArchiveError("invalid_report_capture_time") from None


def _filename_time(stamp):
    # UTC terminal time, not the Actions run ID, orders captures. Rerunning an
    # older workflow can observe a newer withdrawal or provider outage.
    return (f"{stamp.year:04d}{stamp.month:02d}{stamp.day:02d}"
            f"{stamp.hour:02d}{stamp.minute:02d}{stamp.second:02d}{stamp.microsecond:06d}Z")


def _report_bytes(report_path):
    try:
        with Path(report_path).open("rb") as source:
            raw = source.read(MAX_ARCHIVE_BYTES + 1)
    except (OSError, TypeError, ValueError):
        raise ArchiveError("report_unavailable") from None
    if not 0 < len(raw) <= MAX_ARCHIVE_BYTES:
        raise ArchiveError("invalid_report_size")
    report = _json(raw, "invalid_report_json")
    if type(report.get("schema")) is not int or report["schema"] != 2:
        raise ArchiveError("invalid_report_schema")
    if report.get("source") != SOURCE:
        raise ArchiveError("invalid_report_source")
    day = _day(report.get("target_betting_day"))
    for flag in ("cdb_writes", "published_picks_changed", "provider_paid_calls"):
        if type(report.get(flag)) is not int or report[flag] != 0:
            raise ArchiveError("invalid_report_side_effects")
    if not isinstance(report.get("status"), str) or report["status"] not in STATUSES:
        raise ArchiveError("invalid_report_status")
    if (type(report.get("coverage_truncated")) is not bool
            or not isinstance(report.get("events_in_target_window"), list)
            or type(report.get("exact_aces_pairs")) is not int
            or report["exact_aces_pairs"] < 0):
        raise ArchiveError("invalid_report_structure")
    captured = _timestamp(report.get("captured_at"))
    terminal = _timestamp(report["completed_at"]) if "completed_at" in report else captured
    if terminal < captured:
        raise ArchiveError("report_completed_before_capture")
    # Unavailable and partial observations must persist too: otherwise a reader
    # could accidentally resurrect an older positive snapshot after an outage.
    return raw, day, terminal


def _run(args):
    return subprocess.check_output(args, stderr=subprocess.PIPE, timeout=60)


def _missing(exc):
    stderr = exc.stderr or b""
    if isinstance(stderr, bytes):
        stderr = stderr.decode("utf-8", errors="replace")
    # Only an explicit HTTP 404 allows a new write. Authentication, network and
    # other read errors must never be interpreted as an absent archive file.
    return bool(re.search(r"\bHTTP 404\b", str(stderr)))


def _get_json(args, runner, *, allow_missing=False):
    try:
        raw = runner(args)
    except subprocess.CalledProcessError as exc:
        if allow_missing and _missing(exc):
            return None
        raise ArchiveError("archive_read_unavailable") from None
    except (OSError, subprocess.SubprocessError):
        raise ArchiveError("archive_read_unavailable") from None
    if not isinstance(raw, (bytes, str)) or len(raw) > 4 * ((MAX_ARCHIVE_BYTES + 2) // 3) + 1024 * 1024:
        raise ArchiveError("archive_response_oversized")
    return _json(raw, "invalid_archive_response")


def _blob_sha(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def _read_existing(repo, path, runner):
    endpoint = f"repos/{repo}/contents/{path}?ref={ARCHIVE_BRANCH}"
    item = _get_json(["gh", "api", endpoint], runner, allow_missing=True)
    if item is None:
        return None
    if item.get("type") != "file" or item.get("path") != path:
        raise ArchiveError("archive_path_mismatch")
    size = item.get("size")
    if type(size) is not int or not 0 < size <= MAX_ARCHIVE_BYTES:
        raise ArchiveError("archive_size_invalid")
    content_sha = item.get("sha")
    if content_sha is not None and (not isinstance(content_sha, str)
                                   or not re.fullmatch(r"[0-9a-f]{40}", content_sha)):
        raise ArchiveError("invalid_archive_blob_id")
    if item.get("encoding") == "none":
        if not content_sha:
            raise ArchiveError("missing_archive_blob_id")
        item = _get_json(["gh", "api", f"repos/{repo}/git/blobs/{content_sha}"], runner)
        if (item.get("sha") != content_sha or type(item.get("size")) is not int
                or item["size"] != size or not 0 < item["size"] <= MAX_ARCHIVE_BYTES):
            raise ArchiveError("archive_blob_metadata_mismatch")
    if item.get("encoding") != "base64" or not isinstance(item.get("content"), str):
        raise ArchiveError("invalid_archive_encoding")
    try:
        encoded = item["content"].encode("ascii")
        encoded = b"".join(encoded.split())
        if len(encoded) > 4 * ((MAX_ARCHIVE_BYTES + 2) // 3):
            raise ArchiveError("archive_content_oversized")
        raw = base64.b64decode(encoded, validate=True)
    except (UnicodeError, binascii.Error, ValueError):
        raise ArchiveError("invalid_archive_base64") from None
    if not 0 < len(raw) <= MAX_ARCHIVE_BYTES or len(raw) != size:
        raise ArchiveError("archive_content_size_mismatch")
    if content_sha and _blob_sha(raw) != content_sha:
        raise ArchiveError("archive_blob_checksum_mismatch")
    return raw


def archive(report_path, *, repo=DATA_REPO, run_id, attempt, runner=None):
    """Archive exact report bytes once; a verified identical rerun is a no-op.

    ``runner`` is injectable for offline tests and follows check_output(argv).
    No existing file SHA is ever supplied to PUT, so replacement is impossible.
    """
    if repo != DATA_REPO:
        raise ArchiveError("archive_repository_not_permitted")
    run_id = _positive_id(run_id, "run_id")
    attempt = _positive_id(attempt, "run_attempt")
    raw, day, terminal = _report_bytes(report_path)
    path = f"{ARCHIVE_PREFIX}/{day}/fortuna-{_filename_time(terminal)}-{run_id}-{attempt}.json"
    digest = hashlib.sha256(raw).hexdigest()
    runner = runner or _run
    existing = _read_existing(repo, path, runner)
    created = False
    if existing is None:
        payload = {"message": f"research: immutable Fortuna aces {run_id}/{attempt} [skip ci]",
                   "branch": ARCHIVE_BRANCH, "content": base64.b64encode(raw).decode("ascii")}
        # A private temporary file keeps source evidence out of argv and logs.
        # The payload deliberately contains no SHA/update lease.
        try:
            with tempfile.TemporaryDirectory(prefix="blinq-fortuna-archive-") as temporary:
                body = Path(temporary) / "create.json"
                body.write_text(json.dumps(payload), encoding="utf-8")
                body.chmod(0o600)
                try:
                    runner(["gh", "api", "--method", "PUT", f"repos/{repo}/contents/{path}",
                            "--input", str(body)])
                    created = True
                except (OSError, subprocess.SubprocessError):
                    # A lost response or a concurrent identical create may
                    # already have persisted the file. Never retry the PUT;
                    # only independent read-back may establish success.
                    pass
        except OSError:
            raise ArchiveError("archive_payload_unavailable") from None
        existing = _read_existing(repo, path, runner)
        if existing is None:
            raise ArchiveError("archive_create_not_verified")
    if hashlib.sha256(existing).hexdigest() != digest or existing != raw:
        raise ArchiveError("immutable_archive_conflict")
    return {"status": "PERSISTED_VERIFIED_READBACK", "archive_path": path,
            "sha256": digest, "bytes": len(raw), "created": created,
            "target_betting_day": day, "run_id": run_id, "run_attempt": attempt}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True)
    parser.add_argument("--repo", default=DATA_REPO)
    parser.add_argument("--run-id", default=os.environ.get("GITHUB_RUN_ID"))
    parser.add_argument("--run-attempt", default=os.environ.get("GITHUB_RUN_ATTEMPT", "1"))
    args = parser.parse_args()
    try:
        receipt = archive(args.report, repo=args.repo, run_id=args.run_id, attempt=args.run_attempt)
    except ArchiveError as exc:
        print(json.dumps({"status": "BLOCKED", "reason": str(exc)}, sort_keys=True))
        raise SystemExit(1) from None
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
