"""One explicitly pinned issued-TOP reconciliation; dry-run by default.

This is a manual incident tool, never a normal publication path. Supply the five
SHA-256 pins from an independently completed read-only audit and its betting day.
Dry-run returns only a candidate digest and sanitized proof. Optional --apply
also requires that candidate digest and an acknowledged main-push production
deployment lock. No model/provider/Telegram/issuance operation is performed.
"""
from __future__ import annotations

import argparse
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import signal
from tempfile import TemporaryDirectory

import audit_current_publication_readonly as audit
from release_store import ReleaseStore
from tbt.services.publication import confirm_market_publications, confirm_publication

REPOSITORY = "BackstageTalks/tbt-data"
HASH_KEYS = ("feed.json", "ledger.json", "daily_offer_snapshot.json", audit.MANIFEST, "telegram_state")
SOURCE_GUARDS = frozenset((
    "prediction_contracts", "market_contracts", "issued_morning_offer", "telegram_exact_receipts",
    "prepare_private_candidate_comparison", "confirmation_private_candidate_comparison",
    "prepare_prediction_contracts_before_restore", "restore_issued_market_snapshots",
))
SNAPSHOT_GUARDS = frozenset((
    "confirmed_snapshot_shape", "final_offer_certificate", "exact_issued_coverage",
    "telegram_exact_receipts", "same_source_feed_generation", "receipt_snapshot_digest",
))


def _require(condition, code):
    audit._require(condition, code)


def _store(directory):
    # Existing release only; its normal constructor can create missing releases.
    store = object.__new__(ReleaseStore)
    store.repository, store.tag, store.directory = REPOSITORY, audit.TAG, directory
    return store


def _hashes(evidence):
    return {**{key: evidence["assets"][key]["sha256"] for key in audit.LIMITS},
            "telegram_state": evidence["telegram_state"]["sha256"]}


def _verify_full_manifest(directory, evidence):
    """Verify every retained file before any write, not only the audited four."""
    inventory = _store(directory)._release_asset_inventory()
    _require(audit._inventory_signature(inventory) == evidence["assets"], "release_generation_changed")
    files = json.loads((directory / audit.MANIFEST).read_text())["files"]
    for name, metadata in files.items():
        _require(isinstance(metadata, dict)
                 and re.fullmatch(r"[0-9a-f]{64}", str(metadata.get("sha256", "")))
                 and type(metadata.get("bytes")) is int and metadata["bytes"] > 0,
                 "full_manifest_entry_invalid")
        asset = inventory.get(name) or {}
        _require(asset.get("digest") == "sha256:" + metadata["sha256"]
                 and asset.get("size") == metadata["bytes"], "retained_asset_digest_mismatch")
    return deepcopy(files)


def _all_guards(checks, required):
    return set(checks) == required and all(value.get("passed") is True for value in checks.values())


def _assert_context(expected_day):
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    _require(os.environ.get("GITHUB_ACTIONS") == "true"
             and os.environ.get("GITHUB_REPOSITORY") == "BackstageTalks/tbt"
             and os.environ.get("GITHUB_EVENT_NAME") == "push"
             and os.environ.get("GITHUB_REF") == "refs/heads/main"
             and re.fullmatch(r"[1-9][0-9]*", run_id)
             and re.fullmatch(r"[0-9a-f]{40}", os.environ.get("GITHUB_SHA", "")),
             "main_push_context_required")
    # GitHub does not expose a lock-ownership API. The reviewed caller must hold
    # its existing tbt-production-deploy concurrency group and acknowledge this
    # exact run. This is a caller contract, not a newly invented remote lock.
    _require(os.environ.get("BLINQ_PUBLICATION_RECONCILE_LOCK") == f"tbt-production-deploy:{run_id}",
             "production_lock_acknowledgement_required")
    _require(audit.day(datetime.now(timezone.utc)) == expected_day, "betting_day_changed")
    main = json.loads(audit.gh("api", "repos/BackstageTalks/tbt/git/ref/heads/main"))
    _require(isinstance(main, dict) and isinstance(main.get("object"), dict)
             and main["object"].get("sha") == os.environ["GITHUB_SHA"], "stale_main_checkout")


