import os
import sys
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / p) for p in ("api", "scripts")]
os.environ.setdefault("GH_TOKEN", "x")
import propline_odds_snapshot as s  # noqa: E402

PAYLOAD = [{"id": "e1", "commence_time": "2026-12-14T10:00:00Z", "home_team": "A", "away_team": "B",
            "tour": "ATP", "bookmakers": [{"key": "dk", "markets": [
                {"key": "h2h", "outcomes": [{"name": "A", "price": -150}, {"name": "B", "price": 120}]},
                {"key": "totals", "outcomes": [{"name": "Over", "point": 2.5, "price": 110},
                                               {"name": "Under", "point": 2.5, "price": None}]}]}]}]


class Flatten(unittest.TestCase):
    def test_quotes(self):
        meta, flat = s.quotes(PAYLOAD)
        self.assertEqual(meta["e1"]["tour"], "ATP")
        self.assertEqual(flat[("e1", "dk", "h2h", "A", None)], -150)
        self.assertEqual(flat[("e1", "dk", "totals", "Over", "2.5")], 110)
        self.assertEqual(len(flat), 3)

    def test_wrapped_and_bad(self):
        self.assertEqual(len(s.quotes({"data": PAYLOAD})[1]), 3)
        self.assertEqual(s.quotes({"message": "x"}), ({}, {}))


class Keys(unittest.TestCase):
    def test_pick_most_remaining_with_reserve(self):
        self.assertEqual(s.pick_key({"B": 1, "K": 1}, {"B": 900, "K": 950}), "K")
        self.assertIsNone(s.pick_key({"B": 1}, {"B": s.RESERVE}))


if __name__ == "__main__":
    unittest.main()
