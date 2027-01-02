"""Offline contracts for prediction-facing source evidence, never model training."""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import copy
import sys
import unittest

sys.path[:0]=["api","scripts"]
import audit_ten_prediction_source_coverage as m


def fixture():
    return {"stats_json":{**{k:(.6 if "service" in k else .4) for k in m.DIRECT},
                          **{k:80 for k in m.WEIGHTS},"p1_aces":0,"p2_aces":3,
                          "total_sets":2,"total_games":20,"deciding_set":0,"p1_sets_won":2,"p2_sets_won":0},
            "provider_context_json":{"_tbt_provider_event_id":"123",
                "_tbt_event_identity":{"event_id":"123","home":"11","away":"22","status":"finished"}},
            "match_id":"1","player1_id":"11","player2_id":"22","winner_id":"11",
            "status":"finished","scheduled_at":datetime(2024,1,1,tzinfo=timezone.utc),
            "surface":"hard","tournament":"Open","round_name":"R32","best_of":3,
            "indoor":False,"player1_rank":2,"player2_rank":None}


def test_direct_weighted_specialist_and_metadata_distinct(monkeypatch):
    monkeypatch.setattr(m,"exact_best_of_from_score_stats",lambda _: (3,"score"))
    monkeypatch.setattr(m,"provider_best_of_from_context",lambda _:3)
    r=fixture();before=copy.deepcopy(r)
    cells,meta,fam=m.historical_evidence(r,{"independent_direct_rates":True})
    assert fam["direct_serve_return_both"] and fam["direct_positive_weighted_serve_return_both"]
    assert not fam["direct_count_corroborated_serve_return_both"]
    assert fam["ace_pair"] and not fam["df_pair"] and cells["p1_aces"]=="valid"
    assert fam["score_workload"] and fam["sets_games_score_format"]
    assert not fam["score_full_flags"] and not fam["raw_cdb_rank_both"]
    assert meta["player2_rank"]=="missing" and fam["native_provider_event_pair"]
    assert r==before


def test_fallback_is_not_direct_or_weighted_coverage():
    r=fixture();s=r["stats_json"];s.pop("p1_return_points_won");s["p1_break_points_won"]=.4
    s["p2_return_points_total"]=0
    cells,meta,fam=m.historical_evidence(r,{"independent_direct_rates":True})
    assert not fam["direct_serve_return_both"] and not fam["serve_return_with_legacy_fallback_both"]
    assert not fam["direct_positive_weighted_serve_return_both"]
    assert cells["p2_return_points_total"]=="invalid" and cells["p2_return_points_won"]=="unknown"
    # Restore a valid p2 side; legacy artifacts discard the incomplete p1 direct
    # serve rate unless a generic first/second serve or ace_rate also exists.
    s["p2_return_points_total"]=80
    _,_,modern=m.historical_evidence(r,{"independent_direct_rates":True})
    _,_,legacy=m.historical_evidence(r,{"independent_direct_rates":False})
    assert modern["serve_return_with_legacy_fallback_both"]
    assert not legacy["serve_return_with_legacy_fallback_both"]


def test_source_coverage_rejects_bad_counts_and_native_aliases(monkeypatch):
    r=fixture();r["stats_json"]["p1_service_points_total_n"]=90
    r["provider_context_json"]["event_id"]="124"
    monkeypatch.setattr(m,"exact_best_of_from_score_stats",lambda _:(3,"score"))
    monkeypatch.setattr(m,"provider_best_of_from_context",lambda _:5)
    cells,_,fam=m.historical_evidence(r,{"independent_direct_rates":True})
    assert cells["p1_service_points_total"]=="invalid"
    assert cells["p1_service_points_won"]=="unknown"
    assert not fam["native_provider_event_pair"] and not fam["sets_games_score_format"]


