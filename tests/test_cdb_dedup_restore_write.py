"""C-040 writer contract tests: fake transport, synthetic data, zero remote calls."""
import json
from pathlib import Path
import shutil

import pytest
import yaml

import cdb_dedup_restore_dry_run as dry
import cdb_dedup_restore_write as write
from test_cdb_dedup_restore import GAME, OTHER, YEAR, _archives, _write_snapshot, match


def request():
    return {
        "workflow": write.WORKFLOW,
        "source": "dedup-restore",
        "mode": "write",
        "approved_by_operator": True,
        "reviewed_dry_run_id": write.DRY_RUN_ID,
        "approved_in_chat": write.APPROVED_IN_CHAT,
        "expected_staged_matches": dry.EXPECTED[0],
        "expected_new_stat_values": dry.EXPECTED[1],
        "expected_changed_years": dry.EXPECTED[2],
    }


@pytest.mark.parametrize("override", [
    {"approved_by_operator": 1}, {"approved_by_operator": False}, {"mode": "dry-run"},
    {"reviewed_dry_run_id": 1}, {"approved_in_chat": "not the scoped approval"},
    {"input": "test.json"}, {"expected_staged_matches": True},
    {"expected_staged_matches": 673}, {"expected_staged_matches": 675},
    {"expected_new_stat_values": 0}, {"expected_new_stat_values": 7893},
    {"expected_new_stat_values": 7895},
    {"expected_changed_years": [YEAR, YEAR]}, {"expected_changed_years": list(reversed(dry.EXPECTED[2]))},
    {"expected_changed_years": []}, {"expected_changed_years": [2099]},
])
def test_unapproved_or_malformed_write_request_fails_closed(override):
    with pytest.raises(dry.RehearsalError):
        write.approved_counts({**request(), **override})


def test_checked_in_request_uses_one_validated_mode():
    root = Path(__file__).resolve().parents[1]
    active = json.loads((root / ".github/cdb-staged-stats-request.json").read_text())
    if active.get("mode") == "write":
        write.approved_counts(active)
    else:
        dry.validate_request(active)


def test_write_job_exclusive_owner_merge_route_no_public_artifacts():
    root = Path(__file__).resolve().parents[1]
    workflow = yaml.safe_load((root / ".github/workflows/cdb-staged-stats-import.yml").read_text())
    jobs = workflow["jobs"]
    write_job = jobs["dedup-restore-write"]
    assert write_job["needs"] == "route"
    for token in ("source == 'dedup-restore'", "mode == 'write'",
                  "github.event_name == 'push'", "github.ref == 'refs/heads/main'"):
        assert token in write_job["if"]
    assert "mode == 'dry-run'" in jobs["dedup-restore"]["if"]
    assert "source == 'legacy'" in jobs["enrich"]["if"]
    assert "actions/upload-artifact" not in repr(write_job)
    assert "secrets." not in repr(jobs["route"])
    assert workflow["permissions"] == write_job["permissions"] == {"contents": "read"}
    for job in jobs.values():
        checkout = [item for item in job["steps"] if item.get("uses", "").startswith("actions/checkout@")]
        assert len(checkout) == 1
        assert checkout[0]["uses"] == "actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683"
        assert checkout[0]["with"] == {"ref": "${{ github.sha }}", "persist-credentials": False}
    assert "env" not in write_job["steps"][2]  # No credentials on dependency install.
    assert "release --if-held" in repr(write_job["steps"][-1])


@pytest.mark.parametrize("event", ["pull_request", "workflow_dispatch", "schedule"])
def test_script_rejects_non_push_before_reading_any_private_input(monkeypatch, event):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_REPOSITORY", "BackstageTalks/tbt")
    monkeypatch.setenv("GITHUB_EVENT_NAME", event)
    monkeypatch.setenv("GITHUB_REF", "refs/heads/main")
    monkeypatch.setattr(dry, "_json", lambda *_: pytest.fail("unexpected request read"))
    with pytest.raises(SystemExit, match="requires the reviewed"):
        write.main()


def _manifest(directory):
    (directory / dry.BUNDLE).write_text(json.dumps({"schema": 1, "files": {
        path.name: {"sha256": dry._sha(path), "bytes": path.stat().st_size}
        for path in directory.iterdir() if path.name != dry.BUNDLE
    }}, sort_keys=True))
    return dry._sha(directory / dry.BUNDLE)


