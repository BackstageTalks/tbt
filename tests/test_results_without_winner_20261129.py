"""29.11 deploy failure: ace publications voided match_not_found_7d put winner-less rows into results."""
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "api/tbt/services/engine.py").read_text(encoding="utf-8")


def test_public_results_skip_rows_without_decided_winner():
    block = SRC[SRC.index("    public_results = []\n    for row in results:"):][:1200]
    assert "match_not_found_7d" in block and "continue" in block
