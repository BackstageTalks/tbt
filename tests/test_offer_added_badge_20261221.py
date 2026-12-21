"""Owner 2026-12-21: picks added after the morning offer show a grey DOPLNENÉ badge."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "web/app.js").read_text(encoding="utf-8")


def _fn(name):
    start = APP.index(f"function {name}(")
    depth, i = 0, APP.index("{", start)
    for j in range(i, len(APP)):
        depth += {"{": 1, "}": -1}.get(APP[j], 0)
        if depth == 0:
            return APP[start:j + 1]


@pytest.mark.skipif(not shutil.which("node"), reason="node missing")
@pytest.mark.parametrize("issued,added", [
    ("2026-12-21T04:38:54Z", False),   # 05:38 Bratislava, morning offer
    ("2026-12-21T07:51:50Z", True),    # 08:51, intraday
    ("2026-12-21T14:26:53Z", True),
    ("2026-12-21T03:30:00Z", True),    # 04:30, late night append
    (None, False),
])
def test_added_after_morning(issued, added):
    row = {"market_publications": [{"issued_at": issued}] if issued else []}
    js = _fn("addedAfterMorning") + f"\nprocess.stdout.write(String(addedAfterMorning({json.dumps(row)})))"
    assert subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout == str(added).lower()


def test_badge_is_grey_and_translated():
    assert "lcopy('ADDED','DOPLNENÉ','DOPLNĚNO')" in APP
    assert ".hub-mobile-started.is-added" in (ROOT / "web/blinq-mobile-unified-cards.css").read_text(encoding="utf-8")
    assert ".hub-offer-status.is-added" in (ROOT / "web/blinq-app.css").read_text(encoding="utf-8")
    for lang in ("de", "hu", "pl"):
        assert "ADDED" in json.loads((ROOT / f"web/locales/{lang}.json").read_text(encoding="utf-8"))
