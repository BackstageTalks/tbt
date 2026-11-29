"""The publication diagnostic must not become another publisher or log pick data."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import base64
from pathlib import Path
import os
import signal
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import audit_current_publication_readonly as audit
from telegram_offer_publisher import result_reference, select_groups
from test_r55_daily_offer_snapshot import publication_for, winner_row
from tbt.services.publication import build_confirmed_daily_offer_snapshot, final_offer_digest

NOW = datetime(2026, 11, 29, 12, tzinfo=timezone.utc)
CONFIRMED = datetime(2026, 11, 29, 9, tzinfo=timezone.utc)
DAY = "2026-11-29"
PRIVATE = "PRIVATE_PLAYER_AND_EVENT_MUST_NEVER_APPEAR"


def inputs():
    rows = [winner_row(PRIVATE + str(n), f"{DAY}T14:00:00+00:00",
                       selection=PRIVATE, odds=1.70, day=DAY) for n in range(4)]
    for row in rows:
        row["probability"] = row["blinq_probability"] = 0.70
    ledger = []
    for n, row in enumerate(rows):
        publication = publication_for(row, "top_daily", issued=n == 0)
        publication["issued_at"] = CONFIRMED.isoformat() if n == 0 else None
        ledger.append({"event_id": row["event_id"], "market_publications": [publication]})
    feed = {"schema": 1, "generated_at": f"{DAY}T05:01:00+00:00", "upcoming": [], "results": [],
            **{key: [] for key in audit.SECTIONS}, "top_daily_picks": rows,
            "market_selection": {"publication_schema": 1,
                                 "top_daily_rule": {"policy": "sports_tiered_top5_60_v24"}}}
    snapshot = build_confirmed_daily_offer_snapshot(feed, ledger, now=CONFIRMED)
    snapshot["final_offer"]["issuer_run_id"] = 12345
    chosen = select_groups(snapshot, {
        "sections": {"top": True, "value": True, "aces": True},
        "free_top_pick": False, "include_started": False, "max_per_section": 0,
    }, CONFIRMED)
    record = {"status": "sent", "reserved_at": CONFIRMED.isoformat(),
              "source_feed_generated_at": feed["generated_at"],
              "snapshot_sha256": audit._digest(snapshot),
              "rows": [result_reference(row, category) for category, group in chosen.items() for row in group]}
    assert len(record["rows"]) == 1
    state = {"schema": 1, "attempts": {DAY + ":daily:0620": record}}
    return feed, ledger, snapshot, state


def test_replay_exposes_blocker_and_comparison_gates_without_mutating_inputs(tmp_path, capsys):
    values = inputs()
    original = deepcopy(values)
    report = audit.replay(*values, NOW, tmp_path)
    assert report["source_feed"]["counts"]["top_daily_picks"]["rows"] == 4
    baseline = report["current_candidate"]
    assert baseline["counts"]["top_daily_picks"]["current_day_unissued"] == 3
    assert baseline["guards"]["issued_morning_offer"]["passed"] is False
    assert baseline["guards"]["market_contracts"]["passed"] is True
    assert baseline["guards"]["telegram_exact_receipts"]["passed"] is True
    candidate = report["offline_candidate"]
    assert candidate["status"] == "offline_only"
    assert candidate["counts"]["top_daily_picks"]["current_day_unissued"] == 0
    assert candidate["guards"]["issued_morning_offer"]["passed"] is True
    assert candidate["guards"]["telegram_exact_receipts"]["passed"] is True
    assert candidate["guards"]["market_contracts"]["passed"] is True
    assert candidate["guards"]["prepare_private_candidate_comparison"]["passed"] is False
    assert candidate["guards"]["confirmation_private_candidate_comparison"]["passed"] is False
    assert candidate["requires_private_candidate_reconciliation"] is True
    assert candidate["issued_contracts_preserved"] is True
    assert candidate["other_feed_fields_unchanged"] is True
    assert candidate["persisted"] is False
    assert values == original
    assert PRIVATE not in json.dumps(report) + capsys.readouterr().out


@pytest.mark.parametrize("corruption", ["receipt_digest", "issued_price", "missing_issued", "source_generation"])
def test_unproven_snapshot_cannot_propose_recovery(tmp_path, corruption):
    feed, ledger, snapshot, state = inputs()
    record = next(iter(state["attempts"].values()))
    if corruption == "receipt_digest":
        record["snapshot_sha256"] = "0" * 64
    elif corruption == "issued_price":
        snapshot["top_daily_picks"][0]["betting"]["odds"] = 2.90
        snapshot["final_offer"]["premium_sha256"] = final_offer_digest(snapshot)
        record["snapshot_sha256"] = audit._digest(snapshot)
    elif corruption == "missing_issued":
        ledger[1]["market_publications"][0].update(
            issued_at=CONFIRMED.isoformat(), publication_status="published")
    else:
        snapshot["source_feed_generated_at"] = f"{DAY}T05:02:00+00:00"
        snapshot["final_offer"]["premium_sha256"] = final_offer_digest(snapshot)
        record["snapshot_sha256"] = audit._digest(snapshot)
    report = audit.replay(feed, ledger, snapshot, state, NOW, tmp_path)
    assert report["offline_candidate"]["status"] == "unavailable_unproven_snapshot"
    assert PRIVATE not in json.dumps(report)


def test_future_day_rows_remain_in_offline_candidate(tmp_path):
    feed, ledger, snapshot, state = inputs()
    future = winner_row("future-private", "2026-11-30T14:00:00+00:00",
                        selection=PRIVATE, odds=1.70, day="2026-11-30")
    feed["top_daily_picks"].append(future)
    ledger.append({"event_id": future["event_id"],
                   "market_publications": [publication_for(future, "top_daily", issued=False)]})
    report = audit.replay(feed, ledger, snapshot, state, NOW, tmp_path)
    assert report["offline_candidate"]["counts"]["top_daily_picks"] == {
        "rows": 2, "current_day": 1, "current_day_unissued": 0,
    }


def test_existing_quarantine_logs_and_guard_exception_details_are_redacted(tmp_path, capsys):
    feed, ledger, snapshot, state = inputs()
    feed["results"] = [{"event_id": PRIVATE}]
    report = audit.replay(feed, ledger, snapshot, state, NOW, tmp_path)
    assert report["sanitized_result_rows"] == 1
    def private_error():
        print(PRIVATE)
        raise RuntimeError(PRIVATE)
    assert audit._check(private_error) == {"passed": False, "error_type": "RuntimeError"}
    assert PRIVATE not in capsys.readouterr().out + json.dumps(report)


def test_no_repair_is_proposed_for_a_candidate_that_already_passes(tmp_path):
    feed, ledger, snapshot, state = inputs()
    feed["top_daily_picks"] = feed["top_daily_picks"][:1]
    report = audit.replay(feed, ledger, snapshot, state, NOW, tmp_path)
    assert report["current_candidate"]["all_replayed_guards_passed"] is True
    assert report["offline_candidate"]["status"] == "not_needed_current_candidate_passes"


def bundle():
    feed, ledger, snapshot, _ = inputs()
    bodies = {name: json.dumps(value).encode() for name, value in zip(
        ("feed.json", "ledger.json", "daily_offer_snapshot.json"), (feed, ledger, snapshot))}
    manifest = {"schema": 1, "files": {name: {
        "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
    } for name, raw in bodies.items()}}
    bodies[audit.MANIFEST] = json.dumps(manifest).encode()
    inventory = {name: {"name": name, "id": n + 1, "state": "uploaded", "size": len(raw),
                        "digest": "sha256:" + hashlib.sha256(raw).hexdigest()}
                 for n, (name, raw) in enumerate(bodies.items())}
    return bodies, inventory


@pytest.mark.parametrize("mismatch", ["binary", "manifest"])
def test_corrupt_or_mixed_generation_assets_are_rejected(tmp_path, mismatch):
    bodies, inventory = bundle()
    if mismatch == "manifest":
        bodies["feed.json"] += b" "
        inventory["feed.json"].update(size=len(bodies["feed.json"]),
            digest="sha256:" + hashlib.sha256(bodies["feed.json"]).hexdigest())
    for name, raw in bodies.items():
        (tmp_path / name).write_bytes(raw)
    if mismatch == "binary":
        (tmp_path / "feed.json").write_bytes(b"corrupt")
    with pytest.raises(audit.AuditInputError, match="asset_byte_count|bundle_manifest_mismatch"):
        audit.verify_bundle(tmp_path, audit._inventory_signature(inventory))


@pytest.mark.parametrize("race", [None, "release", "state"])
def test_collection_never_initializes_writer_and_rejects_concurrent_change(tmp_path, monkeypatch, race):
    bodies, inventory = bundle()
    _, _, _, state = inputs()
    calls = []
    def no_constructor(*args, **kwargs):
        pytest.fail("ReleaseStore constructor can create a release")
    monkeypatch.setattr(audit.ReleaseStore, "__init__", no_constructor)
    after = deepcopy(inventory)
    if race == "release":
        after["feed.json"]["id"] += 99
    reads = iter((inventory, after))
    monkeypatch.setattr(audit.ReleaseStore, "_release_asset_inventory", lambda self: next(reads))
    state_reads = iter(((state, {"sha256": "a"}), (state, {"sha256": "b" if race == "state" else "a"})))
    monkeypatch.setattr(audit, "_read_state", lambda repo: next(state_reads))
    def read_only_gh(*args):
        assert args == ("repo", "view", "BackstageTalks/tbt-data", "--json", "visibility")
        return '{"visibility": "PRIVATE"}'
    monkeypatch.setattr(audit, "gh", read_only_gh)
    def download(repo, asset_id, path):
        assert asset_id == inventory[path.name]["id"]
        calls.append(path.name)
        path.write_bytes(bodies[path.name])
    monkeypatch.setattr(audit, "_download_asset", download)
    if race:
        with pytest.raises(audit.AuditInputError, match="release_generation_changed|telegram_state_changed"):
            audit.collect_inputs("BackstageTalks/tbt-data", tmp_path)
    else:
        _, evidence = audit.collect_inputs("BackstageTalks/tbt-data", tmp_path)
        assert evidence["same_generation"] and evidence["manifest_verified"]
    assert set(calls) == set(audit.LIMITS)


def test_main_cleans_raw_inputs_even_on_failure_and_redacts_exception(tmp_path, monkeypatch, capsys):
    locations = []
    def fail_collection(repo, directory):
        locations.append(directory)
        (directory / "feed.json").write_text(PRIVATE)
        raise RuntimeError(PRIVATE)
    monkeypatch.setenv("GH_TOKEN", "test-token")
    monkeypatch.setattr(audit, "collect_inputs", fail_collection)
    report_path = tmp_path / "report.json"
    assert audit.main(["--output", str(report_path)]) == 2
    output = capsys.readouterr().out + report_path.read_text()
    assert PRIVATE not in output and "test-token" not in output
    assert all(not path.exists() for path in locations)
    report = json.loads(report_path.read_text())
    assert report["raw_inputs_cleaned"] is True
    assert report["error_code"] == "details_redacted"
    assert report["production_writes"] == report["provider_requests"] == report["telegram_sends"] == 0


def test_ci_timeout_signal_cleans_private_temporary_directory(tmp_path, monkeypatch, capsys):
    locations = []
    def interrupted_collection(repo, directory):
        locations.append(directory)
        (directory / "feed.json").write_text(PRIVATE)
        audit._check(lambda: os.kill(os.getpid(), signal.SIGTERM))
        pytest.fail("A timeout must escape individual guard checks")
    monkeypatch.setenv("GH_TOKEN", "test-token")
    monkeypatch.setattr(audit, "collect_inputs", interrupted_collection)
    previous = signal.getsignal(signal.SIGTERM)
    assert audit.main([]) == 2
    assert signal.getsignal(signal.SIGTERM) == previous
    assert all(not path.exists() for path in locations)
    report = json.loads(capsys.readouterr().out)
    assert report["error_code"] == "audit_interrupted"
    assert report["raw_inputs_cleaned"] is True


@pytest.mark.parametrize("tampered", [False, True])
def test_telegram_state_content_is_pinned_to_git_blob(monkeypatch, tampered):
    state = inputs()[3]
    raw = json.dumps(state).encode()
    blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    metadata = {"encoding": "base64", "sha": "0" * 40 if tampered else blob,
                "content": base64.b64encode(raw).decode()}
    def read_only_gh(*args):
        assert args == ("api", f"repos/BackstageTalks/tbt-data/{audit.STATE_PATH}")
        return json.dumps(metadata)
    monkeypatch.setattr(audit, "gh", read_only_gh)
    if tampered:
        with pytest.raises(audit.AuditInputError, match="state_blob_digest"):
            audit._read_state("BackstageTalks/tbt-data")
    else:
        observed, proof = audit._read_state("BackstageTalks/tbt-data")
        assert observed == state and proof["git_blob_sha"] == blob


def test_incomplete_transaction_or_unbounded_asset_is_rejected_before_download():
    _, inventory = bundle()
    inventory["blinq-txn-inflight.json"] = {"id": 100}
    with pytest.raises(audit.AuditInputError, match="release_transaction_in_progress"):
        audit._inventory_signature(inventory)
    del inventory["blinq-txn-inflight.json"]
    inventory["ledger.json"]["size"] = audit.LIMITS["ledger.json"] + 1
    with pytest.raises(audit.AuditInputError, match="asset_size"):
        audit._inventory_signature(inventory)
