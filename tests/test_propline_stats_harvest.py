import base64
import json
import os
import tempfile
from unittest import mock
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / p) for p in ("api", "scripts")]
os.environ.setdefault("GH_TOKEN", "x")
import propline_stats_harvest as h  # noqa: E402


class Accounts(unittest.TestCase):
    def test_four_keys(self):
        env = dict(PROPL="a", PROPL_B="b", PROPL_M="m", PROPL_K="k", PROPL_D="d")
        self.assertEqual(h.accounts(env), {"B": "b", "M": "m", "K": "k", "D": "d"})

    def test_same_suffixes_as_shared_pool(self):
        from tbt.services.propline_live import SUPPLEMENTAL_SUFFIXES, supplemental_keys
        self.assertEqual(h.SUFFIXES, SUPPLEMENTAL_SUFFIXES)
        self.assertEqual(supplemental_keys(dict(PROPL="a", PROPL_B="a", PROPL_M=" ", PROPL_L="l", PROPL_BT="l")),
                         [("L", "l")])
        for name in ("data", "match-status", "odds-snapshot", "propline-odds-snapshots", "propline-stats-harvest"):
            text = (Path(__file__).resolve().parents[1] / f".github/workflows/{name}.yml").read_text()
            for suffix in h.SUFFIXES:
                self.assertIn(f"PROPL_{suffix}: ${{{{ secrets.PROPL_{suffix} }}}}", text)

    def test_never_production_key(self):
        self.assertEqual(h.accounts(dict(PROPL="a", PROPL_K="a", PROPL_D="d")), {"D": "d"})

    def test_duplicates_spend_only_one_shared_key(self):
        self.assertEqual(h.accounts(dict(PROPL_B="x", PROPL_M="x", PROPL_D="d")), {"B": "x", "D": "d"})

    def test_empty(self):
        self.assertEqual(h.accounts({}), {})


class Window(unittest.TestCase):
    def test_reset_window(self):
        t = lambda hh, mm: datetime(2026, 12, 13, hh, mm, tzinfo=timezone.utc)
        self.assertTrue(h.reset_window(t(23, 56)))
        self.assertTrue(h.reset_window(t(0, 3)))
        self.assertFalse(h.reset_window(t(0, 6)))
        self.assertFalse(h.reset_window(t(12, 0)))


class FakeResp:
    def __init__(self, code, left=500, body=None):
        self.status_code, self.headers, self._b = code, {"X-Daily-Remaining": str(left)}, body or {}

    def json(self):
        return self._b


class FakeClient:
    def __init__(self, codes):
        self.codes, self.used = list(codes), []

    def get(self, url, params=None, headers=None):
        self.used.append(headers["X-API-Key"])
        return self.codes.pop(0)


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(h.time, "sleep"))
        self.enterContext(mock.patch.object(h.n, "now", return_value=datetime(
            2026, 12, 13, 12, tzinfo=timezone.utc)))

    def test_429_disables_key_and_retries_same_page(self):
        c = FakeClient([FakeResp(429), FakeResp(200, 900), FakeResp(200, 899)])
        b = h.Budget({"B": "b", "K": "k"}, c, 100)
        b.get("x", {})
        b.get("x", {})
        self.assertEqual(b.left["B"], 0)
        self.assertEqual(c.used, ["b", "k", "k"])

    def test_http_errors_only_switch_on_401_403_or_429(self):
        c = FakeClient([FakeResp(code) for code in (503, 404, 401, 403, 429, 200)])
        b = h.Budget({"B": "b", "M": "m", "K": "k", "D": "d"}, c, 100)
        for _ in range(3):
            b.get("x", {})
        self.assertEqual(c.used, ["b", "b", "b", "m", "k", "d"])
        self.assertEqual(b.attempts, {"B": 3, "M": 1, "K": 1, "D": 1})

    def test_no_attempt_after_change_of_provider_day(self):
        c = FakeClient([])
        b = h.Budget({"K": "k"}, c, 100, day="2026-12-12")
        with self.assertRaisesRegex(StopIteration, "reset_window"):
            b.get("x", {})
        self.assertFalse(c.used)

    def test_reserve_stops(self):
        b = h.Budget({"D": "d"}, FakeClient([FakeResp(200, h.RESERVE)]), 100)
        b.get("x", {})
        with self.assertRaises(StopIteration):
            b.get("x", {})

    def test_repeated_errors(self):
        b = h.Budget({"D": "d"}, FakeClient([FakeResp(503)] * 3), 100)
        b.get("x", {}); b.get("x", {})
        with self.assertRaises(StopIteration):
            b.get("x", {})

    def test_run_cap(self):
        b = h.Budget({"D": "d"}, FakeClient([FakeResp(200)]), 1)
        b.get("x", {})
        with self.assertRaises(StopIteration):
            b.get("x", {})


