"""Network-free Cito historical pilot tests. All identities invented."""
import copy
from datetime import datetime, date, timedelta, timezone
import unittest
from unittest import mock
from scripts import cito_archive_gap_pilot as m


def fixture():
    day=date(2020,10,6)
    p1={"id":"atp_11","name":"First Player"}
    p2={"id":"atp_22","name":"Second Player"}
    orient={"score_player1":"6-3 6-4","score_winner":"6-3 6-4","winner_side":"player1",
            "player1_sets":2,"player2_sets":0}
    row=dict(id="atp_2020_99_1",canonical_id="atp_2020_99_1",tournament_id="atp_2020_99",
        match_date=day.isoformat(),date_is_tournament_start=False,year=2020,tour="ATP",level="G",
        round="F",match_type="singles",is_doubles=False,status="COMPLETED",outcome="COMPLETED",is_final=True,
        score_orientation=orient,score_player1=orient["score_player1"],score_winner=orient["score_winner"],
        winner_id=p1["id"],loser_id=p2["id"],player1=p1,player2=p2,tournament_name="Synthetic Open",surface="Hard")
    def side(pid,aces,df,points,first,fw,sw,bps,bpf):
        return dict(player_id=pid,aces=aces,double_faults=df,serve_points=points,first_serves_in=first,
                    first_serves_won=fw,second_serves_won=sw,break_points_saved=bps,break_points_faced=bpf)
    d=dict(row,success=True,match_id=row["id"],stats_available=True,stats=dict(scope="individual",
        player1=side(p1["id"],4,1,55,33,26,12,2,3),
        player2=side(p2["id"],0,2,56,35,22,10,3,7)))
    # Actual detail top-level side objects are stats/ID only, not named player objects.
    d["player1"]=dict(d["stats"]["player1"],id=p1["id"])
    d["player2"]=dict(d["stats"]["player2"],id=p2["id"])
    c=dict(id="canon1",group="ATP",level="G",tour="atp",day=day,tournament="synthetic open",
           surface="hard",round="F",best=3,names=("first player","second player"),score=((6,3),(6,4)),
           side=1,prior={k:None for k in m.ALL_KEYS},gaps=len(m.ALL_KEYS)-2)
    c["prior"].update(p2_aces=4,p1_aces=0)
    listing=dict(success=True,items=[row],total=1,page=1,page_size=100,total_pages=1,has_next=False)
    return c,row,d,listing


