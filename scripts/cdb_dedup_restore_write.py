"""Approved C-040 publication: a single, private, globally locked writer."""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import cdb_dedup_restore_dry_run as dry
from release_store import ReleaseStore

CANONICAL = "tbt-data-v1"
DRY_RUN_ID = 47512392806
WORKFLOW = "cdb-staged-stats-import.yml"
APPROVED_IN_CHAT = (
    "2026-12-05 owner: schválený ostrý zápis C-040 po dry-rune 47512392806 "
    "(674/7894, 0 drift, 0 overwritten)"
)
# GitHub.com REST settings and release/asset endpoints are pinned to this API
# version; a missing/denied endpoint is not evidence that the policy is enabled.
GH_API = ("gh", "api", "--hostname", "github.com", "-H", "X-GitHub-Api-Version: 2026-03-10")


def approved_counts(request):
    """Owner reviews these exact evidence-backed totals in the one-shot PR."""
    fields = {
        "workflow", "source", "mode", "approved_by_operator", "reviewed_dry_run_id",
        "approved_in_chat", "expected_staged_matches", "expected_new_stat_values", "expected_changed_years",
    }
    dry._check(isinstance(request, dict) and set(request) == fields and request["workflow"] == WORKFLOW
               and request["source"] == "dedup-restore" and request["mode"] == "write"
               and request["approved_by_operator"] is True
               and type(request["reviewed_dry_run_id"]) is int
               and request["reviewed_dry_run_id"] == DRY_RUN_ID
               and request["approved_in_chat"] == APPROVED_IN_CHAT,
               "No exact operator-approved C-040 write request")
    matches, values, years = (request[key] for key in
                              ("expected_staged_matches", "expected_new_stat_values", "expected_changed_years"))
    dry._check(type(matches) is int and type(values) is int
               and isinstance(years, list) and all(type(year) is int for year in years)
               and (matches, values, years) == dry.EXPECTED,
               "C-040 write scope differs from the exact approved dry-run")
    return matches, values, years


def writer_lock(action):
    if action == "acquire":
        options = ("--wait-seconds", "1200")
    elif action == "release":
        options = ("--if-held",)
    else:
        options = ()
    dry._run(sys.executable, "scripts/cdb_global_writer_lock.py", action, *options,
             reason=f"C-040 writer lock {action} failed")


def _backup_tag():
    run = os.environ.get("GITHUB_RUN_ID", "")
    attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
    dry._check(all(re.fullmatch(r"[1-9][0-9]*", value) for value in (run, attempt)),
               "Missing trusted runner identity")
    return f"blinq-cdb-dedup-restore-prewrite-{run}-{attempt}"


def download_snapshot(root, dirname, reportname):
    dry._run(sys.executable, "scripts/download_stable_cdb.py", "--repository", dry.REPO,
             "--out", str(root / dirname), "--report", str(root / reportname),
             reason="Independently verified CDB readback unavailable")
    return dry._json(root / reportname)


def github_json(endpoint, *, reason):
    result = subprocess.run(
        (*GH_API, "-H", "Accept: application/vnd.github+json", endpoint),
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False,
    )
    dry._check(result.returncode == 0, reason)
    try:
        data = json.loads(result.stdout)
    except (ValueError, UnicodeError):
        raise dry.RehearsalError(reason) from None
    dry._check(isinstance(data, dict), reason)
    return data


def require_immutable_backup_repo():
    """Refuse a repository that reports immutability as disabled.

    Reading the repository setting needs Administration:read, which the runner
    token may lack. A denied read is therefore not fatal: the authoritative
    guarantee is the per-release ``immutable is True`` check in
    ``pinned_immutable_inventory`` before any CDB write (owner enabled the
    setting on 2026-12-05; run 47522576487 failed only on this denied read).
    """
    dry._check_repo()
    try:
        policy = github_json(
            f"repos/{dry.REPO}/immutable-releases",
            reason="Cannot verify immutable release settings on the private repository",
        )
    except dry.RehearsalError:
        return
    dry._check(policy.get("enabled") is True,
               "Immutable releases are not enabled on the private repository")


def pinned_immutable_inventory(release, tag, expected):
    dry._check(release.get("tag_name") == tag and release.get("draft") is False
               and release.get("immutable") is True
               and type(release.get("id")) is int and release["id"] > 0,
               "Private prewrite backup is not an immutable published release")
    assets = release.get("assets")
    dry._check(isinstance(assets, list) and len(assets) == len(expected),
               "Immutable backup asset inventory differs")
    inventory = {}
    seen_ids = set()
    for asset in assets:
        dry._check(isinstance(asset, dict), "Immutable backup has malformed asset metadata")
        name, asset_id = asset.get("name"), asset.get("id")
        dry._check(isinstance(name, str) and name in expected and name not in inventory
                   and type(asset_id) is int and asset_id > 0 and asset_id not in seen_ids
                   and asset.get("state") == "uploaded"
                   and type(asset.get("size")) is int and asset["size"] == expected[name][1]
                   and asset.get("digest") == f"sha256:{expected[name][0]}",
                   "Immutable backup asset identity, size or digest differs")
        inventory[name] = asset_id
        seen_ids.add(asset_id)
    return release["id"], inventory


