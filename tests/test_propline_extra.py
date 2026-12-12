import os
import sys
from pathlib import Path
import unittest
from unittest.mock import patch
from datetime import datetime, timezone
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import propline_evening_extra as x

NOW = datetime(2026, 12, 12, 22, tzinfo=timezone.utc)
RESET = int(NOW.timestamp()) + 7200


def fixture(i):
    return dict(id=str(i), home_team="First", away_team="Second",
                commence_time="2026-12-13T10:00:00Z", bookmakers=[])


class Extra(unittest.TestCase):
    def test_keys(self):
        self.assertEqual(x.accounts(dict(PROPL="a", PROPL_B="b")), {"B": "b"})
        self.assertFalse(x.accounts(dict(PROPL_B="b", PROPL_M="b")))
        self.assertFalse(x.accounts(dict(PROPL="b", PROPL_B="b")))

    def test_dedup(self):
        self.assertEqual(x.candidates([fixture(1)] * 2, NOW), [fixture(1)])
        self.assertFalse(x.candidates([fixture(1), dict(fixture(1), home_team="Other")], NOW))

    def simulate(self, response, priced=False, now=NOW):
        with patch.object(x.time, "sleep"), patch.object(x.night, "now", return_value=now), \
             patch.object(x, "fetch", side_effect=response), \
             patch.object(x, "quotes", return_value={1} if priced else set()):
            return x.collect(map(fixture, range(1, 2004)), {"B": "b", "M": "m"},
                             "2026-12-12", lambda *args: None)

    def test_cap(self):
        def answer(key, i):
            return fixture(i), 1000 - (int(i)+1)//2, RESET
        self.assertEqual([s["attempts"] for s in self.simulate(answer, True).values()], [1000, 1000])
        self.assertEqual([s["attempts"] for s in self.simulate(answer).values()], [10, 10])
        self.assertEqual(self.simulate(answer, now=NOW.replace(hour=23, minute=55))["B"]["attempts"], 0)

    def test_cached_counter(self):
        stats = self.simulate(lambda k, i: (fixture(i), 999, RESET), True)
        self.assertEqual(stats["M"]["remaining"], 0)
        self.assertEqual(stats["B"]["attempts"], 1000)

    def test_stop(self):
        for code in (429, 502):
            stats = self.simulate(HTTPError("test", code, "", {}, None))
            self.assertEqual(stats["M"]["attempts"], 0)
        self.assertEqual(self.simulate(lambda k, i: (fixture(i), 1000-int(i), RESET))["B"]["stop"],
                         "quota_anomaly")
        self.assertEqual(self.simulate(lambda k, i: (fixture(i), 999, RESET-7200))["B"]["stop"],
                         "quota_anomaly")

    def test_rerun(self):
        with patch.dict(os.environ, dict(GITHUB_RUN_ID="1", BOARD_RUN="2", GITHUB_RUN_ATTEMPT="2", PROPL_B="b")), \
             patch.object(x.night, "TOKEN", "test"), patch.object(x.night, "now", return_value=NOW), \
             patch.object(x, "board", return_value=[]), patch.object(x.night, "github", return_value={ "sha": "exists" }), \
             patch.object(x, "collect") as collect:
            x.main()
            collect.assert_not_called()

    def test_normal_combined_receipts_and_archive_order(self):
        workflow = (Path(__file__).resolve().parents[1] /
                    ".github/workflows/propline-nightly-closeout.yml").read_text()
        self.assertIn("needs: archive", workflow)
        self.assertIn("vars.PROPL_EXTRA_DISABLED != 'true'", workflow)
        self.assertGreaterEqual(x.night.EVENING_ARCHIVE_REMAINING_RESERVE, 30)
        with patch.dict(os.environ, dict(GITHUB_RUN_ID="1", BOARD_RUN="", GITHUB_RUN_ATTEMPT="1",
                                         PROPL="a", PROPL_B="b", PROPL_M="m")), \
             patch.object(x.night, "TOKEN", "test"), patch.object(x.night, "now", return_value=NOW), \
             patch.object(x, "board", return_value=[]), patch.object(x.night, "github", return_value=None), \
             patch.object(x.Path, "read_text", side_effect=['{"calls":1,"remaining":100,"reason":"done"}',
                                                            '{"counts":{},"cdb_updated":false}']), \
             patch.object(x, "store") as store:
            x.main()
            self.assertEqual(len(store.call_args_list), 4)
            self.assertIn("/A/", store.call_args_list[0].args[0])
            self.assertIn("/B/", store.call_args_list[2].args[0])
            self.assertIn("/M/", store.call_args_list[3].args[0])
