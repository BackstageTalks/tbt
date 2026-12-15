import os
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

    def test_duplicates_dropped(self):
        self.assertEqual(h.accounts(dict(PROPL_B="x", PROPL_M="x", PROPL_D="d")), {"D": "d"})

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
        h.time.sleep = lambda s: None
        h.n.now = lambda: datetime(2026, 12, 13, 12, tzinfo=timezone.utc)

    def test_round_robin_and_429_disables_key(self):
        c = FakeClient([FakeResp(429), FakeResp(200, 900), FakeResp(200, 899)])
        b = h.Budget({"B": "b", "K": "k"}, c, 100)
        b.get("x", {}); b.get("x", {}); b.get("x", {})
        self.assertEqual(b.left["B"], 0)
        self.assertEqual(c.used, ["b", "k", "k"])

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


class PlanOrder(unittest.TestCase):
    def setUp(self):
        self._w = (h.COVERAGE_START, h.LAG_DAYS)
        h.COVERAGE_START, h.LAG_DAYS = "2026-01-01", 0

    def tearDown(self):
        h.COVERAGE_START, h.LAG_DAYS = self._w

    def test_coverage_window_and_weight_order(self):
        from types import SimpleNamespace as N
        d = lambda day: datetime.fromisoformat(day + "T12:00:00+00:00")
        h.cdb._valid_name = lambda x: True
        h.cdb.api_pro_gap_reason = lambda m: "gap"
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
        h.cdb._valid_name = lambda x: True
        h.cdb.api_pro_gap_reason = lambda m: "gap"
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
        h.cdb._valid_name = lambda x: True
        h.cdb.api_pro_gap_reason = lambda m: "gap"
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