@pytest.mark.parametrize("fault", [
    None, "repo-disabled", "repo-policy-denied", "drift", "score", "baseline-corrupt",
    "mutable", "immutable-missing", "asset-alias", "asset-alias-after-bytes", "backup", "cas", "persisted",
])
def test_actual_local_importer_and_guarded_writer_order(monkeypatch, tmp_path, fault):
    """Use actual stage/write/readback with a fake private release server."""
    monkeypatch.chdir(Path(__file__).resolve().parents[1])
    monkeypatch.setattr(dry, "EXPECTED_MAPPING", 1)
    monkeypatch.setattr(dry, "EXPECTED", (1, 1, [YEAR]))
    monkeypatch.setenv("GITHUB_RUN_ID", "1")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    archived, evidence, _ = _archives(tmp_path, monkeypatch)
    canonical = tmp_path / "fake-canonical"
    kept = {OTHER: 3} if fault != "drift" else {}
    _write_snapshot(canonical, [match("keep", kept)])
    original_digest = _manifest(canonical)
    fake_private_backup = tmp_path / "fake-stored-backup"
    calls = []
    real_run = dry._run
    state_root = tmp_path / "runner-only"

    class FakeStore:
        def __init__(self, repository, tag, directory):
            assert repository == dry.REPO and tag == write.CANONICAL
            self.directory = directory

        def _download_asset(self, name):
            assert name == dry.BUNDLE
            calls.append("cas")
            shutil.copyfile(canonical / name, self.directory / name)
            if fault == "cas":
                (self.directory / name).write_text("{}")

        def upload_bundle(self, paths, *, before_upload):
            before_upload()
            calls.append("publish")
            for path in paths:
                shutil.copyfile(path, canonical / path.name)
            _manifest(canonical)
            shutil.copyfile(canonical / dry.BUNDLE, self.directory / dry.BUNDLE)

    def simulate_commands(*cmd, **kwargs):
        if cmd[:3] == ("gh", "release", "create"):
            assert cmd[3] == "blinq-cdb-dedup-restore-prewrite-1-1"
            assert cmd[cmd.index("--repo") + 1] == dry.REPO
            assert "--clobber" not in cmd
            assert "--latest=false" in cmd
            assert calls[:3] == ["policy", "acquire", "baseline"]
            calls.append("backup")
            shutil.copytree(state_root / "write-backup", fake_private_backup)
        elif cmd[1].endswith("download_stable_cdb.py"):
            target = Path(cmd[cmd.index("--out") + 1])
            report = Path(cmd[cmd.index("--report") + 1])
            calls.append("persisted" if target.name == "persisted" else "baseline")
            shutil.copytree(canonical, target)
            digest = dry._sha(target / dry.BUNDLE)
            if fault == "persisted" and target.name == "persisted":
                digest = "f" * 64
            report.write_text(json.dumps({"status": "verified",
                                          "manifest_sha256": digest, "provider_api_requests": 0}))
        else:
            assert cmd[1].endswith("import_cdb_staged_stats.py"), cmd
            real_run(*cmd, **kwargs)

    def simulate_release(tag, out):
        # Original private source inputs keep using the dry-run downloader.
        # The NEW prewrite backup must never be fetched by a tag alone.
        shutil.copytree({dry.PREWRITE: archived, dry.EVIDENCE: evidence}[tag], out)

    by_id_reads = 0

    def asset_paths():
        return dict(enumerate(sorted(fake_private_backup.iterdir()), start=30))

    def simulate_github_json(endpoint, *, reason):
        nonlocal by_id_reads
        prefix = f"repos/{dry.REPO}/"
        assert endpoint.startswith(prefix)
        if endpoint == prefix + "immutable-releases":
            calls.append("policy")
            if fault == "repo-policy-denied":
                raise dry.RehearsalError(reason)
            return {"enabled": fault != "repo-disabled"}
        release_id = 20
        tag = "blinq-cdb-dedup-restore-prewrite-1-1"
        if endpoint == prefix + f"releases/tags/{tag}":
            calls.append("backup-by-tag")
        else:
            assert endpoint == prefix + f"releases/{release_id}"
            by_id_reads += 1
            calls.append("backup-by-id")
        assets = [
            {"id": asset_id, "name": path.name, "size": path.stat().st_size,
             "state": "uploaded", "digest": "sha256:" + dry._sha(path)}
            for asset_id, path in asset_paths().items()
        ]
        if (fault == "asset-alias" and by_id_reads >= 1
                or fault == "asset-alias-after-bytes" and by_id_reads >= 2):
            assets[0]["id"] = 9999
        result = {"id": release_id, "tag_name": tag, "draft": False,
                  "immutable": fault != "mutable", "assets": assets}
        if fault == "immutable-missing":
            result.pop("immutable")
        return result

    def simulate_pinned_asset(asset_id, path):
        calls.append("backup-asset-by-id")
        source = asset_paths()[asset_id]
        assert source.name == path.name
        shutil.copyfile(source, path)
        if fault == "backup":
            path.write_bytes(b"synthetic readback corruption")

    monkeypatch.setattr(dry, "_check_repo", lambda: None)
    monkeypatch.setattr(dry, "_run", simulate_commands)
    monkeypatch.setattr(dry, "_download", simulate_release)
    monkeypatch.setattr(write, "writer_lock", calls.append)
    monkeypatch.setattr(write, "github_json", simulate_github_json)
    monkeypatch.setattr(write, "download_pinned_asset", simulate_pinned_asset)
    monkeypatch.setattr(write, "ReleaseStore", FakeStore)
    real_prepare = dry.prepare_rehearsal

    def prepare_rehearsal(root, expected, *, require_exact):
        result = real_prepare(root, expected, require_exact=require_exact)
        if fault == "score":
            result["score_total_violations"] = 1
        if fault == "baseline-corrupt":
            partition = root / "rehearsal-before" / f"history-{YEAR}.parquet"
            with partition.open("ab") as file:
                file.write(b"synthetic bit drift")
        return result

    monkeypatch.setattr(dry, "prepare_rehearsal", prepare_rehearsal)
    progress = {}
    # A denied settings read is not fatal; the release-level immutable flag decides.
    if fault and fault != "repo-policy-denied":
        with pytest.raises(dry.RehearsalError):
            write.run_approved_write(state_root, request(), progress=progress)
        if fault == "persisted":
            assert progress == {"phase": "postwrite_readback"}
        elif "cas" not in calls:
            assert progress == {"phase": "prewrite"}
        if fault == "repo-disabled":
            assert calls == ["policy"]
            assert dry._sha(canonical / dry.BUNDLE) == original_digest
            return
        assert calls[-1] == "release"
        if fault == "persisted":
            # Never claim success after a completed upload with an unverified readback.
            assert calls.index("publish") < calls.index("persisted")
        else:
            assert "publish" not in calls
            assert dry._sha(canonical / dry.BUNDLE) == original_digest
            if fault in {"drift", "score"}:
                assert calls == ["policy", "acquire", "baseline", "release"]
            if fault == "baseline-corrupt":
                assert "backup" not in calls
        return

    report = write.run_approved_write(state_root, request(), progress=progress)
    assert progress == {"phase": "verified"}
    assert calls == [
        "policy", "acquire", "baseline", "verify", "policy", "backup", "backup-by-tag", "backup-by-id",
        *(["backup-asset-by-id"] * 4), "backup-by-id",
        "verify", "cas", "verify", "cas", "publish", "persisted", "release",
    ]
    assert report == {"persisted_manifest_sha256": dry._sha(canonical / dry.BUNDLE),
                      "verified_matches": 1, "new_stat_values": 1, "changed_year_count": 1,
                      "existing_values_overwritten": 0, "provider_requests": 0, "production_writes": 1,
                      "private_prewrite_backup_immutable": 1, "persisted_manifest_verified": 1,
                      "persisted_readback_verified": 1, "second_stage_matches": 0,
                      "second_stage_new_stat_values": 0,
                      "score_total_violations": 0, "score_winner_violations": 0}
    assert dry.load_snapshot(canonical / f"history-{YEAR}.parquet")[0].stats == {GAME: 6, OTHER: 3}
    assert dry._sha(canonical / dry.BUNDLE) != original_digest
