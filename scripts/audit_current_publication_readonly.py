"""Replay publication guards against one pinned private release, without writes.

GH_TOKEN must have read access to BackstageTalks/tbt-data. Only GitHub GETs are
used; no provider, Telegram, deployment, issuance or recovery entrypoint runs.
Raw inputs and hypothetical candidates exist only in a TemporaryDirectory.
Exit 0 means the audit completed, NOT that publication is allowed. Exit 2 means
input integrity/collection failed. Only aggregate counts and hashes are output.
"""
from __future__ import annotations

import argparse
import base64
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
from tempfile import TemporaryDirectory

from _bootstrap import ROOT  # noqa: F401: make api imports work as a script
from release_store import ReleaseStore, gh
from confirm_prediction_publication import (
    _matches_private_publication_candidate,
    summarize_confirmed_offer_snapshot,
)
from prepare_prediction_publication import _publication_candidate_view
from telegram_offer_publisher import day, verify_frozen_daily_offer
from telegram_publication_barrier import verify_final_offer_snapshot
from tbt.services.feed import read_feed, sanitize_public_results
from tbt.services.publication import (
    DAILY_TELEGRAM_MARKET_KEYS,
    DAILY_TELEGRAM_SECTIONS,
    _issued_exact_market_row,
    _market_commitment_from_feed_row,
    _market_commitment_from_publication,
    _market_ledger_index,
    _market_row_section,
    _row_betting_day,
    build_confirmed_daily_offer_snapshot,
    restore_published_market_snapshots,
    validate_market_publication_candidate,
    validate_no_late_telegram_offer_rows,
    validate_publication_candidate,
)

TAG = "tbt-predictions-v1"
MANIFEST = ReleaseStore.BUNDLE_MANIFEST
LIMITS = {MANIFEST: 2_000_000, "feed.json": 64 * 1024 * 1024,
          "ledger.json": 512 * 1024 * 1024, "daily_offer_snapshot.json": 12_000_000}
STATE_PATH = "contents/ops/telegram-bot-state.json?ref=telegram-bot-state"
SECTIONS = (*DAILY_TELEGRAM_MARKET_KEYS, "prime_picks", "sg_picks", "doubles_picks")


class AuditInputError(ValueError):
    """Only fixed, public diagnostic codes are allowed in this exception."""


class AuditInterrupted(AuditInputError):
    """Interrupts must unwind the audit, not become a failed individual guard."""


def _require(condition, code):
    if not condition:
        raise AuditInputError(code)


def _digest(value):
    # Match the exact serialization used for Telegram's snapshot_sha256.
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode()).hexdigest()


def _read_state(repository):
    metadata = json.loads(gh("api", f"repos/{repository}/{STATE_PATH}"))
    _require(metadata.get("encoding") == "base64", "state_encoding")
    _require(re.fullmatch(r"[0-9a-f]{40}", str(metadata.get("sha", ""))), "state_blob")
    encoded = metadata.get("content")
    _require(isinstance(encoded, str) and len(encoded) < 3_000_000, "state_size")
    raw = base64.b64decode("".join(encoded.split()), validate=True)
    _require(0 < len(raw) <= 2_000_000, "state_size")
    blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    _require(blob == metadata["sha"], "state_blob_digest")
    state = json.loads(raw)
    _require(isinstance(state, dict) and isinstance(state.get("attempts"), dict), "state_schema")
    return state, {"git_blob_sha": blob, "sha256": hashlib.sha256(raw).hexdigest()}


def _inventory_signature(inventory):
    _require(not any(name.startswith(("blinq-rollback-", "blinq-txn-", "blinq-candidate-"))
                     for name in inventory), "release_transaction_in_progress")
    result = {}
    for name, limit in LIMITS.items():
        item = inventory.get(name) or {}
        _require(type(item.get("id")) is int and item["id"] > 0, "asset_missing")
        _require(type(item.get("size")) is int and 0 < item["size"] <= limit, "asset_size")
        _require(re.fullmatch(r"sha256:[0-9a-f]{64}", str(item.get("digest", ""))), "asset_digest_missing")
        result[name] = {"id": item["id"], "bytes": item["size"],
                        "sha256": item["digest"].removeprefix("sha256:")}
    return result


