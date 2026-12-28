from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import pytest
from tbt.services import closing_receipt_projection as p

NOW=datetime(2025,12,24,16,tzinfo=timezone.utc)
START=NOW-timedelta(hours=2)
ISSUE=START-timedelta(hours=3)

def fixture():
    x={"publication_key":"private-synthetic-key","selection_id":"one","market":"match_winner",
       "section":"prime","publication_status":"published","odds":2.,"odds_source":"propline",
       "odds_bookmaker":"pinnacle","odds_provider_event_id":"source-event","issued_at":ISSUE.isoformat(),
       "betting_day":p.betting_day(ISSUE),"issued_snapshot":{"market_captured_at":(ISSUE-timedelta(minutes=1)).isoformat()}}
    x["issued_snapshot"].update(event_id="native-event",selection_id="one",market="match_winner",section="prime",odds=2.,
                              betting={"odds_source":"propline","odds_bookmaker":"pinnacle","odds_provider_event_id":"source-event"})
    r={"event_id":"native-event","player1":{"id":"one","name":"Secret A"},"player2":{"id":"two","name":"Secret B"},
       "scheduled_at":START.isoformat(),"market_publications":[x]}
    q={"publication_hash":hashlib.sha256(x["publication_key"].encode()).hexdigest(),
       "provider":"propline","selection_id":"one","market":"match_winner","section":"prime",
       "issued_at":x["issued_at"],"scheduled_at":r["scheduled_at"],"issued_odds":2.,"closing_odds":1.8,
       "received_at":(START-timedelta(minutes=30)).isoformat(),"actual_started_at":START.isoformat(),
       "observed_at":NOW.isoformat(),"clock_basis":"strict_actual","contract_scope":"same_book_contract",
       "closing_quality":"closing","lead_minutes":-120,"clv_pct":100*(2/1.8-1),
       "movement_pp":2.5,"movement_at":(START-timedelta(minutes=20)).isoformat(),"movement_basis":"pinnacle",
       "private_ignored":"do not emit"}
    return r,x,q

def index(r,x,q):
    m=p.metrics(r,x,q,NOW);assert m
    raw=json.dumps({"schema":1,"records":[{"binding":p.binding(r,x),"actual_started_at":q["actual_started_at"],
                                   "observed_at":q["observed_at"],"metrics":m}]}).encode()
    return p.ProjectionIndex(raw,expected_sha256=hashlib.sha256(raw).hexdigest())

def run(rows,load,**changes):
    args=dict(enabled="true",authenticated=True,email_verified=True,suspended=False,
              detail_access={"allowed":True,"sections":{"history":True}},results_allowed=True,
              window_start=START-timedelta(days=1),window_end=NOW+timedelta(days=1),now=NOW,
              load_private_index=load)
    return p.attach_authorized_results(rows,**{**args,**changes})

def test_exact_authorized_projection():
    r,x,q=fixture(); rows=[r]; before=deepcopy(rows)
    out=run(rows,lambda:index(r,x,q))
    projected=out[0]["market_publications"][0]["tennis_receipt"]
    assert projected["strict_true_clv"] is True and projected["clv_pct"]==pytest.approx(100*(2/1.8-1))
    assert projected["movement_pp"]==2.5 and set(projected)<=p.FIELDS
    assert "private" not in json.dumps(projected) and "pinnacle" in projected["movement_basis"]
    assert rows==before

@pytest.mark.parametrize("flag",["","false","TRUE"," true","true "])
def test_disabled_identity_and_no_read(flag):
    r,*_=fixture();rows=[r]
    assert run(rows,lambda:pytest.fail("read attempted"),enabled=flag) is rows

@pytest.mark.parametrize("changes",[
    {"authenticated":False},{"email_verified":False},{"suspended":True},{"results_allowed":False},
    {"detail_access":{"allowed":False,"sections":{"history":True}}},
    {"detail_access":{"allowed":True,"sections":{"history":False}}},
    {"window_start":NOW},{"window_end":START},{"now":START-timedelta(seconds=1)}])
