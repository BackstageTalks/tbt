"""Publish an exact Sackmann rehearsal through the existing canonical release writer."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil

from cdb_global_writer_lock import verify
from cdb_sackmann_csv_stage import SEASON_SCOPES, digest, read_rows
from cdb_sackmann_waves import wave_quality_gate
from download_stable_cdb import download_stable
from recover_cdb_opponent_service_rates import verify_readback
from release_store import ReleaseStore, gh
from tbt.data.history_snapshot import load_partitions

REPOSITORY = "BackstageTalks/tbt-data"
TAG = "tbt-data-v1"
SIDE_CAR = "external_ids.jsonl"
BUNDLE = "_tbt_bundle_manifest.json"


def backup(history, destination, names, tag):
    destination.mkdir()
    original = destination / "original"
    restored = destination / "restored"
    original.mkdir()
    restored.mkdir()
    for name in names:
        shutil.copyfile(history / name, original / name)
    checksums = {name: digest(original / name) for name in names}
    receipt = original / "backup-sha256.json"
    receipt.write_text(json.dumps(checksums, sort_keys=True), encoding="utf-8")
    gh("release", "create", tag, *map(str, sorted(original.iterdir())),
       "--repo", REPOSITORY, "--target", "main", "--prerelease",
       "--title", "Sackmann canonical CDB prewrite backup")
    metadata = json.loads(gh("api", f"repos/{REPOSITORY}/releases/tags/{tag}"))
    if metadata.get("immutable") is not True or metadata.get("draft") is not False:
        raise RuntimeError("Backup is not immutable")
    gh("release", "download", tag, "--repo", REPOSITORY, "--dir", str(restored))
    if digest(receipt) != digest(restored / receipt.name):
        raise RuntimeError("Backup inventory readback mismatch")
    if any(digest(restored / name) != checksum for name, checksum in checksums.items()):
        raise RuntimeError("Backup asset readback mismatch")


def publish(history, staged, persisted):
    state = Path(".cdb-global-writer-lock.json")
    verify(REPOSITORY, state)
    report = json.loads((staged / "report.json").read_text(encoding="utf-8"))
    before_sha = digest(history / BUNDLE)
    if report["canonical_manifest_sha256"] != before_sha:
        raise RuntimeError("Rehearsal baseline changed")
    scope = report["scope"]
    if scope in SEASON_SCOPES:
        counts = report["counts"]
        if (report.get("quality_gate") is not True
                or not wave_quality_gate(counts["matched"], counts["large_conflict_matches"])):
            raise RuntimeError("Season thresholds not satisfied")
    elif scope in ("pilot", "pilot-original", "pilot-expanded"):
        if report["quality_gate"] is not True:
            raise RuntimeError("Pilot thresholds not satisfied")
    else:
        raise RuntimeError("Unknown Sackmann write scope")
    rows = read_rows(staged / "stage.jsonl")
    years = sorted({row["utc_year"] for row in rows})
    changes = [f"history-{year:04d}.parquet" for year in years]
    expected = sum(len(row["additions"]) for row in rows)
    if expected != report["local_rehearsal_new_values"] or report["local_second_run_new_values"] != 0:
        raise RuntimeError("Local rehearsal evidence mismatch")
    map_before = history / SIDE_CAR
    map_after = staged / SIDE_CAR
    proposed_map = bool(read_rows(map_after))
    changed_map = proposed_map and (not map_before.is_file() or digest(map_before) != digest(map_after))
    out = staged / "rehearsal"
    paths = [out / name for name in changes]
    if changes:
        paths.append(out / "history_manifest.json")
    if changed_map:
        paths.append(map_after)
    if paths:
        names = [BUNDLE, "history_manifest.json", *changes]
        if map_before.is_file():
            names.append(SIDE_CAR)
        run_id = int(os.environ["GITHUB_RUN_ID"])
        attempt = int(os.environ["GITHUB_RUN_ATTEMPT"])
        scope = report["scope"]
        backup(history, staged / "backup", names, f"blinq-sackmann-prewrite-{run_id}-{attempt}-{scope}")
        fresh = staged / "cas"
        fresh.mkdir()
        store = ReleaseStore(REPOSITORY, TAG, fresh, require_existing=True)

        def compare_live_manifest():
            verify(REPOSITORY, state)
            store._download_asset(BUNDLE)
            if digest(fresh / BUNDLE) != before_sha:
                raise RuntimeError("Canonical CDB changed before publication")

        ReleaseStore(REPOSITORY, TAG, out, require_existing=True).upload_bundle(
            paths, before_upload=compare_live_manifest,
        )
    download_stable(REPOSITORY, TAG, persisted, optional_assets=(SIDE_CAR,))
    verified = 0
    for year, name in zip(years, changes):
        if digest(persisted / name) != digest(out / name):
            raise RuntimeError("Live partition differs from rehearsed bytes")
        selected = [row for row in rows if row["utc_year"] == year]
        before = load_partitions(history, years=[year])
        after = load_partitions(persisted, years=[year])
        by_id = {str(match.match_id): match for match in before}
        if any(key in (by_id[row["match_id"]].stats or {})
               and by_id[row["match_id"]].stats[key] is not None
               for row in selected for key in row["additions"]):
            raise RuntimeError("Live verification found an existing value in stage")
        verified += verify_readback(before, after, selected)["new_stat_values"]
    if verified != expected:
        raise RuntimeError("Live readback total mismatch")
    expected_map = map_after if proposed_map else map_before
    actual_map = persisted / SIDE_CAR
    if actual_map.is_file() != expected_map.is_file():
        raise RuntimeError("Live external_ids presence mismatch")
    if actual_map.is_file() and digest(actual_map) != digest(expected_map):
        raise RuntimeError("Live external_ids readback mismatch")
    # Unchanged partitions are independently compared by committed digest.
    original_files = json.loads((history / BUNDLE).read_bytes())["files"]
    persisted_files = json.loads((persisted / BUNDLE).read_bytes())["files"]
    permitted = {path.name for path in paths}
    if {k: v for k, v in original_files.items() if k not in permitted} != {
            k: v for k, v in persisted_files.items() if k not in permitted}:
        raise RuntimeError("Untouched canonical assets changed during write")
    return {"scope": report["scope"], "matched": report["counts"]["matched"],
            "quarantine": report["counts"]["quarantined_matches"],
            "quarantined_players": report["counts"]["quarantined_players"],
            "quarantined_player_matches": report["counts"]["quarantined_player_matches"],
            "large_conflicts": report["counts"]["large_conflict_matches"],
            "new_stat_values": expected, "external_ids_changed": changed_map,
            "conflicts": report["counts"]["conflict_matches"],
            "quarantine_reasons": report["quarantine_reasons"], "by_season": report["by_season"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", required=True, type=Path)
    parser.add_argument("--stage", required=True, type=Path)
    parser.add_argument("--persisted", required=True, type=Path)
    args = parser.parse_args()
    if (os.getenv("GITHUB_ACTIONS"), os.getenv("GITHUB_REPOSITORY"),
            os.getenv("GITHUB_REF"), os.getenv("GITHUB_EVENT_NAME")) != (
            "true", "BackstageTalks/tbt", "refs/heads/main", "workflow_dispatch"):
        raise SystemExit("Canonical Sackmann publication requires reviewed main dispatch")
    result = publish(args.history, args.stage, args.persisted)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
