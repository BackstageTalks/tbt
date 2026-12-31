"""Incident regressions: no GitHub 5xx can silently drop a CDB asset."""
import hashlib
from pathlib import Path

import pytest

from release_store import ReleaseStore


@pytest.fixture(autouse=True)
def _simulate_owned_global_writer_lock(monkeypatch):
    # CI itself is a GitHub Actions environment, so the production writer
    # correctly enforces its lock. Only this isolated in-memory unit fixture
    # substitutes lock ownership; the lock integration tests remain unchanged.
    import cdb_global_writer_lock
    monkeypatch.setattr(cdb_global_writer_lock, "verify", lambda *_args, **_kwargs: {})


def make_store(tmp_path, *, existing=(), fail_upload=None, fail_rename=None):
    store = object.__new__(ReleaseStore)
    store.repository = "BackstageTalks/tbt-data"
    store.tag = "tbt-data-v1"
    store.directory = tmp_path
    data = {}
    next_id = [100]

    def create(name, content):
        next_id[0] += 1
        data[name] = {
            "id": next_id[0], "name": name, "state": "uploaded",
            "size": len(content), "digest": "sha256:" + hashlib.sha256(content).hexdigest(),
            "body": content,
        }

    for name in existing:
        create(name, b"previous verified content: " + name.encode())

    def inventory():
        return {name: asset.copy() for name, asset in data.items()}

    def upload(paths):
        for path in paths:
            path = Path(path)
            if fail_upload is not None and fail_upload(path.name):
                raise RuntimeError("GitHub CLI operation failed: HTTP 500")
            create(path.name, path.read_bytes())

    def api(method, asset_id, *, name=None):
        item = next((a for a in data.values() if a["id"] == asset_id), None)
        if item is None:
            raise RuntimeError("asset id not found")
        if method == "DELETE":
            del data[item["name"]]
            return ""
        if method == "PATCH":
            if fail_rename is not None and fail_rename(item["name"], name):
                raise RuntimeError("GitHub CLI operation failed: HTTP 500")
            if name in data:
                raise RuntimeError("GitHub release asset name collision")
            del data[item["name"]]
            item["name"] = name
            data[name] = item
            return ""
        raise AssertionError(method)

    store._release_asset_inventory = inventory
    store._remote_bundle_files = lambda: {}
    store._asset_names = lambda: set(data)
    store.upload = upload
    store._asset_api = api
    return store, data


def write_payloads(tmp_path):
    parquet = tmp_path / "history-2026.parquet"
    parquet.write_bytes(b"new year data with validated canonical identities")
    history = tmp_path / "history_manifest.json"
    history.write_text('{"years": {"2026": {"asset": "history-2026.parquet"}}}')
    progress = tmp_path / "download_progress.json"
    progress.write_text('{"schema": 1, "completed_days": ["2026-10-30"]}')
    return [parquet, history, progress]


def test_successful_bundle_commit_preserves_new_bytes_and_cleans_backups(tmp_path):
    old = ("history-2026.parquet", "history_manifest.json",
           "download_progress.json", "_tbt_bundle_manifest.json")
    store, remote = make_store(tmp_path, existing=old)
    paths = write_payloads(tmp_path)
    store.upload_bundle(paths)
    assert set(remote) == set(old)
    for path in paths:
        assert remote[path.name]["body"] == path.read_bytes()
    assert store._verified_asset(store._release_asset_inventory(),
                                  "_tbt_bundle_manifest.json",
                                  tmp_path / "_tbt_bundle_manifest.json")


def test_failed_checksum_commit_restores_all_previous_canonical_assets(tmp_path):
    old = ("history-2026.parquet", "history_manifest.json",
           "download_progress.json", "_tbt_bundle_manifest.json")
    store, remote = make_store(
        tmp_path, existing=old,
        fail_upload=lambda name: name.startswith("blinq-candidate-")
        and name.endswith("_tbt_bundle_manifest.json"))
    originals = {name: remote[name]["body"] for name in old}
    with pytest.raises(RuntimeError, match="HTTP 500"):
        store.upload_bundle(write_payloads(tmp_path))
    assert all(remote[name]["body"] == payload for name, payload in originals.items())
    assert not any(name.startswith("blinq-rollback-") for name in remote)


