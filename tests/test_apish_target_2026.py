import copy
import datetime as dt
import httpx
import pytest
import tennis_collect as tc
from apish_free_proof import validate, account_proof, ProofError, FreeMetered, ReceiptError, utc_reset
from test_tennis_jobs import fake_state, NOW
from test_apish_priority import eligible
from test_apish_manual_workflow import shell_step
import os, subprocess


def payload():
    return {"success":True,"account":{"status":"active","unlimited":False},
            "credits":{"total":40,"free":40,"plan":0,"payg":0,"free_resets_at":"2027-01-01T00:00:00Z"},
            "plan":None,"spend":{"today":0,"this_month":960,"daily_limit":30,"monthly_limit":1000,"period":"UTC"}}


def test_proof_valid_and_zero_meter():
    report=validate(payload(), NOW.astimezone(dt.timezone.utc))
    assert report == {"free_credits":40,"monthly_headroom":40,"daily_headroom":30,"free_room":30}
    calls=[]
    def get(url,**kwargs):
        calls.append((url,kwargs["follow_redirects"]))
        return httpx.Response(200,json=payload(),headers={"x-credits-used":"0"})
    assert account_proof("synthetic",NOW,get=get)==report
    assert calls==[("https://api.api.sh/v1/account",False)]


@pytest.mark.parametrize("mutate",[
    lambda p:p["credits"].update(plan=1),lambda p:p["credits"].update(payg=1),
    lambda p:p["credits"].update(total=41),lambda p:p["credits"].update(free=True),
    lambda p:p["credits"].update(free_resets_at="2026-12-01T00:00:00Z"),
    lambda p:p["spend"].update(monthly_limit=None),lambda p:p["spend"].update(monthly_limit=1001),
    lambda p:p["account"].update(unlimited=True),lambda p:p.update(plan={}),
    lambda p:p["spend"].update(period="local"),lambda p:p["spend"].pop("daily_limit"),
])
def test_bad_proof(mutate):
    d=payload();mutate(d)
    with pytest.raises(ProofError): validate(d,NOW.astimezone(dt.timezone.utc))


@pytest.mark.parametrize("status", [301,401,402,403,429,503])
def test_proof_denied(status):
    with pytest.raises(ProofError):
        account_proof("synthetic",NOW,get=lambda *a,**k:httpx.Response(status))


def test_metered_receipt_and_stop():
    response=lambda *a: httpx.Response(200,json={"credits_used":1,"matches":[]},
                                          headers={"x-credits-used":"1","x-credits-remaining":"39"})
    meter=FreeMetered(40,utc_reset(NOW.astimezone(dt.timezone.utc)),response,lambda:NOW)
    assert meter("main","matches",{})[1]=="ok"
    with pytest.raises(ReceiptError):meter("main","matches",{})


def scoped_rows():
    new=eligible("new",p1=("2026a","Fresh Player"),p2=("2026b","Other Player"),winner="2026a")
    new["day"]=dt.date(2026,11,1)
    old=eligible("old",p1=("old1","Old Player"),p2=("old2","Past Player"),winner="old1")
    old["day"]=dt.date(2025,2,1)
    return [old,new]


def test_scope_is_pure_and_not_old_or_itf():
    state,files=fake_state("nightly")
    rows=scoped_rows()+[eligible("itf",level="ITF-M")]
    out=tc.scope_summary(state,rows,"ash:main",2026,30)
    assert out["eligible_matches"]==1 and out["eligible_players"]==2
    assert out["initial_planned_requests"]==1 and out["local_cap"]==30
    assert state.data=={} and files=={}


def test_scope_shared_seen_and_cutoff():
    state,_=fake_state("nightly");rows=scoped_rows()
    state.data={"seen":{"ash:main":{"history/atp/2026a/0":"?"}},
                "ash_next":{"main":{"2026b":["Other Player",500]}},
                "ash_page_yield":{"main":{"2026b":{"offset":500,"through":"2025-12-01","zeros":0}}}}
    original=copy.deepcopy(state.data)
    assert tc.scope_summary(state,rows,"ash:main",2026,30)["local_cap"]==0
    assert state.data==original


def test_free_proof_before_reservation_and_target_only(monkeypatch):
    state,files=fake_state("nightly");rows=scoped_rows();calls=[]
    monkeypatch.setenv("ASH","synthetic")
    def proof(key,now):
        assert not state.data and not files
        return {"free_room":1,"free_credits":1}
    def transport(slot,path,params):
        calls.append((slot,path,params["player"],params.get("year")))
        return httpx.Response(200,json={"credits_used":1,"player":{"name":params["player"]},"matches":[]},
                              headers={"x-credits-used":"1","x-credits-remaining":"0"})
    report=tc.run(state,rows,[],clock=lambda:NOW,manual="ash:main",max_requests=1,
                  target_year=2026,free_only_confirmed=True,proof=proof,transport=transport,pause=0)
    assert report["accounts"]["ash:main"]["calls"]==1
    assert calls==[("main","matches","Fresh Player",None)]
    assert state.data["seen"]["ash:main"]=={"history/atp/2026a/0":NOW.date().isoformat()}


