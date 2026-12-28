from datetime import datetime, timedelta, timezone
from copy import deepcopy
import gzip
import json
import pytest
import closing_receipts as cr
from closing_archives import prop_frames
from closing_observations import Evidence,movement
from test_closing_receipts import fixture, START

def seen(minutes):
    return START-timedelta(minutes=minutes)

def qrow(price, at, side="A"):
    return ["p","pinnacle","h2h",side,None,price,at.isoformat()]

def board():
    return dict(schema=1,events={"p":{"home_team":"A","away_team":"B","commence_time":START.isoformat()}},
                snapshots=[dict(ok=True,at=seen(m).isoformat(),requested_at=(seen(m)-timedelta(seconds=1)).isoformat()) for m in (30,25,20)],
                base=[qrow(2.,seen(30)),qrow(2.,seen(30),"B")],
                changes=[qrow(1.8,seen(25)),qrow(None,seen(20))])

def test_reconstruct_and_withdraw():
    frames=list(prop_frames(board(),{"p"},seen(31),seen(19)))
    assert [len(rows) for _,rows in frames]==[2,2,1]
    assert [r["odds"] for r in frames[1][1] if r["selection"]=="A"]==[1.8]
    assert all(r["selection"]!="A" for r in frames[-1][1])

def test_unwitnessed_delta_rejected():
    b=board(); b["changes"][0][6]=seen(24).isoformat()
    with pytest.raises(ValueError,match="Unwitnessed"):
        list(prop_frames(b,{"p"},seen(31),seen(19)))

def test_failed_tick_never_confirms():
    b=board(); b["snapshots"].append(dict(ok=False,at=seen(15).isoformat(),requested_at=seen(16).isoformat()))
    assert len(list(prop_frames(b,{"p"},seen(31),seen(10))))==3

def pair(at, a=1.8,b=2.2,provider="rapidapi"):
    r,q=fixture();q["captured_at"]=at.isoformat();q["odds"]=a;q["archive_source"]="board"
    return [q,{**q,"selection_id":"b","odds":b}]

class Source:
    pulse_observed={}
    def actual(self,now): return {}
    def legacy(self,first,last): yield from pair(seen(7))
    def pulse(self,*_): return []
    def hourly(self,*_): return []

def evidence(source=None):
    return Evidence(source or Source(),START-timedelta(hours=2),START,START+timedelta(hours=2),{START})

def test_exact_contract_schedule_proxy_never_strict():
    r,_=fixture();x=r["market_publications"][0]
    out=evidence().quote("hash",r,x,START+timedelta(hours=2),-120)
    assert out["closing_odds"]==1.8 and out["scheduled_proxy_clv_pct"]==pytest.approx(100*(2/1.8-1))
    assert out["clv_pct"] is None and out["actual_observation_clv_pct"] is None
    assert evidence().quote("hash",r,x,START,10)["closing_odds"] is None
    wrong=deepcopy(r);wrong["market_publications"][0]["provider_id"]=2
    assert evidence().quote("hash",wrong,wrong["market_publications"][0],START+timedelta(hours=2),-120)["closing_odds"] is None

def test_old_quote_only_last_known():
    class Old(Source):
        def legacy(self,*_): yield from pair(seen(61))
    r,_=fixture(); out=evidence(Old()).quote("hash",r,r["market_publications"][0],START+timedelta(hours=2),-120)
    assert out["last_known_odds"]==1.8 and out["closing_odds"] is None
    assert out["clv_pct"] is None and out["scheduled_proxy_clv_pct"] is None

def test_independent_movement_pinnacle_other_common():
    def obs(a,b,t):return dict(selected=a,other=b,captured_at=t.isoformat(),completed_at=t.isoformat())
    books={"pinnacle":{"first":obs(2,2,seen(20)),"last":obs(1.5,2.5,seen(10))},
           "book":{"first":obs(2,2,seen(20)),"last":obs(2.5,1.5,seen(10))}}
    assert movement(books,START)["movement_pp"]==pytest.approx(12.5)
    assert movement(books,START)["movement_basis"]=="pinnacle"
    books["book2"]=books.pop("pinnacle")
    assert movement(books,START)["movement_pp"]==pytest.approx(0)
    assert movement(books,START)["movement_basis"]=="common_median"

def test_late_final_opt_in_and_default_plan():
    r,_=fixture()
    assert not cr.plan([r],START+timedelta(hours=2))
    assert (START+timedelta(hours=2),-120) in cr.plan([r],START+timedelta(hours=2),extended=True)

def test_disabled_extended_not_even_private_read(monkeypatch):
    import actual_start_archive
    for flag in ("","false","TRUE"," true"):
        monkeypatch.setenv("BLINQ_CLOSING_ARCHIVE_V2_ENABLED",flag)
        monkeypatch.setattr(actual_start_archive,"verify_private_destination",lambda:pytest.fail("unexpected read"))
        cr.capture_extended(START+timedelta(hours=2),{},{})

def test_extended_create_only_separate_schema(monkeypatch):
    import actual_start_archive,closing_archives,closing_observations,odds_snapshot
    r,_=fixture();x=r["market_publications"][0]
    monkeypatch.setenv("BLINQ_CLOSING_ARCHIVE_V2_ENABLED","true")
    monkeypatch.setattr(actual_start_archive,"verify_private_destination",lambda:True)
    monkeypatch.setattr(odds_snapshot,"remote_sha",lambda *_:type("R",(),{"returncode":1}))
    monkeypatch.setattr(closing_archives,"Archives",lambda *_:type("Source",(),{"sha":"a"*40})())
    monkeypatch.setattr(closing_observations,"Evidence",lambda *_:type("E",(),{"quote":lambda *_:dict(closing_odds=1.8,clv_pct=None,movement_pp=None)})())
    paths=[]
    def put(repo,path,raw):
        assert repo=="BackstageTalks/tbt-data" and "/clv/extended/v1/" in path
        assert json.loads(gzip.decompress(raw))["schema"]==4
        paths.append(path);return True
    monkeypatch.setattr(odds_snapshot,"put_new",put)
    cr.capture_extended(START+timedelta(hours=2),{"hash":(r,x)}, {})
    assert len(paths)==1

def test_actual_clock_cannot_supply_missing_bookmaker(monkeypatch):
    import closing_observations as co
    r,_=fixture();x=r["market_publications"][0]
    monkeypatch.setattr(co,"frozen_snapshot",lambda *_:dict(scheduled_at=START.isoformat(),odds=2.))
    monkeypatch.setattr(co,"verified_actual",lambda *_:START)
    out=evidence().quote("hash",r,x,START+timedelta(hours=2),-120)
    assert out["closing_odds"]==1.8 and out["contract_scope"]=="same_provider_unknown_book"
    assert out["clv_pct"] is None and out["actual_observation_clv_pct"] is None
