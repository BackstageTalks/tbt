"""Exercise the actual production panel with a priced row across New Year."""
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from split_admin import split_admin


def test_csv_split(tmp_path):
    for name in ("app.js", "index.html", "admin-csv-export.js", "telegram-admin.css"):
        shutil.copyfile(ROOT / "web" / name, tmp_path / name)
    split_admin(tmp_path)
    panel = (tmp_path / "admin-panel.js").read_text(encoding="utf-8")
    marker = "return {pollAdminModelFactory,rerenderAdmin,render(host)"
    assert panel.count(marker) == 1
    (tmp_path / "panel.mjs").write_text(panel.replace(marker,
        "return {adminCsvResultsEntries,renderAdminDataExport,adminDownloadCsv,pollAdminModelFactory,rerenderAdmin,render(host)"), encoding="utf-8")
    (tmp_path / "check.mjs").write_text("""
import assert from 'node:assert/strict';
import {createAdmin} from './panel.mjs';
const results=['2026-12-31','2027-01-01'].map(date=>({date,market_publications:[{section:'top_daily',odds:1.75}]}));
const state={feed:{results}},saved=[];
globalThis.window={BlinqAdminCsv:{mergePredictionInputs:h=>h,resultRows:r=>r,predictionRows:r=>r,
  download:(kind,data)=>{saved.push([kind,data.map(x=>x.row.date)]);return {count:data.length}}}};
const panel=createAdmin({state,csvArchiveState:()=>state.feed.results_boot_partial?'loading':
  state.feed.results_archive_unavailable?'archive':state.feed.results_exclusions_unavailable?'policy':'ready',isAdminAccount:()=>true,showStatus:()=>{},
  settledPublishedEntries:rows=>rows.map(row=>({row,publication:row.market_publications[0]})),
  publicationOutcome:()=>({kind:'win'}),isProjectionPublication:()=>false,resultPickIdentity:()=>({name:'Test'}),
  aceWithoutMarketOdds:()=>false,publicResultPublications:r=>r.market_publications,
  RESULT_CATEGORY_BY_TAB:{daily:'top_daily'},dailyHubRows:()=>[]},()=>0);
assert.deepEqual(panel.adminCsvResultsEntries().map(x=>x.displayOdds),['1.75','1.75']);
assert.equal(panel.renderAdminDataExport().split('✓</span>').length,3);
for(const kind of ['results','predictions'])panel.adminDownloadCsv(kind);
assert.deepEqual(saved,[['results',['2026-12-31','2027-01-01']],['predictions',['2026-12-31','2027-01-01']]]);
for(const flag of ['results_archive_unavailable','results_exclusions_unavailable','results_boot_partial']){
  state.feed[flag]=true;
  const html=panel.renderAdminDataExport();
  assert.equal(html.split(' disabled>').length,3);
  assert.equal(html.includes('0 publikovaných'),false);
  assert.equal(html.includes('data-csv-retry'),flag!=='results_boot_partial');
  for(const kind of ['results','predictions'])panel.adminDownloadCsv(kind);
  delete state.feed[flag];
}
assert.equal(saved.length,2);
""",encoding="utf-8")
    subprocess.run(["node", str(tmp_path / "check.mjs")], check=True)
