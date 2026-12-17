import os
import tempfile
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from tennis_bulk_queue import history, raptor
from tennis_reservations import run_job
from tennis_purpose_plan import ROUTES

now = datetime(2026,12,16,12,tzinfo=timezone.utc)
def test_worker():
    with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {k:"fake" for k in ROUTES.values()}):
        def run(pending, extra=()):
            return run_job(root+"/quota.db", pending, lambda:{k:(1000,0,now+timedelta(days=5)) for k in pending},
                           clock=lambda:now,extra_for=extra)
        def queue():
            return {k:[lambda key: True]*500 for k in ROUTES}
        assert run(queue()) == 700
        assert run(queue()) == 0
        assert run(queue(),ROUTES_PROVIDERS) == 0
        assert run(queue(),ROUTES_PROVIDERS) == 0

def test_bulk():
    calls, saved = [], []
    def fetch(key, path, p):
        calls.append(p)
        return {"matches":[{"match_id":n} for n in range(1,501)],"next_offset":500}
    for req in history("Player","wta",fetch,saved.append,lambda:True):
        assert req("fake") == (len(calls)==1)
    assert len(saved)==500 and [x["offset"] for x in calls]==[0,500]
    assert all(x["limit"]==500 and x["career"]=="true" for x in calls)
    def get(key,path,p):
        if path=="/matches":
            assert p["limit"]==100
            return {"data":[{"id":i,"has_stats":i!=1} for i in [1,2,3,3]]}
        assert path=="/matches/3/stats"
        return {"data":{"match_id":3}}
    out=[]
    for req in raptor({},get,lambda row:row["id"]!=2,lambda row,s:out.append(row["id"]),lambda:True):
        assert req("fake")
    assert out==[3]


def test_scoped_month():
    from tennis_reservations import Ledger
    with tempfile.TemporaryDirectory() as root:
        today = now
        reset = now + timedelta(days=30)
        for day in (19, 20):
            today = now + timedelta(days=day)
            ledger = Ledger(root+"/quota.db", lambda: today)
            try:
                if day == 19:
                    ledger.db.executemany("INSERT INTO attempts VALUES(?,?,?,?,?)", [
                        (k[0], name, now.date().isoformat(), int(reset.timestamp()), 950)
                        for k, name in ROUTES.items()])
                _, reserve = ledger.reservation(lambda: {k:(2000,0,reset) for k in ROUTES}, scoped=True)
                for k in ROUTES:
                    for _ in range(50 if day < 20 else 0):
                        assert reserve(k, reset, today.date(), 500)
                    assert not reserve(k, reset, today.date(), 500)
                totals = ledger.db.execute("SELECT provider,SUM(n) FROM attempts WHERE day=? GROUP BY provider",
                                           (today.date().isoformat(),)).fetchall()
                assert dict(totals) == ({"raptor":350, "abstract":350} if day < 20 else {})
            finally:
                ledger.close()

ROUTES_PROVIDERS = {"raptor","abstract"}
if __name__=="__main__":
    test_worker()
    test_scoped_month()
    test_bulk()
    print("OFFLINE durable restart, limits, paging and gap filtering passed")
