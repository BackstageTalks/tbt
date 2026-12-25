"""Synthetic regressions for the read-only holdout diagnostic. No CDB/API calls."""
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass, replace
from pathlib import Path
import tempfile
import subprocess
import sys
import bp_holdout
from unittest.mock import patch
import pandas as pd
from bp_holdout import (BASE, EXTRAS, observed, historical_rows, week_ci,
                        report_group, gates, validate_contract, validate_paths,
                        validate_source, save_report)

def stats(a=4,b=6,x=2,y=3):
    return {"p1_break_point_serve_win_total_n":a,"p2_break_point_serve_win_total_n":b,
            "p1_break_point_serve_win_won_n":x,"p2_break_point_serve_win_won_n":y}

def test_observed_counts_and_orientation_contract():
    assert observed(stats())[1]==[(4,6,2),(6,4,3)]
    assert observed(stats(0,0,None,None))[1]==[(0,0,0),(0,0,0)]
    assert observed(stats(-1,4,1,1))==(False,None)
    assert observed(stats(2,4,3,1))==(True,None)
    assert observed(stats(2,4,None,1))==(True,None)
    assert observed({**stats(),"p1_break_point_return_win_total_n":7})==(True,None)
    assert observed({**stats(),"p2_break_point_return_win_won_n":2})[1] is not None
    assert observed(stats(True,4,1,1))==(False,None)

@dataclass
class M:
    match_id:str;scheduled_at:datetime;stats:dict
    player1_id:str="A";player2_id:str="B";tour:str="ATP";tournament_level:str="ATP 250";is_completed:bool=True
origin=datetime(2025,1,1,tzinfo=timezone.utc)
def m(i, day, st=None):return M(str(i),origin+timedelta(days=day),stats() if st is None else st)
def orient(x): return x, 1
def reverse(x):return replace(x,player1_id="B",player2_id="A"),0

def test_prior_only_day_isolation_and_duplicate_refusal():
    rows=[m(i,i) for i in range(5)]+[m(5,5,stats(40,60,20,30)),m(6,5),m(7,6,{})]
    h=historical_rows(rows,orient).set_index("match_id")
    assert not h.loc["4","prior_complete"]
    assert h.loc["5","prior_complete"] and h.loc["6","prior_complete"]
    assert h.loc["5",EXTRAS].tolist()==h.loc["6",EXTRAS].tolist()==[-2.,2.,-1.]
    assert h.loc["7","totals_present"]==False and h.loc["7","prior_complete"]
    assert h.loc["7",EXTRAS].tolist()!=h.loc["6",EXTRAS].tolist()
    r=historical_rows(rows,reverse).set_index("match_id")
    assert (r.loc["5",EXTRAS].astype(float)==-h.loc["5",EXTRAS].astype(float)).all()
    assert h.loc["7",EXTRAS].tolist()==historical_rows(list(reversed(rows)),orient).set_index("match_id").loc["7",EXTRAS].tolist()
    try: historical_rows(rows+[rows[0]],orient)
    except ValueError: pass
    else: raise AssertionError("duplicate IDs")

def test_matched_week_bootstrap_and_diagnostic_gate():
    g=pd.DataFrame({"date":pd.date_range("2026-01-01",periods=200).strftime("%Y-%m-%d"),"target":[1]*200,"baseline":[.5]*200,"candidate":[.6]*200,"totals_present":[True]*200})
    w=week_ci(g);assert w==week_ci(g) and w["ci95"][1]<0 and w["weeks"]>=20
    assert report_group(g)["totals_missing"]["candidate"] is None
    rep={k:report_group(g) for k in ("ATP/WTA","Challenger","ITF")}
    siz={k:[1000,300,400] for k in rep};siz["ITF"]=[0,0,0]
    assert gates(rep,siz)=={"ATP/WTA":"POSITIVE_DIAGNOSTIC_ONLY","Challenger":"POSITIVE_DIAGNOSTIC_ONLY","ITF":"INSUFFICIENT_COVERAGE"}

def _reject(fn,*args):
    try:fn(*args)
    except ValueError:return
    raise AssertionError("unsafe input was accepted")

def test_frozen_contract_rejects_missing_or_contaminated_inputs():
    good={"artifact_sha256":"a"*64,"feature_names":["elo_diff"],"excluded_features":[],
          "independent_serve_return":False,"independent_direct_rates":False,
          "point_weighted_quality":False,"objective":"log_loss"}
    assert validate_contract(good)==good
    for bad in ({},None,{**good,"artifact_sha256":"x"*64},{**good,"feature_names":[]},
                {**good,"feature_names":["elo_diff","elo_diff"]},{**good,"feature_names":EXTRAS},
                {**good,"objective":"missing"},{**good,"point_weighted_quality":1},
                {**good,"excluded_features":"not a list"}):
        _reject(validate_contract,bad)

def test_output_confined_to_fresh_scratch_and_no_source_overwrite():
    with tempfile.TemporaryDirectory() as work:
        root=Path(work);source=root/"src";history=root/"history";source.mkdir();history.mkdir()
        contract=root/"contract.json";contract.write_text("{}")
        out=root/"report.json"
        validate_paths(source,history,contract,out)
        for bad in (source/"script.py",history/"history_manifest.json",contract,source,history):
            _reject(validate_paths,source,history,contract,bad)
        alias=root/"alias.json";alias.symlink_to(history/"history_manifest.json")
        _reject(validate_paths,source,history,contract,alias)
        save_report(out,{"status":"HOLD"},initial=True)
        _reject(validate_paths,source,history,contract,out)
        save_report(out,{"status":"HOLD_OFFLINE_DIAGNOSTIC_ONLY"})
        assert '"HOLD_OFFLINE_DIAGNOSTIC_ONLY"' in out.read_text()

def test_pinned_source_must_be_clean():
    with tempfile.TemporaryDirectory() as work:
        source=Path(work).resolve()
        with patch("subprocess.check_output",side_effect=[str(source),BASE,""]):
            validate_source(source)
        with patch("subprocess.check_output",side_effect=[str(source),BASE," M arbitrary.py"]):
            _reject(validate_source,source)
        with patch("subprocess.check_output",side_effect=[str(source),"other"]):
            _reject(validate_source,source)


def test_cli_without_frozen_contract_fails_before_output():
    with tempfile.TemporaryDirectory() as work:
        root=Path(work);out=root/"report.json"
        result=subprocess.run([sys.executable,bp_holdout.__file__,"--source",str(root/"source"),
                               "--history",str(root/"history"),"--contract",str(root/"missing.json"),
                               "--out",str(out)],capture_output=True,text=True)
        assert result.returncode!=0 and not out.exists()

if __name__ == "__main__":
    tests=[fn for name,fn in globals().items() if name.startswith("test_")]
    for fn in tests:fn()
    print(f"PASS: {len(tests)} synthetic functions; no CDB/API calls")