def test_failed_manifest_rename_restores_canonical_and_never_deletes_old(tmp_path):
    store, remote = make_store(
        tmp_path, existing=("history_manifest.json",),
        fail_rename=lambda src, dst: src.startswith("blinq-candidate-")
        and dst == "history_manifest.json")
    original = remote["history_manifest.json"]["body"]
    history = tmp_path / "history_manifest.json"
    history.write_text('{"years": {}}')
    with pytest.raises(RuntimeError, match="HTTP 500"):
        store._guarded_publish(history, "0" * 32)
    assert remote["history_manifest.json"]["body"] == original
    assert not any(name.startswith("blinq-rollback-") for name in remote)


def test_failed_commit_removes_new_partitions_without_previous_copy(tmp_path):
    old = ("history_manifest.json", "_tbt_bundle_manifest.json")
    store, remote = make_store(
        tmp_path, existing=old,
        fail_upload=lambda name: name.startswith("blinq-candidate-")
        and name.endswith("_tbt_bundle_manifest.json"))
    originals = {name: remote[name]["body"] for name in old}
    with pytest.raises(RuntimeError, match="HTTP 500"):
        store.upload_bundle(write_payloads(tmp_path))
    assert "history-2026.parquet" not in remote
    assert "download_progress.json" not in remote
    assert all(remote[name]["body"] == payload for name, payload in originals.items())


def test_retention_removal_is_rolled_back_on_checksum_failure(tmp_path):
    old = ("history-2024.parquet", "history_manifest.json",
           "_tbt_bundle_manifest.json")
    store, remote = make_store(
        tmp_path, existing=old,
        fail_upload=lambda name: name.startswith("blinq-candidate-")
        and name.endswith("_tbt_bundle_manifest.json"))
    originals = {name: remote[name]["body"] for name in old}
    history = tmp_path / "history_manifest.json"
    history.write_text('{"years": {}}')
    with pytest.raises(RuntimeError, match="HTTP 500"):
        store.upload_bundle([history], remove_names=("history-2024.parquet",))
    assert all(remote[name]["body"] == payload for name, payload in originals.items())


def test_interrupted_commit_restores_previous_manifest_before_next_api_run(
    tmp_path, monkeypatch,
):
    import cdb_global_writer_lock
    import json

    monkeypatch.setattr(cdb_global_writer_lock, "verify", lambda *_args: None)
    store, remote = make_store(
        tmp_path, existing=("history_manifest.json", "_tbt_bundle_manifest.json"))
    old = remote["history_manifest.json"]["body"]
    token = "a" * 32
    history = tmp_path / "history_manifest.json"
    history.write_text('{"years": {"2026": {"asset": "history-2026.parquet"}}}')
    store._guarded_publish(history, token)
    assert remote["history_manifest.json"]["body"] != old
    journal = tmp_path / f"blinq-txn-{token}.json"
    journal.write_text(json.dumps({
        "schema": 1,
        "created": [],
        "target_bundle_sha256": "f" * 64,
    }))
    store.upload([journal])
    store._download_asset = lambda name: (store.directory / name).write_bytes(remote[name]["body"])
    store.download = lambda: (
        None if remote["history_manifest.json"]["body"] == old
        else (_ for _ in ()).throw(RuntimeError("uncommitted checksum"))
    )
    report = store.recover_interrupted_swaps()
    assert report["status"] == "previous_generation_restored"
    assert remote["history_manifest.json"]["body"] == old
    assert not any(n.startswith("blinq-rollback-") or n.startswith("blinq-txn-")
                   for n in remote)


