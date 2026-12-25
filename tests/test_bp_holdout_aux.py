"""Synthetic regressions for pinned local auxiliary replay; no CDB/API calls."""
from datetime import date, datetime, timezone
from pathlib import Path
import hashlib
import math
import csv
import gzip
import io
import json
import tarfile
from unittest.mock import patch
import tempfile
from types import SimpleNamespace
import pandas as pd

from bp_holdout import check_digest, validate_paths, read_contract_document
from bp_holdout_aux import (AUX_LAYOUT, asset_contract, auxiliary_copy, required_groups,
                            PITProvider, augment, cohort_availability, local_priors)
from tbt.data.atp_leaderboards import ATPLeaderboardPriors, ATP_METRICS, ATP_LEADERBOARD_FEATURE_NAMES, _surface_key
from tbt.data.atp_rank_history import ATPRankHistory, ATP_RANK_HISTORY_FEATURE_NAMES
from tbt.data.wta_rank_history import WTARankHistory, WTA_RANK_HISTORY_FEATURE_NAMES
from tbt.data.wta_season_stats import WTASeasonPriors, WTA_METRICS, WTA_SEASON_FEATURE_NAMES

GROUPS={"atp_leaderboards":ATP_LEADERBOARD_FEATURE_NAMES,"atp_rank_history":ATP_RANK_HISTORY_FEATURE_NAMES,
        "wta_rank_history":WTA_RANK_HISTORY_FEATURE_NAMES,"wta_season_stats":WTA_SEASON_FEATURE_NAMES}
ALL=[x for cols in GROUPS.values() for x in cols]


def rejects(fn,*args):
    try:fn(*args)
    except ValueError:return
    raise AssertionError("unsafe auxiliary input accepted")


def fixture(root):
    directory=root/"aux";directory.mkdir()
    specs=[]
    for i,name in enumerate(AUX_LAYOUT):
        data=f"synthetic auxiliary fixture {i}".encode()
        (directory/name).write_bytes(data)
        specs.append({"asset":name,"bytes":len(data),"sha256":hashlib.sha256(data).hexdigest()})
    contract={"feature_names":ALL}
    envelope={"contract_fields":contract,"frozen_auxiliary_inputs":{
        "release":"blinq-full-training-backup-synthetic","certificate_sha256":"a"*64,"frozen_manifest_sha256":"b"*64,
        "assets":specs,"asset_count":len(specs),"total_compressed_bytes":sum(x["bytes"] for x in specs),
        "auxiliary_features":GROUPS,"weekly_lists_expected":{t:{"status":"extended","archive_end":"2024-12-01",
          "latest_date":"2024-12-08","lists_added":1} for t in ("atp","wta")}}}
    return directory,contract,envelope


def test_missing_auxiliary_contract_and_asset_provenance_are_fail_closed():
    with tempfile.TemporaryDirectory() as work:
        root=Path(work);d,c,e=fixture(root)
        assert required_groups(["elo_diff"],GROUPS)==[]
        rejects(required_groups,[ALL[0]],GROUPS)
        rejects(asset_contract,None,c,GROUPS)
        specs,active=asset_contract(e,c,GROUPS)
        assert set(specs)==set(AUX_LAYOUT) and len(active)==4
        e["frozen_auxiliary_inputs"]["assets"].pop()
        rejects(asset_contract,e,c,GROUPS)
        source=root/"source";history=root/"history";source.mkdir();history.mkdir()
        contract=root/"contract.json";contract.write_text("{}")
        rejects(validate_paths,source,history,contract,d/"report.json",d)



