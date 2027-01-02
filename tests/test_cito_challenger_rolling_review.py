"""Offline fixture coverage for the Cito rolling read-only comparator."""
from pathlib import Path
import hashlib
import sys

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from cito_challenger_rolling_review import bykey, compare, integer, rows, source_box
from tbt.data.sackmann_stats import source_statistics


def fixture():
    m={"match_id":"x","match_date":"2026-12-20","tournament_name":"Test CH",
       "challenger_category":"Challenger 50","surface":"Hard","round":"F",
       "best_of":"3","outcome":"COMPLETED","winner_id":"a","winner_name":"Alice A",
       "loser_id":"b","loser_name":"Bob B","score_raw":"6-4 6-3","winner_sets_won":"2","loser_sets_won":"0"}
    b={k:m[k] for k in ("match_id","match_date","tournament_name","challenger_category","surface",
                        "winner_id","winner_name","loser_id","loser_name")}
    vals={"ace":"3.0","df":"2.0","svpt":"50","1st_in":"30","1st_won":"20","2nd_won":"10",
          "sv_gms":"10","bp_saved":"2","bp_faced":"3"}
    for s in ("w","l"):
        b.update({s+"_"+k:v for k,v in vals.items()})
    sets={str(i):{"match_id":"x","match_date":m["match_date"],"is_super_tiebreak":"False",
                 "winner_games":str(a),"loser_games":str(b)} for i,(a,b) in enumerate(((6,4),(6,3)),1)}
    totals={s:{"match_id":"x","match_date":m["match_date"],"set_num":"0","side":s,
              "player_id":m[n+"_id"],"player_name":m[n+"_name"],"aces":"3","double_faults":"2",
              "service_points_played":"50","service_points_won":"30","bp_saved":"2","bp_faced":"3",
              "games_won":g} for s,n,g in (("w","winner","12"),("l","loser","7"))}
    return m,b,sets,totals


def canonical():
    return {"scheduled_day":"2026-12-20","player1_name":"Bob B","player2_name":"Alice A",
            "player1_id":"p2","player2_id":"p1","winner_id":"p1","tour":"atp","status":"finished",
            "_review_canonical_tier":"Challenger","_review_eligible":True,"tournament":"Test CH",
            "round_name":"Final","surface":"hard","best_of":3,"stats_json":{
            "p1_set1_games":4,"p2_set1_games":6,"p1_set2_games":3,"p2_set2_games":6}}


@pytest.mark.parametrize("v",["-1","1.5","NaN","1e2","", "1.01","inf"])
def test_reject_unusable_counts(v):
    with pytest.raises(ValueError):
        integer(v)


def test_hash_and_unique(tmp_path):
    p=tmp_path/"sample.csv"; p.write_text("id,value\na,2\n")
    assert len(rows(p,hashlib.sha256(p.read_bytes()).hexdigest(),1))==1
    with pytest.raises(ValueError):
        rows(p,"0"*64,1)
    with pytest.raises(ValueError):
        bykey([{"id":"a"},{"id":"a"}],"id")


def test_full_score_and_set0_expected():
    m,b,t,s=fixture()
    raw=source_box(m,b,t,s)
    assert source_statistics(raw,winner_is_p1=False)["p1_aces"]==3
    c=canonical()
    report,fields=compare([(m,raw)],[c])
    assert report["exact_context_and_stats_review_matches"]==1
    assert report["potential_null_cells_review_only"]>0
    assert report["potential_core_null_cells_review_only"]>0
    assert fields
    assert "p1_aces" not in c["stats_json"]


@pytest.mark.parametrize("witness,column,value",[
    ("box","w_df","3"), ("set0","player_id","other"), ("set0","games_won","11"),
    ("tape","winner_games","5"), ("box","match_date","2026-12-19"),
    ("box","w_1st_won","99"), ("set0","service_points_won","29")])
def test_conflicting_source_witness_holds(witness,column,value):
    m,b,t,s=fixture()
    {"box":b,"set0":s["w"],"tape":t["1"]}[witness][column]=value
    with pytest.raises(ValueError):
        source_box(m,b,t,s)


def test_duplicate_canonical_and_populated_conflict_held():
    m,b,t,s=fixture(); raw=source_box(m,b,t,s)
    c=canonical()
    report,_=compare([(m,raw)],[c,dict(c,_review_canonical_tier="unclassified")])
    assert report["held_no_unique_canonical_pair_date"]==1
    c["stats_json"]["p1_aces"]=8
    report,_=compare([(m,raw)],[c])
    assert report["held_any_populated_conflict"]==1
    assert "potential_core_null_cells_review_only" not in report


@pytest.mark.parametrize("changes,reason",[
    ({"_review_eligible":False},"held_canonical_tier_status_or_identity"),
    ({"_review_canonical_tier":"ITF"},"held_canonical_tier_status_or_identity"),
    ({"tournament":"Other CH"},"held_tournament_round_surface_or_format"),
    ({"round_name":"Semifinal"},"held_tournament_round_surface_or_format"),
    ({"winner_id":"p2"},"held_canonical_score_or_winner")])
def test_context_holds(changes,reason):
    m,b,t,s=fixture(); raw=source_box(m,b,t,s)
    report,_=compare([(m,raw)],[dict(canonical(),**changes)])
    assert report[reason]==1
    assert "potential_core_null_cells_review_only" not in report