def _load(directory):
    return tuple(json.loads((directory / name).read_text()) for name in HASH_KEYS[:3])


def _verified_replay(feed, ledger, snapshot, state, now, directory):
    _require((feed.get("market_selection") or {}).get("publication_schema") == 1,
             "publication_schema_required")
    result = audit.replay(feed, ledger, snapshot, state, now, directory)
    _require(_all_guards(result["confirmed_snapshot"]["guards"], SNAPSHOT_GUARDS), "snapshot_proof_incomplete")
    return result


def simulate_confirmation(feed, ledger, state, now):
    """Run the normal CI confirmation functions in memory, with no issuance I/O."""
    serving = deepcopy(feed)
    with open(os.devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink):
        audit.sanitize_public_results(serving)
    serving = audit.restore_published_market_snapshots(serving, ledger)
    before = sum(bool(row.get("issued_at")) for row in ledger)
    # ci.yml currently invokes confirmation without --require-prepared-evidence.
    confirmed = confirm_publication(ledger, serving["upcoming"], now, require_prepared=False)
    confirmed, new_markets = confirm_market_publications(confirmed, serving, now, require_prepared=False)
    audit.verify_frozen_daily_offer(
        audit.build_confirmed_daily_offer_snapshot(serving, confirmed, now=now), state, now)
    old = {row["event_id"]: row for row in ledger}
    return {"new_predictions": sum(bool(row.get("issued_at")) for row in confirmed) - before,
            "new_markets": new_markets,
            "ledger_rows_changed_in_memory": sum(row != old[row["event_id"]] for row in confirmed),
            "persisted": False}


def _no_new_issuance(simulation):
    _require(simulation["new_predictions"] == 0 and simulation["new_markets"] == 0,
             "normal_deploy_would_issue_new_contracts")


def prepare_candidate(feed, ledger, snapshot, state, *, now, late_top_count, directory):
    """Return only an in-memory candidate; preserve all unrelated raw fields."""
    baseline = _verified_replay(feed, ledger, snapshot, state, now, directory)
    checks = baseline["current_candidate"]["guards"]
    _require(set(checks) == SOURCE_GUARDS
             and {name for name, result in checks.items() if result.get("passed") is not True}
             == {"issued_morning_offer"}, "not_exclusively_late_top")
    counts = baseline["current_candidate"]["counts"]
    _require(counts["top_daily_picks"]["current_day_unissued"] == late_top_count > 0
             and all(counts[key]["current_day_unissued"] == 0 for key in ("value_picks", "ace_picks")),
             "late_top_count_changed")
    _require(baseline["offline_candidate"].get("status") == "offline_only"
             and baseline["offline_candidate"].get("changed_sections") == ["top_daily_picks"],
             "unrelated_offer_change")

    candidate = deepcopy(feed)
    for key in audit.DAILY_TELEGRAM_MARKET_KEYS:
        _require(isinstance(feed.get(key), list), "raw_offer_section_missing")
        future_or_historical = [row for row in feed[key] if audit._row_betting_day(row) != audit.day(now)]
        candidate[key] = deepcopy(snapshot[key]) + deepcopy(future_or_historical)
        _require([row for row in candidate[key] if audit._row_betting_day(row) != audit.day(now)]
                 == future_or_historical, "other_betting_day_rows_changed")
    _require(set(candidate) == set(feed)
             and all(candidate[key] == feed[key] for key in feed if key not in audit.DAILY_TELEGRAM_MARKET_KEYS),
             "unrelated_raw_feed_field_changed")
    replay = _verified_replay(candidate, ledger, snapshot, state, now, directory)
    _require(_all_guards(replay["current_candidate"]["guards"], SOURCE_GUARDS), "candidate_guard_failed")
    encoded = (json.dumps(candidate, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False) + "\n").encode()
    return encoded, {
        "source": baseline["current_candidate"],
        "confirmed_snapshot": baseline["confirmed_snapshot"],
        "candidate": replay["current_candidate"],
        "raw_nonpremium_fields_preserved": True,
        "noncurrent_day_rows_preserved": True,
        "raw_results_preserved": True,
        "normal_result_sanitizer_rows": baseline["sanitized_result_rows"],
        "confirmation_simulation": simulate_confirmation(candidate, ledger, state, now),
    }