def test_interrupted_cleanup_preserves_verified_new_bundle(tmp_path, monkeypatch):
    import cdb_global_writer_lock
    import json

    monkeypatch.setattr(cdb_global_writer_lock, "verify", lambda *_args: None)
    store, remote = make_store(
        tmp_path, existing=("history_manifest.json", "_tbt_bundle_manifest.json"))
    token = "b" * 32
    history = tmp_path / "history_manifest.json"
    history.write_text('{"years": {}}')
    store._guarded_publish(history, token)
    bundle = tmp_path / "_tbt_bundle_manifest.json"
    bundle.write_text('{"schema": 1, "files": {}}')
    store._guarded_publish(bundle, token)
    journal = tmp_path / f"blinq-txn-{token}.json"
    journal.write_text(json.dumps({
        "schema": 1, "created": [],
        "target_bundle_sha256": store._sha256(bundle),
    }))
    store.upload([journal])
    store._download_asset = lambda name: (store.directory / name).write_bytes(remote[name]["body"])
    store.download = lambda: None
    report = store.recover_interrupted_swaps()
    assert report["status"] == "committed_generation_verified"
    assert remote["_tbt_bundle_manifest.json"]["body"] == bundle.read_bytes()
    assert not any(n.startswith("blinq-rollback-") or n.startswith("blinq-txn-")
                   for n in remote)


def _prediction_orphans_fixture(tmp_path, *, corrupt_manifest=False):
    """Two orphaned tokens surrounding a valid current production bundle."""
    import json

    canonical = ("feed.json", "ledger.json", "daily_offer_snapshot.json",
                 "_tbt_bundle_manifest.json")
    store, remote = make_store(tmp_path, existing=canonical)
    store.tag = "tbt-predictions-v1"
    def put(name, content):
        path = tmp_path / name
        path.write_bytes(content)
        store.upload([path])

    manifest = {"schema": 1, "files": {
        name: {"sha256": remote[name]["digest"][7:],
               "bytes": remote[name]["size"]}
        for name in canonical if name != "_tbt_bundle_manifest.json"}}
    put("_tbt_bundle_manifest.json", json.dumps(manifest).encode())
    original_ids = {name: remote[name]["id"] for name in canonical}
    original_digests = {name: remote[name]["digest"] for name in canonical}
    for token in ("a" * 32, "b" * 32):
        put(f"blinq-txn-{token}.json", json.dumps({
            "schema": 1, "created": [],
            "target_bundle_sha256": "f" * 64,
        }).encode())
        put(f"blinq-rollback-{token}-daily_offer_snapshot.json",
            b"old preserved release asset")
    put(f"blinq-candidate-{'a' * 32}-daily_offer_snapshot.json",
        b"abandoned staged bytes")

    def fake_download(*, required_names=()):
        if corrupt_manifest:
            raise RuntimeError("Release bundle checksum mismatch")
        remote_manifest = json.loads(remote["_tbt_bundle_manifest.json"]["body"])
        for name in required_names:
            assert hashlib.sha256(remote[name]["body"]).hexdigest() == (
                remote_manifest["files"][name]["sha256"])
            assert len(remote[name]["body"]) == remote_manifest["files"][name]["bytes"]
        return list(required_names)

    store._download_asset = lambda name: (
        (store.directory / name).write_bytes(remote[name]["body"]))
    store.download = fake_download
    return store, remote, original_ids, original_digests


def test_multiple_prediction_orphans_cleaned_only_after_verified_bundle(tmp_path):
    store, remote, ids, digests = _prediction_orphans_fixture(tmp_path)
    report = store.recover_interrupted_swaps()
    assert report == {
        "pending_transactions": 2,
        "status": "committed_generation_verified",
        "orphan_assets_cleaned": 5,
    }
    assert all(remote[name]["id"] == ids[name] for name in ids)
    assert all(remote[name]["digest"] == digests[name] for name in digests)
    assert not any(name.startswith(("blinq-candidate-", "blinq-rollback-",
                                    "blinq-txn-")) for name in remote)
    assert store.recover_interrupted_swaps()["status"] == "clean"


