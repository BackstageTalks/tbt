"""Synthetic-only tests for C-040; no network or private input."""
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import pandas as pd
import pytest
import yaml

import cdb_dedup_restore_dry_run as runner
import gen_dedup_restore_input as gen
from tbt.data.history_snapshot import load_snapshot

YEAR = 2024
GAME = "p1_set1_games"
OTHER = "p2_set1_games"
ROOT = Path(__file__).resolve().parents[1]
# Synthetic dry-run fixture stays a dry-run even when the owner later
# approves a one-shot production request in the checked-in runner JSON.
REQUEST = {
    "workflow": "cdb-staged-stats-import.yml",
    "source": "dedup-restore",
    "mode": "dry-run",
    "approved_by_operator": False,
    "expected_staged_matches": runner.EXPECTED[0],
    "expected_new_stat_values": runner.EXPECTED[1],
    "expected_changed_years": runner.EXPECTED[2],
}


def match(mid, stats, ids=("a", "b"), names=("Player A", "Player B")):
    return SimpleNamespace(match_id=mid, stats=stats, player1_id=ids[0], player2_id=ids[1],
                           player1_name=names[0], player2_name=names[1])


def mapping(*source_ids):
    return [{"utc_year": YEAR, "remove_id": mid, "keep_id": "keep", "policy": runner.POLICY}
            for mid in source_ids]


@pytest.fixture
def rows(monkeypatch, tmp_path):
    def generate(source, keep, *, both=None):
        def fake(path):
            return [keep] if path.parent.name == "post" else source

        monkeypatch.setattr(gen, "load_snapshot", fake)
        out = tmp_path / "out.jsonl.gz"
        args = (tmp_path / "pre", tmp_path / "post", out, both or mapping(*(m.match_id for m in source)))
        counts = gen.generate(*args)
        first = out.read_bytes()
        assert gen.generate(*args) == counts and out.read_bytes() == first
        with gzip.open(out, "rt") as file:
            return [json.loads(line) for line in file], counts

    return generate


def test_null_only_score_only_keeps_existing_even_zero(rows):
    source = match("old", {GAME: 6, OTHER: 2, "p1_return_points_won": 0.4, "p1_aces": 7})
    keep = match("keep", {GAME: None, OTHER: 0})
    assert rows([source], keep)[0] == [{"match_id": "keep", "stats": {GAME: 6}}]


def test_flip_only_exact_player_order_and_keep_match_totals(rows):
    source = match("old", {GAME: 4, OTHER: 6, "total_games": 22},
                   ids=("b", "a"), names=("Player B", "Player A"))
    restored, counts = rows([source], match("keep", {}))
    assert restored[0]["stats"] == {GAME: 6, OTHER: 4, "total_games": 22}
    assert counts["flipped"] == 1


@pytest.mark.parametrize("ids,names", [
    (("", ""), ("Same", "Same")),
    (("a", "b"), ("Player B", "Player A")),
    (("x", "y"), ("Unknown", "Unproven")),
])
def test_unproven_or_contradictory_order_is_skipped(rows, ids, names):
    restored, counts = rows([match("old", {GAME: 6}, ids, names)], match("keep", {}))
    assert restored == [] and counts["orientation_unproven"] == 1


def test_partial_declared_conflict_family_is_not_filled(rows, monkeypatch):
    # The current shared conflict helper groups serve/return values; the
    # generator also honors a declared family if a score field belongs to one.
    monkeypatch.setattr(gen, "conflict_family", lambda key: {GAME, OTHER})
    restored, counts = rows([match("old", {GAME: 6, OTHER: 3})], match("keep", {OTHER: 3}))
    assert restored == [] and counts["family_partial_on_keeper"] == 1


@pytest.mark.parametrize("scores", [(6, 5, 6), (5, 6, 6), (6, 6, 5)])
def test_conflicting_duplicates_are_sticky_for_every_order(rows, scores):
    sources = [match(f"old{i}", {GAME: score}) for i, score in enumerate(scores)]
    restored, counts = rows(sources, match("keep", {}))
    assert restored == [] and counts["keeper_conflicting_sources"] == 1