def test_unauthorized_window_never_reads(changes):
    r,x,_=fixture();x["tennis_receipt"]={"forged":True}
    out=run([r],lambda:pytest.fail("read attempted"),**changes)
    assert "tennis_receipt" not in out[0]["market_publications"][0]

@pytest.mark.parametrize("change",[
    {"clock_basis":"scheduled"},{"clock_basis":"actual_observation"},{"contract_scope":"same_provider_unknown_book"},
    {"clv_pct":99},{"selection_id":"two"},{"issued_odds":2.1},{"provider":"pulse_sk"},
    {"received_at":(START-timedelta(minutes=61)).isoformat()},
    {"received_at":START.isoformat()},{"actual_started_at":None},{"observed_at":(NOW+timedelta(seconds=1)).isoformat()},
    {"publication_hash":"0"*64},{"closing_odds":False},{"lead_minutes":0}])
def test_reject_proxy_or_bad_contract(change):
    r,x,q=fixture();assert p.metrics(r,x,{**q,**change},NOW) is None

def test_mutated_publication_after_receipt_never_attaches():
    r,x,q=fixture();i=index(r,x,q)
    for k,v in (("odds",2.01),("selection_id","two"),("odds_bookmaker","other"),
                ("odds_provider_event_id","different"),("publication_key","other"),
                ("issued_at",(ISSUE+timedelta(minutes=1)).isoformat())):
        bad=deepcopy(r);bad["market_publications"][0][k]=v
        assert "tennis_receipt" not in run([bad],lambda:i)[0]["market_publications"][0]
    bad=deepcopy(r);bad["market_publications"][0]["issued_snapshot"]["market_captured_at"]=ISSUE.isoformat()
    assert "tennis_receipt" not in run([bad],lambda:i)[0]["market_publications"][0]

def test_duplicate_issued_claim_and_bad_pins_fail_closed():
    r,x,q=fixture();i=index(r,x,q);bad=deepcopy(r);bad["market_publications"][0]["selection_id"]="two"
    out=run([r,bad],lambda:pytest.fail("read attempted"))
    assert not any("tennis_receipt" in a["market_publications"][0] for a in out)
    with pytest.raises(ValueError):p.ProjectionIndex(b'{"schema":1,"records":[]}',expected_sha256="0"*64)
    assert "tennis_receipt" not in run([r],lambda:(_ for _ in ()).throw(ValueError("unavailable")))[0]["market_publications"][0]

def test_invalid_movement_not_mistaken_for_clv():
    r,x,q=fixture()
    out=p.metrics(r,x,{**q,"movement_at":START.isoformat()},NOW)
    assert out["strict_true_clv"] is True and "movement_pp" not in out

def test_incomplete_duplicate_claim_veto_and_top_level_untrusted_field():
    r,x,q=fixture(); incomplete=deepcopy(r)
    incomplete["market_publications"][0].pop("selection_id")
    incomplete["tennis_receipt"]={"forged":True}
    out=run([r,incomplete],lambda:pytest.fail("read attempted"))
    assert not any("tennis_receipt" in a["market_publications"][0] or "tennis_receipt" in a for a in out)

def test_no_pin_no_storage_constructor(monkeypatch):
    from tbt.services import media_storage
    monkeypatch.setattr(media_storage,"_connection_string",lambda:pytest.fail("storage read"))
    for env in ({}, {"BLINQ_CLOSING_RECEIPT_PROJECTION_ENABLED":"true"},
                {"BLINQ_CLOSING_RECEIPT_PROJECTION_ENABLED":"TRUE","BLINQ_CLOSING_RECEIPT_PROJECTION_SHA256":"a"*64}):
        assert p.load_configured_projection(env=env) is None

