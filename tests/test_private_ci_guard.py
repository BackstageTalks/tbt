"""Synthetic no-egress guards for the standard private PR diagnostics."""
import contextlib, io, os, subprocess, sys, unittest
from pathlib import Path
from unittest.mock import patch
import yaml
import private_ci_guard as m

class Guard(unittest.TestCase):
 def capture(self,label,script,env=None):
  out,err=io.StringIO(),io.StringIO()
  with contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
   rc=m.run_private(label,script,env=env)
  return rc,out.getvalue()+err.getvalue()
 def test_success_and_failure_no_output(self):
  secret=b"SYNTHETIC_PRIVATE_ID_OR_PROBABILITY"
  for command,status in ((b"printf '%s' "+secret+b"; printf '%s' "+secret+b" >&2",0),
                         (b"printf '%s' "+secret+b"; printf '%s' "+secret+b" >&2; exit 7",1),
                         (b"echo '::warning::SYNTHETIC_PRIVATE'; echo '::set-output name=x::SYNTHETIC_PRIVATE'; false",1)):
   code,output=self.capture("comparator-readback",command)
   self.assertEqual(code,status);self.assertNotIn("SYNTHETIC_PRIVATE",output)
   self.assertEqual(output,"PRIVATE_CHECK comparator-readback "+("PASS" if not status else "FAIL")+"\n")
 def test_environment_channels(self):
  env={"PATH":os.environ.get("PATH","/usr/bin:/bin"),"GH_TOKEN":"synthetic-read-scope",**{k:"SYNTHETIC_PRIVATE_PATH" for k in m.PRIVATE_OUTPUT_CHANNELS}}
  script=b"test \"$GH_TOKEN\" = synthetic-read-scope\n"+b"\n".join(("test -z \"$"+k+"\"").replace('$'+k,'${'+k+'-}').encode() for k in sorted(m.PRIVATE_OUTPUT_CHANNELS))
  rc,output=self.capture("historical-ace-filter",script,env)
  self.assertEqual((rc,output),(0,"PRIVATE_CHECK historical-ace-filter PASS\n"))
 def test_invalid_args_static(self):
  for label,script in (("PRIVATE_LABEL",b"echo secret"),("comparator-readback",b""),("comparator-readback",b"x"*(m.MAX_SCRIPT_BYTES+1))):
   rc,output=self.capture(label,script);self.assertEqual(rc,1);self.assertEqual(output,"PRIVATE_CHECK unavailable\n")
 def test_timeout_and_exception_static(self):
  class Fake:
   pid=99999;returncode=1
   def __enter__(self):return self
   def __exit__(self,*args):pass
   def communicate(self,**kwargs):raise subprocess.TimeoutExpired("SYNTHETIC_SECRET",1)
   def wait(self):pass
  out=io.StringIO()
  with patch.object(m.os,"killpg") as kill,contextlib.redirect_stdout(out):
   self.assertEqual(m.run_private("comparator-second-pass",b"echo x",popen=lambda *a,**k:Fake()),1)
   kill.assert_called_once()
  self.assertEqual(out.getvalue(),"PRIVATE_CHECK comparator-second-pass FAIL\n")
  out=io.StringIO()
  def boom(*a,**k):raise RuntimeError("SYNTHETIC_SECRET")
  with contextlib.redirect_stdout(out):
   self.assertEqual(m.run_private("local-aces-roi",b"x",popen=boom),1)
  self.assertEqual(out.getvalue(),"PRIVATE_CHECK local-aces-roi FAIL\n")

