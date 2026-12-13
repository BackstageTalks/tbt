import hashlib, json, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from cdb_legacy_score_batch import SCHEMA, SCORE_FIELDS, digest, preflight
from offline_exact_cdb_write import SCORE_FIELDS as WRITER_SCORE_FIELDS

GOOD = {"p1_sets_won": 2, "p2_sets_won": 1, "total_sets": 3, "p1_games_won": 16,
        "p2_games_won": 13, "total_games": 29, "p1_first_set_won": 1, "p2_first_set_won": 0,
        "p1_set1_games": 6, "p2_set1_games": 3, "tiebreak_sets": 1, "straight_sets": 0,
        "deciding_set": 1}


class TestLegacyScoreBatch(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        import pyarrow as pa, pyarrow.parquet as pq
        self.pq, self.pa = pq, pa
        for y, ids in (("2005", ["a"]), ("2026", ["b"])):
            pq.write_table(pa.table({"match_id": ids, "stats_json": ["{}"] * len(ids)}), self.root / f"history-{y}.parquet")
        self.req = self.root / "legacy-score-batch.json"
        self.data = {"source": SCHEMA,
                     "year_digests": {y: digest(self.root / f"history-{y}.parquet") for y in ("2005", "2026")},
                     "rows": [{"match_id": "a", "stats": dict(GOOD)}, {"match_id": "b", "stats": {"total_sets": 2}}]}

    def write(self):
        self.req.write_text(json.dumps(self.data)); return hashlib.sha256(self.req.read_bytes()).hexdigest()

    def bad(self):
        with self.assertRaises(ValueError):
            preflight(self.req, self.write(), self.root)

    def test_fields_match_writer_allowlist(self):
        self.assertEqual(SCORE_FIELDS, WRITER_SCORE_FIELDS)

    def test_exact_counts(self):
        _, r = preflight(self.req, self.write(), self.root)
        self.assertEqual(r, {"staged_matches": 2, "new_stat_values": len(GOOD) + 1, "changed_years": [2005, 2026]})

    def test_year_drift(self):
        sha = self.write(); self.pq.write_table(self.pa.table({"match_id": ["b"], "stats_json": ['{"x":1}']}), self.root / "history-2026.parquet")
        with self.assertRaises(ValueError): preflight(self.req, sha, self.root)

    def test_wrong_digest(self):
        self.write()
        with self.assertRaises(ValueError): preflight(self.req, "0" * 64, self.root)

    def test_unapproved_field(self):
        self.data["rows"][0]["stats"]["p1_aces"] = 3; self.bad()

    def test_float_rejected(self):
        self.data["rows"][0]["stats"]["total_sets"] = 3.0; self.bad()

    def test_inconsistent_sets(self):
        self.data["rows"][0]["stats"]["total_sets"] = 2; self.bad()

    def test_inconsistent_games(self):
        self.data["rows"][0]["stats"]["total_games"] = 30; self.bad()

    def test_flag_range(self):
        self.data["rows"][0]["stats"]["p1_first_set_won"] = 2; self.bad()

    def test_set_winner_pair(self):
        self.data["rows"][0]["stats"]["p2_first_set_won"] = 1; self.bad()

    def test_set_winner_contradicts_games(self):
        self.data["rows"][0]["stats"]["p1_first_set_won"] = 0
        self.data["rows"][0]["stats"]["p2_first_set_won"] = 1; self.bad()

    def test_straight_sets_flag(self):
        self.data["rows"][0]["stats"]["straight_sets"] = 1; self.bad()

    def test_conflict_with_existing_canonical_games(self):
        self.pq.write_table(self.pa.table({"match_id": ["a"], "stats_json": ['{"p1_set1_games":3,"p2_set1_games":6}']}),
                            self.root / "history-2005.parquet")
        self.data["year_digests"]["2005"] = digest(self.root / "history-2005.parquet")
        self.data["rows"][0]["stats"] = {"p1_first_set_won": 1, "p2_first_set_won": 0}; self.bad()

    def test_identity_missing_from_years(self):
        self.data["rows"][1]["match_id"] = "zzz"; self.bad()

    def test_duplicate_identity(self):
        self.data["rows"][1]["match_id"] = "a"; self.bad()

    def test_schema(self):
        self.data["source"] = "matchstat_draws_v1"; self.bad()

    def test_route_selects_historic_score_only_on_reviewed_main_dispatch(self):
        import os, subprocess, textwrap
        wf = (ROOT / ".github/workflows/cdb-staged-stats-import.yml").read_text()
        start = wf.index('          if [[ -n "$MATCHSTAT_TAG'); end = wf.index("          source=legacy", start)
        route = "set -eu\n" + textwrap.dedent(wf[start:end]) + "exit 93\n"
        out = self.root / "route"
        env = dict(os.environ, GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_REF="refs/heads/main",
                   MATCHSTAT_TAG="blinq-legacy-score-2261", MATCHSTAT_SHA="c" * 64, MATCHSTAT_MODE="dry-run",
                   MATCHSTAT_DRY_RUN="", ITF_MODE="legacy", PRIMARY_REVALIDATION_SHA="", GITHUB_OUTPUT=str(out))
        self.assertEqual(subprocess.run(["bash", "-c", route], env=env).returncode, 0)
        self.assertIn("source=historic_score", out.read_text())
        for wrong in ({"GITHUB_REF": "refs/heads/x"}, {"MATCHSTAT_MODE": "write"}, {"MATCHSTAT_SHA": "bad"},
                      {"PRIMARY_REVALIDATION_SHA": "a" * 64}):
            self.assertNotEqual(subprocess.run(["bash", "-c", route], env={**env, **wrong}).returncode, 0)
        self.assertIn('echo "TBT_STAGED_ALLOW_SCORE=1"', wf)


if __name__ == "__main__":
    unittest.main()