def test_loader_fixed_private_blob_digest(monkeypatch):
    from tbt.services import media_storage
    raw=b'{"schema":1,"records":[]}'
    pin=hashlib.sha256(raw).hexdigest()
    env={"BLINQ_CLOSING_RECEIPT_PROJECTION_ENABLED":"true","BLINQ_CLOSING_RECEIPT_PROJECTION_SHA256":pin}
    monkeypatch.setattr(media_storage,"_connection_string",lambda:"synthetic")
    calls=[]
    class Service:
        def __enter__(self):return self
        def __exit__(self,*_):return None
        def get_container_client(self,_):return self
        def get_container_properties(self,**_):return {"public_access":None}
        def get_blob_client(self,name):calls.append(name);return self
        def download_blob(self,**kw):
            assert kw["length"]==p.MAX_BYTES+1 and kw["max_concurrency"]==1
            return self
        def readall(self):return raw
    assert isinstance(p.load_configured_projection(env=env,service_factory=lambda *a,**k:Service()),p.ProjectionIndex)
    assert calls==["private/closing-receipt-projection/v1/"+pin+".json"]
    class Public(Service):
        def get_container_properties(self,**_):return {"public_access":"blob"}
        def get_blob_client(self,_):pytest.fail("public container read")
    assert p.load_configured_projection(env=env,service_factory=lambda *a,**k:Public()) is None

def test_exact_results_page_body_paginates_before_projection(monkeypatch):
    # Execute exact endpoint body with the existing already-authorized payload
    # injection, rather than a parallel implementation or service calls.
    import ast, os
    from pathlib import Path
    from types import SimpleNamespace
    source=ast.parse((Path(__file__).resolve().parents[1]/"api/function_app.py").read_text())
    defs=[node for node in source.body if isinstance(node,ast.FunctionDef)
          and node.name in ("results_page","_results_page_row")]
    for node in defs: node.decorator_list=[]
    grants={"allowed":True,"sections":{"history":True}}
    row,x,q=fixture(); i=index(row,x,q); calls=[]
    data={"results":[row],"entitlements":{"results":True},"_closing_receipt_detail_grant":grants}
    env=dict(os=os,datetime=datetime,timedelta=timedelta,timezone=timezone,ZoneInfo=p.ZONE.__class__,
             RESULTS_PAGE_MAX=2000,RESULTS_WINDOWS=("",*map(str,range(1,31))),_RESULTS_ROW_EVIDENCE=("prepared_publication",),
             _RESULTS_PUBLICATION_EVIDENCE=("prepared_snapshot",),
             _authorized_results_payload=lambda _:data,
             _authorized_results_revision=lambda _:"base-revision",response=lambda data,status=200:data)
    exec(compile(ast.Module(body=defs,type_ignores=[]),"<results-page>", "exec"),env)
    monkeypatch.setattr(p,"load_configured_projection",lambda: (calls.append(True) or i))
    monkeypatch.setenv("BLINQ_CLOSING_RECEIPT_PROJECTION_ENABLED","true")
    endpoint=env["results_page"]
    resp=endpoint(SimpleNamespace(params={}))
    assert resp["results"][0]["market_publications"][0]["tennis_receipt"]["strict_true_clv"] is True
    assert calls==[True] and resp["snapshot"]=="base-revision" and "_closing_receipt_detail_grant" not in resp
    assert endpoint(SimpleNamespace(params={"page":"1","limit":"1"}))["results"]==[] and calls==[True]
    monkeypatch.setenv("BLINQ_CLOSING_RECEIPT_PROJECTION_ENABLED","false")
    assert endpoint(SimpleNamespace(params={}))["results"]==[env["_results_page_row"](row)] and calls==[True]

def test_frozen_bookmaker_not_mutable_ledger_alias():
    r,x,q=fixture();x["odds_bookmaker"]="other"
    assert p.metrics(r,x,q,NOW) is None
    r,x,q=fixture();x["issued_snapshot"]["two_way_match_winner"]={"odds_bookmaker":"other"}
    assert p.binding(r,x) is None
