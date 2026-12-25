"""Regression for destructive dedupe proof; only synthetic local Parquet."""
from pathlib import Path
import tempfile
from unittest.mock import patch
import json
import pandas as pd
import cdb_dedupe_hist_js as d

T = pd.Timestamp("2024-06-01T10:00:00Z")

def _frame():
    data = []
    for i in range(3):
        for old in (True, False):
            p1, p2 = str(i+1), str(i+10)
            data.append(dict(match_id=("hist-js:" if old else "native:")+str(i),
                             scheduled_at=T, player1_id=p1, player2_id=p2,
                             winner_id=p1, tour="atp", player1_name="Alpha Player",
                             player2_name="Beta Player", tournament="M15 Poznan",
                             tournament_level="itf futures", tournament_id="legacy" if old else "native",
                             round_name="r32", status="completed" if old else "finished",
                             surface="clay", indoor=False, best_of=3, player1_rank=None,
                             player2_rank=None, provider_context_json="{}",
                             stats_json=json.dumps(dict(p1_games_won=12,p2_games_won=4,
                                 p1_set1_games=6,p2_set1_games=2,p1_set2_games=6,p2_set2_games=2))))
    return pd.DataFrame(data)

def _refused(f):
    assert not d.plan_frame(f, 2024)[0]

def test_full_row_and_edition_guards():
    f = _frame()
    rows, _ = d.plan_frame(f, 2024)
    assert len(rows) == 3
    for col, value in (("surface","hard"), ("status","retired"), ("indoor",True),
                       ("best_of",5), ("best_of",None), ("tournament_level","grand slam"),
                       ("round_name","qf"), ("tournament","M15 Poznan 2"),
                       ("provider_context_json",'{"unknown":1}')):
        x=f.copy(); x.loc[0,col]=value; _refused(x)
    # Third nominal pair is 6 days apart and no longer witnesses the other two.
    x=f.copy(); x.loc[4,"scheduled_at"]=T-pd.Timedelta(days=6); _refused(x)
    x=f.copy();x["future_column"]=None;x.loc[0,"future_column"]="unique";_refused(x)
    x=f.copy();x["invalid-column-name"]=None;x.loc[0,"invalid-column-name"]="unique";_refused(x)
    x=f.copy()
    for i,v in ((0,9),(1,8)):
        st=json.loads(x.loc[i,"stats_json"]);st["p1_aces"]=v;x.loc[i,"stats_json"]=json.dumps(st)
    _refused(x)
    # Full valid sets required; an incomplete split-set score cannot be removed.
    x=f.copy()
    for i in (0,1):
        st=json.loads(x.loc[i,"stats_json"]);st.update(p1_games_won=16,p2_games_won=13,p1_set1_games=6,p2_set1_games=4,p1_set2_games=4,p2_set2_games=6)
        x.loc[i,"stats_json"]=json.dumps(st)
    _refused(x)

def test_stage_write_readback_exact_plan_with_real_local_parquet():
    f = _frame()
    with tempfile.TemporaryDirectory() as tmp:
        before = Path(tmp)/"before"; after=Path(tmp)/"after"; before.mkdir();after.mkdir()
        def path(root,y): return root/f"{y}.parquet"
        for root in (before,after):f.to_parquet(path(root,2024),engine="pyarrow",index=False)
        # Only the manifest and model-schema adapter are substituted: the real
        # dedupe algorithm, pandas/PyArrow write and readback run in full.
        with patch.object(d,"_years",return_value=[2024]), patch.object(d,"partition_path",side_effect=path), \
             patch.object(d,"load_snapshot",side_effect=lambda p:pd.read_parquet(p)),patch.object(d,"update_year_manifest"):
            plan,counts=d.stage(before);assert len(plan)==counts["removed_matches"]==3
            # Simulate CLI stage JSONL round trip.
            plan=json.loads(json.dumps(plan))
            original=path(after,2024).read_bytes()
            for forged in (plan[:1],[{**plan[0],"stat_additions":{"p1_aces":9}},*plan[1:]]):
                try:d.write(after,forged)
                except ValueError:pass
                else:raise AssertionError("non-exact plan accepted")
                assert original==path(after,2024).read_bytes()
            assert d.write(after,plan)==[2024]
            result=d.verify(before,after,plan)
            assert result["removed_matches"]==3 and result["unplanned_changes"]==0 and result["canonical_matches_after"]==3
            assert d.stage(after)[0]==[]
