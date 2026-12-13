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


if __name__ == "__main__":
    unittest.main()