def test_multiple_prediction_orphans_block_without_canonical_readback(tmp_path):
    store, remote, ids, _ = _prediction_orphans_fixture(
        tmp_path, corrupt_manifest=True)
    before = set(remote)
    with pytest.raises(RuntimeError, match="Multiple pending bundle swaps"):
        store.recover_interrupted_swaps()
    assert set(remote) == before
    assert all(remote[name]["id"] == ids[name] for name in ids)


def test_unrecognized_prediction_candidate_prevents_cleanup(tmp_path):
    store, remote, _, _ = _prediction_orphans_fixture(tmp_path)
    path = tmp_path / f"blinq-candidate-{'c' * 32}-feed.json"
    path.write_bytes(b"unknown transaction")
    store.upload([path])
    before = set(remote)
    with pytest.raises(RuntimeError, match="Unrecognized pending"):
        store.recover_interrupted_swaps()
    assert set(remote) == before


def test_single_stale_prediction_journal_does_not_rollback_verified_bundle(tmp_path):
    store, remote, ids, digests = _prediction_orphans_fixture(tmp_path)
    for name in list(remote):
        if ("b" * 32) in name:
            store._asset_api("DELETE", remote[name]["id"])
    report = store.recover_interrupted_swaps()
    assert report["status"] == "committed_generation_verified"
    assert report["pending_transactions"] == 1
    assert all(remote[name]["id"] == ids[name] for name in ids)
    assert all(remote[name]["digest"] == digests[name] for name in digests)


def _candidate_only_fixture(tmp_path, **kw):
    store, remote, ids, digests = _prediction_orphans_fixture(tmp_path, **kw)
    for name in [n for n in remote if n.startswith(("blinq-txn-", "blinq-rollback-", "blinq-candidate-"))]:
        del remote[name]
    path = tmp_path / f"blinq-candidate-{'7' * 32}-_tbt_bundle_manifest.json"
    path.write_bytes(b"abandoned staged manifest")
    store.upload([path])
    return store, remote, ids, digests


def test_candidate_only_debris_cleaned_after_verified_bundle(tmp_path):
    # 2026-12-01: restored swap left only blinq-candidate-<t>-_tbt_bundle_manifest.json.
    store, remote, ids, digests = _candidate_only_fixture(tmp_path)
    report = store.recover_interrupted_swaps()
    assert report["status"] == "committed_generation_verified"
    assert report["orphan_assets_cleaned"] == 1
    assert all(remote[n]["id"] == ids[n] and remote[n]["digest"] == digests[n] for n in ids)
    assert not any(n.startswith("blinq-candidate-") for n in remote)
    assert store.recover_interrupted_swaps()["status"] == "clean"


def test_candidate_only_debris_kept_without_readback(tmp_path):
    store, remote, ids, _ = _candidate_only_fixture(tmp_path, corrupt_manifest=True)
    before = set(remote)
    with pytest.raises(RuntimeError, match="Candidate-only"):
        store.recover_interrupted_swaps()
    assert set(remote) == before

