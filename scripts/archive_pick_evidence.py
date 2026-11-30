"""Stage small private model evidence and archive it after exact publication."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from _bootstrap import ROOT
from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError
from tbt.services.pick_evidence import (
    MAX_PENDING_BYTES, MAX_RECORD_BYTES, PENDING_FILE, _encode, confirmed_records, evidence_container,
)


def _write_verified(blob, data):
    try:
        blob.upload_blob(data, overwrite=False)
    except ResourceExistsError:
        pass
    if blob.download_blob(offset=0, length=len(data) + 1).readall() != data:
        raise ValueError("Stored pick evidence differs from the staged bytes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("stage", "archive"))
    parser.add_argument("--attempt", default=os.environ.get("GITHUB_RUN_ATTEMPT"))
    args = parser.parse_args()
    run_id = int(os.environ["GITHUB_RUN_ID"])
    attempt = int(args.attempt)
    if min(run_id, attempt) <= 0:
        raise ValueError("Invalid workflow run or attempt")
    pending_path = ROOT / ".cache/tbt/predictions" / PENDING_FILE
    if args.action == "stage" and not pending_path.is_file():
        return
    container = evidence_container(create=args.action == "stage")
    pending_blob = container.get_blob_client(f"pending/{run_id}/{attempt}.json")
    if args.action == "stage":
        data = pending_path.read_bytes()
        if len(data) > MAX_PENDING_BYTES:
            raise ValueError("Pick evidence exceeded staging limit")
        _write_verified(pending_blob, data)
        with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as handle:
            handle.write(f"pick_evidence_attempt={attempt}\n")
        return

    try:
        raw = pending_blob.download_blob(offset=0, length=MAX_PENDING_BYTES + 1).readall()
    except ResourceNotFoundError:
        return
    if len(raw) > MAX_PENDING_BYTES:
        raise ValueError("Pick evidence exceeded staging limit")
    deployed = json.loads((ROOT / "api/data/feed.json").read_text(encoding="utf-8"))
    confirmation = ROOT / ".cache/tbt/predictions-confirm"
    snapshot = json.loads((confirmation / "daily_offer_snapshot.json").read_text(encoding="utf-8"))
    ledger = json.loads((confirmation / "ledger.json").read_text(encoding="utf-8"))
    count = 0
    for key, record in confirmed_records(json.loads(raw), deployed, snapshot, ledger, run_id):
        data = _encode({"schema": 1, "key": key, "record": record})
        if len(data) > MAX_RECORD_BYTES:
            raise ValueError("Pick evidence exceeded record limit")
        _write_verified(container.get_blob_client(f"issued/{key}.json"), data)
        count += 1
    try:
        pending_blob.delete_blob()
    except ResourceNotFoundError:
        pass
    print(json.dumps({"pick_evidence": {"status": "verified", "records": count, "provider_requests": 0}}))


if __name__ == "__main__":
    main()