def test_envelope_requires_independently_pinned_digest():
    with tempfile.TemporaryDirectory() as work:
        root=Path(work);d,c,e=fixture(root)
        e["contract_fields"].update({"artifact_sha256":"a"*64,"excluded_features":[],
                                      "independent_serve_return":True,"independent_direct_rates":True,
                                      "point_weighted_quality":True,"objective":"log_loss"})
        path=root/"evidence.json";path.write_text(json.dumps(e))
        digest=hashlib.sha256(path.read_bytes()).hexdigest()
        rejects(read_contract_document,path)
        rejects(read_contract_document,path,"b"*64)
        _,document,contract=read_contract_document(path,digest)
        assert document==e and contract==e["contract_fields"]

def test_auxiliary_copy_checks_bytes_and_mutations():
    for changed in ("none","source","copy"):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work);d,c,e=fixture(root);specs,_=asset_contract(e,c,GROUPS)
            name=next(iter(specs))
            try:
                with auxiliary_copy(d,root,specs,check_digest) as (scratch,tokens):
                    assert scratch!=d
                    for a in specs:
                        dst=scratch/AUX_LAYOUT[a]
                        assert not dst.stat().st_mode & 0o222
                        assert dst.read_bytes()==(d/a).read_bytes()
                    if changed!="none":
                        target=d/name if changed=="source" else scratch/AUX_LAYOUT[name]
                        if changed=="copy":target.chmod(0o600)
                        b=bytearray(target.read_bytes());b[0]^=1;target.write_bytes(b)
            except ValueError:
                assert changed!="none"
            else:
                assert changed=="none"
            assert not any(root.glob("bp-auxiliary-*"))
    with tempfile.TemporaryDirectory() as work:
        root=Path(work);d,c,e=fixture(root);specs,_=asset_contract(e,c,GROUPS)
        (d/next(iter(specs))).write_bytes(b"corrupt")
        def attempt():
            with auxiliary_copy(d,root,specs,check_digest):raise AssertionError("corrupt bytes reached replay")
        rejects(attempt)


def match(tour):
    return SimpleNamespace(tour=tour,scheduled_at=datetime(2025,1,6,tzinfo=timezone.utc),
                           player1_name="Alpha Fixture",player2_name="Beta Fixture",
                           player1_id="a",player2_id="b",surface="hard")


def test_actual_pinned_atp_leaderboard_previous_year_not_current():
    rows=[]
    for year in ("2024","2025","52week"):
        for surface in ("all","hard"):
            for pid,name,base in (("a","Alpha Fixture",30),("b","Beta Fixture",10)):
                for board in ("serve","return","pressure"):
                    metrics={field: base if year=="2024" else base*(2 if pid=="a" else 3)
                             for b,field in ATP_METRICS.values() if b==board}
                    rows.append({"period":year,"surface":surface,"board":board,"PlayerId":pid,"PlayerName":name,**metrics})
    provider=ATPLeaderboardPriors(rows)
    checked=PITProvider("atp_leaderboards",provider,ATP_LEADERBOARD_FEATURE_NAMES,_surface_key)
    out=checked.features_for_match(match("atp"),current=False)
    assert out["atp_serve_rating_diff"]==20 and out["atp_leaderboard_known_both"]==1
    assert provider.features_for_match(match("atp"),current=True)["atp_serve_rating_diff"]!=20
    # Deliberately leak current values despite current=False; independent prior-season comparison rejects.
    original=provider.features_for_match
    provider.features_for_match=lambda m,current=False:original(m,current=True)
    rejects(checked.features_for_match,match("atp"))


def test_actual_pinned_wta_previous_year_not_future():
    rows=[]
    for season in (2024,2025):
        for pid,first,base in ((1,"Alpha",30),(2,"Beta",10)):
            vals={field:base if season==2024 else base*(2 if pid==1 else 3)
                  for field in WTA_METRICS.values() if not field.startswith("__")}
            rows.append({"season":season,"PlayerNbr":pid,"First_Name":first,"Last_Name":"Fixture",
                         "MatchCount":10,"Aces":base,"Double_Faults":base,**vals})
    provider=WTASeasonPriors(rows)
    checked=PITProvider("wta_season_stats",provider,WTA_SEASON_FEATURE_NAMES,_surface_key)
    out=checked.features_for_match(match("wta"))
    assert out["wta_first_serve_pct_diff"]==20 and out["wta_season_stats_known_both"]==1
    orig=provider.features_for_match
    def contaminate(m,current=False):
        result=orig(m,current=False);result["wta_first_serve_pct_diff"]=123;return result
    provider.features_for_match=contaminate
    rejects(checked.features_for_match,match("wta"))