class Workflow(unittest.TestCase):
 def test_private_steps_and_cleanup(self):
  wf=yaml.safe_load((Path(__file__).resolve().parents[1]/".github/workflows/ci.yml").read_text())
  steps=wf["jobs"]["checks"]["steps"]
  expected={
    "Reproduce comparator with canonical release (PR only)":"comparator-readback",
    "Audit all comparator name variants (PR only)":"comparator-name-variants",
    "Replay current publication guards (scoped read-only PR)":"publication-guards",
    "Prove pinned issued-offer correction without writes (scoped PR)":"issued-offer-replay",
    "Audit comparator names second pass (PR only)":"comparator-second-pass",
    "Audit 10 October Results categories (target PR only)":"results-category-audit",
    "Audit canonical CDB identity overlaps (target PR only)":"canonical-identity-audit",
    "Audit historical Aces UNDER filter (PR only)":"historical-ace-filter",
    "Verify actual Farjat Aces receipt linkage (scoped PR)":"farjat-receipt-audit",
    "Audit Nov 1+ approved local Aces in private Results release (scoped PR)":"local-aces-roi",
  }
  for step in steps:
   name=step.get("name")
   uses_private_token="research_token_" in str((step.get("env") or {}).get("GH_TOKEN") or "")
   if uses_private_token:self.assertIn(name,expected)
   if name in expected:
    self.assertTrue(step["run"].startswith(f"python scripts/private_ci_guard.py {expected[name]} <<'BLINQ_PRIVATE_AUDIT'\n"))
    self.assertTrue(step["run"].rstrip().endswith("BLINQ_PRIVATE_AUDIT"))
    self.assertIn("pull_request",step.get("if",""))
  self.assertTrue(set(expected.values()).issubset(m.TIMEOUTS))
  names=[step.get("name") for step in steps]
  cleanup=names.index("Remove private PR diagnostic scratch files")
  self.assertTrue(max(names.index(name) for name in expected)<cleanup<names.index("Run backend tests"))
  self.assertIn("always()",steps[cleanup]["if"])
  self.assertIn("pull_request",steps[cleanup]["if"])
  self.assertTrue(steps[0]["uses"].startswith("actions/checkout@"))
  self.assertNotIn("ref",steps[0].get("with",{}))
 def test_cross_repo_lock_workflow_privacy(self):
  wf=yaml.safe_load((Path(__file__).resolve().parents[1]/".github/workflows/cdb-global-writer-validation.yml").read_text())
  steps=wf["jobs"]["lock-contract"]["steps"]
  roles={
   "Checkout paired private data candidate":("cdb-lock-checkout","python3 scripts/private_ci_guard.py"),
   "Check app lock and final release-store write boundary":("cdb-lock-app","python scripts/private_ci_guard.py"),
   "Check private data lock from its own checkout":("cdb-lock-private","python ../scripts/private_ci_guard.py"),
   "Reject divergent global lock implementations":("cdb-lock-parity","python scripts/private_ci_guard.py"),
  }
  self.assertEqual(len(set(roles.values())),4)
  named={s.get("name"):s for s in steps}
  for name,(label,program) in roles.items():
   self.assertTrue(named[name]["run"].startswith(f"{program} {label} <<'BLINQ_PRIVATE_AUDIT'\n"))
   self.assertTrue(named[name]["run"].rstrip().endswith("BLINQ_PRIVATE_AUDIT"))
   self.assertIn(label,m.TIMEOUTS)
  checkout=named["Checkout paired private data candidate"]
  self.assertEqual(checkout["env"]["GH_TOKEN"],"${{ steps.research_token_2.outputs.token }}")
  self.assertNotIn("uses",checkout)
  self.assertIn("GIT_CONFIG_VALUE_0=",checkout["run"])
  self.assertIn("git clone --quiet --depth=1",checkout["run"])
  self.assertIn("permission-contents",str(steps))
  self.assertIn("always()",named["Remove paired private checkout"]["if"])
  self.assertIn("cmp scripts/cdb_global_writer_lock.py private-data/scripts/cdb_global_writer_lock.py",named["Reject divergent global lock implementations"]["run"])
 def test_private_checkout_synthetic_auth_and_metadata(self):
  wf=yaml.safe_load((Path(__file__).resolve().parents[1]/".github/workflows/cdb-global-writer-validation.yml").read_text())
  checkout=next(s["run"] for s in wf["jobs"]["lock-contract"]["steps"] if s.get("name")=="Checkout paired private data candidate")
  body="\n".join(checkout.splitlines()[1:-1]).encode()
  fake=b"""gh() { printf '%s\\n' "${SYNTHETIC_PRIVATE_VISIBILITY:-true}"; }
git() {
  test "$#" -gt 0
  if [ "$1" = clone ]; then
    test "$GIT_CONFIG_COUNT" = 2
    test "$GIT_CONFIG_KEY_1" = http.followRedirects
    test "$GIT_CONFIG_VALUE_1" = false
    test "$GIT_CONFIG_KEY_0" = http.https://github.com/.extraheader
    case "$GIT_CONFIG_VALUE_0" in "AUTHORIZATION: basic "*) ;; *) return 7;; esac
    case "$*" in *"$GH_TOKEN"*) return 8;; esac
    case "$*" in *"https://github.com/BackstageTalks/tbt-data.git private-data"*) ;; *) return 9;; esac
    echo SYNTHETIC_PRIVATE_REF_AND_SHA >&2
    return 0
  fi
  test "$1" = -C
  test "$2" = private-data
  test -z "${GH_TOKEN-}"
  case "$3" in
    checkout) return 0;;
    remote) echo https://github.com/BackstageTalks/tbt-data.git;;
    symbolic-ref) if [ "${SYNTHETIC_TAG_MAIN:-no}" = yes ]; then return 1; else echo main; fi;;
    rev-parse) if [ "${5:-}" = refs/remotes/origin/main ]; then echo "${SYNTHETIC_REMOTE_MAIN:-SYNTHETIC_PRIVATE_COMMIT_SHA}"; else echo SYNTHETIC_PRIVATE_COMMIT_SHA; fi;;
    status) return 0;;
    config) if [ "${SYNTHETIC_RETAINED_AUTH:-no}" = yes ]; then echo SYNTHETIC_PRIVATE_AUTH; return 0; else return 1; fi;;
    *) return 10;;
  esac
}
"""
  for changed,status in (({},0),({"SYNTHETIC_PRIVATE_VISIBILITY":"false"},1),({"SYNTHETIC_RETAINED_AUTH":"yes"},1),({"SYNTHETIC_TAG_MAIN":"yes"},1),({"SYNTHETIC_REMOTE_MAIN":"SYNTHETIC_DIFFERENT_COMMIT"},1)):
   out=io.StringIO()
   env={"PATH":os.environ.get("PATH","/usr/bin:/bin"),"GH_TOKEN":"SYNTHETIC_PRIVATE_TOKEN",**changed}
   with contextlib.redirect_stdout(out):
    self.assertEqual(m.run_private("cdb-lock-checkout",fake+body,env=env),status)
   self.assertNotIn("SYNTHETIC_PRIVATE",out.getvalue())
   self.assertEqual(out.getvalue(),"PRIVATE_CHECK cdb-lock-checkout "+("PASS" if status==0 else "FAIL")+"\n")
 def test_main_invalid_label_static(self):
  out=io.StringIO()
  with patch.object(sys,"argv",["SYNTHETIC_PRIVATE_PATH","SYNTHETIC_PRIVATE_LABEL"]),contextlib.redirect_stderr(out):
   self.assertEqual(m.main(),1)
  self.assertEqual(out.getvalue(),"PRIVATE_CHECK unavailable\n")

if __name__=="__main__":unittest.main()
