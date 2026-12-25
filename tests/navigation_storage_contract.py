"""Offline-only storage tests. Synthetic UIDs and ETags; no cloud access."""
import importlib.util
import sys
import types
from pathlib import Path
from unittest import TestCase, main

# Expose only the real storage module under a synthetic package with a mocked
# table service. No Firebase, Azure, provider, or account calls are made.
class StorageUnavailable(RuntimeError): pass
class Conflict(Exception): status_code = 412
class Entity(dict):
    def __init__(self, value, etag):
        super().__init__(value)
        self.metadata={"etag":etag}
class Table:
    def __init__(self):
        self.rows={}
        self.events=[]
        self.unrelated_change=False
        self.nav_race=None
    def get_entity(self, *, partition_key, row_key):
        row=self.rows.get((partition_key,row_key))
        if row is None: raise KeyError(row_key)
        return Entity(*row)
    def create_entity(self,entity):
        key=entity["PartitionKey"],entity["RowKey"]
        if key in self.rows: raise Conflict()
        self.rows[key]=(dict(entity),1)
        self.events.append(("create",set(entity)))
    def update_entity(self,entity,*,mode,etag,match_condition):
        key=entity["PartitionKey"],entity["RowKey"]
        row,version=self.rows[key]
        if self.unrelated_change:
            self.unrelated_change=False
            row={**row,"telegram_nick":"@new_nick"};version+=1;self.rows[key]=(row,version)
        if self.nav_race is not None:
            row={**row,"navigation_preferences_json":self.nav_race};version+=1;self.rows[key]=(row,version);self.nav_race=None
        if mode!="merge" or match_condition!="IfNotModified" or etag!=version:raise Conflict()
        self.rows[key]=({**row,**entity},version+1);self.events.append(("merge",set(entity)))
    def upsert_entity(self,*a,**kw):
        raise AssertionError("Navigation must not use unconditional upsert")
db=Table()
# Only the explicit standalone CI invocation loads the mocked modules.
m=None
def load_source(source):
    global m
    pkg=types.ModuleType("nav_test");pkg.__path__=[]
    storage=types.ModuleType("nav_test.admin_storage");storage.AdminStorageUnavailable=StorageUnavailable;storage._table=lambda name:db
    sys.modules["nav_test"]=pkg;sys.modules["nav_test.admin_storage"]=storage
    azure=types.ModuleType("azure");azure.__path__=[]
    core=types.ModuleType("azure.core");core.MatchConditions=types.SimpleNamespace(IfNotModified="IfNotModified")
    sys.modules["azure"]=azure;sys.modules["azure.core"]=core
    spec=importlib.util.spec_from_file_location("nav_test.account_storage",source)
    m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)


def req(rev=0,order=None,hidden=None,reset=False):
    return {"version":1,"expected_revision":rev,"reset":reset,
            "order":order or [],"hidden":hidden or []}

class TestNavStorage(TestCase):
    def setUp(self):
        db.rows.clear();db.events.clear();db.unrelated_change=False;db.nav_race=None
    def test_isolated_two_accounts_and_reset_tombstone(self):
        a=m.save_navigation_preferences("synthetic-a",req(order=["tt","tt","unknown"],hidden=["results"]))
        b=m.save_navigation_preferences("synthetic-b",req(order=["compare"],hidden=["tt"]))
        self.assertEqual(a["navigation_preferences"]["order"][0],"tt")
        self.assertEqual(b["navigation_preferences"]["order"][0],"compare")
        self.assertEqual(m.load_account_metadata("synthetic-a")["navigation_preferences"]["hidden"],["results"])
        self.assertEqual(m.load_account_metadata("synthetic-b")["navigation_preferences"]["hidden"],["tt"])
        reset=m.save_navigation_preferences("synthetic-a",req(1,reset=True))["navigation_preferences"]
        self.assertEqual(reset,{"version":1,"revision":2,"reset":True,"order":[],"hidden":[]})
        self.assertEqual(m.load_account_metadata("synthetic-b")["navigation_preferences"]["revision"],1)
    def test_revision_conflict_and_no_access_fields(self):
        m.save_navigation_preferences("synthetic-a",req(order=["tt"]))
        with self.assertRaises(m.NavigationPreferenceConflict) as exc:
            m.save_navigation_preferences("synthetic-a",req(order=["compare"]))
        self.assertEqual(exc.exception.current["revision"],1)
        self.assertEqual(len(db.events),1)
        self.assertEqual(db.events[0][1],{"PartitionKey","RowKey","user_id","navigation_preferences_json"})
    def test_retry_unrelated_etag_preserves_profile(self):
        uid="synthetic-a";key=("account",m._key(uid))
        db.rows[key]=({"user_id":uid,"telegram_nick":"@old","daily_access_day":"2026-01-01","payment_reference":"test"},1)
        db.unrelated_change=True
        out=m.save_navigation_preferences(uid,req(order=["live"]))
        self.assertEqual(out["telegram_nick"],"@new_nick")
        self.assertEqual(db.rows[key][0]["payment_reference"],"test")
        self.assertEqual(db.rows[key][0]["daily_access_day"],"2026-01-01")
    def test_concurrent_nav_change_not_overwritten(self):
        m.save_navigation_preferences("synthetic-a",req(order=["tt"]))
        db.nav_race=m.json.dumps({"version":1,"revision":2,"reset":False,"order":["compare"],"hidden":[]})
        with self.assertRaises(m.NavigationPreferenceConflict) as exc:m.save_navigation_preferences("synthetic-a",req(1,order=["hb"]))
        self.assertEqual(exc.exception.current["order"][0],"compare")
        self.assertEqual(len(db.events),1)
    def test_malformed_and_mixed_fields_rejected(self):
        for bad in [req(True),req(-1),{"version":2,"expected_revision":0,"reset":False,"order":[],"hidden":[]},
                    {**req(),"user_id":"other"},{**req(),"order":["tt",True]},req(reset=True,order=["tt"])]:
            with self.assertRaises(ValueError):m.normalize_navigation_update(bad)
        with self.assertRaises(ValueError):m.normalize_profile_update({"navigation_preferences":req(),"display_name":"test"})
        self.assertEqual(db.events,[])
    def test_corrupt_storage_or_uid_mismatch_fails_closed(self):
        uid="synthetic-a";key=("account",m._key(uid))
        db.rows[key]=({"user_id":"other"},1)
        with self.assertRaises(StorageUnavailable):m.save_navigation_preferences(uid,req())
        db.rows[key]=({"user_id":uid,"navigation_preferences_json":"broken"},2)
        with self.assertRaises(StorageUnavailable):m.save_navigation_preferences(uid,req())
        self.assertEqual(db.events,[])
    def test_profile_update_delegates_to_conditional_write(self):
        out=m.save_profile_metadata("synthetic-a",{"navigation_preferences":req(order=["results"])})
        self.assertEqual(out["navigation_preferences"]["order"][0],"results")
        self.assertEqual(len(db.events),1)

if __name__=="__main__":
    source=Path(sys.argv.pop(1) if len(sys.argv)>1 else "api/tbt/services/account_storage.py")
    load_source(source)
    main()
