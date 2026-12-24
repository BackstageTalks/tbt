"""TT portraits: the list in app.js and the shipped files are the same set."""
import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[1]/"web"


def test_every_listed_photo_ships_and_nothing_else():
    app = (WEB/"app.js").read_text(encoding="utf-8")
    listed = re.search(r"TT_PHOTOS=new Set\('([a-z -]+)'",app).group(1).split()
    files = {p.stem for p in (WEB/"assets/player-photos/tt").iterdir()}
    assert len(listed)==len(set(listed)) and set(listed)==files
    assert "jakub-nowak" not in files    # too common to match by name
    assert all((WEB/"assets"/f"missing_foto_{g}_tt.webp").is_file() for g in "mw")
