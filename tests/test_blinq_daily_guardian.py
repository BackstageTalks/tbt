import hashlib
import json
from datetime import datetime, date, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from unittest.mock import patch
import os
import subprocess
import textwrap
from scripts import blinq_daily_guardian as g
from scripts import blinq_blend_shadow as s

NOW=datetime(2026,12,27,12,tzinfo=timezone.utc)

def fixture(i, day, p=.7, correct=True, section="top_daily", version="fixture-v1"):
    d=day.isoformat()
    issue=d+"T04:45:00Z"; start=d+"T08:00:00Z"; cap=d+"T04:30:00Z"
    event="fixture-event-"+str(i); match="fixture-match-"+str(i); player1={"id":"11"}; player2={"id":"22"}
    pub={"publication_key":"fixture-publication-"+str(i)+section,"section":section,
       "market":"match_winner","selection_id":"11","betting_day":d,"publication_status":"published",
       "issued_at":issue,"model_probability":p,"odds":1.6,"provider_id":1,
       "fair_implied_probability":(1/1.6)/(1/1.6+1/2.5),
       "result":{"correct":correct,"status":"hit" if correct else "miss","settled_at":d+"T10:00:00Z"}}
    pub["issued_snapshot"]={"schema":2,"source":"pre_deploy_feed_confirmed","event_id":event,
       "section":section,"market":"match_winner","selection_id":"11","confirmed_at":issue,
       "scheduled_at":start,"provider_id":1,"odds":1.6,"model_probability":p,
       "model_version":version,"market_captured_at":cap,"players":{"player1":player1,"player2":player2},
       "two_way_match_winner":{"player1_odds":1.6,"player2_odds":2.5,"provider_id":1,"captured_at":cap}}
    return {"event_id":event,"match_id":match,"competition":"challenger","player1":player1,"player2":player2,
       "model_version":version,"scheduled_at":start,"market_publications":[pub]}

def run(rows):
    return g.report(rows,s.read(s.CONFIG)[0],NOW,replicates=25)

