"""Synthetic public log/metadata probes; no CDB data or external services."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest

import cdb_public_dry_run as guard

SENSITIVE = "PRIVATE_ROW_ID_XYZ_123"
HASH = "abcdef" * 10 + "0123"
CODE = Path(guard.__file__)


class PublicDryRunTest(unittest.TestCase):
    def invoke(self, phase, shell, env=None):
        return subprocess.run([sys.executable, str(CODE), "run", "--phase", phase, "--", "bash", "-s"],
                              input=shell, text=True, capture_output=True,
                              env={**os.environ, **(env or {})})

    def assert_private(self, raw):
        for marker in (SENSITIVE, HASH, "::error::", "Traceback", "private-column-name"):
            self.assertNotIn(marker, raw)

    def test_stdout_stderr_annotation_and_exception_are_not_relayed(self):
        shell = f"""echo '{SENSITIVE} {HASH}'
echo '::error::{SENSITIVE}' >&2
python -c 'raise ValueError("{SENSITIVE} {HASH}")'
"""
        r = self.invoke("snapshot", shell)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(json.loads(r.stdout),
                         {"phase": "snapshot", "status": "FAILED", "reason": "ValueError"})
        self.assert_private(r.stdout + r.stderr)

    def test_success_and_nonzero_shell_exit_hide_data(self):
        for code in (0, 7):
            r = self.invoke("rehearsal", f"echo '{SENSITIVE} {HASH}'; exit {code}")
            self.assertEqual(r.returncode, code)
            self.assert_private(r.stdout+r.stderr)
            self.assertEqual(json.loads(r.stdout)["status"], "PASS" if code == 0 else "FAILED")

    def test_stage_output_channel_accepts_only_boolean(self):
        with tempfile.TemporaryDirectory() as work:
            output = Path(work)/"github-output"
            for value, expected in (("changes=true",0),("changes=false",0),("changes="+SENSITIVE,1),
                                    ("changes=true\\nsecret="+HASH,1),("",1)):
                output.write_text("",encoding="utf-8")
                r = self.invoke("stage", f"printf '%b\\n' '{value}' > \"$GITHUB_OUTPUT\"; echo '{SENSITIVE}'",
                                {"GITHUB_OUTPUT":str(output)})
                self.assertEqual(r.returncode, expected)
                self.assert_private(r.stdout+r.stderr)
                self.assertEqual(output.read_text(), value+"\n" if expected==0 else "")

    def test_nonstage_cannot_write_actions_channels(self):
        with tempfile.TemporaryDirectory() as work:
            paths={k:str(Path(work)/k) for k in ("GITHUB_OUTPUT","GITHUB_STEP_SUMMARY","GITHUB_ENV","GITHUB_PATH")}
            r = self.invoke("snapshot", "test -z \"$GITHUB_OUTPUT$GITHUB_STEP_SUMMARY$GITHUB_ENV$GITHUB_PATH\"", paths)
            self.assertEqual(r.returncode,0)
            self.assertFalse(any(Path(p).exists() for p in paths.values()))

    def _fixture(self, root):
        (root/"stage").mkdir(); (root/"rehearsal-readback").mkdir()
        source={"schema":1,"status":"verified","manifest_sha256":HASH,"provider_api_requests":0,"attempt":1}
        stage={"schema":1,"mode":"stage","policy":"hist_js_exact_duplicate_removal_v1",
               "counts":{"hist_js_rows":6,"ambiguous_native_keys":0,"invalid_stats_json":0,
                         "removed_matches":3,"score_twin_removed":0,"player_links":0,"moved_stat_values":0},
               "changed_years":[2024],"removals_by_year":{"2024":3},
               "provider_requests":0,"production_mutated":False}
        verified={"status":"verified","removed_matches":3,"unplanned_changes":0,
                  "moved_stat_values":0,"moved_context_values":0,"moved_rank_values":0,
                  "canonical_matches_after":3}
        for path,raw in ((root/"source-snapshot.json",source),(root/"stage/report.json",stage),
                         (root/"rehearsal-readback/report.json",verified)):
            path.write_text(json.dumps(raw))
        return source,stage,verified

    def _summary_cli(self, root, outcomes=("success","success","success")):
        args=[sys.executable,str(CODE),"summary","--root",str(root)]
        for phase,outcome in zip(guard.PHASES,outcomes):args += ["--"+phase+"-outcome",outcome]
        return subprocess.run(args,text=True,capture_output=True)

    def test_summary_whitelist(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            _,stage,_=self._fixture(root)
            private_numeric=12345678
            stage["counts"].update({"retention_column_loss_private-column-name":private_numeric,
                                    SENSITIVE:private_numeric,
                                    "retention_rank_loss_or_conflict":1})
            (root/"stage/report.json").write_text(json.dumps(stage))
            result=guard.summary(root,{p:"success" for p in guard.PHASES});encoded=json.dumps(result)
            self.assert_private(encoded)
            self.assertNotIn(str(private_numeric),encoded)
            self.assertNotIn(str(private_numeric*2),encoded)
            self.assertNotIn("other_count_classes",encoded)
            self.assertNotIn("retention_column_loss",encoded)
            self.assertTrue(result["unknown_fields_omitted"])
            self.assertEqual(result["status"],"INCOMPLETE")
            self.assertEqual(result["stage"]["counts"]["retention_rank_loss_or_conflict"],1)
            self.assertEqual(result["stage"]["removals_by_year"],{"2024":3})
            self.assertTrue(result["snapshot"]["verified"])
            self.assertEqual(result["rehearsal"]["counts"]["removed_matches"],3)

    def test_valid_summary_and_explicit_zero_rehearsal(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work);_,stage,_=self._fixture(root)
            ok=self._summary_cli(root)
            self.assertEqual(ok.returncode,0)
            out=root/"public-summary.json"
            self.assertEqual(json.loads(out.read_text())["status"],"COMPLETE")
            self.assert_private(out.read_text()+ok.stdout+ok.stderr)
            stage["counts"]["removed_matches"]=0
            stage["changed_years"]=[];stage["removals_by_year"]={}
            (root/"stage/report.json").write_text(json.dumps(stage))
            (root/"rehearsal-readback/report.json").unlink()
            zero=self._summary_cli(root,("success","success","skipped"))
            self.assertEqual(zero.returncode,0)
            result=json.loads(out.read_text())
            self.assertEqual(result["status"],"COMPLETE")
            self.assertEqual(result["phase_status"]["rehearsal"],"NOT_REQUIRED")

    def test_bad_report_cannot_publish_or_traceback(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work); (root/"source-snapshot.json").write_text(SENSITIVE)
            (root/"public-summary.json").write_text(HASH)
            r=self._summary_cli(root)
            self.assertNotEqual(r.returncode,0)
            self.assert_private(r.stdout+r.stderr)
            self.assertEqual(json.loads(r.stdout)["reason"],"SANITIZATION_FAILED")
            self.assertFalse((root/"public-summary.json").exists())

    def test_malformed_known_counts_or_years_rejected(self):
        def set_value(s):s["counts"]["invalid_stats_json"]=SENSITIVE
        def set_bool(s):s["counts"]["moved_stat_values"]=True
        def set_missing(s):s["counts"].pop("removed_matches")
        def set_year_hash(s):s["removals_by_year"]["2024"]=HASH
        def set_year_key(s):s["removals_by_year"][SENSITIVE]=1
        def set_year_bool(s):s["changed_years"]=[True]
        def set_year_missing(s):s.pop("removals_by_year")
        def set_year_map_bad(s):s["removals_by_year"]=[]
        def set_year_sum(s):s["removals_by_year"]["2024"]=12345678
        for mutate in (set_value,set_bool,set_missing,set_year_hash,set_year_key,set_year_bool,
                       set_year_missing,set_year_map_bad,set_year_sum):
            with self.subTest(case=mutate.__name__), tempfile.TemporaryDirectory() as work:
                root=Path(work);_,stage,_=self._fixture(root)
                mutate(stage);(root/"stage/report.json").write_text(json.dumps(stage))
                r=self._summary_cli(root)
                self.assertNotEqual(r.returncode,0)
                self.assert_private(r.stdout+r.stderr)
                self.assertNotIn("12345678",r.stdout+r.stderr)
                self.assertFalse((root/"public-summary.json").exists())

    def test_failed_or_missing_phase_never_claims_complete(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work);self._fixture(root)
            out=root/"public-summary.json"
            failed=self._summary_cli(root,("success","failure","skipped"))
            self.assertEqual(failed.returncode,0)
            result=json.loads(out.read_text())
            self.assertEqual(result["status"],"INCOMPLETE")
            self.assertNotIn("stage",result)
            (root/"stage/report.json").unlink()
            missing=self._summary_cli(root)
            self.assertNotEqual(missing.returncode,0)
            self.assertFalse(out.exists())
            (root/"source-snapshot.json").unlink()
            missing_source=self._summary_cli(root,("failure","skipped","skipped"))
            self.assertEqual(missing_source.returncode,0)
            self.assertEqual(json.loads(out.read_text())["status"],"INCOMPLETE")

    def test_inconsistent_rehearsal_rejected(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work);_,_,verified=self._fixture(root)
            verified["removed_matches"]=12345678
            (root/"rehearsal-readback/report.json").write_text(json.dumps(verified))
            r=self._summary_cli(root)
            self.assertNotEqual(r.returncode,0)
            self.assertNotIn("12345678",r.stdout+r.stderr)
            self.assert_private(r.stdout+r.stderr)
            self.assertFalse((root/"public-summary.json").exists())

    def test_invalid_args_and_xtrace_are_private(self):
        r=subprocess.run([sys.executable,str(CODE),"summary","--root",SENSITIVE,
                          "--snapshot-outcome",HASH],text=True,capture_output=True)
        self.assertNotEqual(r.returncode,0)
        self.assert_private(r.stdout+r.stderr)
        traced=self.invoke("snapshot",f"set -x; echo '{SENSITIVE}'; echo '::warning::{HASH}' >&2")
        self.assertEqual(traced.returncode,0)
        self.assert_private(traced.stdout+traced.stderr)


if __name__ == "__main__":
    unittest.main()
