"""Synthetic regressions for the read-only holdout diagnostic. No CDB/API calls."""
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass, replace
from pathlib import Path
import tempfile
import subprocess
import sys
import json
import hashlib
import math
import pyarrow as pa
import pyarrow.parquet as pq
import bp_holdout
from unittest.mock import patch
import pandas as pd
from bp_holdout import (BASE, EXTRAS, observed, historical_rows, week_ci,
                        report_group, gates, validate_contract, validate_paths,
                        validate_source, save_report, scores, verified_history, final_integrity,
                        SNAPSHOT_COLUMNS, TEXT_COLUMNS, NUMERIC_COLUMNS)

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
    for malformed in (-1,0.5,True,"bad",float("nan")):
        assert observed(stats(0,0,malformed,None))==(True,None)
    omitted=stats(0,0,None,None);del omitted["p1_break_point_serve_win_won_n"]
    assert observed(omitted)[1]==[(0,0,0),(0,0,0)]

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
    assert validate_contract(good,known_features={"elo_diff"})==good
    _reject(validate_contract,{**good,"excluded_features":["unknown"]},{"elo_diff"})
    _reject(validate_contract,{**good,"excluded_features":EXTRAS})
    # Explicit known production exclusion may be outside selected names.
    assert validate_contract({**good,"excluded_features":["weather_known"]},
                             {"elo_diff","weather_known"})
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
        save_report(out,{"status":"HOLD"})
        _reject(validate_paths,source,history,contract,out)
        try:save_report(out,{"status":"HOLD_OFFLINE_DIAGNOSTIC_ONLY"})
        except FileExistsError:pass
        else:raise AssertionError("existing report overwritten")
        assert '"HOLD"' in out.read_text()
        _reject(validate_paths,source,source/"history",contract,out)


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


def test_identical_calibration_bins_exact_decimal_boundaries():
    p=[0.3,0.31];y=[0,1]
    result=scores(p,y)
    assert len(result["calibration"])==1 and result["calibration"][0]["n"]==2
    assert math.isclose(result["ece10"],0.195,abs_tol=1e-12)
    from_chart=sum(b["n"]*abs(b["pred"]-b["actual"]) for b in result["calibration"])/2
    assert math.isclose(from_chart,result["ece10"],abs_tol=1e-12)
    g=pd.DataFrame({"date":["2026-01-01"]*2,"target":y,"baseline":[0.2,0.21],"candidate":p})
    assert math.isclose(week_ci(g)["ece10_delta"],result["ece10"]-scores([0.2,0.21],y)["ece10"],abs_tol=1e-12)

def fixture_history(root, wrong_schema=False, wrong_year=False):
    history=root/"history";history.mkdir();scratch=root/"scratch";scratch.mkdir()
    t=[datetime(2024,1,1,tzinfo=timezone.utc),datetime(2024,1,2,tzinfo=timezone.utc)]
    if wrong_year:t[1]=datetime(2023,1,2,tzinfo=timezone.utc)
    data={name:pa.array(["A","B"],type=pa.string()) for name in TEXT_COLUMNS}
    data.update({name:pa.array([1,None],type=pa.int64()) for name in NUMERIC_COLUMNS})
    data["scheduled_at"]=pa.array(t,type=pa.timestamp("us",tz="UTC"))
    data["indoor"]=pa.array([False,None],type=pa.bool_())
    if wrong_schema:data.pop("stats_json")
    asset=history/"history-2024.parquet"
    pq.write_table(pa.table(data),asset)
    entry={"year":2024,"asset":asset.name,"snapshot_schema_version":2,"rows":2,
           "bytes":asset.stat().st_size,"sha256":hashlib.sha256(asset.read_bytes()).hexdigest(),
           "history_start":"2024-01-01T00:00:00+00:00","history_end":"2024-01-02T00:00:00+00:00"}
    manifest={"manifest_schema_version":1,"partition_schema_version":2,"years":{"2024":entry}}
    (history/"history_manifest.json").write_text(json.dumps(manifest))
    return history,scratch,asset,manifest