def download_pinned_asset(asset_id, destination):
    with destination.open("xb") as file:
        result = subprocess.run(
            (*GH_API, "-H", "Accept: application/octet-stream",
             f"repos/{dry.REPO}/releases/assets/{asset_id}"),
            stdout=file, stderr=subprocess.DEVNULL, check=False,
        )
    dry._check(result.returncode == 0, "Pinned immutable backup asset retrieval failed")


def verify_immutable_backup(tag, backup, readback, expected):
    all_names = set(expected) | {"SHA256SUMS"}
    expected_bytes = {name: (dry._sha(backup / name), (backup / name).stat().st_size)
                      for name in all_names}
    dry._check(all(expected_bytes[name][0] == sha for name, sha in expected.items()),
               "Local prewrite backup changed before independent readback")
    by_tag = github_json(
        f"repos/{dry.REPO}/releases/tags/{tag}",
        reason="Cannot identify the published private prewrite release by its exact tag",
    )
    release_id, inventory = pinned_immutable_inventory(by_tag, tag, expected_bytes)
    endpoint = f"repos/{dry.REPO}/releases/{release_id}"

    def verify_fixed_release():
        # Never use an asset download URL from metadata, nor fetch by a mutable
        # tag. Resolve and recheck this release and its fixed asset IDs.
        by_id = github_json(endpoint, reason="Pinned immutable release metadata unavailable")
        dry._check(pinned_immutable_inventory(by_id, tag, expected_bytes) == (release_id, inventory),
                   "Pinned immutable release or asset identity changed")

    verify_fixed_release()
    readback.mkdir(mode=0o700)
    for name in sorted(inventory):
        destination = readback / name
        download_pinned_asset(inventory[name], destination)
        dry._check(destination.stat().st_size == expected_bytes[name][1]
                   and dry._sha(destination) == expected_bytes[name][0],
                   "Pinned immutable backup asset readback differs")
    checksums = dry.verify_checksums(readback, re.compile(
        r"history-\d{4}\.parquet|history_manifest\.json|_tbt_bundle_manifest\.json"
    ))
    dry._check(checksums == expected and (readback / "SHA256SUMS").read_bytes()
               == (backup / "SHA256SUMS").read_bytes(),
               "Pinned immutable backup checksum inventory differs")
    verify_fixed_release()


def backup_and_verify(root, frozen, years):
    writer_lock("verify")
    require_immutable_backup_repo()
    names = {dry.BUNDLE, "history_manifest.json"} | {f"history-{year:04d}.parquet" for year in years}
    backup, readback = root / "write-backup", root / "write-backup-readback"
    backup.mkdir(mode=0o700)
    for name in sorted(names):
        shutil.copyfile(frozen / name, backup / name)
    expected = {name: dry._sha(backup / name) for name in sorted(names)}
    bundle = dry._json(backup / dry.BUNDLE)
    dry._check(bundle["schema"] == 1, "Invalid prewrite bundle schema")
    for name in names - {dry.BUNDLE}:
        meta = bundle["files"].get(name, {})
        dry._check(meta.get("sha256") == expected[name]
                   and meta.get("bytes") == (backup / name).stat().st_size,
                   "Private prewrite backup bytes do not match the baseline manifest")
    (backup / "SHA256SUMS").write_text(
        "".join(f"{digest}  {name}\n" for name, digest in expected.items()), encoding="utf-8"
    )
    tag = _backup_tag()
    dry._run("gh", "release", "create", tag, *(str(backup / name) for name in sorted(
                 names | {"SHA256SUMS"})),
             "--repo", dry.REPO, "--target", "main", "--latest=false",
             "--title", "C-040 score-restore prewrite backup",
             "--notes", "Private backup of changed partitions and both prewrite manifests; verify before restore.",
             reason="Private prewrite backup creation failed")
    verify_immutable_backup(tag, backup, readback, expected)
    shutil.rmtree(readback)
    return expected[dry.BUNDLE]


def publish_canonical(root, current, years, expected_base):
    remote = root / "cas"
    remote.mkdir(mode=0o700)
    # Check before entering the writer and again immediately after its own
    # private manifest read. The cross-repo lock remains held throughout.
    def compare_and_swap():
        writer_lock("verify")
        dry._check_repo()
        (remote / dry.BUNDLE).unlink(missing_ok=True)
        ReleaseStore(dry.REPO, CANONICAL, remote)._download_asset(dry.BUNDLE)
        dry._check(dry._sha(remote / dry.BUNDLE) == expected_base,
                   "Canonical manifest changed; C-040 write refused")

    files = [current / f"history-{year:04d}.parquet" for year in years]
    files.append(current / "history_manifest.json")
    dry._check(all(path.is_file() and path.stat().st_size > 0 for path in files),
               "Prepared canonical partition or manifest missing")
    # ReleaseStore can print private command/transport errors; suppress that
    # stream here and surface only the fixed surrounding failure message.
    with open(os.devnull, "w") as silent, redirect_stdout(silent), redirect_stderr(silent):
        compare_and_swap()
        ReleaseStore(dry.REPO, CANONICAL, current).upload_bundle(files, before_upload=compare_and_swap)
    return dry._sha(current / dry.BUNDLE)


