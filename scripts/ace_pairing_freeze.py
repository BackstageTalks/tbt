"""Private, create-only evidence for the C-015 shadow. No provider or CDB access."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, time, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
from zoneinfo import ZoneInfo
import subprocess

from archive_fortuna_aces import (
    ArchiveError, DATA_REPO, ARCHIVE_BRANCH, _day, _get_json, _positive_id,
    _read_existing, _report_bytes, _timestamp,
)

TZ = ZoneInfo("Europe/Bratislava")
MAX_BYTES = 2 * 1024 * 1024
PREFIX = "research/ace-pairing-shadow"
FIELDS = ("event_id", "market", "selection_id", "scheduled_at", "projection_model",
          "projection", "opponent_projection", "projection_confidence", "price_status",
          "price_contract", "market_line", "ou_side")


def decision_clock(day, stamp):
    opening = datetime.combine(datetime.fromisoformat(_day(day)).date(), time(6), TZ)
    end = datetime.combine(opening.date() + timedelta(days=1), time(6), TZ)
    stamp = _timestamp(stamp)
    return opening - timedelta(hours=6) <= stamp < end


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
            + "\n").encode()


def planned_snapshot(rows, *, day, observed_at):
    stamp = _timestamp(observed_at)
    if not decision_clock(day, stamp):
        raise ArchiveError("invalid_morning_observation_clock")
    planned = []
    for row in rows:
        if row.get("market") != "aces":
            continue
        if row.get("odds") is not None or any(row.get(k) for k in ("issued_at", "published_at")):
            raise ArchiveError("not_a_pre_price_snapshot")
        if row.get("publication_status") == "published":
            raise ArchiveError("not_a_pre_price_snapshot")
        item = {key: row.get(key) for key in FIELDS}
        for slot in ("player1", "player2"):
            source = row[slot]
            item[slot] = {k: source[k] for k in ("id", "name")}
        planned.append(item)
    return {"schema": 1, "kind": "planned", "day": day,
            "as_of": stamp.isoformat(), "planned": planned}


def local_write(path, document):
    target = Path(path)
    blob = encode(document)
    if not 0 < len(blob) <= MAX_BYTES:
        raise ArchiveError("snapshot_too_large")
    with open(target, "xb", opener=lambda name, flags: os.open(name, flags, 0o600)) as f:
        f.write(blob)


def _run(args):
    return subprocess.check_output(args, stderr=subprocess.PIPE, timeout=8)


def persist(document, *, run_id, attempt, repo=DATA_REPO, runner=None):
    if repo != DATA_REPO:
        raise ArchiveError("archive_repository_not_permitted")
    runner = runner or _run
    day = _day(document.get("day"))
    kind = document.get("kind")
    if document.get("schema") != 1 or kind not in ("planned", "fortuna-scan"):
        raise ArchiveError("invalid_snapshot_kind")
    run_id = _positive_id(run_id, "run_id")
    attempt = _positive_id(attempt, "run_attempt")
    raw = encode(document)
    if len(raw) > MAX_BYTES:
        raise ArchiveError("snapshot_too_large")
    meta = _get_json(["gh", "api", f"repos/{DATA_REPO}"], runner)
    if meta.get("full_name") != DATA_REPO or meta.get("private") is not True:
        raise ArchiveError("private_destination_not_verified")
    # Keep every distinct real run immutable; a daily reader must select the
    # run associated with the verified morning decision (never latest by guess).
    key = f"{PREFIX}/{day}/{kind}-{run_id}-{attempt}.json"
    existing = _read_existing(repo, key, runner)
    if existing is None:
        payload = {"message": f"research: immutable aces shadow {kind} {run_id}/{attempt} [skip ci]",
                   "branch": ARCHIVE_BRANCH, "content": base64.b64encode(raw).decode()}
        with tempfile.TemporaryDirectory(prefix="blinq-ace-shadow-") as directory:
            p = Path(directory) / "body.json"
            local_write(p, payload)
            try:
                runner(["gh", "api", "--method", "PUT", f"repos/{repo}/contents/{key}",
                        "--input", str(p)])
            except (OSError, subprocess.SubprocessError):
                pass  # An ambiguous write is resolved by readback, not a second PUT.
        existing = _read_existing(repo, key, runner)
    if existing != raw:
        raise ArchiveError("immutable_snapshot_unverified_or_conflicting")
    return {"status": "PRIVATE_READBACK_VERIFIED", "day": day, "kind": kind,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "provider_requests": 0, "cdb_writes": 0}


def bind_fortuna_report(scan, report_path):
    raw, day, completed = _report_bytes(report_path)
    report = json.loads(raw)
    if (scan.get("kind") != "fortuna-scan" or scan.get("day") != day
            or _timestamp(scan.get("completed_at")) != completed
            or scan.get("catalog_count") != report.get("candidate_urls")
            or scan.get("opened_count") != report.get("detail_requests")):
        raise ArchiveError("scan_and_report_disagree")
    return {**scan, "source_report_sha256": hashlib.sha256(raw).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--fortuna-report")
    args = parser.parse_args()
    try:
        with args.snapshot.open("rb") as f:
            raw = f.read(MAX_BYTES + 1)
        if not raw or len(raw) > MAX_BYTES:
            raise ArchiveError("snapshot_size_outside_limit")
        doc = json.loads(raw)
        if args.fortuna_report:
            doc = bind_fortuna_report(doc, args.fortuna_report)
        print(json.dumps(persist(doc, run_id=os.environ.get("GITHUB_RUN_ID"),
                                 attempt=os.environ.get("GITHUB_RUN_ATTEMPT"))))
    except (ArchiveError, ValueError, OSError, TypeError, KeyError, AttributeError):
        print(json.dumps({"status": "PRIVATE_SHADOW_FREEZE_NOT_VERIFIED"}))
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