def _fake_loader(path):
    frame=pq.read_table(path/"history-2024.parquet",columns=["scheduled_at"]).to_pandas()
    return [M(str(i),t.to_pydatetime(),{}) for i,t in enumerate(frame.scheduled_at)]

def _flip_same_size(path):
    b=bytearray(path.read_bytes());b[len(b)//2]^=1;path.write_bytes(b)

def test_verified_real_synthetic_parquet_snapshot_and_disjoint_copy():
    with tempfile.TemporaryDirectory() as work:
        root=Path(work);history,scratch,asset,manifest=fixture_history(root)
        seen=[]
        def loader(path):
            seen.append(path);assert path.parent==scratch and path!=history
            assert not (path/"history-2024.parquet").stat().st_mode & 0o222
            return _fake_loader(path)
        got,raw,token,entries,tokens=verified_history(history,scratch,loader)
        assert len(got)==2 and len(seen)==1 and not seen[0].exists()
        contract=root/"contract.json";contract.write_text("{}")
        final_integrity(history,raw,token,entries,tokens,contract,b"{}")
        # Same manifest, same size, changed partition must prevent final report.
        _flip_same_size(asset)
        _reject(final_integrity,history,raw,token,entries,tokens,contract,b"{}")
        assert not (root/"report.json").exists()

def test_bad_partition_and_manifest_proofs_rejected_before_loader():
    mutations=[
        lambda h,a,m:_flip_same_size(a),
        lambda h,a,m:m["years"]["2024"].update(rows=3),
        lambda h,a,m:m["years"]["2024"].update(bytes=1),
        lambda h,a,m:m["years"]["2024"].update(year=2025),
        lambda h,a,m:m["years"]["2024"].update(asset="../history-2024.parquet"),
        lambda h,a,m:m["years"]["2024"].update(snapshot_schema_version=3),
        lambda h,a,m:m.update(partition_schema_version=3),
        lambda h,a,m:m["years"]["2024"].update(history_end="2024-12-01T00:00:00+00:00"),
        lambda h,a,m:(h/"history-2023.parquet").write_bytes(a.read_bytes()),
    ]
    for mutate in mutations:
        with tempfile.TemporaryDirectory() as work:
            root=Path(work);history,scratch,asset,manifest=fixture_history(root)
            mutate(history,asset,manifest)
            (history/"history_manifest.json").write_text(json.dumps(manifest))
            def loader(_):raise AssertionError("bad partition reached the loader")
            _reject(verified_history,history,scratch,loader)
    for schema,year in ((True,False),(False,True)):
        with tempfile.TemporaryDirectory() as work:
            history,scratch,asset,manifest=fixture_history(Path(work),schema,year)
            def loader(_):raise AssertionError("bad schema/year reached the loader")
            _reject(verified_history,history,scratch,loader)

def test_source_and_scratch_change_during_loader_rejected_before_report():
    for location in ("source","scratch"):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work);history,scratch,asset,manifest=fixture_history(root)
            manifest_bytes=(history/"history_manifest.json").read_bytes()
            def loader(path):
                records=_fake_loader(path)
                changed=asset if location=="source" else path/asset.name
                if location=="scratch":changed.chmod(0o600)
                _flip_same_size(changed)
                return records
            _reject(verified_history,history,scratch,loader)
            assert (history/"history_manifest.json").read_bytes()==manifest_bytes
            assert not (root/"report.json").exists()
            assert not any(scratch.iterdir())

def test_loader_missing_rows_rejected():
    with tempfile.TemporaryDirectory() as work:
        history,scratch,asset,manifest=fixture_history(Path(work))
        _reject(verified_history,history,scratch,lambda path:_fake_loader(path)[:1])

if __name__ == "__main__":
    tests=[fn for name,fn in globals().items() if name.startswith("test_")]
    for fn in tests:fn()
    print(f"PASS: {len(tests)} synthetic functions; no CDB/API calls")