class NightlyProbe(unittest.TestCase):
    def setUp(self):
        from tbt.schemas import MatchRecord
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict(h.os.environ, {
            "PROPL_B": "b", "PROPL_M": "m", "PROPL": "p",
            "GITHUB_OUTPUT": str(self.root / "output"),
        }, clear=True))
        self.enterContext(mock.patch.object(h.time, "sleep"))
        self.enterContext(mock.patch.object(h.n, "now", return_value=datetime(
            2026, 12, 15, 0, 35, tzinfo=timezone.utc)))
        self.saved = {}
        self.enterContext(mock.patch.object(h.n, "github", side_effect=self.archive))
        self.enterContext(mock.patch.object(h, "_store", side_effect=self.saved.__setitem__))
        self.enterContext(mock.patch.object(h, "load_registry", return_value={"players": {}}))
        self.row = MatchRecord(
            match_id="cdb1", tour="atp", scheduled_at=datetime(2026, 10, 4, 12, tzinfo=timezone.utc),
            player1_id="1", player1_name="Alpha One", player2_id="2", player2_name="Beta Two",
            winner_id="1", stats={"p2_aces": 5})
        self.fetch = self.enterContext(mock.patch.object(h.cdb, "fetch_current", return_value=([self.row], "sha")))
        queue = [("alpha one", "Alpha One", None)] + [
            (f"player {i}", f"Player {i}", None) for i in range(100)]
        self.enterContext(mock.patch.object(h, "plan", return_value=queue))

    def archive(self, path, method="GET", content=None, optional=False):
        if method == "PUT":
            self.assertNotIn(path, self.saved)
            body = json.loads(content)
            self.assertNotIn("sha", body)
            self.saved[path] = {"sha": h.n.blob_sha(base64.b64decode(body["content"]))}
        return self.saved.get(path)

    def run_tick(self, run, responses, cap=4000):
        client = FakeClient(responses)
        argv = ["harvest", "--reports", str(self.root / run), "--max-requests", str(cap)]
        with mock.patch.object(sys, "argv", argv), mock.patch.dict(h.os.environ, {"GITHUB_RUN_ID": run}), \
             mock.patch.object(h.httpx, "Client") as factory:
            factory.return_value.__enter__.return_value = client
            h.main()
        return client.used

    def summary(self, run):
        return self.saved[f"{h.ROOT}/2026-12-15/{run}-1/summary.json.gz"]

    @staticmethod
    def page(stats, event_id="17"):
        return FakeResp(200, body={"games": [{
            "status": "final", "event_id": event_id, "commence_time": "2026-10-04T12:00:00Z",
            "home_team": "Alpha One", "away_team": "Beta Two", "stats": stats,
        }]})

    def test_three_ticks_and_rerun_share_one_night_including_retry_on_attempt_40(self):
        responses = [FakeResp(200, body={"games": []})] * 39 + [FakeResp(429)]
        self.assertEqual(len(self.run_tick("first", responses)), 40)
        self.assertEqual(self.summary("first")["reason"], "probe_no_gain")
        self.assertEqual(self.summary("first")["probe_staged_cells"], 0)
        for tick in ("second", "third", "first"):
            self.assertEqual(self.run_tick(tick, []), [])
        self.assertEqual(self.fetch.call_count, 1)
        self.assertEqual((self.root / "output").read_text().splitlines(), ["harvested=true"])

    def test_one_missing_cell_unlocks_remaining_budget_without_refetching_probe(self):
        responses = [self.page({"aces": 0})] + [FakeResp(404)] * 41
        self.assertEqual(len(self.run_tick("gain", responses, cap=42)), 42)
        result = self.summary("gain")
        self.assertEqual(result["probe_staged_cells"], 1)
        self.assertEqual(result["full_harvest_calls"], 2)
        self.assertEqual(result["reason"], "run_cap")
        self.assertEqual(result["attempts"], {"B": 42})
        self.assertEqual(self.run_tick("other", []), [])

    def test_candidate_with_conflict_does_not_unlock_full_harvest(self):
        responses = [self.page({"aces": 4, "opp_aces": 8})] + [FakeResp(404)] * 39
        self.assertEqual(len(self.run_tick("conflict", responses)), 40)
        result = self.summary("conflict")
        self.assertEqual(result["candidate_cells"], 1)
        self.assertEqual(result["probe_staged_cells"], 0)
        self.assertEqual(result["full_harvest_calls"], 0)

    def test_failed_preflight_does_not_consume_the_night(self):
        self.fetch.side_effect = RuntimeError("preflight failed")
        with self.assertRaisesRegex(RuntimeError, "preflight failed"):
            self.run_tick("first", [])
        self.assertEqual(self.saved, {})
        self.fetch.side_effect = None
        self.assertEqual(len(self.run_tick("second", [FakeResp(404)] * 40)), 40)

    def test_verified_claim_required_before_spending(self):
        with mock.patch.object(h.n, "github", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "could not be verified"):
                self.run_tick("failed", [])
        self.assertFalse((self.root / "output").exists())

    def test_workflow_skips_publish_and_commit_on_duplicate_tick(self):
        workflow = (Path(__file__).resolve().parents[1] /
                    ".github/workflows/propline-stats-harvest.yml").read_text()
        self.assertEqual(workflow.count("if: steps.harvest.outputs.harvested == 'true'"), 2)
        self.assertLess(workflow.index("propline_nightly_cdb.py publish --reports"),
                        workflow.index("--commit-registry"))
        self.assertIn("cancel-in-progress: false", workflow)


