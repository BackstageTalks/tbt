"""Synthetic fixtures only: no API, secret reads, CDB or network."""
import copy
import unittest

from apish_transport_replay import ProbeError, comparable_fetch_lag, run, summarize


def args():
    return {
        "request_id": "d8449cfd-1234-abcd-23ab-89b1927055ac",
        "route": "/tennisabstract/v1/matches", "http_status": 200,
        "params": {"player": "Fake A", "tour": "wta", "limit": 500, "raw": 0, "career": "true"},
        "player_slug": "FakeA",
    }


def row(mid="1"):
    return {
        "match_id": mid, "date": "2025-01-03", "tournament": "Demo Challenger",
        "round": "R16", "score": "6-4 6-2", "result": "win", "level": "C",
        "opponent": {"slug": "SensitiveFixture", "name": "Sensitive Fixture"},
        "stats": {"aces": 0, "double_faults": 2, "first_serves_in": 31},
        "opponent_stats": {"aces": 2, "double_faults": None},
    }


def page():
    return {
        "player": {"slug": "FakeA", "tour": "wta"}, "matches": [row()],
        "includes_full_career": True, "applied_filters": {"year": None, "level": None},
        "count": 1, "credits_used": 1,
    }


class ProbeTests(unittest.TestCase):
    def forbidden(self, *_):
        self.fail("unexpected marketplace call")

    def test_replay_only(self):
        def replay(rid, key):
            self.assertEqual((rid, key), (args()["request_id"], "test-key"))
            return page()
        report = run(args(), "test-key", replay=replay, rapid=self.forbidden)
        self.assertEqual(report["direct_rows"], 1)
        self.assertEqual(report["marketplace_requests"], 0)

    def test_fail_closed_before_marketplace(self):
        for edit in ("path", "history", "key", "filters", "slug", "count", "offset", "empty"):
            with self.subTest(edit=edit):
                a, p = args(), page()
                if edit == "path":
                    a["route"] = "/other/data"
                if edit == "history":
                    a["params"].pop("career")
                if edit == "filters":
                    p["applied_filters"]["year"] = 2025
                if edit == "slug":
                    p["player"]["slug"] = "DifferentPlayer"
                if edit == "count":
                    p["count"] = 0
                if edit == "offset":
                    a["params"]["offset"] = 500
                if edit == "empty":
                    p["matches"][0].pop("opponent")
                with self.assertRaises(ProbeError):
                    run(a, None if edit == "key" else "test-key", True,
                        replay=lambda *_: p, rapid=self.forbidden)

    def test_replay_failure_does_not_spend(self):
        def replay(*_):
            raise ProbeError("replay_http_410")
        with self.assertRaisesRegex(ProbeError, "replay_http_410"):
            run(args(), "test-key", True, replay=replay, rapid=self.forbidden)

    def test_rapid_only_after_replay_with_identical_query(self):
        events = []
        def replay(*_):
            events.append("replay")
            return page()
        def rapid(params):
            events.append("market")
            self.assertEqual(params, args()["params"])
            p = page()
            p["matches"][0]["opponent_stats"]["aces"] = 3
            p["matches"][0]["opponent_stats"]["double_faults"] = 0
            return p, {"limit": 50, "remaining": 48}
        report = run(args(), "test-key", True, replay=replay, rapid=rapid)
        self.assertEqual(events, ["replay", "market"])
        self.assertEqual(report["cells"]["aces"], {"same": 1, "value_conflict": 1})
        self.assertEqual(report["cells"]["double_faults"], {"same": 1, "only_rapid": 1})
        self.assertNotIn("Sensitive", str(report))
        self.assertNotIn("Fake", str(report))

    def test_fetch_separation_does_not_infer_missing_as_of(self):
        a = {"fetched_at": "2026-12-15T22:43:09Z"}
        self.assertEqual(comparable_fetch_lag(a, {"fetched_at": "2026-12-16T00:44:09+02:00"}), 60)
        self.assertIsNone(comparable_fetch_lag(a, {"fetched_at": "2026-12-15T22:43:09"}))
        self.assertIsNone(comparable_fetch_lag(a, {}))

    def test_identity_conflicts_duplicates_and_bad_numeric_types(self):
        a = [row("valid"), row("duplicate"), row("duplicate"), row("conflict"), row("missing")]
        b = copy.deepcopy(a[:2]) + [row("conflict")]
        b[0]["stats"]["aces"] = True
        b[2]["round"] = "SF"
        a[-1]["opponent"].pop("slug")
        report = summarize(a, b)
        self.assertEqual(report["matched"], 1)
        self.assertEqual(report["identity_conflicts"], 1)
        self.assertEqual(report["direct_duplicate_ids"], 1)
        self.assertEqual(report["direct_rows_missing_identity"], 1)
        self.assertEqual(report["cells"]["aces"], {"same": 1, "invalid": 1})


if __name__ == "__main__":
    unittest.main()