class TestGuardian(unittest.TestCase):
    def test_empty(self):
        r=run([])
        self.assertEqual(r["strict"]["status"],"NOT_MEASURED")
        self.assertEqual(r["strict_clv"]["status"],"NOT_MEASURED")
        self.assertEqual(r["provider_schedule_proxy"]["status"],"NOT_MEASURED")

    def test_one_proxy_strict_not_measured(self):
        r=run([fixture(1,date(2026,12,20))])
        sec=r["provider_schedule_proxy"]["sections"]["overall"]
        self.assertEqual(sec["proxy_matches_in_window"],1)
        self.assertEqual(r["provider_schedule_proxy"]["status"],"INSUFFICIENT_SAMPLE")
        self.assertEqual(sec["models"]["fixture-v1"]["recent"]["status"],"INSUFFICIENT_SAMPLE")
        self.assertEqual(r["strict"]["status"],"NOT_MEASURED")
        self.assertFalse(r["degradation_alert_allowed"])
        self.assertNotIn("fixture-event",json.dumps(r))

    def test_pending_void_and_invalid_price(self):
        a,b,c=[fixture(i,date(2026,12,20)) for i in range(3)]
        a["market_publications"][0]["result"]={}
        b["market_publications"][0]["result"]["status"]="void"
        c["market_publications"][0]["odds"]=2.0
        self.assertEqual(run([a,b,c])["provider_schedule_proxy"]["sections"]["overall"]["proxy_matches_in_window"],0)

    def test_future_and_maturity(self):
        r=run([fixture(1,date(2026,12,26)),fixture(2,date(2026,12,28))])
        self.assertEqual(r["provider_schedule_proxy"]["sections"]["overall"]["proxy_matches_in_window"],0)

    def test_deterministic_temporal_model_vs_market_distinct(self):
        rows=[fixture(i,date(2026,12,5)+timedelta(days=i%15),p=.8,correct=False) for i in range(60)]
        rows += [fixture(i+60,date(2026,11,1)+timedelta(days=i%15),p=.8,correct=True) for i in range(60)]
        r=run(rows); self.assertEqual(r,run(rows))
        m=r["provider_schedule_proxy"]["sections"]["overall"]["models"]["fixture-v1"]
        self.assertAlmostEqual(m["recent"]["unit_stake_roi"],-1)
        self.assertAlmostEqual(m["prior"]["unit_stake_roi"],.6)
        self.assertGreater(m["recent"]["model_minus_market"]["brier"],0)
        self.assertGreater(m["temporal_comparison"]["brier_change"],0)
        self.assertFalse(m["temporal_comparison"]["alert"])
        self.assertEqual(m["temporal_comparison"]["status"],"DESCRIPTIVE_ONLY")
        self.assertEqual(r["strict"]["status"],"NOT_MEASURED")

    def test_version_not_pooled(self):
        r=run([fixture(1,date(2026,12,9),version="v1"),fixture(2,date(2026,11,9),version="v2")])
        m=r["provider_schedule_proxy"]["sections"]["overall"]["models"]
        self.assertEqual(set(m),{"v1","v2"})
        self.assertEqual(m["v1"]["prior"]["matches"],0)
        self.assertEqual(m["v2"]["recent"]["matches"],0)

    def test_duplicate_and_ambiguous_match(self):
        a=fixture(1,date(2026,12,20)); b=fixture(2,date(2026,12,20))
        b["match_id"]=a["match_id"]
        p=b["market_publications"][0]; p["selection_id"]="22"; p["odds"]=2.5
        p["fair_implied_probability"]=(1/2.5)/(1/1.6+1/2.5)
        p["issued_snapshot"]["selection_id"]="22"; p["issued_snapshot"]["odds"]=2.5
        r=run([a,b]); self.assertEqual(r["provider_schedule_proxy"]["sections"]["overall"]["proxy_matches_in_window"],0)
        self.assertEqual(r["provider_schedule_proxy"]["sections"]["overall"]["excluded_ambiguous_match_rows_in_window"],2)

    def test_cli_manifest_and_exclusive_output(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); ledger=p/"ledger.json"; manifest=p/"manifest.json"; out=p/"out.json"
            raw=json.dumps([fixture(1,date(2026,12,20))]).encode(); ledger.write_bytes(raw)
            manifest.write_text(json.dumps({"files":{"ledger.json":{"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw)}}}))
            argv=["--ledger",str(ledger),"--manifest",str(manifest),"--out",str(out),"--as-of",NOW.isoformat()]
            stdout=StringIO()
            with redirect_stdout(stdout): self.assertEqual(g.main(argv),0)
            self.assertEqual(stdout.getvalue().strip(),"GUARDIAN_DIAGNOSTIC_READY strict=NOT_MEASURED proxy=INSUFFICIENT_SAMPLE private_archive=DISABLED zero_admission=NO")
            old=out.read_bytes()
            out.unlink()
            production={"BLINQ_GUARDIAN_PRIVATE_ARCHIVE_ENABLED":"true","GITHUB_RUN_ID":"1",
                "GITHUB_RUN_ATTEMPT":"1","GITHUB_SHA":"c"*40,"GITHUB_REPOSITORY":"BackstageTalks/tbt",
                "GITHUB_REF":"refs/heads/main","GH_TOKEN":"synthetic-test-token"}
            for invalid in ({"BLINQ_GUARDIAN_PRIVATE_ARCHIVE_ENABLED":"false"},
                            {"GH_TOKEN":""},{"GH_TOKEN":" "},{"GITHUB_REF":"refs/heads/other"},
                            {"GITHUB_REPOSITORY":"synthetic/other"}):
                with self.subTest(invalid=invalid), patch.dict(os.environ, {**production,**invalid},clear=True), \
                        patch.object(g.shadow,"checked_ledger") as read, patch("scripts.blinq_guardian_archive.persist") as persist, \
                        redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                    g.main(argv+["--persist-private"])
                read.assert_not_called(); persist.assert_not_called(); self.assertFalse(out.exists())
            with patch.dict(os.environ, production,clear=True), patch("scripts.blinq_guardian_archive.persist",return_value=True) as persist, redirect_stdout(StringIO()) as archive_status:
                self.assertEqual(g.main(argv+["--persist-private"]),0)
            persist.assert_called_once()
            self.assertIn("private_archive=VERIFIED",archive_status.getvalue())
            self.assertEqual(out.stat().st_mode & 0o777,0o600)
            with redirect_stderr(StringIO()),self.assertRaises(SystemExit):g.main(argv)
            self.assertEqual(out.read_bytes(),old)
            out.unlink();ledger.write_bytes(raw+b" ")
            with redirect_stderr(StringIO()),self.assertRaises(SystemExit):g.main(argv)
            self.assertFalse(out.exists())

    def test_real_ledger_id_and_moved_starts(self):
        a=fixture(1,date(2026,12,20)); a["id"]=a.pop("match_id")
        a["original_scheduled_at"]=a["scheduled_at"]
        a["scheduled_at"]="2026-12-20T08:20:00Z"
        self.assertEqual(run([a])["provider_schedule_proxy"]["sections"]["overall"]["proxy_matches_in_window"],1)
        a["scheduled_at"]="2026-12-20T04:40:00Z"
        self.assertEqual(run([a])["provider_schedule_proxy"]["sections"]["overall"]["proxy_matches_in_window"],0)

    def test_tip_issued_after_the_first_announced_start_is_rejected(self):
        # The snapshot already carries the later start, so only the original one can reject it.
        a=fixture(1,date(2026,12,20)); a["id"]=a.pop("match_id")
        self.assertEqual(run([a])["provider_schedule_proxy"]["sections"]["overall"]["proxy_matches_in_window"],1)
        a["original_scheduled_at"]="2026-12-20T04:00:00Z"
        self.assertEqual(run([a])["provider_schedule_proxy"]["sections"]["overall"]["proxy_matches_in_window"],0)

    def test_older_admitted_row_does_not_hide_zero_admission(self):
        rows=[fixture(i,date(2026,11,15)) for i in range(50)]
        for row in rows:
            row["market_publications"][0]["issued_snapshot"].pop("scheduled_at")
        old=fixture(99,date(2026,10,1))
        sec=run(rows+[old])["provider_schedule_proxy"]["sections"]["overall"]
        self.assertEqual(sec["proxy_matches_in_window"],0)
        self.assertEqual(sec["considered_publications_in_window"],50)
        self.assertTrue(sec["zero_admission_warning"])

    def test_zero_admission_and_unmeasured_prior(self):
        rows=[fixture(i,date(2026,11,15)) for i in range(50)]
        for row in rows:
            row["id"]=row.pop("match_id")
            row["market_publications"][0]["issued_snapshot"].pop("scheduled_at")
        sec=run(rows)["provider_schedule_proxy"]["sections"]["overall"]
        self.assertTrue(sec["zero_admission_warning"])
        self.assertEqual(sec["prior_window"]["status"],"NOT_MEASURED")
        self.assertEqual(sec["prior_window"]["missing_confirmed_snapshot_or_start"],50)
        self.assertEqual(sec["prior_window"]["eligible_matches"],0)
        recent=fixture(99,date(2026,12,20)); recent["id"]=recent.pop("match_id")
        sec=run(rows+[recent])["provider_schedule_proxy"]["sections"]["overall"]
        self.assertFalse(sec["zero_admission_warning"])
        self.assertEqual(sec["models"]["fixture-v1"]["temporal_comparison"]["status"],"NOT_MEASURED")
        self.assertEqual(sec["prior_window"]["status"],"NOT_MEASURED")

    def test_workflow_opt_in_and_failure_isolation(self):
        workflow=(Path(__file__).resolve().parents[1]/".github/workflows/data.yml").read_text()
        block=workflow.split("      - name: Daily Guardian diagnostic after settlement",1)[1].split(
            "      - name: Warn if Guardian diagnostic unavailable",1)[0]
        self.assertIn("success() && vars.BLINQ_GUARDIAN_PRIVATE_ARCHIVE_ENABLED == 'true'",block)
        self.assertIn("continue-on-error: true",block)
        self.assertIn("timeout-minutes: 3",block)
        self.assertIn("timeout --signal=TERM --kill-after=5s 160s",block)
        self.assertIn("--persist-private",block)
        script=textwrap.dedent(block.split("        run: |\n",1)[1])
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); fake=p/"timeout"; marker=p/"called"; summary=p/"summary"
            fake.write_text("#!/bin/sh\nprintf 'called' > \"$MOCK_MARKER\"\nprintf '%s\\n' \"$MOCK_OUTPUT\"\nexit \"$MOCK_STATUS\"\n")
            fake.chmod(0o700)
            base={**os.environ,"PATH":f"{p}:{os.environ['PATH']}","RUNNER_TEMP":str(p),
                "GITHUB_STEP_SUMMARY":str(summary),"MOCK_MARKER":str(marker),
                "MOCK_OUTPUT":"synthetic-private-output","MOCK_STATUS":"17",
                "BLINQ_GUARDIAN_PRIVATE_ARCHIVE_ENABLED":"true","GH_TOKEN":"synthetic-test-token"}
            def execute(**changes):
                return subprocess.run(["bash","-c",script],env={**base,**changes},
                                      capture_output=True,text=True,timeout=10)
            for change in ({"BLINQ_GUARDIAN_PRIVATE_ARCHIVE_ENABLED":"false"},{"GH_TOKEN":""}):
                self.assertNotEqual(execute(**change).returncode,0)
                self.assertFalse(marker.exists()); self.assertFalse(summary.exists())
            # Even an enabled failing command may emit private diagnostics; neither
            # stdout nor the public summary may receive the unallowlisted text.
            result=execute(); self.assertNotEqual(result.returncode,0)
            self.assertTrue(marker.exists()); self.assertFalse(summary.exists())
            self.assertNotIn("synthetic-private-output",result.stdout+result.stderr)
            # A nominal process success with bad status also fails closed.
            result=execute(MOCK_STATUS="0"); self.assertNotEqual(result.returncode,0)
            self.assertFalse(summary.exists())
            valid="GUARDIAN_DIAGNOSTIC_READY strict=NOT_MEASURED proxy=INSUFFICIENT_SAMPLE private_archive=VERIFIED zero_admission=NO"
            result=execute(MOCK_STATUS="0",MOCK_OUTPUT=valid)
            self.assertEqual(result.returncode,0); self.assertEqual(summary.read_text().strip(),valid)

if __name__=="__main__": unittest.main()