class TestCito(unittest.TestCase):
    def test_exact_and_zero_preserved(self):
        c,row,d,p=fixture()
        a,reason=m.find_list(p,c,[c])
        self.assertEqual(reason,"")
        out=m.compare(d,a,c)
        self.assertEqual(out["matching_controls"],2)
        self.assertGreater(out["provisional_null_cells"],20)
        values,_=m.raw_facts(d,a)
        self.assertEqual(values[1,"aces"],0)
        self.assertEqual(values[0,"service_points_total"],55)
        self.assertEqual(values[0,"return_points_total"],56)
        self.assertAlmostEqual(values[0,"return_points_won"],24/56)
    def test_bad_page_or_ambiguous_link(self):
        c,row,d,p=fixture()
        p["has_next"]=True
        self.assertEqual(m.find_list(p,c,[c])[1],"list_incomplete")
        p["has_next"]=False
        self.assertEqual(m.find_list(p,c,[c,dict(c,id="canon2")])[1],"identity_ambiguity")
        p["items"]=[row,dict(row)];p["total"]=2
        self.assertEqual(m.find_list(p,c,[c])[1],"identity_ambiguity")
    def test_tournament_start_or_wrong_level(self):
        c,row,d,p=fixture()
        row["date_is_tournament_start"]=True
        self.assertEqual(m.find_list(p,c,[c])[1],"no_exact_context")
        row["date_is_tournament_start"]=False;row["level"]="C"
        self.assertEqual(m.find_list(p,c,[c])[1],"no_exact_context")
    def test_detail_identity_and_stats_side(self):
        c,row,d,p=fixture()
        a,_=m.find_list(p,c,[c])
        d["match_id"]="atp_2020_99_2"
        self.assertEqual(m.compare(d,a,c),{"detail_identity_held":1})
        d["match_id"]=row["id"]
        d["stats"]["player1"]["player_id"]="atp_22"
        self.assertEqual(m.compare(d,a,c),{"stats_side_id_held":1})
    def test_optional_detail_name_disagrees(self):
        c,row,d,p=fixture();a,_=m.find_list(p,c,[c]);d["player1"]["name"]="Unexpected Person"
        self.assertEqual(m.compare(d,a,c),{"detail_identity_held":1})
    def test_units_and_count_conflicts(self):
        c,row,d,p=fixture()
        a,_=m.find_list(p,c,[c])
        d["stats"]["player1"]["service_points_won"]=1
        self.assertEqual(m.compare(d,a,c),{"direct_or_derived_count_disagreement":1})
        del d["stats"]["player1"]["service_points_won"]
        d["stats"]["player1"]["first_serves_won"]=100
        d["player1"]["first_serves_won"]=100
        self.assertEqual(m.compare(d,a,c),{"invalid_counts":1})
    def test_present_conflict_holds_all_nulls(self):
        c,row,d,p=fixture();a,_=m.find_list(p,c,[c])
        c["prior"]["p2_aces"]=9
        result=m.compare(d,a,c)
        self.assertEqual(result["conflicts"],1)
        self.assertEqual(result["provisional_null_cells"],0)
    def test_duplicate_alias_disagreement(self):
        c,row,d,p=fixture();a,_=m.find_list(p,c,[c]);d["stats"]["player1"]["service_points_played"]=99
        self.assertEqual(m.compare(d,a,c),{"alias_disagreement":1})
    def test_no_core_controls_never_counts_nulls(self):
        c,row,d,p=fixture();a,_=m.find_list(p,c,[c]);c["prior"]["p2_aces"]=None
        self.assertEqual(m.compare(d,a,c)["provisional_null_cells"],0)
    def test_live_or_retirement_held(self):
        c,row,d,p=fixture();row["status"]="IN_PROGRESS"
        self.assertEqual(m.find_list(p,c,[c])[1],"no_exact_context")
    def test_bulk_inline_ignored_and_actual_stats(self):
        c,row,d,p=fixture()
        row.update(match_date="2022-10-10",year=2022,level="C")
        self.assertEqual(m.bulk_inline(p)["no_inline_stats"],1)
        self.assertEqual(m.bulk_inline(p)["verified_stats_rows"],0)
        row.update(stats=d["stats"],stats_available=True)
        self.assertEqual(m.bulk_inline(p)["verified_stats_rows"],1)
        self.assertGreater(m.bulk_inline(p)["verified_count_cells"],10)
        row["stats"]["player1"]["player_id"]="atp_22"
        self.assertEqual(m.bulk_inline(p)["verified_stats_rows"],0)

    def test_bulk_batch_exact_set_and_valid_stats(self):
        _,_,d,_=fixture()
        rows=[]
        for native in m.BULK_IDS:
            r=copy.deepcopy(d);r["match_id"]=r["canonical_id"]=native
            rows.append(r)
        p=dict(success=True,items=rows,total=2,requested=2,not_found=[])
        self.assertEqual(m.bulk_batch(p)["verified_stats_rows"],2)
        rows[0]["match_id"]=m.BULK_IDS[1]
        self.assertEqual(m.bulk_batch(p)["batch_id_set_unverified"],1)

    def test_bulk_two_requests_mode_and_hard_stop(self):
        c,row,d,p=fixture()
        now=datetime(2027,1,1,10,0,tzinfo=timezone.utc)
        reset=now+timedelta(days=29)
        env=dict(GITHUB_REPOSITORY="BackstageTalks/tbt",GITHUB_REF="refs/heads/main",
            GITHUB_EVENT_NAME="workflow_dispatch",GITHUB_RUN_ATTEMPT="1",CITO_BULK_ENABLED="on",
            CITO_MODE="bulk_probe",CITO_APPROVAL=m.BULK_APPROVAL,CITO_APPROVED_SHA="a"*40,GITHUB_SHA="a"*40,
            CITO_FREE_NO_CONCURRENT="true",CITO_RAPIDAPI_KEY="synthetic",CITO_PROOF_UTC=now.isoformat(),
            CITO_RESET_UTC=reset.isoformat(),CITO_REMAINING="489")
        calls=[]
        def req(key,path,params):
            calls.append((path,params))
            return p,(500,489-len(calls),int((reset-now).total_seconds()))
        opts=dict(env=env,request=req,reservation=lambda *_:True,clock=lambda:now,pause=lambda _:None)
        report=m.run([],**opts)
        self.assertEqual(report["attempts"],2)
        self.assertEqual(report["verified_quota_debits"],2)
        self.assertEqual(calls,[
            ("/matches",dict(date="2022-10-10",level="C",page=1,page_size=100,include="stats")),
            ("/matches/stats",dict(ids=",".join(m.BULK_IDS)))])
        self.assertEqual(report["canonical_writes"],0)
        calls.clear();env["CITO_KEY_ALIAS"]="RAPIDAPI_KEY"
        self.assertEqual(m.run([],**opts)["attempts"],0)
        env["CITO_SELECTED_ACCOUNT_CONFIRMED"]="true"
        def bad(*_): raise m.S("provider_access_or_limit")
        opts["request"]=bad
        self.assertEqual(m.run([],**opts)["attempts"],1)
        def debit(*_): return p,(500,480,int((reset-now).total_seconds()))
        opts["request"]=debit
        self.assertEqual(m.run([],**opts)["attempts"],1)
        env["CITO_APPROVAL"]=m.APPROVAL
        self.assertEqual(m.run([],**opts)["attempts"],0)

    def test_canonical_transport_cito_window_and_fail_closed(self):
        import httpx
        from tbt.providers import guarded_rapidapi as g
        now=datetime(2027,1,1,10,0,tzinfo=timezone.utc)
        reset=now+timedelta(days=29)
        env=dict(GITHUB_REPOSITORY="BackstageTalks/tbt",GITHUB_REF="refs/heads/main",
            GITHUB_EVENT_NAME="workflow_dispatch",GITHUB_RUN_ATTEMPT="1",CITO_BULK_ENABLED="on",
            CITO_MODE="bulk_probe",CITO_APPROVAL=m.BULK_APPROVAL,CITO_APPROVED_SHA="a"*40,GITHUB_SHA="a"*40,
            CITO_FREE_NO_CONCURRENT="true",CITO_RAPIDAPI_KEY="synthetic",CITO_PROOF_UTC=now.isoformat(),
            CITO_RESET_UTC=reset.isoformat(),CITO_REMAINING="489")
        calls=[]; reserved=[]
        real=httpx.Client
        _,_,_,p=fixture()
        def handler(req):
            self.assertTrue(reserved)
            calls.append(req.url.path)
            self.assertEqual(req.url.host,m.HOST)
            self.assertEqual(req.headers["x-rapidapi-key"],"synthetic")
            hdr={"x-ratelimit-requests-limit":"500","x-ratelimit-requests-remaining":str(489-len(calls)),
                 "x-ratelimit-requests-reset":str(int((reset-now).total_seconds()))}
            return httpx.Response(200 if len(calls)==1 else 429,headers=hdr if len(calls)==1 else {},json=p)
        def make(*args,**kw):
            self.assertIs(kw.get("trust_env"),False)
            self.assertIs(kw.get("follow_redirects"),False)
            return real(transport=httpx.MockTransport(handler),**kw)
        def hold(*_):
            reserved.append(True)
            return True
        with self.assertRaises(g.SharedBudgetUnavailable):
            g.GuardedRapidApiHttp("synthetic",m.HOST)
        with self.assertRaises(g.SharedBudgetUnavailable):
            g.GuardedRapidApiHttp("synthetic",m.HOST,budget=lambda:None,provider_reserve=0)
        with mock.patch.object(g.httpx,"Client",side_effect=make), mock.patch.object(g,"_enforce_provider_day_hard_stop",lambda:None):
            report=m.run([],env=env,reservation=hold,clock=lambda:now,pause=lambda _:None)
            self.assertEqual(report["attempts"],2)
            self.assertEqual(report["reason"],"provider_access_or_limit")
            self.assertEqual(calls,["/matches","/matches/stats"])
            calls.clear();reserved.clear()
            report=m.run([],env=env,reservation=lambda *_:False,clock=lambda:now,pause=lambda _:None)
            self.assertEqual(report["attempts"],0)
            self.assertFalse(calls)

    def test_window_callback_immutable_cap_and_close(self):
        now=datetime(2027,1,1,10,0,tzinfo=timezone.utc)
        from tbt.providers import guarded_rapidapi as g
        with self.assertRaises(g.SharedBudgetUnavailable):
            g.CitoReservedWindowBudget(2,now+timedelta(days=1),lambda:now,lambda:False)
        budget=g.CitoReservedWindowBudget(2,now+timedelta(days=1),lambda:now,lambda:True)
        budget();budget()
        with self.assertRaises(g.RequestBudgetExceeded): budget()
        self.assertEqual(budget.spent,2)
        budget.close()
        with self.assertRaises(g.RequestBudgetExceeded): budget()

    def test_budget_and_no_canonical_claim(self):
        c,row,d,p=fixture()
        now=datetime(2027,1,1,10,0,tzinfo=timezone.utc)
        reset=now+timedelta(days=29)
        env=dict(GITHUB_REPOSITORY="BackstageTalks/tbt",GITHUB_REF="refs/heads/main",
            GITHUB_EVENT_NAME="workflow_dispatch",GITHUB_RUN_ATTEMPT="1",CITO_GAP_ENABLED="on",
            CITO_APPROVAL=m.APPROVAL,CITO_APPROVED_SHA="a"*40,GITHUB_SHA="a"*40,
            CITO_FREE_NO_CONCURRENT="true",CITO_RAPIDAPI_KEY="synthetic",CITO_PROOF_UTC=now.isoformat(),
            CITO_RESET_UTC=reset.isoformat(),CITO_REMAINING="491")
        calls=[];reservations=[]
        def req(key,path,params):
            calls.append(path)
            return (p if path=="/matches" else d),(500,491-len(calls),int((reset-now).total_seconds()))
        def hold(reset,env):reservations.append(reset);return True
        report=m.run([c],env=env,request=req,reservation=hold,clock=lambda:now,pause=lambda _:None)
        self.assertEqual(report["outcome"],"COMPLETE_AGGREGATE_ONLY")
        self.assertEqual(report["attempts"],2)
        self.assertEqual(report["verified_canonical_new_cells"],0)
        self.assertEqual(len(reservations),1)
        calls.clear();reservations.clear()
        env["CITO_GAP_ENABLED"]="off"
        self.assertEqual(m.run([c],env=env,request=req,reservation=hold,clock=lambda:now,pause=lambda _:None)["attempts"],0)
        self.assertFalse(calls);self.assertFalse(reservations)
        env["CITO_GAP_ENABLED"]="on"
        def bad(*args):
            calls.append(1)
            return p,(500,491,int((reset-now).total_seconds()))
        report=m.run([c],env=env,request=bad,reservation=hold,clock=lambda:now,pause=lambda _:None)
        self.assertEqual(report["reason"],"quota_decrement_or_window_unverified")
        self.assertEqual(report["attempts"],1)
        self.assertEqual(len(calls),1)
        calls.clear()
        report=m.run([c],env=env,request=req,reservation=lambda *_:False,clock=lambda:now,pause=lambda _:None)
        self.assertEqual(report["attempts"],0)
        self.assertFalse(calls)


if __name__ == "__main__":
    unittest.main()