def test_actual_pinned_rank_history_strict_prior_for_both_tours():
    rows=[]
    for day in (date(2024,12,30),date(2025,1,6),date(2025,1,13)):
        for id,name,rank in (("a","Alpha Fixture",10),("b","Beta Fixture",30)):
            rows.append({"date":day,"name":name,"rank":rank if day.year==2024 else rank*2,
                         "points":100,"sackmann_player_id":id})
    for tour,klass,columns in (("atp",ATPRankHistory,ATP_RANK_HISTORY_FEATURE_NAMES),
                               ("wta",WTARankHistory,WTA_RANK_HISTORY_FEATURE_NAMES)):
        provider=klass(rows);group=tour+"_rank_history"
        checked=PITProvider(group,provider,columns,_surface_key)
        out=checked.features_for_match(match(tour))
        assert math.isclose(out[tour+"_hist_rank_advantage"],math.log1p(30)-math.log1p(10))
        assert out[tour+"_hist_known_both"]==1
        # A same-day snapshot would pass a simple numeric check, but PIT guard refuses it.
        old=provider._snapshot
        def wrong(*a,**kw):
            result=old(*a,**kw);return {**result,"date":date(2025,1,6)}
        provider._snapshot=wrong
        rejects(checked.features_for_match,match(tour))


def test_augmentation_rejects_missing_sources_and_zero_known_flags():
    group="atp_leaderboards";columns=GROUPS[group]
    f=pd.DataFrame({"tour":["atp"],**{k:[0.] for k in columns}})
    rejects(augment,f,[],{},GROUPS,[group],{})
    rejects(cohort_availability,f,[group])
    class Provider:pass
    def inject(frame,matches,provider,inplace):
        assert isinstance(provider,Provider) and inplace
        frame["atp_leaderboard_known_both"]=1.
        return frame,{"known_both_rate":1.}
    out,report=augment(f,[],{group:Provider()},GROUPS,[group],{group:inject})
    assert report[group]["known_both_rate"]==1
    assert cohort_availability(out,[group])[group]=={"rows":1,"known_both":1}



