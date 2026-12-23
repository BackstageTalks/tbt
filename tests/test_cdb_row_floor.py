"""C-031 B (#2065): CDB row floor comes from an evidenced ledger, not 993759."""
import json
import re
from pathlib import Path

import pytest

import cdb_row_floor as rf

ROOT = Path(__file__).resolve().parents[1]


def _ledger(tmp_path, entries):
    p = tmp_path / "ledger.json"
    p.write_text(json.dumps({"schema": 1, "entries": entries}))
    return p


def test_current_floor_is_verified_post_dedup_count():
    assert rf.floor() == 974177


def test_post_dedup_count_passes_and_lower_fails():
    assert rf.check(974177) == 974177
    assert rf.check(980000) == 980000
    with pytest.raises(AssertionError, match="974176 < approved floor 974177"):
        rf.check(974176)
    with pytest.raises(AssertionError, match="non-integer"):
        rf.check("974177")


def test_ledger_delta_must_reconcile(tmp_path):
    bad = _ledger(tmp_path, [{"date": "2026-11-24", "rows_before": 10, "delta": -3,
                              "rows_after": 8, "evidence": "run 1"}])
    with pytest.raises(ValueError, match="reconcile"):
        rf.floor(bad)


def test_ledger_requires_evidence_and_order(tmp_path):
    with pytest.raises(ValueError, match="evidence"):
        rf.floor(_ledger(tmp_path, [{"date": "2026-11-24", "rows_after": 5, "evidence": ""}]))
    with pytest.raises(ValueError, match="chronological"):
        rf.floor(_ledger(tmp_path, [{"date": "2026-11-25", "rows_after": 5, "evidence": "a"},
                                    {"date": "2026-11-24", "rows_after": 4, "evidence": "b"}]))


def test_no_workflow_hardcodes_the_stale_floor():
    hits = [p.name for p in (ROOT / ".github/workflows").glob("*.yml")
            if re.search(r"\b993_?759\b", p.read_text(encoding="utf-8"))]
    assert hits == []
    users = [p.name for p in (ROOT / ".github/workflows").glob("*.yml")
             if "cdb_row_floor" in p.read_text(encoding="utf-8")]
    assert len(users) == 3  # the fourth was a finished importer, retired 2026-12-23
