import unittest
from unittest.mock import patch, mock_open
import json
from types import SimpleNamespace
from datetime import datetime,date,timedelta,timezone
from scripts import lta_archive_gap_pilot as p

NOW=datetime(2026,12,31,11,0,0,tzinfo=timezone.utc)

def usage(left=100, **kw):
    return {"tier":"free","base_tier":"free","channel":"direct","subscription_state":"none",
            "history_limits":None,"tier_expires_at":None,"paid_until":None,
            "limits":{"per_day":100,"per_minute":30},"today":{"calls":100-left,"errors":0,"remaining_day":left},
            "as_of":NOW.isoformat(),**kw}

def env(**kw):
    return {"GITHUB_REPOSITORY":"BackstageTalks/tbt","GITHUB_REF":"refs/heads/main",
            "GITHUB_EVENT_NAME":"workflow_dispatch","GITHUB_RUN_ATTEMPT":"1",
            "GITHUB_SHA":"a"*40,"LTA_GAP_APPROVED_SHA":"a"*40,"LTA_GAP_APPROVAL":p.APPROVAL,
            "LTA_GAP_ENABLED":"on","LTA_FREE_NO_CONCURRENT_CONFIRMED":"true","LTA":"dummy","LTA_DISPATCH_MONTH":"2026-12",
            "LTA_MONTH_HISTORY_REMAINING":"20","LTA_MONTH_PROOF_UTC":NOW.isoformat(),**kw}

def canonical(i,year,group,kind):
    tour="wta" if group=="WTA" else "atp"
    level="C" if group=="CHALLENGER" else ("A" if group=="ATP" else None)
    old={k:None if kind=="gap" else 0 for k in p.KEYS}
    old["p1_aces"]=3
    old["p2_aces"]=1
    old["p1_first_serve_win"]=0.75
    old["p2_first_serve_win"]=0.67
    return dict(id=str(i),group=group,level=level,tour=tour,day=date(year,7,5),
                tournament="sample",surface="clay",round="R32",best=3,
                names=(f"winner {i}",f"loser {i}"),query_name=f"Winner {i}",side=0,
                score=((6,3),(6,2)),prior=old,gaps=sum(v is None for v in old.values()))

def row(c,i):
    return {"id":i,"source_id":f"archive-{i}","tour":c["tour"],"level":c["level"] or "A",
            "event_date":c["day"].replace(day=1).isoformat(),"tournament":"Sample",
            "surface":"Clay","round":"R32","best_of":3,"outcome":"completed","score":"6-3 6-2",
            "winner":{"name":c["names"][0],"player_id":i*2},"loser":{"name":c["names"][1],"player_id":i*2+1}}