def _csv_bytes(rows):
    out=io.StringIO();w=csv.DictWriter(out,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    return out.getvalue().encode()


def test_complete_local_loader_with_pinned_rank_apis_and_no_network():
    import rank_feature_inputs as rank
    from tbt.data.weekly_rank_lists import COLUMNS
    with tempfile.TemporaryDirectory() as work:
        root=Path(work);d=root/"flat";d.mkdir();layout=root/"layout";layout.mkdir()
        def put(relative,data):
            p=layout/relative;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data);return p
        for rel in AUX_LAYOUT.values():put(rel,b"{}")
        names=["Alpha Fixture","Beta Fixture"]+[f"Player{i} Fixture" for i in range(3,201)]
        players=[{"player_id":i,"name_first":name.split()[0],"name_last":"Fixture"} for i,name in enumerate(names,1)]
        source=layout/"rank-feature-inputs/source"
        audit_sources=[]
        for tour,asset in (("atp",rank.ATP_ASSET),("wta",rank.WTA_ASSET)):
            rankings=[{"ranking_date":"20241230","rank":i,"player":i,"points":500-i} for i in range(1,201)]
            path=source/asset
            with tarfile.open(path,"w:gz") as archive:
                for n,b in ((tour+"_players.csv",_csv_bytes(players)),(tour+"_rankings_2020s.csv",_csv_bytes(rankings))):
                    item=tarfile.TarInfo(n);item.size=len(b);archive.addfile(item,io.BytesIO(b))
            audit_sources.append({"asset":asset,"sha256":hashlib.sha256(path.read_bytes()).hexdigest()})
        put("training-source-metadata/rank_source_acquisition.json",json.dumps({"downloaded":audit_sources}).encode())
        supplement=put("rank-feature-inputs/source/"+Path(rank.WTA_OFFICIAL_SUPPLEMENT_PATH).name,
                       gzip.compress(b"sackmann_player_id,ranking_date,rank,points,player_name\n"))
        put("training-source-metadata/wta_supplement_audit.json",
            json.dumps({"singles":{"gzip_sha256":hashlib.sha256(supplement.read_bytes()).hexdigest()}}).encode())
        put("rank-feature-inputs/profiles/player_profiles.json",b"[]")
        lists=[]
        for tour in ("atp","wta"):
            for day in ("2024-12-30","2025-01-06"):
                lists.append({"schema":1,"tour":tour,"columns":COLUMNS,"date":day,
                              "rows":[[i,name,"",i,500-i] for i,name in enumerate(names,1)]})
        put("rank-feature-inputs/source/"+rank.WEEKLY_LISTS_FILE,gzip.compress(json.dumps(lists).encode()))
        atp_rows=[]
        for pid,name,value in ((1,names[0],30),(2,names[1],10)):
            for board in ("serve","return","pressure"):
                atp_rows.append({"period":"2024","surface":"all","board":board,"PlayerId":pid,"PlayerName":name,
                                 **{field:value for _,field in ATP_METRICS.values()}})
        put("atp-leaderboards/atp_leaderboards_1991_2026_52week_career.csv",_csv_bytes(atp_rows))
        wta_rows=[]
        for pid,name,value in ((1,names[0],30),(2,names[1],10)):
            wta_rows.append({"season":2024,"PlayerNbr":pid,"First_Name":name.split()[0],"Last_Name":"Fixture",
                            "MatchCount":10,"Aces":20,"Double_Faults":5,
                            **{field:value for field in WTA_METRICS.values() if not field.startswith("__")}})
        put("wta-season-stats/wta_stats_2010_2026_serving_returning.csv",_csv_bytes(wta_rows))
        specs={}
        for name,relative in AUX_LAYOUT.items():
            b=(layout/relative).read_bytes();(d/name).write_bytes(b)
            specs[name]={"asset":name,"bytes":len(b),"sha256":hashlib.sha256(b).hexdigest()}
        expected={t:{"status":"extended","archive_end":"2024-12-30","latest_date":"2025-01-06","lists_added":1} for t in ("atp","wta")}
        with patch.object(rank,"ReleaseStore",side_effect=AssertionError("network forbidden")), \
             patch.object(rank,"gh",side_effect=AssertionError("network forbidden")), \
             patch.object(rank,"_download_repo_binary",side_effect=AssertionError("network forbidden")), \
             patch.object(rank,"_download_weekly_lists",side_effect=AssertionError("network forbidden")):
            with auxiliary_copy(d,root,specs,check_digest) as (scratch,_):
                priors=local_priors(scratch,[match("atp"),match("wta")],rank,ATPLeaderboardPriors,WTASeasonPriors,expected)
                for tour in ("atp","wta"):
                    m=match(tour);family=tour+"_rank_history"
                    checked=PITProvider(family,priors[family],GROUPS[family],_surface_key)
                    assert checked.features_for_match(m)[tour+"_hist_known_both"]==1
                    m.scheduled_at=datetime(2025,1,7,tzinfo=timezone.utc)
                    assert checked.features_for_match(m)[tour+"_hist_known_both"]==1

if __name__=="__main__":
    tests=[fn for name,fn in globals().items() if name.startswith("test_")]
    for fn in tests:fn()
    print(f"PASS: {len(tests)} auxiliary synthetic functions using exact pinned PIT APIs")