def test_insufficient_credit_no_claim(monkeypatch):
    state,files=fake_state("nightly"); monkeypatch.setenv("ASH","synthetic")
    with pytest.raises(ProofError):
        tc.run(state,scoped_rows(),[],clock=lambda:NOW,manual="ash:main",max_requests=2,
               target_year=2026,free_only_confirmed=True,proof=lambda *a:{"free_room":1})
    assert not files and not state.data


def test_invalid_receipt_stops_and_keeps_unknown(monkeypatch):
    state,files=fake_state("nightly");monkeypatch.setenv("ASH","synthetic")
    report=tc.run(state,scoped_rows(),[],clock=lambda:NOW,manual="ash:main",max_requests=2,
                target_year=2026,free_only_confirmed=True,proof=lambda *a:{"free_room":2,"free_credits":2},
                transport=lambda *a:httpx.Response(200,json={"credits_used":1}),pause=0)
    assert report["status"]=="failed" and report["accounts"]["ash:main"]["calls"]==1
    assert state.data["seen"]["ash:main"]["history/atp/2026a/0"]=="?"


@pytest.mark.parametrize("account,year,check,proof,confirmation,valid",[
    ("ash:main","2026","true","false","false",True),
    ("ash:B","2026","false","true","false",True),
    ("ash:B","2026","false","false","true",True),
    ("ash:B","2026","false","false","false",False),
    ("ash:BT","2026","true","false","false",False),
    ("ash:main","2025","true","false","false",False),
    ("ash:main","all","false","true","false",False),
])
def test_workflow_target_validation(account,year,check,proof,confirmation,valid):
    result=subprocess.run(["bash","-c",shell_step("Validate manual inputs")],
         env={**os.environ,"ACCOUNT":account,"MAX_REQUESTS":"2","TARGET_YEAR":year,
              "CHECK_ONLY":check,"QUOTA_PROOF":proof,"FREE_ONLY_CONFIRMED":confirmation})
    assert (result.returncode==0)==valid


def test_target_scope_rejects_unknown_continuation_and_no_claim(monkeypatch):
    state,files=fake_state("nightly"); rows=scoped_rows()
    state.data={"ash_next":{"main":{"2026a":["Fresh Player",500],"2026b":["Other Player",500]}}}
    original=copy.deepcopy(state.data)
    monkeypatch.setenv("ASH","synthetic")
    out=tc.run(state,rows,[],clock=lambda:NOW,manual="ash:main",max_requests=1,target_year=2026,
               free_only_confirmed=True,proof=lambda *a:pytest.fail("proof reached"))
    assert out["status"]=="no_target_work" and state.data==original and not files


def test_target_archive_postpair_rejects_boundary_ambiguity(tmp_path,monkeypatch):
    import json
    import pyarrow as pa
    import pyarrow.parquet as pq
    import apish_cdb_batch as batch
    import apish_cdb_pilot as pilot
    from test_apish_cdb_batch import pages
    from test_apish_cdb_pilot import src
    current=eligible("new");current["day"]=dt.date(2026,1,1)
    old=eligible("old");old["day"]=dt.date(2025,12,30)
    for yr,row in ((2025,old),(2026,current)):
        pq.write_table(pa.Table.from_pylist([{"match_id":row["id"],"stats_json":json.dumps(row["st"])}]),
                       tmp_path/f"history-{yr}.parquet")
    seen=[]
    def load(history,since):
        seen.append(since)
        return [old,current]
    monkeypatch.setattr(pilot,"load",load)
    source=pages(src(date="2025-12-30"))
    staged,report=batch.build(source,tmp_path,target_year=2026)
    assert seen==[2015] and not staged["rows"]
    monkeypatch.setattr(pilot,"load",lambda *a:[current,dict(old,day=dt.date(2025,1,1))])
    staged,_=batch.build(source,tmp_path,target_year=2026)
    assert set(staged["year_digests"])=={"2026"} and [x["match_id"] for x in staged["rows"]]==["new"]


def test_check_cli_no_provider_or_ledger_write(monkeypatch,capsys):
    import sys,json,apish_cdb_pilot
    state,files=fake_state("nightly"); monkeypatch.setenv("ASH","synthetic")
    monkeypatch.setattr(tc,"State",lambda *_:state)
    monkeypatch.setattr(apish_cdb_pilot,"load",lambda *a,**k:scoped_rows())
    monkeypatch.setattr(tc,"account_proof",lambda *a:pytest.fail("provider reached"))
    monkeypatch.setattr(sys,"argv",["tennis_collect.py","--manual","ash:main","--target-year","2026","--check","--max-requests","2"])
    tc.main()
    o=json.loads(capsys.readouterr().out)
    assert o["provider_calls"]==0 and o["local_cap"]==2 and o["eligible_matches"]==1
    assert not files and not state.data
