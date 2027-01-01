"""Offline exact source/target-scope contracts for broad TML read-only review."""
from pathlib import Path
import copy
import sys
import unittest

sys.path[:0]=["api","scripts"]
import tml_broad_delta_review as m


def fixture(level="C",rnd="R32"):
    row={"source_delta_class":"new_composite","source_scope_hold":"UNLINKED_EVENT_HOLD",
         "tourney_id":"2024-example","match_num":"1","winner_id":"A11","loser_id":"B22",
         "tourney_date":"20240101","tourney_name":"Example","tourney_level":level,
         "winner_name":"Winner","loser_name":"Loser","round":rnd,"score":"6-4 6-4",
         "surface":"Hard","best_of":"3"}
    for side in ("w","l"):
        for key,value in zip(("ace","df","svpt","1stIn","1stWon","2ndWon","SvGms","bpSaved","bpFaced"),
                             (3,2,70,44,31,13,10,2,5)):
            row[f"{side}_{key}"]=str(value)
    return row


def test_scope_and_round_boundaries():
    cases=[
        ("atp-challenger","C","R32",("Challenger",None)),
        ("atp-challenger","C","Q1",("Challenger",None)),
        ("atp-challenger","250","R32",(None,"source_family_tier_conflict")),
        ("atp-challenger","C","unknown",(None,"round_unverified")),
        ("atp","250","R32",("ATP 250",None)),
        ("atp","M","R32",("Masters 1000",None)),
        ("atp","G","F",("ATP Grand Slam",None)),
        ("atp","250","Q1",(None,"main_draw_qualifying_conflict")),
        ("atp-qualifying","500","Q2",("ATP 500",None)),
        ("atp-qualifying","500","R32",(None,"qualifying_round_unverified")),
        ("atp","D","R32",(None,"tier_unclassified")),
        ("atp","C","R32",(None,"source_family_tier_conflict")),
        ("wta","250","R32",(None,"wta_native_crosswalk_required")),
        ("wta","A","R32",(None,"tier_unclassified")),
    ]
    for family,level,round_,expected in cases:
        assert m.classify(family,fixture(level,round_))==expected


def test_pinned_input_scope_and_sha():
    assert sum(v[2] for v in m.PINS.values())==2815
    assert {m.family_and_year(p)[1] for p in m.PINS}==set(m.YEARS)
    for p in ("research-only/atp-challenger-2022.csv","research-only/wta-2023.csv","../atp-2026.csv"):
        with unittest.TestCase().assertRaises(ValueError):m.family_and_year(p)
    with unittest.TestCase().assertRaises(ValueError):m.strict_json('{"a":1,"a":2}')


def test_native_source_only_and_explicit_wta_hold(monkeypatch):
    x=fixture();snapshot=copy.deepcopy(x)
    a=m.source_observation(x,"research-only/atp-challenger-2024.csv","a"*64,"b"*64,1)
    assert a["hold"] is None and a["expected_canonical_tier"]=="Challenger"
    assert a["write_authorized"] is False and a["import_ready"] is False and a["canonical_match_id"] is None
    assert x==snapshot and "source_scope_hold" not in a["raw_columns"]
    x=fixture("250");x["source_scope_hold"]="WTA_CROSSWALK_HOLD"
    w=m.source_observation(x,"research-only/wta-2024.csv","a"*64,"b"*64,1)
    assert w["hold"]=="wta_native_crosswalk_required" and w["tour"]=="wta"
    x["source_scope_hold"]="UNLINKED_EVENT_HOLD"
    with unittest.TestCase().assertRaisesRegex(ValueError,"invalid pinned source context"):
        m.source_observation(x,"research-only/wta-2024.csv","a"*64,"b"*64,1)
    x=fixture();x["surface"]=""
    assert m.source_observation(x,"research-only/atp-challenger-2024.csv","a"*64,"b"*64,1)["hold"]=="missing_source_surface"
    x=fixture();x["w_df"]=""
    assert m.source_observation(x,"research-only/atp-challenger-2024.csv","a"*64,"b"*64,1)["hold"]=="incomplete_native_boxscore"
    x=fixture();x["score"]="6-4 3-2"
    assert m.source_observation(x,"research-only/atp-challenger-2024.csv","a"*64,"b"*64,1)["hold"]=="unsupported_full_score"