def _download_asset(repository, asset_id, target):
    # Download the pinned ID, never the mutable tag/name. stdout is private data.
    with target.open("wb") as handle:
        proc = subprocess.run(
            ["gh", "api", "--method", "GET", "-H", "Accept: application/octet-stream",
             f"repos/{repository}/releases/assets/{asset_id}"],
            stdout=handle, stderr=subprocess.PIPE, timeout=180, check=False,
        )
    _require(proc.returncode == 0, "asset_download_failed")


def verify_bundle(directory, assets):
    """Require both GitHub byte digests and the committed manifest's coverage."""
    for name, meta in assets.items():
        path = directory / name
        _require(path.stat().st_size == meta["bytes"], "asset_byte_count")
        _require(ReleaseStore._sha256(path) == meta["sha256"], "asset_digest_mismatch")
    manifest = json.loads((directory / MANIFEST).read_text())
    _require(isinstance(manifest, dict) and manifest.get("schema") == 1
             and isinstance(manifest.get("files"), dict), "bundle_manifest_schema")
    for name in LIMITS:
        if name == MANIFEST:
            continue
        committed = manifest["files"].get(name) or {}
        _require(committed.get("sha256") == assets[name]["sha256"]
                 and committed.get("bytes") == assets[name]["bytes"], "bundle_manifest_mismatch")


def collect_inputs(repository, directory):
    _require(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository), "repository_name")
    info = json.loads(gh("repo", "view", repository, "--json", "visibility"))
    _require(info.get("visibility") == "PRIVATE", "repository_not_private")
    # ReleaseStore.__init__ creates absent releases. Deliberately use only its
    # existing GET-only inventory helper, without constructor/recovery/upload.
    store = object.__new__(ReleaseStore)
    store.repository, store.tag, store.directory = repository, TAG, directory
    assets = _inventory_signature(store._release_asset_inventory())
    state, state_evidence = _read_state(repository)
    for name, meta in assets.items():
        _download_asset(repository, meta["id"], directory / name)
    verify_bundle(directory, assets)
    _require(_inventory_signature(store._release_asset_inventory()) == assets, "release_generation_changed")
    _, second_state = _read_state(repository)
    _require(second_state == state_evidence, "telegram_state_changed")
    return state, {"assets": assets, "telegram_state": state_evidence,
                   "same_generation": True, "manifest_verified": True}


def _check(function):
    try:
        # The existing result sanitizer prints event IDs. Never let imported
        # diagnostics or exception messages reach the sanitized audit log.
        with open(os.devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink):
            function()
        return {"passed": True}
    except AuditInterrupted:
        raise
    except Exception as exc:
        return {"passed": False, "error_type": type(exc).__name__}


def _counts(feed, ledger, now):
    index = _market_ledger_index(ledger)
    return {key: {
        "rows": len(feed.get(key) or []),
        "current_day": sum(_row_betting_day(row) == day(now) for row in feed.get(key) or []),
        "current_day_unissued": sum(
            _row_betting_day(row) == day(now) and not _issued_exact_market_row(row, key, index)
            for row in feed.get(key) or []),
    } for key in SECTIONS}


def _replay_guards(feed, ledger, state, now, released, restored):
    checks = {
        "prediction_contracts": _check(lambda: validate_publication_candidate(feed, ledger)),
        "issued_morning_offer": _check(lambda: validate_no_late_telegram_offer_rows(feed, ledger, now=now)),
        "telegram_exact_receipts": _check(lambda: verify_frozen_daily_offer(
            build_confirmed_daily_offer_snapshot(feed, ledger, now=now), state, now)),
        "prepare_private_candidate_comparison": {"passed":
            _publication_candidate_view(feed) == _publication_candidate_view(restored)},
        "confirmation_private_candidate_comparison": {"passed":
            _matches_private_publication_candidate(feed, released, restored)},
    }
    if (feed.get("market_selection") or {}).get("publication_schema") == 1:
        checks["market_contracts"] = _check(lambda: validate_market_publication_candidate(feed, ledger))
    return {"guards": checks, "all_replayed_guards_passed": all(v["passed"] for v in checks.values()),
            "counts": _counts(feed, ledger, now)}