def test_agreeing_duplicates_yield_one_keeper(rows):
    sources = [match("old1", {GAME: 6}), match("old2", {GAME: 6, OTHER: 3})]
    assert rows(sources, match("keep", {}))[0] == [
        {"match_id": "keep", "stats": {GAME: 6, OTHER: 3}}]


@pytest.mark.parametrize("override", [
    {"mode": "write", "approved_by_operator": True},
    {"mode": "write", "expected_staged_matches": 673},
    {"expected_new_stat_values": 7893},
    {"expected_changed_years": [2022, 2023, 2024, 2025]},
    {"input": "fixture.jsonl"},
])
def test_restore_never_accepts_write_or_changed_request_contract(override):
    runner.validate_request(REQUEST)
    with pytest.raises(runner.RehearsalError):
        runner.validate_request({**REQUEST, **override})


def test_workflow_dedup_path_is_exclusive_main_only_and_has_no_publisher():
    filename = ROOT / ".github/workflows/cdb-staged-stats-import.yml"
    jobs = yaml.safe_load(filename.read_text())["jobs"]
    job = jobs["dedup-restore"]
    assert job["needs"] == "route" and "github.event_name == 'push'" in job["if"]
    assert "github.ref == 'refs/heads/main'" in job["if"]
    assert "needs.route.outputs.source == 'legacy'" in jobs["enrich"]["if"]
    assert "secrets." not in json.dumps(jobs["route"])
    body = json.dumps(job)
    assert 'actions/upload-artifact' not in body and 'restore_dry_run.py' in body
    for marker in ('git push', 'git commit', 'release upload', 'writer_lock', 'BLINQ_SHARED_API'):
        assert marker not in body


def _write_snapshot(directory, rows):
    directory.mkdir()
    part = directory / "history-2024.parquet"
    pd.DataFrame([{
        "match_id": row.match_id, "scheduled_at": datetime(2024, 3, 1, tzinfo=timezone.utc),
        "player1_id": row.player1_id, "player2_id": row.player2_id,
        "player1_name": row.player1_name, "player2_name": row.player2_name,
        "winner_id": "a", "status": "finished", "tournament": "Synthetic",
        "stats_json": json.dumps(row.stats),
    } for row in rows]).to_parquet(part, index=False)
    (directory / "history_manifest.json").write_text(json.dumps({
        "years": {"2024": {"asset": part.name, "sha256": runner._sha(part), "rows": len(rows)}}
    }))
    return part


def _checksums(directory):
    (directory / "SHA256SUMS").write_text("".join(
        f"{runner._sha(path)}  {path.name}\n" for path in sorted(directory.iterdir())
        if path.name != "SHA256SUMS"
    ))


def _archives(tmp_path, monkeypatch):
    before, evidence = tmp_path / "source-before", tmp_path / "source-evidence"
    part = _write_snapshot(before, [
        match("hist-js:old", {GAME: 6, OTHER: 3, "p1_aces": 7}),
        match("keep", {}),
    ])
    (before / runner.BUNDLE).write_text(json.dumps({"schema": 1, "files": {
        path.name: {"sha256": runner._sha(path), "bytes": path.stat().st_size}
        for path in before.iterdir()
    }}))
    monkeypatch.setattr(runner, "PREWRITE_BUNDLE_SHA256", runner._sha(before / runner.BUNDLE))
    monkeypatch.setattr(runner, "BACKUP_YEARS", (YEAR,))
    _checksums(before)
    evidence.mkdir()
    stage = evidence / "stage.jsonl"
    original = {**mapping("hist-js:old")[0], "schema": 1, "stat_additions": {"p1_aces": 7.0}}
    stage.write_text(json.dumps(original) + "\n")
    (evidence / "report.json").write_text("{}")
    (evidence / "batch.json").write_text(json.dumps({
        "batch_id": "blinq-cdb-dedupe-45490719990-1", "policy": runner.POLICY, "removed_rows": 1,
        "prewrite_manifest_sha256": runner._sha(before / runner.BUNDLE), "stage_sha256": runner._sha(stage),
    }))
    _checksums(evidence)
    return before, evidence, part


