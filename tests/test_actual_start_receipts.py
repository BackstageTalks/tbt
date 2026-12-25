import unittest, copy
from datetime import datetime,timezone
try:
 from tbt.services.actual_start_receipts import explicit,update,clean_map
except ModuleNotFoundError as e:
 if e.name != "tbt": raise
 from actual_start_receipts import explicit,update,clean_map
NOW=datetime(2026,12,25,12,tzinfo=timezone.utc)
ROW={'event_id':'123','player1':{'id':'p1'},'player2':{'id':'p2'},'tournament_id':'97','season_id':'2026','scheduled_at':'2026-12-25T10:00:00Z'}
EVENT={'id':'123','homeTeam':{'id':'p1'},'awayTeam':{'id':'p2'},'tournament':{'id':'97'},'season':{'id':'2026'},'startTimestamp':1798192800,'scheduledAt':'2026-12-25T10:00:00Z','status':{'type':'inprogress'},'actual_started_at':'2026-12-25T10:01:00Z'}
EVENT['startTimestamp']=int(datetime(2026,12,25,10,tzinfo=timezone.utc).timestamp())
class Receipts(unittest.TestCase):
 def setUp(self):self.r={};self.row=copy.deepcopy(ROW);self.event=copy.deepcopy(EVENT)
 def apply(self):update(self.r,self.row,self.event,NOW)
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
 def test_no_edition(self):del self.event['season'];self.apply();self.assertEqual(self.r['123']['status'],'conflict')
 def test_notstarted(self):self.event['status']={'type':'notstarted'};self.apply();self.assertEqual(self.r['123']['status'],'conflict')
 def test_identical_aliases_and_ms(self):self.event['actualStartTimestamp']=int(datetime(2026,12,25,10,1,tzinfo=timezone.utc).timestamp())*1000;self.apply();self.assertEqual(self.r['123']['status'],'verified_explicit')
 def test_tampered_storage(self):self.apply();self.r['123']['observed_at']='2026-12-25T09:00:00Z';self.assertEqual(clean_map(self.r,NOW),{})
 def test_entity_key_mismatch(self):self.apply();self.assertEqual(clean_map({'456':self.r['123']},NOW),{})
 def test_tracked_scope(self):self.apply();self.assertEqual(clean_map(self.r,NOW,{'other'}),{})
if __name__=='__main__':unittest.main()