def test_denominators_include_holds_but_do_not_infer_filled():
    r=fixture();c=m.Cohort();champ={"independent_direct_rates":True}
    c.add(r,"singles",champ)
    r["status"]="scheduled";c.add(r,"singles",champ)
    out=c.result()
    assert out["source_rows"]==2 and out["states"]=={"eligible":1,"not_applicable":1}
    assert out["source_families"]["direct_serve_return_both"]["n"]==1
    assert out["fields"]["p1_double_faults"]["missing"]==1
    assert out["raw_metadata"]["player2_rank"]["missing"]==1
    merged=m.Cohort();merged.merge(c);merged.merge(c);total=merged.result()
    assert total["source_rows"]==4 and total["source_families"]["direct_serve_return_both"]=={"n":2,"observed":2,"observed_pct":100.0}


def test_artifact_pin_and_fixed_scope():
    assert m.SERVING_SHA=="fa4f0d0758804b133b04b4c0a791b0b7a224a70970de838a2accbc35ccac7c5b"
    assert m.SERVING_VERSION.startswith("v7.2.3-") and m.YEARS==tuple(str(y) for y in range(2020,2027))
    assert "ITF-M" not in m.TIERS and "Challenger" in m.TIERS
    # Broad 20-core breakpoint groups are not mandatory winner-model source cells.
    assert "p1_break_point_serve_win" not in m.FIELDS


def test_no_default_execution(monkeypatch):
    monkeypatch.setattr(sys,"argv",["audit","--history","unused","--receipt","unused",
        "--model","unused","--expected-snapshot-sha","a"*64])
    monkeypatch.setattr(m,"audit",lambda *a:unittest.TestCase().fail("no consent"))
    with unittest.TestCase().assertRaises(SystemExit):m.main()


def test_score_winner_and_raw_best_of_conflicts():
    champion={"independent_direct_rates":True}
    r=fixture()
    assert m.historical_evidence(r,champion)[2]["sets_games_score_format"]
    r["winner_id"]="22"
    assert not m.historical_evidence(r,champion)[2]["sets_games_score_format"]
    r["winner_id"]="11";r["best_of"]=5
    _,meta,fam=m.historical_evidence(r,champion)
    assert meta["best_of"]=="invalid" and not fam["sets_games_score_format"]
    r["best_of"]=None
    assert m.historical_evidence(r,champion)[2]["sets_games_score_format"]
    r["stats_json"].update(p1_sets_won=3,p2_sets_won=3,total_sets=6)
    assert not m.historical_evidence(r,champion)[2]["sets_games_score_format"]


def test_reciprocal_rates_counts_and_denominators():
    champion={"independent_direct_rates":True}
    r=fixture();s=r["stats_json"]
    for k in m.DIRECT:
        stem=k.removesuffix("_won")
        s[stem+"_won_n"]=48 if "service" in k else 32
        s[stem+"_total_n"]=80
    assert m.historical_evidence(r,champion)[2]["direct_count_corroborated_serve_return_both"]
    s["p1_service_points_won_n"]=1
    cells,_,fam=m.historical_evidence(r,champion)
    assert cells["p1_service_points_won"]=="unknown" and not fam["direct_positive_weighted_serve_return_both"]
    assert not fam["direct_count_corroborated_serve_return_both"]
    r=fixture();s=r["stats_json"];s.update({k:.6 for k in m.DIRECT})
    cells,_,fam=m.historical_evidence(r,champion)
    assert all(cells[k]=="unknown" for k in m.DIRECT)
    assert not fam["direct_serve_return_both"] and not fam["direct_positive_weighted_serve_return_both"]
    r=fixture();r["stats_json"]["p1_service_points_total"]=81
    assert not m.historical_evidence(r,champion)[2]["direct_positive_weighted_serve_return_both"]
    # Both individually rounded rates can look valid, but exact counts cannot
    # jointly win more points than the common total.
    r=fixture();s=r["stats_json"]
    for k in m.DIRECT:
        stem=k.removesuffix("_won")
        s[stem+"_total_n"]=s[stem+"_total"]=200
        s[stem+"_won_n"]=121 if "service" in k else 80
    assert not m.historical_evidence(r,champion)[2]["direct_count_corroborated_serve_return_both"]