@pytest.mark.parametrize("damage", ["backup", "stage", "batch", "count", "inventory", "path", "bundle", "manifests", "coherent-stage"])
def test_verify_sources_fails_closed(monkeypatch, tmp_path, damage):
    monkeypatch.setattr(runner, "EXPECTED_MAPPING", 1)
    before, evidence, part = _archives(tmp_path, monkeypatch)
    assert len(runner.verify_sources(before, evidence)) == 1
    if damage == "backup":
        part.write_bytes(b"corrupt")
    elif damage == "stage":
        (evidence / "stage.jsonl").write_text("")
    elif damage == "batch":
        (evidence / "batch.json").write_text("{}")
        _checksums(evidence)
    elif damage == "count":
        monkeypatch.setattr(runner, "EXPECTED_MAPPING", 2)
    elif damage == "inventory":
        (before / "unlisted-file").write_text("")
    elif damage == "path":
        (before / "SHA256SUMS").write_text(f"{runner._sha(part)}  ../{part.name}\n")
    elif damage == "bundle":
        (before / runner.BUNDLE).write_text("{}")
        _checksums(before)
    elif damage == "manifests":
        (before / "history_manifest.json").write_text("{}")
        _checksums(before)
    elif damage == "coherent-stage":
        stage = evidence / "stage.jsonl"
        altered = json.loads(stage.read_text())
        altered["keep_id"] = "different-keeper"
        stage.write_text(json.dumps(altered) + "\n")
        batch_file = evidence / "batch.json"
        batch = json.loads(batch_file.read_text())
        batch["stage_sha256"] = runner._sha(stage)
        batch_file.write_text(json.dumps(batch))
        _checksums(evidence)
    with pytest.raises(runner.RehearsalError):
        runner.verify_sources(before, evidence)


@pytest.mark.parametrize("existing", [3, None, "both"])
def test_rehearsal_runs_real_local_stage_write_and_readback(monkeypatch, tmp_path, existing):
    monkeypatch.chdir(ROOT)
    monkeypatch.setattr(runner, "EXPECTED_MAPPING", 1)
    before, evidence, _ = _archives(tmp_path, monkeypatch)
    kept = {OTHER: 3 if existing == "both" else existing}
    if existing == "both":
        kept[GAME] = 6
    canonical = _write_snapshot(tmp_path / "canonical", [match("keep", kept)])
    original_digest = runner._sha(canonical)
    monkeypatch.setattr(runner, "_check_repo", lambda: None)

    def download(tag, out):
        shutil.copytree({runner.PREWRITE: before, runner.EVIDENCE: evidence}[tag], out)

    monkeypatch.setattr(runner, "_download", download)
    real_run = runner._run

    def fake_fetch(*command, **kwargs):
        if command[1].endswith("download_stable_cdb.py"):
            shutil.copytree(canonical.parent, Path(command[command.index("--out") + 1]))
        else:
            assert command[1] == "scripts/import_cdb_staged_stats.py"
            assert kwargs["env"]["TBT_STAGED_ALLOW_SCORE"] == "1"
            assert "GH_TOKEN" not in kwargs["env"]
            real_run(*command, **kwargs)

    monkeypatch.setattr(runner, "_run", fake_fetch)
    root = tmp_path / "private"
    result = runner.rehearse(root, REQUEST)
    assert result["new_stat_values"] == (0 if existing == "both" else 1 if existing else 2)
    assert result["count_or_year_drift"] == 1
    assert result["production_writes"] == result["provider_requests"] == 0
    assert result["existing_values_overwritten"] == 0
    assert all(type(count) is int for count in result.values())
    assert runner._sha(canonical) == original_digest
    assert load_snapshot(root / "history" / canonical.name)[0].stats == {GAME: 6, OTHER: 3}

def test_score_validation_detects_inconsistent_restored_total_and_winner(tmp_path):
    current = tmp_path / "history"
    _write_snapshot(current, [match("keep", {
        "p1_games_won": 12, "p2_games_won": 5, "total_games": 20,
        "p1_sets_won": 0, "p2_sets_won": 2, "total_sets": 2,
    })])
    stage = tmp_path / "stage.jsonl"
    stage.write_text(json.dumps({"utc_year": YEAR, "match_id": "keep",
                                 "additions": {"total_games": 20, "p2_sets_won": 2}}) + "\n")
    assert runner.score_integrity_counts(current, stage) == {
        "score_total_violations": 1, "score_winner_violations": 1,
    }
