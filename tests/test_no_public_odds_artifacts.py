"""Public repo guard: no workflow may upload odds/quote data as an Actions artifact."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
# Aggregate-only report (no individual quotes) is explicitly allowed.
ALLOWED = {"issued-clv-combo-aggregate.yml"}
ODDS = re.compile(r"odds|propline|clv|quote|closeout", re.I)


def _upload_blocks(text):
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if "upload-artifact" in line:
            yield "\n".join(lines[i:i + 14])


def test_no_workflow_uploads_odds_artifacts():
    offenders = []
    for wf in sorted((ROOT / ".github/workflows").glob("*.y*ml")):
        if wf.name in ALLOWED:
            continue
        for block in _upload_blocks(wf.read_text(encoding="utf-8")):
            m = re.search(r"name:\s*(\S+)", block)
            path = re.search(r"path:([\s\S]*?)(?:\n\s*[a-z-]+:|\Z)", block)
            if (m and ODDS.search(m.group(1))) or (path and ODDS.search(path.group(1))):
                offenders.append(wf.name)
    assert not offenders, offenders


def test_bulk_odds_backfill_stores_privately():
    wf = (ROOT / ".github/workflows/bulk-odds-backfill-readonly.yml").read_text(encoding="utf-8")
    assert wf.index("Refuse paid run without private persistence") < wf.index("backfill_daily_bulk_odds.py")
    assert wf.index("backfill_daily_bulk_odds.py") < wf.index("private_daily_odds.py save")
    assert "upload-artifact" not in wf