class Pilot(unittest.TestCase):
    def test_scopes(self):
        self.assertEqual(p.exact_score("6-4 7-6(5)",3),((6,4),(7,6)))
        for s in ("6-4 RET","6-4 6-3 6-1","6-5 7-6","6-4 0-1","6-4 6-3(0)"):
            self.assertIsNone(p.exact_score(s,3))
    def test_free_only(self):
        self.assertEqual(p.free_usage(usage(),NOW),100)
        for q in (usage(tier="basic"),usage(history_limits={}),usage(subscription_state="active"),
                  usage(today={"calls":1,"errors":0,"remaining_day":100}),usage(channel="rapidapi")):
            with self.assertRaises(p.Stop):
                p.free_usage(q,NOW)
    def test_freshness(self):
        with self.assertRaises(p.Stop):p.free_usage(usage(as_of="2026-12-30T00:00:00Z"),NOW)
    def test_month_unknown(self):
        self.assertIsNone(p.monthly_bound(usage(),NOW))
        first=NOW.replace(day=1)
        self.assertEqual(p.monthly_bound(usage(history=[]),first),20)
        complete=[{"day":date(2026,12,i).isoformat(),"calls":0,"errors":0} for i in range(1,31)]
        complete[0]["calls"]=12
        self.assertEqual(p.monthly_bound(usage(history=complete),NOW),8)
        self.assertIsNone(p.monthly_bound(usage(history=complete[1:]),NOW))
    def test_manual_proof(self):
        self.assertEqual(p.dashboard_confirmation(env(),NOW),20)
        for value in (env(LTA_MONTH_HISTORY_REMAINING="21"),env(LTA_MONTH_PROOF_UTC="2026-12-30T00:00:00Z")):
            with self.assertRaises(p.Stop):p.dashboard_confirmation(value,NOW)
    def test_guard(self):
        for opts in ({"GITHUB_RUN_ATTEMPT":"2"},{"LTA_GAP_APPROVED_SHA":"b"*40},{"LTA_GAP_ENABLED":"off"},
                     {"LTA_FREE_NO_CONCURRENT_CONFIRMED":"false"},{"LTA":""}):
            with self.assertRaises(p.Stop): p.guard(env(**opts))
    def test_one_dispatch_month(self):
        e=env(GITHUB_RUN_ID="10"); a={"id":10,"run_number":4,"event":"workflow_dispatch",
            "created_at":NOW.isoformat(),"head_sha":"a"*40,"head_branch":"main"}
        self.assertEqual(p.dispatch_witness({"total_count":1,"workflow_runs":[a]},e,NOW),"2026-12")
        later=dict(a,id=11,run_number=5)
        self.assertEqual(p.dispatch_witness({"total_count":2,"workflow_runs":[a,later]},e,NOW),"2026-12")
        with self.assertRaises(p.Stop):
            p.dispatch_witness({"total_count":2,"workflow_runs":[a,later]},env(GITHUB_RUN_ID="11"),NOW)
        with self.assertRaises(p.Stop):
            p.dispatch_witness({"total_count":2,"workflow_runs":[a]},e,NOW)
    def test_only_never_started_skip_is_disregarded(self):
        cur={"id":11,"run_number":5,"event":"workflow_dispatch","created_at":NOW.isoformat(),
             "head_sha":"a"*40,"head_branch":"main"}
        old=dict(cur,id=10,run_number=4,status="completed",conclusion="skipped",run_attempt=1)
        job={"run_id":10,"status":"completed","conclusion":"skipped","steps":[],"runner_id":None}
        e=env(GITHUB_RUN_ID="11")
        def check(row,jobs):
            return p.dispatch_witness({"total_count":2,"workflow_runs":[row,cur]},e,NOW,lambda _:jobs)
        good={"total_count":1,"jobs":[job]}
        self.assertEqual(check(old,good),"2026-12")
        for change in ({"conclusion":"failure"},{"conclusion":"cancelled"},{"conclusion":None,"status":"in_progress"},
                       {"run_attempt":2},{"run_attempt":None}):
            with self.subTest(change=change), self.assertRaises(p.Stop): check(dict(old,**change),good)
        no_runner={k:v for k,v in job.items() if k!="runner_id"}
        for bad in ({}, {"total_count":0,"jobs":[]}, {"total_count":2,"jobs":[job]}, {"total_count":2,"jobs":[job,job]},
                    {"total_count":1,"jobs":[no_runner]},
                    *({"total_count":1,"jobs":[dict(job,**c)]} for c in
                      ({"steps":[{"name":"x"}]},{"steps":None},{"runner_id":7},{"conclusion":"cancelled"},{"run_id":9}))):
            with self.subTest(bad=bad), self.assertRaises(p.Stop): check(old,bad)
    def test_dispatch_step_output(self):
        class Fixed(datetime):
            @classmethod
            def now(cls,*args,**kwargs): return NOW
        e=env(GITHUB_RUN_ID="10",GITHUB_OUTPUT="dummy")
        a={"id":10,"run_number":4,"event":"workflow_dispatch","created_at":NOW.isoformat(),
           "head_sha":"a"*40,"head_branch":"main"}
        out=mock_open()
        with patch.object(p,"datetime",Fixed), patch.object(p.subprocess,"run",return_value=SimpleNamespace(stdout=json.dumps({"total_count":1,"workflow_runs":[a]}))) as cmd, patch.dict(p.os.environ,e,clear=True), patch("builtins.open",out):
            self.assertEqual(p.verify_dispatch_main(),0)
        out().write.assert_called_once_with("month=2026-12\n")
        self.assertIn("event=workflow_dispatch",cmd.call_args.args[0])
    def test_month_binding(self):
        r=p.run([],env=env(LTA_DISPATCH_MONTH="2026-11"),request=lambda *a:self.fail("provider call"),clock=lambda:NOW,pause=lambda _:None)
        self.assertEqual(r["reason"],"reset_unsafe")
    def test_context_uniqueness(self):
        c=canonical(1,2020,"ATP","gap");r=row(c,11)
        data={"data":[r],"meta":{"has_more":False,"count":1}}
        self.assertTrue(p.find_archive(data,c,[c])[0])
        self.assertEqual(p.find_archive(data,c,[c,dict(c,id="dup")])[1],"context_ambiguity")
        self.assertEqual(p.find_archive({"data":[r],"meta":{"has_more":True,"count":1}},c,[c])[1],"list_incomplete")
        self.assertIsNone(p.find_archive({"data":[dict(r,tournament="other")],"meta":{"has_more":False,"count":1}},c,[c])[0])
    def test_target_requires_four_known_values(self):
        c=canonical(1,2020,"ATP","gap")
        bad=dict(c,id="bad",gaps=15,prior={k:None for k in p.KEYS})
        self.assertEqual(p.select_targets([c,bad])[0][-1]["id"],c["id"])
        self.assertIsNone(p.select_targets([bad])[0][-1])
    def test_accent_fold_and_collision(self):
        c=canonical(1,2020,"ATP","gap")
        c["names"]=(p.name_norm("Tomáš Macháč"),p.name_norm("Jan Šimák"))
        c["tournament"]=p.name_norm("Pražský turnaj")
        r=row(c,11)
        r["winner"]["name"]="Tomas Machac"
        r["loser"]["name"]="Jan Simak"
        r["tournament"]="Prazsky turnaj"
        self.assertEqual(p.fold_accents("Tomáš Macháč"),"Tomas Machac")
        data={"data":[r],"meta":{"has_more":False,"count":1}}
        self.assertTrue(p.find_archive(data,c,[c])[0])
        self.assertEqual(p.find_archive(data,c,[c,dict(c,id="duplicate")])[1],"context_ambiguity")
        r2=dict(r,id=12,source_id="duplicate",winner=dict(r["winner"],name="Tomáš Macháč"))
        self.assertEqual(p.find_archive({"data":[r,r2],"meta":{"has_more":False,"count":2}},c,[c])[1],"archive_ambiguity")
    def test_unmatched_diagnostics_aggregate_only(self):
        c=canonical(1,2020,"ATP","gap")
        r=row(c,11)
        changes=dict(r,tournament="Private tournament",round="QF",surface="Grass",
                     score="6-2 6-2",event_date="2020-06-01",level="M",
                     winner=dict(r["winner"],name="Private name"))
        diagnostics={}
        data={"data":[changes,{},dict(r,tournament="different")],"meta":{"has_more":False,"count":3}}
        self.assertEqual(p.find_archive(data,c,[c],diagnostics)[1],"list_unmatched")
        self.assertEqual(diagnostics,{"list_rows":3,"list_mismatch_counts":{
            "tournament":2,"round":1,"surface":1,"score":1,"date":1,"level":1,"names":1,"invalid_record":1}})
        self.assertNotIn("Private",json.dumps(diagnostics))
    def test_identity_conflict(self):
        c=canonical(1,2020,"ATP","gap");r=row(c,11);a=p.archive_record(r)
        self.assertEqual(p.compare(dict(r,id=12),a,c),{"detail_identity_held":1})
        self.assertEqual(p.compare(dict(r,stats=None),a,c),{"stats_missing":1})
    def test_stats_counts(self):
        v={"aces":3,"double_faults":1,"serve_points":60,"first_in":40,"first_won":30,"second_won":10,"bp_saved":0,"bp_faced":0}
        w={"aces":1,"double_faults":2,"serve_points":55,"first_in":30,"first_won":20,"second_won":10,"bp_saved":2,"bp_faced":4}
        f=p.facts({"winner":v,"loser":w})
        self.assertAlmostEqual(f[0,"service_points_won"],40/60)
        self.assertAlmostEqual(f[0,"return_points_won"],25/55)
        self.assertNotIn((0,"break_point_serve_win"),f)
        self.assertNotIn((1,"break_point_return_win"),f)
        self.assertIsNone(p.facts({"winner":dict(v,first_won=41),"loser":w}))
        self.assertIsNone(p.facts({"winner":dict(v,aces=True),"loser":w}))
        self.assertEqual(p.facts({"winner":{},"loser":{}}),{})
    def test_conflicts_no_delta(self):
        c=canonical(1,2020,"ATP","gap");r=row(c,11);a=p.archive_record(r)
        x=dict(r,stats={"winner":{"aces":3,"double_faults":1},"loser":{"aces":1,"double_faults":0}})
        self.assertEqual(p.compare(x,a,c)["provisional_null_cells"],2)
        x["stats"]["loser"]["aces"]=2
        self.assertEqual(p.compare(x,a,c)["provisional_null_cells"],0)
    def test_cap_all_cohorts(self):
        cs=[canonical(i+1,*plan) for i,plan in enumerate(p.PLAN)]
        native={i+11:row(c,i+11) for i,c in enumerate(cs)}
        attempts=[]
        def ask(key,path,params):
            if path=="/usage":return usage(100-len(attempts))
            attempts.append(path)
            if path=="/history/archive/matches":
                r=next(r for r in native.values() if r["winner"]["name"]==params["name"].lower())
                return {"data":[r],"meta":{"has_more":False,"count":1}}
            return dict(native[int(path.rsplit("/",1)[1])],stats={"winner":{"aces":3,"double_faults":1},"loser":{"aces":1,"double_faults":0}})
        r=p.run(cs,env=env(),request=ask,clock=lambda:NOW,pause=lambda _:None)
        self.assertEqual(r["outcome"],"COMPLETE_AGGREGATE_ONLY")
        self.assertEqual(r["history_attempts"],8)
        self.assertEqual(r["usage_attempts"],9)
        self.assertEqual(r["canonical_writes"],0)
        self.assertEqual(r["verified_canonical_new_cells"],0)
    def test_fail_closed_missing_headroom(self):
        seen=[]
        def ask(key,path,params):
            seen.append(path);return usage()
        r=p.run([],env=env(LTA_MONTH_HISTORY_REMAINING="",LTA_MONTH_PROOF_UTC=""),request=ask,clock=lambda:NOW,pause=lambda _:None)
        self.assertEqual(seen,["/usage"])
        self.assertEqual(r["reason"],"monthly_history_headroom_unverified")
    def test_no_retry_bad_decrement(self):
        cs=[canonical(1,2020,"ATP","gap")]
        seen=[]
        def ask(key,path,params):
            seen.append(path)
            return usage() if path=="/usage" else {"data":[],"meta":{"count":0,"has_more":False}}
        r=p.run(cs,env=env(),request=ask,clock=lambda:NOW,pause=lambda _:None)
        self.assertEqual(r["reason"],"day_budget_decrement_unverified")
        self.assertEqual(r["history_attempts"],1)
        self.assertEqual(len(seen),3)
    def test_no_retry_403(self):
        cs=[canonical(1,2020,"ATP","gap")];seen=[]
        def ask(key,path,params):
            seen.append(path)
            if path=="/usage": return usage()
            raise p.Stop("http_403")
        r=p.run(cs,env=env(),request=ask,clock=lambda:NOW,pause=lambda _:None)
        self.assertEqual(r["reason"],"http_403")
        self.assertEqual(r["history_attempts"],1)
        self.assertEqual(seen,["/usage","/history/archive/matches"])

if __name__=="__main__":
    unittest.main()