def _snapshot_contracts(snapshot, ledger, now):
    """Do not silently lose an issued pick absent from both current feed and snapshot."""
    index = _market_ledger_index(ledger)
    expected, actual = set(), set()
    for source in ledger:
        for publication in source.get("market_publications") or []:
            if (isinstance(publication, dict) and publication.get("issued_at")
                    and publication.get("publication_status") == "published"
                    and publication.get("section") in DAILY_TELEGRAM_SECTIONS
                    and (publication.get("betting_day") or _row_betting_day(source)) == day(now)):
                expected.add(_market_commitment_from_publication(source["event_id"], publication))
    for key in DAILY_TELEGRAM_MARKET_KEYS:
        for row in snapshot[key]:
            _require(_row_betting_day(row) == day(now)
                     and _issued_exact_market_row(row, key, index), "snapshot_unissued_contract")
            commitment = _market_commitment_from_feed_row(row, _market_row_section(key, row))
            _require(commitment not in actual, "snapshot_duplicate_contract")
            actual.add(commitment)
    _require(actual == expected and bool(expected), "snapshot_issued_coverage")


def replay(feed, ledger, snapshot, state, now, directory):
    """Offline evidence only; the proposed candidate is never returned or persisted."""
    _require(isinstance(feed, dict) and isinstance(ledger, list) and isinstance(snapshot, dict), "input_schema")
    released = deepcopy(feed)
    with open(os.devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink):
        removed = sanitize_public_results(released)
    prepared_path = directory / "sanitized-feed.json"
    prepared_path.write_text(json.dumps(released, ensure_ascii=False, allow_nan=False))
    read_feed(prepared_path)  # same strict validation/order as prepare_feed.py
    # Validate the raw prediction commitments before restoring market metadata.
    initial = _check(lambda: validate_publication_candidate(released, ledger))
    restored = released
    restoration = {"passed": True}
    if (released.get("market_selection") or {}).get("publication_schema") == 1:
        holder = []
        restoration = _check(lambda: holder.append(restore_published_market_snapshots(released, ledger)))
        if restoration["passed"]:
            restored = holder[0]
    current = _replay_guards(restored, ledger, state, now, released, restored)
    current["guards"]["prepare_prediction_contracts_before_restore"] = initial
    current["guards"]["restore_issued_market_snapshots"] = restoration
    current["all_replayed_guards_passed"] &= initial["passed"] and restoration["passed"]

    batches = [record for key, record in state["attempts"].items()
               if isinstance(key, str) and key.startswith(day(now) + ":")
               and not key.startswith(day(now) + ":repost:") and isinstance(record, dict)
               and record.get("status") in ("sent", "reserved")]
    snapshot_digest = _digest(snapshot)
    snapshot_checks = {
        "confirmed_snapshot_shape": _check(lambda: summarize_confirmed_offer_snapshot(snapshot)),
        "final_offer_certificate": _check(lambda: verify_final_offer_snapshot(snapshot, now)),
        "exact_issued_coverage": _check(lambda: _snapshot_contracts(snapshot, ledger, now)),
        "telegram_exact_receipts": _check(lambda: verify_frozen_daily_offer(snapshot, state, now)),
        "same_source_feed_generation": {"passed": snapshot.get("source_feed_generated_at") == feed.get("generated_at")},
        "receipt_snapshot_digest": {"passed": len(batches) == 1 and batches[0].get("snapshot_sha256") == snapshot_digest},
    }
    report = {"betting_day": day(now), "sanitized_result_rows": removed,
              "source_feed": {"generated_at": released.get("generated_at"),
                              "counts": _counts(feed, ledger, now)},
              "current_candidate": current,
              "confirmed_snapshot": {"sha256_canonical": snapshot_digest, "guards": snapshot_checks,
                                     "counts": _counts(snapshot, ledger, now)},
              "telegram_receipts": {"active_batches": len(batches), "counts": {
                  category: sum(isinstance(row, dict) and row.get("channel") == category
                                for record in batches for row in record.get("rows") or [])
                  for category in ("top", "value", "aces")}}}
    if current["all_replayed_guards_passed"]:
        report["offline_candidate"] = {"status": "not_needed_current_candidate_passes", "persisted": False}
        return report
    trusted = initial["passed"] and restoration["passed"] and all(v["passed"] for v in snapshot_checks.values())
    if not trusted:
        report["offline_candidate"] = {"status": "unavailable_unproven_snapshot", "persisted": False}
        return report

    # A bounded hypothesis: restore the already-issued three morning sections
    # verbatim. Keep every other feed field/category and the full ledger intact.
    candidate = deepcopy(restored)
    for key in DAILY_TELEGRAM_MARKET_KEYS:
        candidate[key] = deepcopy(snapshot[key]) + [
            deepcopy(row) for row in restored.get(key) or []
            if _row_betting_day(row) != day(now)
        ]
    result = _replay_guards(candidate, ledger, state, now, released, restored)
    result.update({"status": "offline_only", "persisted": False,
                   "changed_sections": [key for key in DAILY_TELEGRAM_MARKET_KEYS if candidate.get(key) != restored.get(key)],
                   "other_feed_fields_unchanged": all(candidate[key] == restored[key]
                       for key in restored if key not in DAILY_TELEGRAM_MARKET_KEYS),
                   "issued_contracts_preserved": True,
                   "requires_private_candidate_reconciliation": not (
                       result["guards"]["prepare_private_candidate_comparison"]["passed"]
                       and result["guards"]["confirmation_private_candidate_comparison"]["passed"])})
    report["offline_candidate"] = result
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-repository", default="BackstageTalks/tbt-data")
    parser.add_argument("--now", help="Optional timezone-aware ISO timestamp for a reproducible replay")
    parser.add_argument("--output", type=Path, help="Sanitized JSON report only; never raw inputs")
    args = parser.parse_args(argv)
    report = {"schema": 1, "audit": "current_publication_readonly", "production_writes": 0,
              "provider_requests": 0, "telegram_sends": 0}
    code = 0
    directory = None
    # GNU timeout sends SIGTERM. Unwind the temporary directory even if the CI
    # wall-clock bound interrupts a slow GitHub request; never retain raw inputs.
    previous_sigterm = signal.getsignal(signal.SIGTERM)
    def interrupted(_signum, _frame):
        raise AuditInterrupted("audit_interrupted")
    signal.signal(signal.SIGTERM, interrupted)
    try:
        _require(bool(os.getenv("GH_TOKEN") or os.getenv("GITHUB_TOKEN")), "github_token_missing")
        now = datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now else datetime.now(timezone.utc)
        _require(now.tzinfo is not None, "timezone_required")
        with TemporaryDirectory(prefix="blinq-publication-readonly-") as temporary:
            directory = Path(temporary)
            state, evidence = collect_inputs(args.data_repository, directory)
            report["inputs"] = evidence
            report["replay"] = replay(
                *(json.loads((directory / name).read_text())
                  for name in ("feed.json", "ledger.json", "daily_offer_snapshot.json")),
                state, now, directory,
            )
            verify_bundle(directory, evidence["assets"])
        report.update(status="audit_completed", raw_inputs_cleaned=True)
    except Exception as exc:
        code = 2
        report.update(status="input_or_replay_failed",
                      raw_inputs_cleaned=directory is None or not directory.exists(),
                      error_type=type(exc).__name__,
                      error_code=str(exc) if isinstance(exc, AuditInputError) else "details_redacted")
    finally:
        signal.signal(signal.SIGTERM, previous_sigterm)
    rendered = json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered)
    print(rendered, end="")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
