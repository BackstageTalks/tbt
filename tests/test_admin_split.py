"""Exercise the same split used by all three staging paths."""
import gzip
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from split_admin import split_admin


def test_staged_admin(tmp_path):
    for name in ("app.js", "index.html", "admin-csv-export.js", "telegram-admin.css"):
        shutil.copyfile(ROOT / "web" / name, tmp_path / name)
    before = (tmp_path / "app.js").read_bytes()
    split_admin(tmp_path)
    public = (tmp_path / "app.js").read_text(encoding="utf-8")
    panel = (tmp_path / "admin-panel.js").read_text(encoding="utf-8")
    index = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "host.textContent='Načítavam administráciu…';" in public
    assert "retry.textContent='Skúsiť znova načítať administráciu';" in public
    assert len(gzip.compress(public.encode())) < .75 * len(gzip.compress(before))
    for asset in ("admin-panel.js", "telegram-admin.css", "admin-csv-export.js"):
        assert "/" + asset not in index
        assert "/" + asset in public
    assert "function verifiedTelegramSending(" in public
    assert "function adminTelegramIcon(" in public
    assert "function renderAdminRoute(" not in public
    assert "function renderAdminRoute(" in panel
    assert "feedGeneration" not in panel
    assert public.index("if(!isAdminAccount() || state.route!=='admin')return;") < public.index("import('/admin-panel.js")
    for name in ("app.js", "admin-panel.js"):
        subprocess.run(["node", "--check", str(tmp_path / name)], check=True)