def reconcile(expected, *, expected_day, late_top_count, expected_candidate_sha,
              apply, now, directory, report):
    _require(set(expected) == set(HASH_KEYS)
             and all(re.fullmatch(r"[0-9a-f]{64}", value or "") for value in expected.values()),
             "five_input_hash_pins_required")
    _require(re.fullmatch(r"\d{4}-\d{2}-\d{2}", expected_day)
             and audit.day(now) == expected_day, "betting_day_changed")
    _require(type(late_top_count) is int and late_top_count > 0, "positive_late_top_count_required")
    _require(expected_candidate_sha is None or re.fullmatch(r"[0-9a-f]{64}", expected_candidate_sha),
             "candidate_hash_invalid")
    if apply:
        _require(expected_candidate_sha is not None, "independent_candidate_hash_required")
        _assert_context(expected_day)
    report["expected_inputs"] = expected
    report["betting_day"] = expected_day
    source = directory / "source"
    source.mkdir()
    state, evidence = audit.collect_inputs(REPOSITORY, source)
    original_files = _verify_full_manifest(source, evidence)
    observed = _hashes(evidence)
    # Even an idempotent retry must retain the exact ledger, snapshot and state.
    _require(all(observed[key] == expected[key]
                 for key in ("ledger.json", "daily_offer_snapshot.json", "telegram_state")),
             "immutable_inputs_changed")
    feed, ledger, snapshot = _load(source)
    if expected_candidate_sha and observed["feed.json"] == expected_candidate_sha:
        replay = _verified_replay(feed, ledger, snapshot, state, now, source)
        _require(_all_guards(replay["current_candidate"]["guards"], SOURCE_GUARDS), "already_correct_guard_failed")
        report["confirmation_simulation"] = simulate_confirmation(feed, ledger, state, now)
        _no_new_issuance(report["confirmation_simulation"])
        report.update(status="already_correct", observed_inputs=observed,
                      candidate_sha256=expected_candidate_sha, replay=replay["current_candidate"])
        return
    _require(observed == expected, "original_generation_changed")
    encoded, proof = prepare_candidate(feed, ledger, snapshot, state, now=now,
                                      late_top_count=late_top_count, directory=source)
    candidate_sha = hashlib.sha256(encoded).hexdigest()
    _require(expected_candidate_sha is None or candidate_sha == expected_candidate_sha, "candidate_digest_changed")
    report.update(status="prepared", candidate_sha256=candidate_sha, proof=proof)
    _no_new_issuance(proof["confirmation_simulation"])
    if not apply:
        return

    # Never let download helpers overwrite the candidate or source evidence.
    candidate_dir = directory / "candidate"
    candidate_dir.mkdir()
    candidate_path = candidate_dir / "feed.json"
    candidate_path.write_bytes(encoded)
    store = _store(candidate_dir)

    def before_upload():
        _assert_context(expected_day)
        before = directory / "before-write"
        before.mkdir()
        _, fresh = audit.collect_inputs(REPOSITORY, before)
        _require(fresh == evidence and _hashes(fresh) == expected, "prewrite_generation_changed")
        _require(_verify_full_manifest(before, fresh) == original_files, "prewrite_manifest_changed")
        # upload_bundle read this file before calling its hook. Reject a stale
        # tag download rather than retaining entries from an older manifest.
        _require(ReleaseStore._sha256(candidate_dir / audit.MANIFEST) == expected[audit.MANIFEST],
                 "writer_manifest_changed")
        _require(ReleaseStore._sha256(candidate_path) == candidate_sha, "candidate_file_changed")
        _assert_context(expected_day)
        report["production_write_attempted"] = True

    store.upload_bundle([candidate_path], before_upload=before_upload)
    # A Telegram writer has a separate lock. Any changed state after the write
    # is an unverified publication, never permission to retry/undo this write.
    after = directory / "readback"
    after.mkdir()
    readback_state, readback = audit.collect_inputs(REPOSITORY, after)
    actual_files = _verify_full_manifest(after, readback)
    expected_files = {**original_files, "feed.json": {"sha256": candidate_sha, "bytes": len(encoded)}}
    _require(actual_files == expected_files, "postwrite_manifest_changed")
    post_hashes = _hashes(readback)
    _require(post_hashes["feed.json"] == candidate_sha
             and all(post_hashes[key] == expected[key]
                     for key in ("ledger.json", "daily_offer_snapshot.json", "telegram_state")),
             "postwrite_inputs_changed")
    _require(audit.day(datetime.now(timezone.utc)) == expected_day, "betting_day_changed")
    post_feed, post_ledger, post_snapshot = _load(after)
    verified = _verified_replay(post_feed, post_ledger, post_snapshot, readback_state, now, after)
    _require(_all_guards(verified["current_candidate"]["guards"], SOURCE_GUARDS), "postwrite_guard_failed")
    report["confirmation_simulation"] = simulate_confirmation(post_feed, post_ledger, readback_state, now)
    _no_new_issuance(report["confirmation_simulation"])
    report.update(status="verified", observed_inputs=post_hashes,
                  ledger_snapshot_state_byte_identical=True,
                  full_manifest_readback_verified=True,
                  replay=verified["current_candidate"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("feed", "ledger", "snapshot", "manifest", "state"):
        parser.add_argument(f"--expected-{flag}-sha256", required=True)
    parser.add_argument("--expected-day", required=True)
    parser.add_argument("--expected-late-top-count", type=int, required=True)
    parser.add_argument("--expected-candidate-sha256")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--now", help="Read-only replay time; forbidden with --apply")
    parser.add_argument("--output", type=Path, help="Sanitized JSON only")
    args = parser.parse_args(argv)
    expected = dict(zip(HASH_KEYS, (args.expected_feed_sha256, args.expected_ledger_sha256,
        args.expected_snapshot_sha256, args.expected_manifest_sha256, args.expected_state_sha256)))
    report = {"schema": 1, "operation": "pinned_issued_top_reconciliation",
              "production_write_attempted": False, "provider_requests": 0, "telegram_sends": 0}
    code, directory = 0, None
    previous_sigterm = signal.getsignal(signal.SIGTERM)
    def interrupted(_signum, _frame):
        raise audit.AuditInterrupted("reconciliation_interrupted")
    signal.signal(signal.SIGTERM, interrupted)
    try:
        _require(bool(os.getenv("GH_TOKEN") or os.getenv("GITHUB_TOKEN")), "github_token_missing")
        _require(not (args.apply and args.now), "apply_requires_current_clock")
        now = datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now else datetime.now(timezone.utc)
        _require(now.tzinfo is not None, "timezone_required")
        with TemporaryDirectory(prefix="blinq-offer-reconcile-") as temporary:
            directory = Path(temporary)
            with open(os.devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink):
                reconcile(expected, expected_day=args.expected_day, late_top_count=args.expected_late_top_count,
                          expected_candidate_sha=args.expected_candidate_sha256, apply=args.apply,
                          now=now, directory=directory, report=report)
        report["raw_inputs_cleaned"] = True
    except Exception as exc:
        attempted = report["production_write_attempted"]
        code = 3 if attempted else 2
        report.update(status="persisted_unverified" if attempted else "blocked",
                      error_type=type(exc).__name__,
                      error_code=str(exc) if isinstance(exc, audit.AuditInputError) else "details_redacted",
                      raw_inputs_cleaned=directory is None or not directory.exists())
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