@pytest.fixture
def prediction_stage(tmp_path, monkeypatch):
    """The actual guarded publisher, with a fake remote asset inventory."""
    import json
    import subprocess
    import release_store

    path = tmp_path / "ledger.json"
    path.write_bytes(b"new ledger")
    store, remote = make_store(tmp_path, existing=(path.name,))
    store.tag = "tbt-predictions-v1"
    uploads = []
    timeout_calls = []
    mode = []
    read_modes = []
    actions = []
    old_api = store._asset_api

    def api(method, asset_id, **kwargs):
        actions.append((method, asset_id, kwargs))
        return old_api(method, asset_id, **kwargs)

    def cli(args, timeout):
        timeout_calls.append(timeout)
        if args[:2] == ("release", "upload"):
            assert "--clobber" not in args
            staged_path = Path(args[3])
            assert staged_path.name.startswith("blinq-candidate-")
            uploads.append(staged_path.name)
            behavior = mode.pop(0)
            if behavior in ("timeout_exact", "success", "500_exact", "422_exact", "409_exact", "reset_exact", "422_mismatch", "auth_exact", "rate_exact", "cli_duplicate_exact", "cli_duplicate_mismatch"):
                store.upload([staged_path])
            elif behavior == "timeout_starter":
                remote[staged_path.name] = {"id": 321, "name": staged_path.name,
                                            "state": "starter", "size": 0}
            elif behavior == "timeout_mismatch":
                store.upload([staged_path])
                remote[staged_path.name]["digest"] = "sha256:" + "0" * 64
            elif behavior == "timeout_size":
                store.upload([staged_path])
                remote[staged_path.name]["size"] += 1
            if behavior.startswith("timeout"):
                raise subprocess.TimeoutExpired(args, timeout)
            if behavior in ("422_mismatch", "cli_duplicate_mismatch"):
                remote[staged_path.name]["digest"] = "sha256:" + "0" * 64
            errors = {
                "500_exact": "HTTP 500",
                "422_exact": "HTTP 422 asset already exists",
                "409_exact": "HTTP 409 conflict",
                "422_mismatch": "HTTP 422 asset already exists",
                "reset_exact": "connection reset by peer",
                "reset_absent": "connection reset by peer",
                "cli_timeout_absent": "connection timed out",
                "auth": "HTTP 401",
                "auth_exact": "HTTP 401 connection reset",
                "rate_exact": "HTTP 429 timeout",
                "rate": "HTTP 429",
                "rate_timeout": "HTTP 429 connection timed out",
                "bare_rate_timeout": "API rate limit exceeded; timeout",
                "not_found_reset": "HTTP 404 connection reset",
                "unknown_http_reset": "HTTP 400 connection reset",
                "cli_duplicate_exact": "asset under the same name already exists: [candidate]",
                "cli_duplicate_mismatch": "asset under the same name already exists: [candidate]",
                "cli_duplicate_absent": "asset under the same name already exists: [candidate]",
            }
            if behavior in errors:
                return subprocess.CompletedProcess(args, 1, "", errors[behavior])
            return subprocess.CompletedProcess(args, 0, "", "")
        assert args[0] == "api"
        assert timeout <= 30
        if "--jq" in args:
            return subprocess.CompletedProcess(args, 0, "123", "")
        assert "--paginate" in args and "--slurp" in args
        behavior = read_modes.pop(0) if read_modes else "normal"
        if behavior == "timeout":
            raise subprocess.TimeoutExpired(args, timeout)
        inventory = [[{k: v for k, v in a.items() if k != "body"}
                      for a in remote.values()]]
        if behavior == "malformed":
            inventory = [{"unexpected": "page"}]
        elif behavior == "duplicate":
            inventory[0].append(inventory[0][0])
        elif behavior == "moved":
            inventory[0][0]["id"] = 900
        return subprocess.CompletedProcess(args, 0, json.dumps(inventory), "")

    monkeypatch.setattr(store, "_prediction_stage_command", cli, raising=False)
    monkeypatch.setattr(store, "_asset_api", api)
    monkeypatch.setattr(release_store, "_GH_TIMEOUT_SECONDS", 1800)
    return store, path, remote, uploads, timeout_calls, mode, read_modes, actions


@pytest.mark.parametrize("behaviors,expected", [
    (["timeout_exact"], 1), (["timeout_absent", "success"], 2),
    (["500_exact"], 1), (["409_exact"], 1), (["reset_exact"], 1),
    (["timeout_absent", "422_exact"], 2),
    (["timeout_absent", "cli_duplicate_exact"], 2),
])
def test_prediction_stage_reconciles_exact_before_swap(prediction_stage, behaviors, expected):
    store, path, remote, uploads, _timeouts, mode, _reads, actions = prediction_stage
    mode.extend(behaviors)
    old_id = remote[path.name]["id"]
    result = store._guarded_publish(path, "a" * 32)
    assert len(uploads) == expected
    assert len(set(uploads)) == 1
    assert remote[path.name]["body"] == path.read_bytes()
    assert result[1] == old_id
    assert len(actions) == 2  # guarded rename only; cleanup is still caller's job


