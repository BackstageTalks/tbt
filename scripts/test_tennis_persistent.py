from tempfile import TemporaryDirectory
from pathlib import Path
from datetime import datetime
from tennis_persistent_worker import execute, TZ

now = lambda: datetime(2026,12,16,12,tzinfo=TZ)
plan = dict(provider="raptor",purpose="challenger_stats",batch="day1",
            remaining=10,reset="2027-01-01T00:00:00+01:00",queries=[{}],verified_gaps=[dict(id=1,cdb_id="fixture",unique=True,missing_fields=["aces"])])
calls = []
def fetch(route,path,p):
    calls.append(path)
    if path == "/matches":
        assert p["limit"] == 100
        if "cursor" in p:
            assert p["cursor"] == "second"
            return {"data":[]}
        return {"data":[dict(id=i,has_stats=True) for i in range(1,101)],
                "meta":{"next_cursor":"second"}}
    assert path == "/matches/1/stats"
    if len(calls)==2:
        raise TimeoutError
    return {"data":{"match_id":1}}

with TemporaryDirectory() as d:
    def run():
        return execute(Path(d),[plan],fetch,now)
    assert run()[1]["challenger_stats"]["failed"]==1
    assert run()[0]==1 and run()[0]==0
    assert calls==["/matches","/matches/1/stats","/matches"]

with TemporaryDirectory() as d:
    queries = [dict(plan,provider="abstract",purpose=t+"_history",queries=[{"player":"X"}],
                    remaining=2) for t in ("atp","wta")]
    def history(route,path,p):
        assert path=="matches" and p["limit"]==500
        return dict(matches=[{"match_id":i} for i in range(1,501)],next_offset=500)
    count,reports=execute(Path(d),queries,history,now)
    assert count==2 and sum(s["listed"] for s in reports.values())==1000
    assert execute(Path(d),queries,history,now)[0]==0
print("OFFLINE persistent restart, 100/500 pages and shared subscription OK")

from tennis_nightly import run as nightly, night
from datetime import timezone
import fcntl
import json

for month in (1,7):
    assert night(datetime(2026,month,16,2,30,tzinfo=TZ))
    assert not night(datetime(2026,month,16,4,tzinfo=TZ))
with TemporaryDirectory() as d:
    root = Path(d)
    current = lambda: datetime(2026,12,16,2,30,tzinfo=TZ)
    daily = dict(plan,yesterday=True)
    del daily["queries"]
    jobs = [daily,queries[0]]
    def simulate(root,provider,items,clock):
        if provider=="raptor":
            assert items[0]["queries"]==[{"from":"2026-12-15","to":"2026-12-15"}]
            raise TimeoutError
        return execute(root,items,history,clock)
    result = nightly(root,jobs,simulate,current)
    assert result["raptor"]["status"]=="failed"
    assert result["abstract"]["reservations"]==2
    assert json.loads((root/"nightly.json").read_text())==result
    assert nightly(root,jobs,simulate,now)["dispatch"]["status"]=="failed"
    with (root/"nightly.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        try:
            nightly(root,jobs,simulate,current)
        except BlockingIOError:
            pass
        else:
            raise AssertionError("parallel job accepted")
print("OFFLINE nightly lock, provider isolation, reporting, winter/summer window OK")

with TemporaryDirectory() as d:
    def repeated(route,path,p):
        return {"data":[{"id":123}],"meta":{"next_cursor":str(int(p.get("cursor",0))+1)}}
    count,stats=execute(Path(d),[plan],repeated,now)
    assert count==2 and stats["challenger_stats"]["repeated_pages"]==1
    assert execute(Path(d),[plan],repeated,now)[0]==0
print("OFFLINE repeating results with changing cursor stopped")

# Real UTC ticks across the spring gap and both occurrences in the autumn fold.
for date, ticks, expected in [
    ((2026,3,29), [(0,59),(1,0),(1,1),(1,50)], ["failed","ok","idle","failed"]),
    ((2026,10,25), [(0,30),(1,30)], ["ok","idle"]),
]:
    with TemporaryDirectory() as directory:
        calls = []
        def worker(*args):
            calls.append(1)
            return 1, {}
        for tick, status in zip(ticks, expected):
            instant = datetime(*date,*tick,tzinfo=timezone.utc)
            report = nightly(Path(directory),[daily],worker,lambda:instant)
            assert report.get("dispatch", report.get("raptor"))["status"] == status
        assert len(calls)==1

with TemporaryDirectory() as directory:
    def forbidden(*args):
        raise AssertionError("zero budget reached transport")
    count, _ = execute(Path(directory), [dict(plan,remaining=0)], forbidden, now)
    assert count==0
assert not night(datetime(2026,12,16,23,59,tzinfo=TZ))
assert not night(datetime(2026,12,17,0,0,tzinfo=TZ))

# Exercise two full pages per scoped history account and verify stored payloads.
import sqlite3
for provider, purpose, size in (("raptor","challenger_stats",100), ("abstract","wta_history",500)):
    with TemporaryDirectory() as d:
        item = dict(plan, provider=provider, purpose=purpose, daily_cap=350,
                    subscription_limit=1000, as_of=now().date().isoformat(),
                    queries=[{} if provider=="raptor" else {"player":"X"}], verified_gaps=[])
        def bulk(route, path, p):
            assert p["limit"] == size
            if provider == "raptor":
                start = int(p.get("cursor", 0))
                return dict(data=[{"id":i+1} for i in range(start,start+size)],
                            meta={"next_cursor":str(size) if not start else None})
            start = p.get("offset",0)
            return dict(matches=[{"match_id":i+1} for i in range(start,start+size)],
                        next_offset=size if not start else None)
        assert execute(Path(d),[item],bulk,now,scoped=True)[0] == 2
        db = sqlite3.connect(Path(d)/(purpose+".db"))
        try:
            pages = [json.loads(row[0]) for row in db.execute("SELECT payload FROM pages")]
            ids = {r.get("id",r.get("match_id")) for page in pages
                   for r in page.get("data",page.get("matches"))}
            assert ids == set(range(1,2*size+1))
        finally:
            db.close()
        assert execute(Path(d),[item],bulk,now,scoped=True)[0] == 0
