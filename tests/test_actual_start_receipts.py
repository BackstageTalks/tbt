import unittest, copy
from datetime import datetime,timezone,timedelta
try:
 from tbt.services.actual_start_receipts import explicit,update,clean_map,verified_for_row,OVERFLOW,LIMIT,RETENTION,reconcile_rows
except ModuleNotFoundError as e:
 if e.name != "tbt": raise
 from actual_start_receipts import explicit,update,clean_map,verified_for_row,OVERFLOW,LIMIT,RETENTION,reconcile_rows
NOW=datetime(2026,12,25,12,tzinfo=timezone.utc)
ROW={'event_id':'123','player1':{'id':'p1'},'player2':{'id':'p2'},'tournament_id':'97','season_id':'2026','scheduled_at':'2026-12-25T10:00:00Z'}
EVENT={'id':'123','homeTeam':{'id':'p1'},'awayTeam':{'id':'p2'},'tournament':{'id':'97'},'season':{'id':'2026'},'startTimestamp':1798192800,'scheduledAt':'2026-12-25T10:00:00Z','status':{'type':'inprogress'},'actual_started_at':'2026-12-25T10:01:00Z'}
EVENT['startTimestamp']=int(datetime(2026,12,25,10,tzinfo=timezone.utc).timestamp())
class Receipts(unittest.TestCase):
 def setUp(self):self.r={};self.row=copy.deepcopy(ROW);self.event=copy.deepcopy(EVENT)
 def apply(self):update(self.r,self.row,self.event,NOW)
 def test_kickoff_during_request(self):
  self.event['actual_started_at']=(NOW+timedelta(seconds=1)).isoformat()
  response=NOW+timedelta(seconds=2)
  update(self.r,self.row,self.event,NOW,response_at=response)
  self.assertEqual(self.r,{})
  update(self.r,self.row,self.event,response)
  self.assertEqual(self.r['123']['status'],'verified_explicit')
 def test_valid(self):self.apply();self.assertEqual(self.r['123']['status'],'verified_explicit');self.assertEqual(self.r,clean_map(self.r,NOW))
 def test_omission(self):self.apply();prior=copy.deepcopy(self.r); del self.event['actual_started_at'];self.event['status']={'type':'finished'};self.apply();self.assertEqual(prior,self.r)
 def test_conflict_alias(self):self.event['actualStartTimestamp']=int(datetime(2026,12,25,10,2,tzinfo=timezone.utc).timestamp());self.apply();self.assertEqual(self.r['123']['status'],'conflict')
 def test_naive(self):self.event['actual_started_at']='2026-12-25T10:01:00';self.apply();self.assertEqual(self.r['123']['status'],'conflict')
 def test_conflict_later(self):self.apply();self.event['actual_started_at']='2026-12-25T10:02:00Z';self.apply();self.assertEqual(self.r['123']['status'],'conflict');self.event=EVENT;self.apply();self.assertEqual(self.r['123']['status'],'conflict')
 def test_future(self):self.event['actual_started_at']='2026-12-25T12:01:00Z';self.apply();self.assertEqual(self.r['123']['status'],'conflict')
 def test_no_explicit(self):del self.event['actual_started_at'];self.apply();self.assertEqual(self.r,{})
 def test_recycled_id(self):self.apply();self.event['season']['id']='2027';del self.event['actual_started_at'];self.apply();self.assertEqual(self.r['123']['status'],'conflict')
 def test_wrong_players(self):self.event['awayTeam']['id']='other';self.apply();self.assertEqual(self.r['123']['status'],'conflict')
 def test_same_player(self):self.row['player2']['id']='p1';self.event['awayTeam']['id']='p1';self.apply();self.assertEqual(self.r['123']['status'],'conflict')
 def test_mismatch_provider_schedule(self):self.event['scheduledAt']='2026-12-25T11:00:00Z';self.apply();self.assertEqual(self.r['123']['status'],'conflict')
 def test_no_edition(self):del self.event['season'];self.apply();self.assertEqual(self.r,{})
 def test_notstarted(self):self.event['status']={'type':'notstarted'};self.apply();self.assertEqual(self.r['123']['status'],'conflict')
 def test_identical_aliases_and_ms(self):self.event['actualStartTimestamp']=int(datetime(2026,12,25,10,1,tzinfo=timezone.utc).timestamp())*1000;self.apply();self.assertEqual(self.r['123']['status'],'verified_explicit')
 def test_tampered_storage(self):self.apply();self.r['123']['observed_at']='2026-12-25T09:00:00Z';self.assertEqual(clean_map(self.r,NOW),{})
 def test_entity_key_mismatch(self):self.apply();self.assertEqual(clean_map({'456':self.r['123']},NOW),{})
 def test_tracked_scope(self):self.apply();self.assertEqual(clean_map(self.r,NOW,{'other'}),self.r)
 def test_season_alias_conflict(self):self.row["seasonId"]="2027";self.apply();self.assertEqual(self.r["123"]["status"],"conflict")
 def test_schedule_alias_conflict(self):self.row["date"]="2026-12-25T11:00:00Z";self.apply();self.assertEqual(self.r["123"]["status"],"conflict")
 def test_stored_numeric_ids(self):self.apply();self.r["123"]["player1_id"]=123;self.assertEqual(clean_map(self.r,NOW),{})
 def test_sparse_omission(self):
  self.apply();before=copy.deepcopy(self.r)
  self.event={"id":"123","status":{"type":"finished"}};self.apply()
  self.assertEqual(self.r,before)
  self.event={"id":"123","season":{"id":"2027"}};self.apply()
  self.assertEqual(self.r["123"]["status"],"conflict")
 def test_missing_canonical_edition(self):
  del self.row["season_id"];self.apply();self.assertEqual(self.r,{})
 def test_rejoin_identity(self):
  self.apply();self.assertIsNotNone(verified_for_row(self.r,self.row,NOW))
  self.row["season_id"]="2027";self.assertIsNone(verified_for_row(self.r,self.row,NOW))
 def test_tombstone_retention_and_expiry(self):
  self.apply();self.event["actual_started_at"]="2026-12-25T10:02:00Z";self.apply()
  self.assertEqual(clean_map(self.r,NOW,set()),self.r)
  self.assertEqual(clean_map(self.r,NOW+RETENTION+timedelta(seconds=1)),{})
 def test_capacity_marker(self):
  self.apply();self.r[OVERFLOW]={"status":"incomplete","observed_at":NOW.isoformat()}
  self.assertEqual(clean_map(self.r,NOW),self.r)
  self.assertIsNone(verified_for_row(self.r,self.row,NOW))
 def test_malformed_provider_state_is_conflict(self):
  self.event["status"]={"type":"notstarted"};self.apply()
  self.assertEqual(self.r["123"]["status"],"conflict")
 def test_unidentified_event_cannot_quarantine(self):
  self.apply();before=copy.deepcopy(self.r)
  self.event={"actual_started_at":"2026-12-25T10:02:00Z"};self.apply();self.assertEqual(self.r,before)

 def test_reconcile_already_settled(self):
  self.apply();self.row["season_id"]="2027";reconcile_rows(self.r,{"123":self.row},NOW)
  self.assertEqual(self.r["123"]["status"],"conflict")
 def test_recent_loss_refreshes_overflow_quarantine(self):
  self.apply();base=self.r["123"]
  self.r={str(i):{**base,"event_id":str(i)} for i in range(LIMIT)}
  # Another valid new event arrives when buffer is full at T0.
  row={**self.row,"event_id":"new"};event={**self.event,"id":"new"}
  update(self.r,row,event,NOW)
  self.assertEqual(self.r[OVERFLOW]["observed_at"],NOW.isoformat())
  later=NOW+timedelta(days=6,hours=12)
  row["scheduled_at"]=(later-timedelta(hours=2)).isoformat()
  event["scheduledAt"]=row["scheduled_at"];event["startTimestamp"]=int((later-timedelta(hours=2)).timestamp())
  event["actual_started_at"]=(later-timedelta(hours=1)).isoformat()
  update(self.r,row,event,later)
  self.assertEqual(self.r[OVERFLOW]["observed_at"],later.isoformat())
  clean=clean_map(self.r,NOW+RETENTION+timedelta(seconds=1))
  self.assertIn(OVERFLOW,clean)
  self.assertIsNone(verified_for_row(clean,self.row,NOW+RETENTION+timedelta(seconds=1)))
  self.assertNotIn(OVERFLOW,clean_map(clean,later+RETENTION+timedelta(seconds=1)))
 def test_malformed_overflow_marker_fail_closed(self):
  self.apply();verified=copy.deepcopy(self.r)
  for marker in (None, {}, {"status":"incomplete","observed_at":"bad"}, {"status":"incomplete","observed_at":(NOW+timedelta(days=1)).isoformat()}):
   with self.subTest(marker=marker):
    self.r={**verified,OVERFLOW:marker}
    clean=clean_map(self.r,NOW)
    self.assertEqual(clean[OVERFLOW],{"status":"incomplete","observed_at":NOW.isoformat()})
    self.assertIsNone(verified_for_row(clean,self.row,NOW))
 def test_clean_map_truncation_refreshes_previous_marker(self):
  self.apply();base=self.r["123"];later=NOW+timedelta(days=6,hours=12)
  raw={str(i):{**base,"event_id":str(i)} for i in range(LIMIT+1)}
  raw[OVERFLOW]={"status":"incomplete","observed_at":NOW.isoformat()}
  clean=clean_map(raw,later)
  self.assertEqual(clean[OVERFLOW]["observed_at"],later.isoformat())
  self.assertIn(OVERFLOW,clean_map(clean,NOW+RETENTION+timedelta(seconds=1)))
 def test_actual_capacity_overflow_is_fail_closed(self):
  self.apply();base=self.r["123"]
  items={str(i):{**base,"event_id":str(i)} for i in range(LIMIT+1)}
  bounded=clean_map(items,NOW)
  self.assertEqual(len(bounded),LIMIT+1);self.assertIn(OVERFLOW,bounded)
  self.assertIsNone(verified_for_row(bounded,self.row,NOW))
 def test_terminal_classifier_compatibility_strict_clock(self):
  import ast
  from pathlib import Path
  from typing import Any
  source=Path(__file__).resolve().parents[1]/"api/tbt/services/match_status.py"
  names={"classify_finished_event","explicit_actual_start"}
  nodes=[n for n in ast.parse(source.read_text()).body if isinstance(n,ast.FunctionDef) and n.name in names]
  scope=dict(Any=Any,datetime=datetime,timezone=timezone,explicit=explicit,
   _status_text=lambda event:"retired",_explicitly_nonterminal_status=lambda _:False,
   _player_id=lambda row,key:str(row[key]["id"]))
  exec(compile(ast.Module(body=nodes,type_ignores=[]),str(source),"exec"),scope)
  classify=scope["classify_finished_event"]
  result=classify(self.row,self.event,checked_at=NOW)
  self.assertEqual(result["actual_started_at"],"2026-12-25T10:01:00+00:00")
  self.event["actual_started_at"]="2026-12-25T10:01:00"
  self.assertNotIn("actual_started_at",classify(self.row,self.event,checked_at=NOW))
  self.event["actual_started_at"]="2026-12-25T10:01:00Z"
  self.event["actualStartTimestamp"]=int(datetime(2026,12,25,10,2,tzinfo=timezone.utc).timestamp())
  self.assertNotIn("actual_started_at",classify(self.row,self.event,checked_at=NOW))
 def test_storage_roundtrip_exact_functions(self):
  import ast, base64, gzip, json, math, re, sys, types, uuid
  from pathlib import Path
  from unittest.mock import patch
  class FixedDateTime(datetime):
   @classmethod
   def now(cls, tz=None): return NOW
  class Table:
   def __init__(self): self.data={}
   def upsert_entity(self, entity, mode=None): self.data[entity["RowKey"]]=dict(entity)
   def query_entities(self, query): return list(self.data.values())
   def get_entity(self, partition_key, row_key): return self.data[row_key]
   def delete_entity(self, partition_key, row_key): del self.data[row_key]
  class StorageError(RuntimeError): pass
  table=Table()
  scope=dict(__name__="tbt.services.admin_storage",__package__="tbt.services",_table=lambda _:table,
             UI_TABLE="fake",datetime=FixedDateTime,timezone=timezone,math=math,re=re,json=json,
             gzip=gzip,base64=base64,uuid=uuid,AdminStorageUnavailable=StorageError,_storage_not_found=lambda e:isinstance(e,KeyError))
  source=Path(__file__).resolve().parents[1]/"api/tbt/services/admin_storage.py"
  names={"save_match_status_snapshot","load_match_status_snapshot","_encode_runtime_ui_payload","_decode_runtime_ui_payload"}
  nodes=[n for n in ast.parse(source.read_text()).body if isinstance(n,ast.FunctionDef) and n.name in names]
  exec(compile(ast.Module(body=nodes,type_ignores=[]),str(source),"exec"),scope)
  stub=types.ModuleType("tbt.services.match_status");stub.ISSUED_ROLLOVER_LIMIT=600
  self.apply()
  # Real source functions with only table and time mocked. No cloud access.
  with patch.dict(sys.modules,{"tbt.services.match_status":stub}):
   clean=scope["save_match_status_snapshot"]({"actual_start_receipts":self.r})
   self.assertEqual(scope["load_match_status_snapshot"]()["actual_start_receipts"],self.r)
   self.assertEqual(clean["actual_start_receipts"],self.r)
   self.r["123"]["player1_id"]=123
   self.assertEqual(scope["save_match_status_snapshot"]({"actual_start_receipts":self.r})["actual_start_receipts"],{})
if __name__=='__main__':unittest.main()
