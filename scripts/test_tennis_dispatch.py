"""Production entry with fake transport, no credentials or CDB."""
from datetime import datetime
import os
from pathlib import Path
import tempfile
from unittest.mock import patch
from tennis_nightly import run, TZ
from tennis_persistent_worker import execute
import sqlite3
from contextlib import closing

with tempfile.TemporaryDirectory() as tmp, patch("socket.socket.connect", side_effect=AssertionError) as net:
    root = Path(tmp)
    now = datetime(2026,12,17,2,30,tzinfo=TZ)
    def item(purpose, cap=1):
        return dict(provider="abstract",purpose=purpose,queries=[dict(player="X")],
                    daily_cap=cap,remaining=9,subscription_limit=9,batch="stable",
                    as_of=now.date().isoformat(),reset="2027-01-01T00:00:00Z")
    calls = []
    def fetch(route,path,params):
        with closing(sqlite3.connect(root/"quota.db")) as db:
            assert db.execute("select sum(n) from attempts").fetchone()[0] == len(calls)+1
        calls.append((route[1],params.get("offset",0)))
        if path=="elo":
            raise RuntimeError("429")
        assert params["limit"]==500
        return dict(matches=[dict(match_id=1)],next_offset=500) if "offset" not in params else dict(matches=[])
    def worker(root,provider,items,clock):
        return execute(root,items,fetch,clock,scoped=True)
    def tick():
        return run(root,[item("surface_elo"),item("wta_history",0),item("atp_history")],worker,lambda:now)
    assert tick()["abstract"]["status"]=="failed"
    assert tick()["dispatch"]["reason"]=="already_claimed"
    now=now.replace(day=18)
    assert tick()["abstract"]["stats"]["surface_elo"]["ambiguous"]==1
    assert calls==[("atp_history",0),("surface_elo",0),("atp_history",500)]
    net.assert_not_called()
    assert not list(root.glob("*cdb*"))
print("Offline dispatch, replay, quota, 429, resume, no network OK")

# Exercise the real key selector and direct adapter with a fake network boundary.
import sys
import types
import json
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,ASH="fixture-a",ASH_B="fixture-b",RUNNER_TEMP=tmp,BLINQ_QUOTA_SAMPLE="1"), \
        patch.dict(sys.modules,apish_reference_snapshot=types.SimpleNamespace()), \
        patch("tennis_nightly.time.sleep"), patch("socket.socket.connect",side_effect=AssertionError) as net:
    observed = []
    def direct(key,path,params,*,on_response):
        on_response(types.SimpleNamespace(status=200,headers={
            "x-ratelimit-requests-limit":"1000",
            "x-ratelimit-requests-remaining":"998" if params["tour"]=="atp" else "997"}))
        observed.append((key,params["tour"]))
        return {"matches":[]}
    sys.modules["apish_reference_snapshot"].fetch = direct
    plan = [item("wta_history"),item("atp_history")]
    report = run(Path(tmp),plan,clock=lambda:now)
    assert report["abstract"]["outcome"]=="no_new_data"
    for pool,left in (("ash",998),("ashB",997)):
        raw = (Path(tmp)/f"quota-{pool}.json").read_text()
        assert json.loads(raw)["left"] == left and "fixture" not in raw
    assert observed == [("fixture-a","atp"),("fixture-b","wta")]
    net.assert_not_called()
