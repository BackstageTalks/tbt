"""Private runner-only C-040 rehearsal; never publishes or requests provider data."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pandas as pd

from cdb_dedupe_hist_js import COLS, plan_year
from gen_dedup_restore_input import generate, read_dedup_stage
from tbt.data.history_snapshot import load_snapshot, partition_path

REPO = "BackstageTalks/tbt-data"
PREWRITE = "blinq-cdb-dedupe-prewrite-45490719990-1"
EVIDENCE = "blinq-cdb-dedupe-evidence-45490719990-1"
BUNDLE = "_tbt_bundle_manifest.json"
# Independently observed in the original job 138787994556 before mutation.
PREWRITE_BUNDLE_SHA256 = "6c610a0a176cc5f68af5fc231808456d283a51befb8cccc10b2b4cf3976b8750"
BACKUP_YEARS = (2016, 2022, 2023, 2024, 2025, 2026)
EXPECTED = (674, 7894, [2022, 2023, 2024, 2025, 2026])
EXPECTED_MAPPING = 36_775
POLICY = "hist_js_exact_duplicate_removal_v1"


class RehearsalError(Exception):
    """Only fixed, non-sensitive messages may appear in public CI."""


def _check(condition, reason):
    if not condition:
        raise RehearsalError(reason)


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _sha(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def verify_checksums(directory, name_pattern):
    entries = {}
    manifest = directory / "SHA256SUMS"
    _check(manifest.is_file() and not manifest.is_symlink(), "Checksum list missing")
    for line in manifest.read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64}) [ *]([a-zA-Z0-9_.-]+)", line)
        _check(match is not None, "Invalid checksum list")
        sha, name = match.groups()
        _check(name_pattern.fullmatch(name) is not None and name not in entries,
               "Unexpected or repeated archive asset")
        path = directory / name
        _check(path.is_file() and not path.is_symlink() and _sha(path) == sha,
               "Archive asset checksum failed")
        entries[name] = sha
    _check(set(entries) == {p.name for p in directory.iterdir()} - {"SHA256SUMS"},
           "Archive inventory does not match checksum list")
    return entries


def verify_sources(before, evidence):
    backup = verify_checksums(
        before, re.compile(r"history-\d{4}\.parquet|history_manifest\.json|_tbt_bundle_manifest\.json")
    )
    staged = verify_checksums(evidence, re.compile(r"stage\.jsonl|batch\.json|report\.json"))
    _check({"history_manifest.json", BUNDLE}.issubset(backup)
           and set(staged) == {"stage.jsonl", "batch.json", "report.json"},
           "Required backup or evidence asset missing")
    _check(backup[BUNDLE] == PREWRITE_BUNDLE_SHA256,
           "Backup is not the independently verified prewrite bundle")
    expected_assets = {"history_manifest.json", BUNDLE} | {
        f"history-{year:04d}.parquet" for year in BACKUP_YEARS
    }
    _check(set(backup) == expected_assets, "Unexpected prewrite partition inventory")
    bundle = _json(before / BUNDLE)
    _check(bundle.get("schema") == 1, "Invalid prewrite bundle schema")
    for name in sorted(expected_assets - {BUNDLE}):
        entry = bundle["files"].get(name, {})
        _check(entry.get("sha256") == backup[name]
               and entry.get("bytes") == (before / name).stat().st_size,
               "Prewrite asset does not match the pinned bundle")
    batch = _json(evidence / "batch.json")
    _check(batch.get("batch_id") == "blinq-cdb-dedupe-45490719990-1"
           and batch.get("policy") == POLICY
           and batch.get("removed_rows") == EXPECTED_MAPPING
           and batch.get("prewrite_manifest_sha256") == backup[BUNDLE]
           and batch.get("stage_sha256") == staged["stage.jsonl"], "Dedup evidence does not bind to backup")
    mapping = read_dedup_stage(evidence / "stage.jsonl")
    _check(len(mapping) == EXPECTED_MAPPING and all(r.get("policy") == POLICY for r in mapping),
           "Dedup mapping count or policy mismatch")
    history = _json(before / "history_manifest.json")["years"]
    reconstructed = []
    for year in BACKUP_YEARS:
        part = f"history-{year:04d}.parquet"
        metadata = history.get(str(year), {})
        _check(part in backup and metadata.get("asset") == part
               and metadata.get("sha256") == backup[part], "Prewrite partition does not match its manifest")
        # No independently logged stage digest. Reproduce the original planner
        # on pinned source bytes to reject a coherently replaced evidence release.
        rows, _ = plan_year(pd.read_parquet(before / part, columns=COLS), year)
        reconstructed.extend(rows)
    _check(reconstructed == mapping, "Evidence does not match historical dedup plan replay")
    return mapping


def validate_request(request):
    _check(request.get("workflow") == "cdb-staged-stats-import.yml"
           and request.get("source") == "dedup-restore", "Unexpected restore request")
    _check(request.get("mode") == "dry-run" and request.get("approved_by_operator", False) is False,
           "C-040 only permits dry-run; write requires a separate reviewed change")
    _check((request.get("expected_staged_matches"), request.get("expected_new_stat_values"),
            request.get("expected_changed_years")) == EXPECTED, "Unexpected C-040 count contract")
    _check("input" not in request, "Restore input must be generated on the runner")


def _run(*command, reason, env=None):
    result = subprocess.run(command, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _check(result.returncode == 0, reason)


def _download(tag, out):
    out.mkdir()
    _run("gh", "release", "download", tag, "-R", REPO, "-D", str(out),
         reason="Private dedup release download failed")


def _check_repo():
    _check(os.environ.get("TBT_DATA_REPOSITORY") == REPO, "Unexpected data repository")
    result = subprocess.run(
        ("gh", "repo", "view", REPO, "--json", "visibility", "-q", ".visibility"),
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
    )
    _check(result.returncode == 0 and result.stdout.strip() == "PRIVATE",
           "Private data repository could not be verified")



def score_integrity_counts(current, stage_file):
    additions_by_year = {}
    for line in stage_file.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        additions_by_year.setdefault(row["utc_year"], {})[row["match_id"]] = row["additions"]
    counts = {"score_total_violations": 0, "score_winner_violations": 0}
    seen = 0
    for year, touched in sorted(additions_by_year.items()):
        for match in load_snapshot(partition_path(current, year)):
            keys = touched.get(match.match_id)
            if keys is None:
                continue
            seen += 1
            stats = match.stats or {}
            for suffix in ("games", "sets"):
                operands = (f"total_{suffix}", f"p1_{suffix}_won", f"p2_{suffix}_won")
                got = [stats.get(key) for key in operands]
                if keys.keys() & set(operands) and all(value is not None for value in got):
                    counts["score_total_violations"] += int(got[0] != got[1] + got[2])
            set_keys = ("p1_sets_won", "p2_sets_won")
            one, two = (stats.get(key) for key in set_keys)
            if keys.keys() & set(set_keys) and one is not None and two is not None:
                if match.status.lower() in {"finished", "completed", "ended", "ft", "final"}:
                    winner = match.player1_id if one > two else match.player2_id if two > one else None
                    counts["score_winner_violations"] += int(winner is None or winner != match.winner_id)
    _check(seen == sum(map(len, additions_by_year.values())), "Incomplete score integrity readback")
    return counts


def run_importer(root, history, mode, out, *args):
    env = dict(os.environ, TBT_STAGED_ALLOW_SCORE="1")
    # These are local-only subprocesses; do not pass release credentials.
    env.pop("GH_TOKEN", None)
    env.pop("GITHUB_TOKEN", None)
    _run(sys.executable, "scripts/import_cdb_staged_stats.py", "--mode", mode,
         "--history-dir", str(history), "--out-dir", str(root / out), *map(str, args),
         reason=f"Local {mode} failed", env=env)
    return _json(root / out / "report.json")


def verify_local_report(checked, matches, values):
    _check(checked["status"] == "verified"
           and checked["enriched_matches"] == matches and checked["new_stat_values"] == values
           and checked["existing_values_overwritten"] == checked["unverified_identities"] == 0,
           "Complete readback did not match stage")


def prepare_rehearsal(root, expected, *, require_exact=False):
    """Use immutable archived mapping and a fresh coherent canonical snapshot."""
    _check_repo()
    root.mkdir(mode=0o700, parents=True)
    before, evidence = root / "dedup-before", root / "dedup-evidence"
    current, frozen = root / "history", root / "rehearsal-before"
    _download(PREWRITE, before)
    _download(EVIDENCE, evidence)
    mapping = verify_sources(before, evidence)
    _run(sys.executable, "scripts/download_stable_cdb.py", "--repository", REPO,
         "--out", str(current), "--report", str(root / "source-snapshot.json"),
         reason="Verified current CDB snapshot unavailable")
    source = root / "restore.jsonl.gz"
    generated = generate(before, current, source, mapping)

    stage = run_importer(root, current, "stage", "stage", "--input", source)
    counts, years = stage["counts"], stage["changed_years"]
    matches, values = (counts[k] for k in ("staged_matches", "new_stat_values"))
    _check(stage["production_mutated"] is False and stage["provider_requests"] == 0
           and (matches, values) == (generated["matches"], generated["values"])
           and not any(counts.get(k, 0) for k in (
               "invalid", "duplicate_input", "missing_match", "nothing_new", "dropped_unapproved_fields"))
           and years == sorted(set(years)) and set(years).issubset(expected[2]),
           "Generated input disagrees with stage or contains invalid rows")
    exact = (matches, values, years) == expected
    if require_exact:
        _check(exact and matches > 0 and values > 0 and bool(years),
               "Fresh restore scope differs from the approved dry-run")
    batch = root / "stage" / "stage.jsonl"
    shutil.copytree(current, frozen)
    wrote = run_importer(root, current, "write", "rehearsal", "--stage-file", batch)
    checked = run_importer(root, current, "verify", "readback", "--stage-file", batch,
                           "--before-dir", frozen)
    _check(wrote["updated"] == matches and wrote["new_stat_values"] == values
           and wrote["changed_years"] == years and wrote["production_mutated"] is False
           and wrote["provider_requests"] == 0, "Full local write did not match stage")
    verify_local_report(checked, matches, values)
    return {
        "dedup_mapping_rows": len(mapping),
        "staged_matches": matches,
        "new_stat_values": values,
        "changed_year_count": len(years),
        "expected_staged_matches": expected[0],
        "expected_new_stat_values": expected[1],
        "expected_changed_year_count": len(expected[2]),
        "count_or_year_drift": int(not exact),
        "verified_matches": checked["enriched_matches"],
        "existing_values_overwritten": checked["existing_values_overwritten"],
        "provider_requests": 0,
        "production_writes": 0,
        **score_integrity_counts(current, batch),
    }


def rehearse(root, request):
    validate_request(request)
    return prepare_rehearsal(root, EXPECTED)


def main():
    request_path = Path(".github/cdb-staged-stats-request.json")
    root = Path(".cache/tbt/cdb-dedup-restore")
    existed = root.exists()
    try:
        # Production data never enters a PR-triggered runner.
        _check(os.environ.get("GITHUB_EVENT_NAME") == "push"
               and os.environ.get("GITHUB_REF") == "refs/heads/main", "Restore requires main request push")
        result = rehearse(root, _json(request_path))
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
            for label, count in result.items():
                summary.write(f"- {label}: {count}\n")
        _check(result["score_total_violations"] == result["score_winner_violations"] == 0,
               "Score consistency failed after local rehearsal")
    except RehearsalError as exc:
        raise SystemExit(f"C-040 blocked: {exc}") from None
    except Exception:
        # Parsers and verification exceptions can contain private IDs/values.
        raise SystemExit("C-040 blocked: private preparation/readback failed") from None
    finally:
        if not existed:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