@pytest.mark.parametrize("behaviors,read,expected", [
    (["timeout_starter"], "normal", 1),
    (["timeout_mismatch"], "normal", 1),
    (["timeout_size"], "normal", 1),
    (["timeout_absent"], "timeout", 1),
    (["timeout_absent"], "malformed", 1),
    (["timeout_absent"], "duplicate", 1),
    (["timeout_absent"], "moved", 1),
    (["timeout_absent", "timeout_absent"], "normal", 2),
    (["auth"], "normal", 1),
    (["rate"], "normal", 1),
    (["timeout_absent", "422_mismatch"], "normal", 2),
    (["timeout_absent", "cli_duplicate_mismatch"], "normal", 2),
    (["cli_duplicate_absent"], "normal", 1),
    (["reset_absent"], "normal", 1),
    (["cli_timeout_absent"], "normal", 1),
    (["rate_timeout"], "normal", 1),
    (["bare_rate_timeout"], "normal", 1),
    (["not_found_reset"], "normal", 1),
    (["unknown_http_reset"], "normal", 1),
])
def test_prediction_stage_fails_closed_before_canonical_swap(prediction_stage, behaviors, read, expected):
    store, path, remote, uploads, _timeouts, mode, reads, actions = prediction_stage
    old = remote[path.name].copy()
    mode.extend(behaviors)
    reads.append(read)
    with pytest.raises((RuntimeError, ValueError)):
        store._guarded_publish(path, "a" * 32)
    assert len(uploads) == expected
    assert remote[path.name] == old
    assert not actions


def test_prediction_stage_size_aware_bounded_without_affecting_generic_gh(monkeypatch):
    import release_store
    monkeypatch.setattr(release_store, "_GH_TIMEOUT_SECONDS", 1800)
    assert ReleaseStore._prediction_stage_timeout(1) == 121
    ledger_timeout = ReleaseStore._prediction_stage_timeout(230_000_000)
    assert 500 < ledger_timeout < 840
    limit = ReleaseStore._prediction_stage_timeout(10**12)
    assert limit * 2 + 30 * 4 <= 1800
    assert release_store._GH_TIMEOUT_SECONDS == 1800
    monkeypatch.setattr(release_store, "_GH_TIMEOUT_SECONDS", 80)
    assert ReleaseStore._prediction_stage_timeout(230_000_000) == 80


def test_prediction_stage_single_cli_attempt_does_not_retry_rate_limit(tmp_path, monkeypatch):
    import subprocess
    import release_store

    store, _remote = make_store(tmp_path)
    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 1, "", "HTTP 429")

    monkeypatch.setattr(release_store.subprocess, "run", run)
    result = store._prediction_stage_command(
        ("release", "upload", "synthetic", "/tmp/candidate"), 123)
    assert result.returncode == 1
    assert len(calls) == 1
    assert calls[0][1]["timeout"] == 123


@pytest.mark.parametrize("behavior", ["auth_exact", "rate_exact"])
def test_prediction_stage_explicit_denial_never_accepts_even_existing_exact_candidate(
        prediction_stage, behavior):
    store, path, remote, uploads, timeout_calls, mode, _reads, actions = prediction_stage
    old = remote[path.name].copy()
    mode.append(behavior)
    with pytest.raises(RuntimeError, match="Prediction candidate upload failed"):
        store._guarded_publish(path, "a" * 32)
    assert len(uploads) == 1
    assert len(timeout_calls) == 1  # no inventory read or retry after explicit denial
    assert remote[uploads[0]]["body"] == path.read_bytes()
    assert remote[path.name] == old
    assert not actions


def test_cdb_ambiguous_patch_reconciles_exact_remote_identity(monkeypatch, tmp_path):
    import release_store
    store, _ = make_store(tmp_path)
    calls = []

    def lost_response(*args):
        calls.append(args)
        raise RuntimeError("GitHub CLI operation failed: unexpected end of JSON input")

    monkeypatch.setattr(release_store, "gh", lost_response)
    store._release_asset_inventory = lambda: {
        "backup": {"id": 101, "state": "uploaded", "size": 4,
                   "digest": "sha256:" + "a" * 64}
    }
    assert ReleaseStore._asset_api(store, "PATCH", 101, name="backup") == ""
    assert len(calls) == 1


