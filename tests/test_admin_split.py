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


def test_staged_admin_uses_saved_kpi_with_excluded_sections(tmp_path):
    for name in ("app.js", "index.html", "admin-csv-export.js", "telegram-admin.css"):
        shutil.copyfile(ROOT / "web" / name, tmp_path / name)
    split_admin(tmp_path)
    panel = (tmp_path / "admin-panel.js").read_text(encoding="utf-8")
    # Expose only the real generated module's helper in this test, leaving
    # createAdmin's actual destructured binding list untouched.
    marker = "return {pollAdminModelFactory,rerenderAdmin,render(host)"
    assert panel.count(marker) == 1
    (tmp_path / "panel-test.mjs").write_text(
        panel.replace(marker, "return {adminPublishedKpiCard,pollAdminModelFactory,rerenderAdmin,render(host)"),
        encoding="utf-8",
    )
    (tmp_path / "check-kpi.mjs").write_text("""
import assert from 'node:assert/strict';
import {createAdmin} from './panel-test.mjs';
const cards=[{metric:'results_roi',period:'30'}],captions=[true];
const published={...cards[0],value:0,sample:12};
const saved={cards,captions,fourth_card_enabled:true,shared_home_kpis:true,excluded_sections:['ace']};
const state={feed:{dashboard_kpi_config:saved,dashboard_kpi_cards:[published]},
    ui:{dashboard:{shared_home_kpis:true}}};
const admin=createAdmin({state,isAdminAccount:()=>true,dashboardKpiSettings:()=>cards,
    dashboardKpiCaptionSettings:()=>captions,statsExcludedSections:()=>new Set(['ace'])},()=>0);
assert.deepEqual(admin.adminPublishedKpiCard(cards[0],0),published);
state.feed.dashboard_kpi_config={...saved,excluded_sections:[]};
assert.equal(admin.adminPublishedKpiCard(cards[0],0),null);
""", encoding="utf-8")
    subprocess.run(["node", str(tmp_path / "check-kpi.mjs")], check=True)
