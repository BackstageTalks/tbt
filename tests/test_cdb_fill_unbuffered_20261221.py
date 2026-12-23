from pathlib import Path


def test_cdb_fill_logs_live():
    text = (Path(__file__).resolve().parents[1] / ".github/workflows/cdb-fill.yml").read_text()
    assert text.count('PYTHONUNBUFFERED: "1"') == 2
