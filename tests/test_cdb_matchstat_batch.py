import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from cdb_matchstat_batch import SCHEMA, digest, preflight


class TestMatchstatBatch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.year = self.root / "history-2026.parquet"
        self.year.write_bytes(b"synthetic immutable year")
        self.request = self.root / "matchstat-batch.json"
        self.data = {"source": SCHEMA, "year_digests": {"2026": digest(self.year)},
                     "rows": [{"match_id": "fictional", "stats": {
                         "p1_service_points_total": 95, "p2_break_point_return_win": 0.25}}]}

    def write(self):
        self.request.write_text(json.dumps(self.data), encoding="utf-8")
        return hashlib.sha256(self.request.read_bytes()).hexdigest()

    def test_exact_counts(self):
        _, expected = preflight(self.request, self.write(), self.root)
        self.assertEqual(expected, {"staged_matches": 1, "new_stat_values": 2, "changed_years": [2026]})

    def test_wrong_digest(self):
        self.write()
        with self.assertRaises(ValueError):
            preflight(self.request, "0" * 64, self.root)

    def test_year_drift(self):
        self.year.write_bytes(b"not the verified canonical partition")
        with self.assertRaises(ValueError):
            preflight(self.request, self.write(), self.root)

    def test_reject_duplicate_and_unapproved(self):
        self.data["rows"] *= 2
        with self.assertRaises(ValueError):
            preflight(self.request, self.write(), self.root)
        self.data["rows"].pop()
        self.data["rows"][0]["stats"]["winner_id"] = 1
        with self.assertRaises(ValueError):
            preflight(self.request, self.write(), self.root)

    def test_fraction_boolean_and_zero_total_fail(self):
        for bad in (False, 4.5, 0, float("inf")):
            with self.subTest(bad=bad):
                self.data["rows"][0]["stats"]["p1_service_points_total"] = bad
                with self.assertRaises(ValueError):
                    preflight(self.request, self.write(), self.root)

    def test_cli_errors_do_not_print_ids(self):
        self.data["rows"][0]["stats"]["p2_break_point_return_win"] = 1.1
        result = subprocess.run([sys.executable, str(ROOT / "scripts/cdb_matchstat_batch.py"),
                                 str(self.request), self.write(), str(self.root),
                                 str(self.root / "stage"), str(self.root / "expected")],
                                text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("fictional", result.stdout + result.stderr)
        self.assertFalse((self.root / "stage").exists())

    def test_route_fails_closed_outside_main_or_without_review(self):
        workflow = (ROOT / ".github/workflows/cdb-staged-stats-import.yml").read_text()
        start = workflow.index('          if [[ -n "$MATCHSTAT_TAG')
        end = workflow.index("          source=legacy", start)
        import textwrap
        route = "set -eu\n" + textwrap.dedent(workflow[start:end]) + "exit 93\n"
        env = dict(os.environ, GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_REF="refs/heads/main",
                   MATCHSTAT_TAG="blinq-matchstat-synthetic", MATCHSTAT_SHA="c"*64,
                   MATCHSTAT_MODE="dry-run", MATCHSTAT_DRY_RUN="", ITF_MODE="legacy",
                   PRIMARY_REVALIDATION_SHA="",
                   GITHUB_OUTPUT=str(self.root / "result"))
        self.assertEqual(subprocess.run(["bash", "-c", route], env=env).returncode, 0)
        self.assertIn("source=matchstat", (self.root / "result").read_text())
        for wrong in ({"GITHUB_REF": "refs/heads/test"}, {"GITHUB_EVENT_NAME": "push"},
                      {"ITF_MODE": "write"}, {"MATCHSTAT_MODE": "write"}, {"MATCHSTAT_SHA": "bad"},
                      {"PRIMARY_REVALIDATION_SHA": "a" * 64}):
            self.assertNotEqual(subprocess.run(["bash", "-c", route], env={**env, **wrong}).returncode, 0)
        self.assertIn('.head_branch == "main" and .conclusion == "success"', workflow)
        self.assertLess(workflow.index("scripts/cdb_import_code_unchanged.py"),
                        workflow.index("- name: Acquire global canonical writer lock"))
        self.assertIn(".display_title == $title", workflow)
        self.assertIn("always() && env.MATCHSTAT_SOURCE != 'matchstat'", workflow)


if __name__ == "__main__":
    unittest.main()