@pytest.mark.parametrize("actual_id", (101, 102))
def test_cdb_ambiguous_patch_does_not_repeat_unverified_write(monkeypatch, tmp_path, actual_id):
    import release_store
    store, _ = make_store(tmp_path)
    calls = []

    def lost_response(*args):
        calls.append(args)
        raise RuntimeError("GitHub CLI operation failed: unexpected end of JSON input")

    monkeypatch.setattr(release_store, "gh", lost_response)
    # Either the original still exists or another identity owns the new name.
    target = "original" if actual_id == 101 else "backup"
    store._release_asset_inventory = lambda: {
        target: {"id": actual_id, "state": "uploaded", "size": 4,
                 "digest": "sha256:" + "a" * 64}
    }
    with pytest.raises(RuntimeError, match="unexpected end of JSON input"):
        ReleaseStore._asset_api(store, "PATCH", 101, name="backup")
    assert len(calls) == 1


def test_cdb_empty_stale_journal_verified_without_canonical_mutations(tmp_path):
    import json
    store, remote = make_store(tmp_path, existing=("history_manifest.json", "history-2026.parquet"))
    manifest = tmp_path / "_tbt_bundle_manifest.json"
    manifest.write_text(json.dumps({"schema": 1, "files": {
        name: {"sha256": asset["digest"][7:], "bytes": asset["size"]}
        for name, asset in remote.items()}}))
    journal = tmp_path / ("blinq-txn-" + "c" * 32 + ".json")
    journal.write_text(json.dumps({"schema": 1, "created": [],
                                  "target_bundle_sha256": "f" * 64}))
    candidate = tmp_path / ("blinq-candidate-" + "c" * 32 + "-history_manifest.json")
    candidate.write_bytes(b"staged old generation")
    store.upload([manifest, journal, candidate])
    baseline = {name: asset["id"] for name, asset in remote.items() if name != journal.name}
    store._download_asset = lambda name: (store.directory / name).write_bytes(remote[name]["body"])

    def readback(*, require_bundle_manifest=False):
        assert require_bundle_manifest
        for name in ("_tbt_bundle_manifest.json", "history_manifest.json", "history-2026.parquet"):
            store._download_asset(name)

    store.download = readback
    store.prepare_canonical_history_write()
    assert {name: asset["id"] for name, asset in remote.items()} == baseline
    assert store.directory == tmp_path


def test_cdb_pending_rollback_stops_new_checkpoint_before_mutation(tmp_path):
    store, remote = make_store(tmp_path, existing=("blinq-rollback-" + "a" * 32 + "-history_manifest.json",))
    baseline = dict(remote)
    with pytest.raises(RuntimeError, match="pending rollback requires review"):
        store.prepare_canonical_history_write()
    assert remote == baseline


def test_cdb_empty_journal_mismatched_canonical_readback_fails_closed(tmp_path):
    import json
    store, remote = make_store(tmp_path, existing=("history_manifest.json",))
    manifest = tmp_path / "_tbt_bundle_manifest.json"
    manifest.write_text(json.dumps({"schema": 1, "files": {
        "history_manifest.json": {"sha256": "e" * 64, "bytes": remote["history_manifest.json"]["size"]}}}))
    journal = tmp_path / ("blinq-txn-" + "d" * 32 + ".json")
    journal.write_text(json.dumps({"schema": 1, "created": [], "target_bundle_sha256": "f" * 64}))
    store.upload([manifest, journal])
    baseline = dict(remote)
    store._download_asset = lambda name: (store.directory / name).write_bytes(remote[name]["body"])
    store.download = lambda **kwargs: store._download_asset("_tbt_bundle_manifest.json")
    with pytest.raises(RuntimeError, match="journal bundle mismatch"):
        store.prepare_canonical_history_write()
    assert remote == baseline