def run_approved_write(root, request, *, progress=None):
    if progress is None:
        progress = {}
    progress["phase"] = "prewrite"
    expected = approved_counts(request)
    # Fail before touching even the writer lock if the runner has no proof
    # that the repository supports new immutable backup releases.
    require_immutable_backup_repo()
    # Acquisition and all read/rehearsal/write phases share the same lock.
    writer_lock("acquire")
    try:
        dry._check_repo()
        result = dry.prepare_rehearsal(root, expected, require_exact=True)
        dry._check(result["score_total_violations"] == result["score_winner_violations"] == 0,
                   "Score consistency failed before publication")
        current, frozen = root / "history", root / "rehearsal-before"
        snap = dry._json(root / "source-snapshot.json")
        original = dry._sha(frozen / dry.BUNDLE)
        dry._check(snap["status"] == "verified" and snap["provider_api_requests"] == 0
                   and snap["manifest_sha256"] == original, "Unverified canonical baseline")
        matches, values, years = expected
        backed_up = backup_and_verify(root, frozen, years)
        dry._check(backed_up == original, "Prewrite backup does not match canonical baseline")
        # A failed publication call may already have mutated the remote.
        # Classify it conservatively even if it failed before completing CAS.
        progress["phase"] = "publication_attempt"
        committed = publish_canonical(root, current, years, backed_up)
        progress["phase"] = "postwrite_readback"
        read = download_snapshot(root, "persisted", "persisted-download.json")
        persisted = root / "persisted"
        dry._check(read["status"] == "verified" and read["provider_api_requests"] == 0
                   and read["manifest_sha256"] == committed == dry._sha(persisted / dry.BUNDLE),
                   "Persisted CDB manifest differs from the published generation")
        batch = root / "stage" / "stage.jsonl"
        report = dry.run_importer(root, persisted, "verify", "persisted-readback",
                                  "--stage-file", batch, "--before-dir", frozen)
        dry.verify_local_report(report, matches, values)
        score = dry.score_integrity_counts(persisted, batch)
        dry._check(score["score_total_violations"] == score["score_winner_violations"] == 0,
                   "Persisted score consistency failed")
        zero = dry.run_importer(root, persisted, "stage", "persisted-idempotence",
                                "--input", root / "restore.jsonl.gz")
        dry._check(zero["counts"]["staged_matches"] == zero["counts"]["new_stat_values"] == 0
                   and zero["production_mutated"] is False and zero["provider_requests"] == 0,
                   "Persisted CDB does not produce a zero-delta second stage")
        progress["phase"] = "verified"
        return {
            "persisted_manifest_sha256": committed,
            "verified_matches": matches, "new_stat_values": values, "changed_year_count": len(years),
            "existing_values_overwritten": 0, "provider_requests": 0, "production_writes": 1,
            "private_prewrite_backup_immutable": 1, "persisted_manifest_verified": 1,
            "persisted_readback_verified": 1,
            "second_stage_matches": zero["counts"]["staged_matches"],
            "second_stage_new_stat_values": zero["counts"]["new_stat_values"],
            **score,
        }
    finally:
        writer_lock("release")


def main():
    progress = {"phase": "prewrite"}
    try:
        dry._check(os.environ.get("GITHUB_ACTIONS") == "true"
                   and os.environ.get("GITHUB_REPOSITORY") == "BackstageTalks/tbt"
                   and os.environ.get("GITHUB_EVENT_NAME") == "push"
                   and os.environ.get("GITHUB_REF") == "refs/heads/main",
                   "C-040 production write requires the reviewed owner-approved main request")
        # Validate before allocation/access and reuse the exact same request
        # through all phases. Runner-only private data never goes to artifacts.
        request = dry._json(Path(".github/cdb-staged-stats-request.json"))
        approved_counts(request)
        with tempfile.TemporaryDirectory(prefix="blinq-c040-write-", dir=os.environ["RUNNER_TEMP"]) as folder:
            result = run_approved_write(Path(folder) / "restore", request, progress=progress)
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
            for label, count in result.items():
                summary.write(f"- {label}: {count}\n")
    except dry.RehearsalError as exc:
        raise SystemExit(f"C-040 write blocked or unverified: phase={progress['phase']}: {exc}") from None
    except Exception:
        raise SystemExit(f"C-040 write blocked or unverified: phase={progress['phase']}: inspect protected runner state") from None


if __name__ == "__main__":
    main()