def test_scope_accounting_and_duplicate_targets(monkeypatch):
    monkeypatch.setattr(m,"SOURCE_ROWS",5);monkeypatch.setattr(m,"TARGET_ROWS",4)
    monkeypatch.setattr(m,"ATP_TARGET",3);monkeypatch.setattr(m,"WTA_TARGET",1);monkeypatch.setattr(m,"TIER_HELD",1)
    a=m.source_observation(fixture(),"research-only/atp-challenger-2024.csv","a"*64,"b"*64,1)
    b=copy.deepcopy(a);b["source_native_event_key"]=["distinct","2"];b["source_composite"]=("unique",)
    c=copy.deepcopy(a);c["source_namespace"]="other"
    wrow=fixture("250");wrow["source_scope_hold"]="WTA_CROSSWALK_HOLD";wrow["match_num"]="3"
    w=m.source_observation(wrow,"research-only/wta-2024.csv","a"*64,"b"*64,1)
    trow=fixture("D");trow["source_scope_hold"]="UNCLASSIFIED_TIER_HOLD";trow["match_num"]="4"
    tier=m.source_observation(trow,"research-only/atp-2024.csv","a"*64,"b"*64,1)
    tier["source_composite"]=("unique-tier",)
    selected,counts=m.select_observations([a,b,c,w,tier])
    assert selected==[b]
    assert counts["held_duplicate_native_or_composite_context"]==2
    assert counts["held_wta_native_crosswalk_required"]==counts["held_tier_unclassified"]==1
    assert counts["atp_typed_review_rows"]==1 and counts["source_target_rows"]==4


def test_review_only_typed_core_candidates_and_tier_guard(monkeypatch):
    s=m.source_observation(fixture(),"research-only/atp-challenger-2024.csv","a"*64,"b"*64,1)
    c={"match_id":"99","player1_id":"p1","stats_json":{},"tour":"atp","scheduled_day":"2024-01-03",
       "_review_canonical_tier":"Challenger"}
    match={"source_namespace":s["source_namespace"],"source_native_event_key":s["source_native_event_key"],
           "candidate_canonical_match_id":"99","score_attested":True,"current_canonical_winner_id":"p1"}
    monkeypatch.setattr(m,"score_event_candidates",lambda *a:([match],{"current_null_core_cells_review_only":999}))
    monkeypatch.setattr(m,"source_statistics",lambda *a,**k:{"p1_aces":5,"p1_other":3})
    monkeypatch.setattr(m,"additions",lambda *a:({"p1_aces":5,"p1_other":3},set()))
    monkeypatch.setattr(m,"CORE",{"p1_aces"})
    private,counts,cohorts=m.compare_review([s],[c],{})
    assert counts["typed_null_cells_review_only"]==2 and counts["core_null_cells_review_only"]==1
    assert counts["pre_scope_current_null_core_cells_review_only"]==999
    assert counts["core_null_field_p1_aces"]==1 and "current_null_core_cells_review_only" not in counts
    r=private[0];assert r["provisional_core_null_field_names"]==["p1_aces"]
    assert r["write_authorized"] is r["import_ready"] is r["independent_event_id_attested"] is False
    assert "stats_json" not in r and "raw_columns" not in r
    assert cohorts["2024:atp-challenger"]["core_null_cells_review_only"]==1
    c["_review_canonical_tier"]="ATP 250"
    private,counts,_=m.compare_review([s],[c],{})
    assert private==[] and counts["held_canonical_tier_mismatch"]==1
    c["_review_canonical_tier"]="Challenger";c["scheduled_day"]="2025-01-03"
    private,counts,_=m.compare_review([s],[c],{})
    assert private==[] and counts["held_canonical_tier_mismatch"]==1
    c["scheduled_day"]="2024-01-03";match["score_attested"]=False
    private,counts,_=m.compare_review([s],[c],{})
    assert private==[] and counts["held_no_full_score"]==1
    match["score_attested"]=True
    monkeypatch.setattr(m,"additions",lambda *a:({"p1_aces":5},{"p1_other"}))
    private,counts,_=m.compare_review([s],[c],{})
    assert private==[] and counts["held_any_populated_conflict"]==1
    monkeypatch.setattr(m,"additions",lambda *a:({"p1_aces":5},set()))
    c["stats_json"]={"p1_aces":0}
    with unittest.TestCase().assertRaisesRegex(ValueError,"populated canonical cell"):
        m.compare_review([s],[c],{})


def test_explicit_read_only_cli(monkeypatch):
    monkeypatch.setattr(sys,"argv",["audit","--bundle","unused","--history","unused","--receipt","unused",
        "--crosswalk","unused","--out","unused-out","--crosswalk-sha256","a"*64,
        "--expected-current-manifest-sha","b"*64])
    monkeypatch.setattr(m,"run",lambda *a:unittest.TestCase().fail("no explicit consent"))
    with unittest.TestCase().assertRaises(SystemExit):m.main()
