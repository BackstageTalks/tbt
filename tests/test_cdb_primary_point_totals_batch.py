from datetime import datetime, timezone
import json
from pathlib import Path

import pytest

from scripts import cdb_primary_point_totals_batch as batch
from scripts.cdb_matchstat_batch import digest
from tests.test_plan_primary_point_totals import match


NOW = datetime(2026, 12, 6, tzinfo=timezone.utc)
TOTALS = {"p1_service_points_total": 78, "p2_return_points_total": 78,
          "p2_service_points_total": 53, "p1_return_points_total": 53}


def fixture_match(i="42"):
    m = match(i)
    m.scheduled_at = m.scheduled_at.replace(year=2023)
    return m


def test_private_batch_readback_enforces_source_asset_checksum_and_year(tmp_path):
    part = tmp_path / "history-2023.parquet"
    part.write_bytes(b"synthetic pinned partition")
    source = tmp_path / "tennisapi-point-totals.json"
    manifest = tmp_path / "SHA256SUMS"
    doc = {"source": batch.SOURCE, "year_digests": {"2023": digest(part)},
           "rows": [{"match_id": "42", "stats": TOTALS}]}

    def write():
        source.write_text(json.dumps(doc), encoding="utf-8")
        sha = digest(source)
        manifest.write_text(f"{sha}  tennisapi-point-totals.json" + chr(10), encoding="ascii")
        return sha

    sha = write()
    assert batch.read_batch(source, sha, tmp_path) == (2023, doc["rows"])
    manifest.write_text("invalid", encoding="ascii")
    with pytest.raises(ValueError, match="checksum manifest"):
        batch.read_batch(source, sha, tmp_path)
    doc["source"] = "matchstat_draws_v1"
    with pytest.raises(ValueError, match="source schema"):
        batch.read_batch(source, write(), tmp_path)
    doc["source"] = batch.SOURCE
    sha = write()
    part.write_bytes(b"drift")
    with pytest.raises(ValueError, match="source year changed"):
        batch.read_batch(source, sha, tmp_path)


def test_primary_point_batch_revalidates_exact_identity_and_no_overwrite():
    m = fixture_match()
    rows = [{"match_id": "42", "stats": TOTALS.copy()}]
    kept, proof = batch.validate_rows(2023, rows, [m], NOW)
    assert kept == rows and proof == {"staged_matches": 1, "new_stat_values": 4,
              "changed_years": [2023], "source": batch.SOURCE}
    assert not (set(m.stats) & TOTALS.keys())
    m.stats["p1_return_points_total"] = 53
    with pytest.raises(ValueError, match="overwrite"):
        batch.validate_rows(2023, rows, [m], NOW)
    del m.stats["p1_return_points_total"]
    rows[0]["stats"]["p2_return_points_total"] = 77
    with pytest.raises(ValueError, match="do not reconcile"):
        batch.validate_rows(2023, rows, [m], NOW)
    rows[0]["stats"]["p2_return_points_total"] = 78
    with pytest.raises(ValueError, match="Ambiguous"):
        batch.validate_rows(2023, rows, [m, fixture_match()], NOW)
    other = fixture_match("43")
    other.provider_payload = m.provider_payload
    with pytest.raises(ValueError, match="identity no longer exact"):
        batch.validate_rows(2023, rows, [m, other], NOW)
    with pytest.raises(ValueError, match="identity no longer exact"):
        batch.validate_rows(2024, rows, [m], NOW)


def test_tennisapi_workflow_keeps_exact_routes_separate_from_public_artifacts():
    workflow = (Path(__file__).resolve().parents[1]
                / ".github/workflows/cdb-staged-stats-import.yml").read_text(encoding="utf-8")
    assert "source=tennisapi_point_totals" in workflow
    assert "label=TennisAPI" in workflow
    assert "cdb_primary_point_totals_batch.py" in workflow
    assert "verify_primary_pilot_archive.py --release" in workflow
    assert "env.MATCHSTAT_SOURCE != 'tennisapi_point_totals'" in workflow
    assert "source-provenance.json" in workflow


def test_revalidation_accepts_only_unchanged_target_rows(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq

    old, new = tmp_path / "old.parquet", tmp_path / "new.parquet"
    rows = [{"match_id": "target", "stats": TOTALS}]
    write = lambda path, records: pq.write_table(pa.Table.from_pylist(records), path)
    target = {"match_id": "target", "stats_json": "{}"}
    write(old, [target, {"match_id": "other", "stats_json": "{}"}])
    write(new, [target, {"match_id": "other", "stats_json": '{"a":1}'}])
    batch.compare_pinned_rows(old, new, rows)
    write(new, [{"match_id": "target", "stats_json": '{"a":1}'}])
    with pytest.raises(ValueError, match="target rows changed"):
        batch.compare_pinned_rows(old, new, rows)
    write(new, [target, target])
    with pytest.raises(ValueError, match="Duplicate"):
        batch.compare_pinned_rows(old, new, rows)
    write(new, [{"match_id": "other", "stats_json": "{}"}])
    with pytest.raises(ValueError, match="Missing"):
        batch.compare_pinned_rows(old, new, rows)


def test_revalidation_requires_both_exact_partition_hashes(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq

    old = tmp_path / "baseline.parquet"
    new = tmp_path / "history-2023.parquet"
    rows = [{"match_id": "target", "stats": TOTALS}]
    target = {"match_id": "target", "stats_json": "{}"}
    pq.write_table(pa.Table.from_pylist([target]), old)
    pq.write_table(pa.Table.from_pylist([target, {"match_id": "other", "stats_json": "{}"}]), new)
    source = tmp_path / "tennisapi-point-totals.json"
    source.write_text(json.dumps({"source": batch.SOURCE, "year_digests": {"2023": digest(old)}, "rows": rows}))
    sha = digest(source)
    (tmp_path / "SHA256SUMS").write_text(f"{sha}  tennisapi-point-totals.json\n")
    with pytest.raises(ValueError, match="year changed"):
        batch.read_batch(source, sha, tmp_path)
    assert batch.read_batch(source, sha, tmp_path, baseline=old, target_sha=digest(new)) == (2023, rows)
    with pytest.raises(ValueError, match="pin mismatch"):
        batch.read_batch(source, sha, tmp_path, baseline=old, target_sha=digest(old))
    with pytest.raises(ValueError, match="pin mismatch"):
        batch.read_batch(source, sha, tmp_path, baseline=new, target_sha=digest(new))


def test_writer_accepts_96_exact_rows_not_97():
    matches = [fixture_match(str(i + 100)) for i in range(97)]
    rows = [{"match_id": str(m.match_id), "stats": TOTALS} for m in matches]
    _, report = batch.validate_rows(2023, rows[:96], matches, NOW)
    assert report["staged_matches"] == 96
    assert report["new_stat_values"] == 384
    with pytest.raises(ValueError, match="batch size"):
        batch.validate_rows(2023, rows, matches, NOW)
