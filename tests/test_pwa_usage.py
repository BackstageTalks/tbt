from datetime import datetime, timedelta, timezone
from uuid import uuid4
import json
import pytest
from tbt.services import pwa_usage as p
from tbt.services.admin_storage import AdminStorageUnavailable, _VersionedStorageEntity, _StorageWriteConflict

NOW = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)

class Table:
    def __init__(self):
        self.rows = {}
        self.writes = 0
        self.race = False
    def get_entity(self, *, partition_key, row_key):
        row, ver = self.rows[row_key]
        return _VersionedStorageEntity(dict(row), ver)
    def create_entity(self, row):
        key = row["RowKey"]
        if key in self.rows: raise _StorageWriteConflict()
        self.rows[key] = (dict(row), 1)
        self.writes += 1
    def update_entity(self, row, *, mode, etag, match_condition):
        key = row["RowKey"]
        old, ver = self.rows[key]
        if ver != etag: raise _StorageWriteConflict()
        self.rows[key] = ({**old, **row}, ver+1)
        self.writes += 1
    def query_entities(self, **kw):
        assert kw["query_filter"] == "PartitionKey eq 'pwa-v1'"
        return [dict(row) for row, _ in self.rows.values()]
    def delete_entity(self, *, partition_key, row_key, etag, match_condition):
        row, ver = self.rows[row_key]
        if self.race:
            self.rows[row_key] = ({**row, "last_seen": NOW.isoformat()}, ver+1)
            raise _StorageWriteConflict()
        if ver != etag: raise _StorageWriteConflict()
        del self.rows[row_key]

def payload(platform="android"):
    return {"instance":str(uuid4()), "platform":platform, "consent":True}

@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("BLINQ_PWA_STATS_ENABLED","true")
    return Table()

def test_off_never_reads_or_writes(monkeypatch):
    monkeypatch.delenv("BLINQ_PWA_STATS_ENABLED",raising=False)
    monkeypatch.setattr(p,"_table",lambda *_: pytest.fail("disabled accessed storage"))
    assert p.aggregate()=={"enabled":False,"counts":None}
    assert p.observe(payload(),now=NOW) is False
    assert p.prune()=={"deleted":0,"enabled":False}

def test_first_open_and_replay_throttle(on):
    a=payload()
    assert p.observe(a,now=NOW,table=on)
    assert not p.observe(a,now=NOW+timedelta(seconds=30),table=on)
    assert p.observe(a,now=NOW+timedelta(minutes=3),table=on)
    assert not p.observe(a,now=NOW+timedelta(minutes=2),table=on)
    assert on.writes==2 and len(on.rows)==1
    row=next(iter(on.rows.values()))[0]
    assert set(row)=={"PartitionKey","RowKey","platform","first_seen","last_seen"}
    assert row["RowKey"]!=a["instance"] and row["first_seen"]==NOW.isoformat()
    assert row["last_seen"]==(NOW+timedelta(minutes=3)).isoformat()

def test_windows_and_platforms(on):
    for platform,days in (("android",0),("ios",1),("desktop",6),("desktop",29),("other",40),("ios",91)):
        p.observe(payload(platform),now=NOW-timedelta(days=days),table=on)
    a=p.aggregate(now=NOW,table=on)
    assert a["counts"]==dict(online_5m=1,active_24h=2,active_7d=3,active_30d=4,
                             known_90d=5,new_24h=2,new_7d=3,new_30d=4)
    assert a["platform_30d"]==dict(android=1,ios=1,desktop=2,other=0)
    assert "RowKey" not in json.dumps(a)
    assert p.aggregate(now=NOW,table=Table())["counts"]["known_90d"]==0

@pytest.mark.parametrize("bad",[{"consent":False},{"instance":"not-a-uuid"},{"platform":"raw-ua"},
    {"email":"x@example.com"},{"consent":1}])
def test_bad_input_no_writes(on,bad):
    with pytest.raises(ValueError): p.observe({**payload(),**bad},now=NOW,table=on)
    assert not on.rows

def test_retention_and_concurrent_heartbeat(on):
    old=payload();new=payload()
    p.observe(old,now=NOW-timedelta(days=91),table=on)
    p.observe(new,now=NOW,table=on)
    assert p.prune(now=NOW,table=on)=={"deleted":1,"complete":True}
    assert len(on.rows)==1
    p.observe(old,now=NOW-timedelta(days=91),table=on)
    on.race=True
    assert p.prune(now=NOW,table=on)["deleted"]==0
    assert len(on.rows)==2 and p.aggregate(now=NOW,table=on)["counts"]["online_5m"]==2

def test_over_limit_never_partial_or_fake_zero(monkeypatch,on):
    p.observe(payload(),now=NOW,table=on)
    monkeypatch.setattr(p,"MAX_ROWS",0)
    with pytest.raises(AdminStorageUnavailable):p.aggregate(now=NOW,table=on)

def test_route_entitlements(monkeypatch,on):
    import azure.functions as func
    import function_app as api
    def req(body=None):
        return func.HttpRequest(method="POST" if body is not None else "GET",
            url="https://synthetic.test/api/pwa-usage",headers={},params={},route_params={},body=json.dumps(body).encode() if body is not None else b"")
    a=payload()
    monkeypatch.setattr(p,"_table",lambda *_:on)
    monkeypatch.setattr(api,"_verified_user",lambda _:None)
    assert api.pwa_usage_event(req(a)).status_code==401
    assert api.admin_pwa_usage(req()).status_code==401
    monkeypatch.setattr(api,"_verified_user",lambda _:{"id":"test","email_verified":False})
    assert api.pwa_usage_event(req(a)).status_code==403
    monkeypatch.setattr(api,"_verified_user",lambda _:{"id":"test","email_verified":True})
    monkeypatch.setattr(api,"is_suspended",lambda _:False)
    monkeypatch.setattr(api,"is_admin",lambda *_:False)
    assert api.admin_pwa_usage(req()).status_code==403
    assert api.pwa_usage_event(req(a)).status_code==200
    assert len(on.rows)==1
    monkeypatch.setattr(api,"is_admin",lambda *_:True)
    result=api.admin_pwa_usage(req())
    assert result.status_code==200 and json.loads(result.get_body())["counts"]["online_5m"]==1
    assert a["instance"] not in result.get_body().decode()

def test_firestore_conditional_delete_keeps_legacy_signature(monkeypatch):
    from azure.core import MatchConditions
    from google.api_core.exceptions import FailedPrecondition
    from tbt.services.admin_storage import _FirestoreTableAdapter
    calls=[]
    class Snap:
        fail=False
        def delete(self, **kw):
            calls.append(kw)
            if self.fail: raise FailedPrecondition("synthetic stale")
    ref=Snap()
    class Collection:
        def document(self, _): return ref
    adapter=object.__new__(_FirestoreTableAdapter)
    adapter._collection=Collection()
    adapter.delete_entity(partition_key="pwa-v1",row_key="synthetic")
    assert calls[-1]=={}
    version=NOW
    adapter.delete_entity(partition_key="pwa-v1",row_key="synthetic",
        etag=version,match_condition=MatchConditions.IfNotModified)
    assert calls[-1]["option"]._last_update_time==version
    ref.fail=True
    with pytest.raises(_StorageWriteConflict):
        adapter.delete_entity(partition_key="pwa-v1",row_key="synthetic",
            etag=version,match_condition=MatchConditions.IfNotModified)