class PlanOrder(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(h.cdb, "_valid_name", return_value=True))
        self.enterContext(mock.patch.object(h.cdb, "api_pro_gap_reason", return_value="gap"))
        self._w = (h.COVERAGE_START, h.LAG_DAYS)
        h.COVERAGE_START, h.LAG_DAYS = "2026-01-01", 0

    def tearDown(self):
        h.COVERAGE_START, h.LAG_DAYS = self._w

    def test_coverage_window_and_weight_order(self):
        from types import SimpleNamespace as N
        d = lambda day: datetime.fromisoformat(day + "T12:00:00+00:00")
        h.COVERAGE_START, h.LAG_DAYS = "2026-08-01", 21
        mk = lambda a, b, day, lvl: N(is_completed=True, scheduled_at=d(day), tour="atp", player1_name=a,
                                     player2_name=b, stats={}, tournament_level=lvl)
        ms = [mk("Too Early", "Early Two", "2026-07-10", "atp"),
              mk("Too Fresh", "Fresh Two", "2026-12-05", "atp"),
              mk("Itf Late", "Itf Two", "2026-11-10", "itf"),
              mk("Atp Older", "Atp Two", "2026-09-10", "atp")]
        q = [x[0] for x in h.plan(ms, {"players": {}}, d("2026-12-13"))]
        self.assertNotIn("too early", q)
        self.assertNotIn("too fresh", q)
        self.assertLess(q.index("atp older"), q.index("itf late"))   # weight before recency
    def test_detail_first_then_recent(self):
        from types import SimpleNamespace as N
        d = lambda day: datetime.fromisoformat(day + "T12:00:00+00:00")
        mk = lambda a, b, day: N(is_completed=True, scheduled_at=d(day), tour="atp", player1_name=a,
                                player2_name=b, stats={}, tournament_level="challenger")
        ms = [mk("Old Detail", "Sets Only", "2026-06-01"), mk("New Guy", "Fresh Two", "2026-12-10")]
        reg = {"players": {"old detail": {"done": True, "fetched_at": "2026-05-01", "detail": True},
                           "sets only": {"done": True, "fetched_at": "2026-05-01", "detail": False}}}
        q = [x[0] for x in h.plan(ms, reg, d("2026-12-13"))]
        self.assertEqual(q[0], "old detail")
        self.assertEqual(q[-1], "sets only")

    def test_no_gain_cooldown_is_terminal_until_new_match(self):
        from types import SimpleNamespace as N
        d = lambda day: datetime.fromisoformat(day + "T12:00:00+00:00")
        mk = lambda day: N(is_completed=True, scheduled_at=d(day), tour="wta", player1_name="Ann Cool",
                           player2_name="Bea Cool", stats={}, tournament_level="wta")
        reg = {"players": {"ann cool": {"done": False, "before": "2026-09-01", "fetched_at": "2026-12-12",
                                        "cooldown_until": "2026-12-19T00:00:00+00:00"}}}
        q = [x[0] for x in h.plan([mk("2026-12-01")], reg, d("2026-12-13"))]
        self.assertNotIn("ann cool", q)
        q = [x[0] for x in h.plan([mk("2026-12-13")], reg, d("2026-12-14"))]
        self.assertIn("ann cool", q)   # new match reopens the player

    def test_level_weight_order(self):
        w = h.level_weight
        self.assertGreater(w("ATP"), w("Challenger"))
        self.assertGreater(w("WTA 125"), w("ITF Women"))
        self.assertEqual(w("ITF Men"), 1)
        self.assertEqual(w("masters 1000"), 25)


if __name__ == "__main__":
    unittest.main()
