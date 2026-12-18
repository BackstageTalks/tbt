import importlib.util
import io
import json
import unittest
from datetime import datetime, timezone
from unittest import mock
from urllib.error import HTTPError
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "closeout", Path(__file__).resolve().parents[1] / "scripts/propline_nightly_closeout.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class CloseoutContractTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(mod, "MAX_CALLS", 750))
        self.enterContext(mock.patch.object(mod, "TOKEN", "offline"))
        self.enterContext(mock.patch.dict(mod.os.environ, {"PROPL_B": "b", "PROPL": "p"}, clear=True))
        self.enterContext(mock.patch.object(mod, "now", return_value=datetime(
            2026, 10, 11, 22, tzinfo=timezone.utc)))
        self.enterContext(mock.patch.object(mod.time, "sleep"))
        self.enterContext(mock.patch.dict(mod.STATE, dict(calls=0, remaining=None, reason="", batches=0),
                                          clear=True))
        mod.DATA.clear()
        self.addCleanup(mod.DATA.clear)
        self.client = mod.CloseoutClient({"PROPL_B": "b"})

    def test_workflow_only_collects_odds_and_preserves_private_observations(self):
        workflow = (Path(__file__).resolve().parents[1] /
                    ".github/workflows/propline-nightly-closeout.yml").read_text(
                        encoding="utf-8")
        self.assertIn("python scripts/propline_nightly_closeout.py", workflow)
        self.assertNotIn("propline_nightly_cdb.py", workflow)
        self.assertNotIn("CLOSEOUT_GAP_TARGETS", workflow)
        self.assertNotIn("actions/upload-artifact", workflow)
        self.assertIn("python -m tbt.providers.quota_sample", workflow)
        self.assertIn("group: propline-nightly-closeout", workflow)
        for suffix in ("B", "M", "K", "D", "L", "BT"):
            self.assertIn(f"secrets.PROPL_{suffix} ", workflow)

    def test_utc_cutoff_excludes_new_quota(self):
        self.assertTrue(mod.allowed(datetime(2026, 10, 10, 12, 0, tzinfo=timezone.utc)))
        self.assertFalse(mod.allowed(datetime(2026, 10, 10, 6, 29, tzinfo=timezone.utc)))
        self.assertTrue(mod.allowed(datetime(2026, 10, 10, 21, 0, tzinfo=timezone.utc)))
        self.assertTrue(mod.allowed(datetime(2026, 10, 10, 22, 0, tzinfo=timezone.utc)))
        self.assertFalse(mod.allowed(datetime(2026, 10, 10, 23, 55, tzinfo=timezone.utc)))
        self.assertFalse(mod.allowed(datetime(2026, 10, 11, 0, 0, tzinfo=timezone.utc)))

    def test_git_blob_sha_uses_nul_byte(self):
        import hashlib
        payload = b"test"
        expected = hashlib.sha1(b"blob 4" + bytes([0]) + payload).hexdigest()
        self.assertEqual(mod.blob_sha(payload), expected)

    @staticmethod
    def response(data, remaining=500):
        response = io.BytesIO(json.dumps(data).encode())
        response.headers = {"X-Daily-Remaining": str(remaining), "X-Daily-Reset": "2000000000"}
        return response

    def test_run_cap_counts_rejected_attempt_before_failover(self):
        client = mod.CloseoutClient({"PROPL_B": "b", "PROPL": "p"})
        client.max_calls = 1
        with mock.patch.object(mod.urllib.request, "urlopen",
                               side_effect=HTTPError("offline", 429, "", {}, None)) as send:
            self.assertIsNone(client.get("/sports/tennis/odds"))
            self.assertEqual(send.call_count, 1)
            self.assertEqual(mod.STATE["reason"], "run_cap")

    def test_exhausted_provider_quota_stops(self):
        self.client.remaining = 0
        with mock.patch.object(mod.urllib.request, "urlopen") as send:
            self.assertIsNone(self.client.get("/sports/tennis/odds"))
            self.assertEqual(mod.STATE["reason"], "accounts_exhausted")
            send.assert_not_called()

    def test_provider_reset_margin_blocks_next_attempt(self):
        with mock.patch.dict(mod.STATE, reset_at=1300), mock.patch.object(mod.time, "time", return_value=1000), \
             mock.patch.object(mod.urllib.request, "urlopen") as send:
            self.assertIsNone(self.client.get("/sports/tennis/odds"))
            send.assert_not_called()
            self.assertEqual(mod.STATE["reason"], "quota_reset_cutoff")

    def test_closeout_stops_at_reserved_provider_remaining_and_no_retry(self):
        response = self.response({"events": []}, mod.EVENING_ARCHIVE_REMAINING_RESERVE)
        with mock.patch.object(mod.urllib.request, "urlopen", return_value=response) as send:
            self.assertEqual(self.client.get("/sports/tennis/odds"), {"events": []})
            self.assertIsNone(self.client.get("/sports/tennis/events/123/odds"))
            self.assertEqual(send.call_count, 1)
            self.assertEqual(mod.STATE["calls"], 1)
            self.assertEqual(mod.STATE["remaining"], mod.EVENING_ARCHIVE_REMAINING_RESERVE)

    def test_shared_pool_moves_only_on_account_stop_primary_last(self):
        client = mod.CloseoutClient(dict(PROPL_B="b", PROPL_M="m", PROPL_K="k",
                                         PROPL_D="d", PROPL_L="p", PROPL_BT="b", PROPL="p"))
        replies = [HTTPError("offline", code, "", {}, None) for code in (401, 403, 429)]
        replies += [self.response({"events": []}, mod.EVENING_ARCHIVE_REMAINING_RESERVE),
                    self.response({"events": []})]
        with mock.patch.object(mod.urllib.request, "urlopen", side_effect=replies), \
             mock.patch.object(mod, "observe_quota") as observe:
            self.assertEqual(client.get("/sports/tennis/odds"), {"events": []})
            self.assertEqual(client.get("/sports/tennis/odds"), {"events": []})
            self.assertEqual([call.args[0] for call in observe.call_args_list],
                             ["propB", "propM", "propK", "propD", "prop"])
            self.assertEqual(mod.STATE["calls"], 5)

    def test_bulk_outage_does_not_spend_another_key_or_hide_missing_board(self):
        for error in (HTTPError("offline", 502, "", {}, None), TimeoutError()):
            with self.subTest(error=type(error)), \
                 mock.patch.object(mod.urllib.request, "urlopen", side_effect=error) as send:
                with self.assertRaisesRegex(RuntimeError, "Nightly board unavailable"):
                    mod.collect()
                self.assertEqual(send.call_count, 1)
                self.assertEqual(mod.DATA, [])

    def test_unique_priced_tennis_markets_prioritized_over_generic_odds(self):
        self.assertEqual(
            mod.SPECIAL_MARKETS,
            ("player_break_points_won", "total_tiebreaks", "total_aces",
             "player_games_won"),
        )
        self.assertTrue(set(mod.SPECIAL_MARKETS).issubset(mod.MARKETS))
        self.assertLess(mod.odds_priority({"player_break_points_won"}),
                        mod.odds_priority({"player_aces"}))
        self.assertLess(mod.odds_priority({"total_tiebreaks"}),
                        mod.odds_priority({"h2h"}))
        self.assertLess(mod.odds_priority({"total_aces"}),
                        mod.odds_priority({"totals"}))
        self.assertEqual(mod.odds_priority(set()), len(mod.MARKETS))
        self.assertEqual(mod.MAX_CALLS, 750)

    def test_odds_only_preserves_bulk_and_nearest_missing_props_with_or_without_gap_file(self):
        board = {"events": [
            {"id": "11", "commence_time": "2026-10-12T03:00:00Z"},
            {"id": "22", "commence_time": "2026-10-12T02:00:00Z",
             "bookmakers": [{"markets": [{"key": "player_aces"}]}]},
            {"id": "33", "commence_time": "2026-10-11T19:00:00Z"},
            {"id": "44", "commence_time": "2026-10-12T01:00:00Z"},
        ]}
        for gap in ("", "unused.json"):
            stored = []
            mod.STATE.update(calls=0, reason="")
            def save(*args):
                stored.extend(mod.DATA)
                mod.DATA.clear()

            replies = [self.response(board), self.response({"id": "44"}), self.response({"id": "11"})]
            with self.subTest(gap=gap), mock.patch.dict(mod.os.environ, {"CLOSEOUT_GAP_TARGETS": gap}), \
                 mock.patch.object(mod, "save", side_effect=save), \
                 mock.patch.object(mod.urllib.request, "urlopen", side_effect=replies) as send:
                mod.collect()
            urls = [call.args[0].full_url for call in send.call_args_list]
            self.assertEqual([url.split("?")[0].removeprefix(mod.API) for url in urls],
                             ["/sports/tennis/odds", "/sports/tennis/events/44/odds",
                              "/sports/tennis/events/11/odds"])
            for url in urls:
                query = mod.urllib.parse.parse_qs(mod.urllib.parse.urlsplit(url).query)
                self.assertEqual(query["markets"], [",".join(mod.MARKETS)])
            self.assertEqual(stored[0]["payload"], board)
            self.assertEqual([r["stage"] for r in stored], ["odds_bulk"] + ["odds"] * 5)
            self.assertEqual([r["event_id"] for r in stored[1:]], ["11", "22", "44", "44", "11"])
            self.assertTrue(all(r["captured_at_utc"] for r in stored))
            self.assertEqual(stored[-1]["source"], "event_detail")
            self.assertEqual(stored[-1]["odds"], {"id": "11"})

    def test_preserves_hundred_detail_cap_and_archives_batches(self):
        board = [{"id": str(i), "commence_time": "2026-10-12T01:00:00Z"} for i in range(120)]
        sizes = []

        def save(*args):
            sizes.append(len(mod.DATA))
            mod.DATA.clear()

        replies = [self.response(board)] + [self.response({"bookmakers": []}) for _ in range(100)]
        with mock.patch.object(mod, "save", side_effect=save), \
             mock.patch.object(mod.urllib.request, "urlopen", side_effect=replies) as send:
            mod.collect()
        self.assertEqual(send.call_count, 101)
        self.assertEqual(sizes[:5], [121, 25, 25, 25, 25])

    def test_persistence_retries_transient_github_503(self):
        transient = HTTPError("https://api.github.com/x", 503, "unavailable", {}, None)
        response = mock.MagicMock()
        response.__enter__.return_value = io.BytesIO(b'{"sha": "a"}')
        with mock.patch.object(mod.urllib.request, "urlopen",
                               side_effect=[transient, response]) as urlopen, \
             mock.patch.object(mod.time, "sleep") as nap:
            result = mod.github("research/test.json.gz")
        self.assertEqual(result, {"sha": "a"})
        self.assertEqual(urlopen.call_count, 2)
        nap.assert_called_once()

    def test_save_batch_preserves_on_readback_failure(self):
        mod.DATA.append({"event_id": "123", "odds": {"bookmakers": []}})
        with mock.patch.object(mod, "github", return_value=None), \
             mock.patch.object(mod.time, "sleep"), \
             mock.patch("pathlib.Path.write_bytes", return_value=1):
            with self.assertRaisesRegex(RuntimeError, "read-back FAILED"):
                mod.save("2026-10-10", "123")
        self.assertEqual(len(mod.DATA), 1)
        self.assertEqual(mod.STATE["batches"], 0)


if __name__ == "__main__":
    unittest.main()
