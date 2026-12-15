import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from odds_snapshot import (
    MAX_PROP_CALLS, MAX_RAPID_CALLS, PROP_MARKETS, allowed, collect,
    collect_prop, days_in_window, prop_slot, rapid_rows, slot_start,
)

NOW = datetime(2026, 12, 12, 10, tzinfo=timezone.utc)


def native_event(i=1, now=NOW):
    return dict(id=str(i), startTimestamp=int((now + timedelta(hours=4)).timestamp()),
                status={"type": "notstarted"}, homeTeam={"id": str(i * 2), "name": "A"},
                awayTeam={"id": str(i * 2 + 1), "name": "B"})


def market(mid=1, **kwargs):
    choices = [dict(name="1", fractionalValue="2/3"), dict(name="2", fractionalValue="6/5")]
    if mid == 12:
        choices = [dict(name=side, choiceGroup="22.5", fractionalValue="9/10")
                   for side in ("Over", "Under")]
    return dict(marketId=mid, choices=choices, **kwargs)


class FakeRapid:
    def __init__(self, *, failure=False, seen=False, n=80):
        self.request_count = 0
        self.failure = failure
        self.seen = seen
        self.events = [native_event(i) for i in range(1, n + 1)]

    def hit(self):
        self.request_count += 1
        if self.failure:
            raise RuntimeError("offline simulated provider failure")

    def category_events(self, category, day):
        self.hit()
        return self.events

    def events_with_odds_for_status_day(self, day):
        self.hit()
        return {"odds": {event["id"]: market() for event in self.events}}

    def event_odds(self, eid, provider):
        self.hit()
        assert provider == 1
        markets = [market(1), market(11), market(12)]
        if self.seen:
            markets.append(market(99, marketName="Total sets"))
        return {"eventId": eid, "markets": markets}


def prop_event(i=1, now=NOW):
    return dict(id=str(i), home_team="A", away_team="B",
                commence_time=(now + timedelta(hours=4)).isoformat(),
                bookmakers=[dict(key="book", markets=[
                    dict(key="player_aces", outcomes=[dict(name="Over", price=-150, point=5.5)]),
                    dict(key="h2h", outcomes=[dict(name="A", price=-150)]),
                    dict(key="total_games", outcomes=[dict(name="Over", price=-150, point=22.5)]),
                    dict(key="total_sets", outcomes=[dict(name="Over", price=-150, point=2.5)]),
                ])])


class SnapshotTest(unittest.TestCase):
    def test_primary_winners_details_and_per_provider_caps(self):
        urls = []
        def fetch(url):
            urls.append(url)
            markets = set(parse_qs(urlsplit(url).query)["markets"][0].split(","))
            self.assertEqual(markets, PROP_MARKETS | {"h2h"})
            if "/events/" in url:
                return prop_event(int(url.split("/events/")[1].split("/")[0])), 900
            return [prop_event(i) for i in range(1, 81)], 900
        fake = FakeRapid()
        report = collect(slot_start(NOW), fake, fetch, lambda: NOW)
        self.assertIsNone(report["rapidapi"]["error"])
        self.assertIsNone(report["propline"]["error"])
        self.assertEqual(fake.request_count, MAX_RAPID_CALLS)
        self.assertEqual(len(urls), MAX_PROP_CALLS)
        self.assertLessEqual(MAX_RAPID_CALLS * 49, 2000)
        self.assertLessEqual(MAX_PROP_CALLS * 25, 400)
        rapid = [r for r in report["rows"] if r["provider"] == "rapidapi"]
        prop = [r for r in report["rows"] if r["provider"] == "propline"]
        self.assertEqual(len([r for r in rapid if r["market"] == "h2h"]), 160)
        self.assertTrue(any(r["market"] == "first_set_winner" for r in rapid))
        self.assertTrue(any(r["market"] == "total_games" and r["line"] == 22.5 for r in rapid))
        self.assertTrue(all(r["bookmaker"] is None for r in rapid))
        self.assertTrue(all(r["market"] in PROP_MARKETS | {"h2h"} for r in prop))
        self.assertEqual(len([r for r in prop if r["market"] != "h2h"]), 160)  # bulk/detail duplicates, fixed clock
        self.assertEqual(len([r for r in prop if r["market"] == "h2h"]), 80)   # secondary, provider-tagged
        self.assertTrue(all(r["odds"] == 1.666667 for r in prop))

    def test_positive_primary_market_evidence_removes_prop_market(self):
        def fetch(url):
            query = parse_qs(urlsplit(url).query)["markets"][0].split(",")
            self.assertNotIn("total_sets", query)
            return [prop_event()], 250
        report = collect(slot_start(NOW), FakeRapid(seen=True, n=1), fetch, lambda: NOW)
        self.assertEqual(report["propline"]["requests"], 1)
        self.assertNotIn("total_sets", [r["market"] for r in report["rows"]])
        self.assertIn("total_sets", report["rapidapi"]["blocked_prop"])

    def test_primary_error_still_captures_tagged_propline(self):
        # Owner 2026-12-15: a RapidAPI failure keeps the PropLine capture;
        # every such row stays provider="propline", never primary evidence.
        def fetch(url):
            return [prop_event()], 900
        report = collect(slot_start(NOW), FakeRapid(failure=True), fetch, lambda: NOW)
        self.assertEqual(report["rapidapi"]["requests"], 1)
        self.assertGreaterEqual(report["propline"]["requests"], 1)
        self.assertEqual(report["propline"]["diagnostics"]["primary_error"], report["rapidapi"]["error"])
        self.assertTrue(all(r["provider"] == "propline" for r in report["rows"]))

    def test_propline_reserve_and_hour_and_no_retry_on_failure(self):
        calls = []
        def fetch(url):
            calls.append(url)
            if len(calls) > 1:
                self.fail("250 reserve prevents detail")
            return [prop_event()], 250
        r = collect_prop(slot_start(NOW), fetch=fetch, clock=lambda: NOW)
        self.assertEqual(r["requests"], 1)
        self.assertEqual(r["remaining"], 250)
        later = NOW + timedelta(minutes=30)
        r = collect_prop(slot_start(later), fetch=fetch, clock=lambda: later)
        self.assertEqual(r["requests"], 0)
        def fail(url):
            raise RuntimeError("429")
        r = collect_prop(slot_start(NOW), fetch=fail, clock=lambda: NOW)
        self.assertEqual(r["requests"], 1)
        self.assertIsNotNone(r["error"])

    def test_morning_protection_cet_cest_and_evening(self):
        for month, hour in ((12, 4), (7, 3)):
            now = datetime(2026, month, 12, hour, 30, tzinfo=timezone.utc)
            self.assertFalse(allowed(now))
            self.assertFalse(allowed(now + timedelta(minutes=45)))
            self.assertTrue(allowed(now + timedelta(minutes=46)))
            evening = now + timedelta(hours=17, minutes=30)
            self.assertFalse(prop_slot(slot_start(evening), evening))
        self.assertGreaterEqual(len(days_in_window(slot_start(NOW))), 3)

    def test_live_suspended_and_incomplete_prices_rejected(self):
        identity = ("1", NOW + timedelta(hours=1), "2", "3", "A", "B")
        self.assertFalse(rapid_rows(market(isLive=True), identity, NOW, "bulk"))
        self.assertFalse(rapid_rows(market(suspended=True), identity, NOW, "bulk"))
        bad = market()
        bad["choices"].pop()
        self.assertFalse(rapid_rows(bad, identity, NOW, "bulk"))
        self.assertFalse(rapid_rows(market(), identity, NOW + timedelta(hours=2), "bulk"))

    def test_duplicate_slot_capture_no_cross_provider_id_join(self):
        r = collect(slot_start(NOW), FakeRapid(n=1), lambda _: ([prop_event()], 250), lambda: NOW)
        self.assertIn("rapidapi:1", {x["match_id"] for x in r["rows"]})
        self.assertIn("propline:1", {x["match_id"] for x in r["rows"]})


class CoverageTest(unittest.TestCase):
    def test_schedule_order_and_distinct_causes(self):
        from collections import Counter
        from odds_snapshot import resolve_schedule
        original = native_event()
        for change, reason in [
            (dict(homeTeam={}), "incomplete"),
            (dict(status={"type": "finished"}), "non_prematch"),
            (dict(startTimestamp=original["startTimestamp"] + 1), "start_conflicts"),
            (dict(homeTeam={"id": "8", "name": "A"}), "side_conflicts"),
            (dict(homeTeam={"id": "2", "name": "Alias"}), "name_only"),
        ]:
            events = [original, dict(original, **change)]
            diagnostics = Counter()
            result = resolve_schedule(events, NOW, diagnostics)
            self.assertEqual(result, resolve_schedule(reversed(events), NOW, Counter()))
            self.assertEqual(bool(result), reason == "name_only")
            self.assertEqual(diagnostics[reason], 1)

    def test_missing_first_across_rotation_boundaries(self):
        from odds_snapshot import detail_order
        for offset in range(50):
            order = list(detail_order({"1", "2", "3", "4"}, {"1", "3"},
                                      NOW + timedelta(minutes=30 * offset), 1))
            self.assertEqual(set(order[:2]), {"2", "4"})

    def test_recovery_and_bulk_errors(self):
        from odds_snapshot import collect_rapid
        client = FakeRapid(n=3)
        responses = iter([None, {"odds": {"1": market(), "2": {"marketId": 1}}}])
        client.events_with_odds_for_status_day = lambda day: next(responses, {"odds": {}})
        result = collect_rapid(NOW, client, lambda: NOW)
        self.assertIsNone(result["error"])
        counts = result["diagnostics"]
        self.assertEqual(counts["bulk_unavailable"], 1)
        self.assertEqual(counts["bulk_unusable_pair"], 1)
        self.assertEqual(counts["bulk_no_h2h"], 1)
        self.assertEqual(counts["detail_new_winners"], 2)
        self.assertTrue(counts["coverage_target_met"])


class DetailFailureTest(unittest.TestCase):
    def test_detail_errors_are_isolated_or_fail_closed(self):
        from unittest.mock import patch
        from odds_snapshot import collect_rapid
        with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "api"), *sys.path]):
            from tbt.errors import ProviderError
        for code, retry, fatal in [(404, 0, False), (503, 1, False), (429, 0, True), (403, 0, True)]:
            client = FakeRapid()
            original = client.event_odds
            calls = []

            def detail(eid, provider):
                calls.append(eid)
                if len(calls) == 1:
                    client.hit()
                    raise ProviderError(f"RapidAPI HTTP {code} for private")
                return original(eid, provider)

            client.event_odds = detail
            with patch("odds_snapshot.time.sleep"):
                report = collect_rapid(NOW, client, lambda: NOW)
            self.assertEqual(bool(report["error"]), fatal)
            self.assertEqual(report["diagnostics"].get("detail_retries", 0), retry)
            self.assertLessEqual(client.request_count, MAX_RAPID_CALLS)
            self.assertNotIn("private", str(report))
            if fatal:
                self.assertEqual(len(calls), 1)
            else:
                self.assertEqual(calls[0] == calls[1], bool(retry))


if __name__ == "__main__":
    unittest.main()


class LockWaitTest(unittest.TestCase):
    def test_wait_then_verify_before_create_and_release(self):
        from unittest.mock import patch
        import odds_snapshot as s
        import cdb_global_writer_lock as lock
        events = []

        def acquire(repo, state, **kwargs):
            self.assertEqual(kwargs, dict(wait_seconds=600, interval_seconds=10))
            state.touch()
            events.append("owned")

        with (patch.object(lock, "acquire", acquire),
              patch.object(lock, "verify", lambda *_: events.append("verify")),
              patch.object(lock, "release", lambda *_: events.append("release")),
              patch.object(s, "put_new", lambda *_: events.append("create"))):
            s.locked_put(s.DATA_REPOSITORY, "data/odds-snapshot/v1/test", b"")
        self.assertEqual(events, ["owned", "verify", "create", "release"])


    def test_reserved_slot_has_shorter_wait(self):
        from unittest.mock import patch
        import odds_snapshot as s
        with patch("cdb_global_writer_lock.acquire", side_effect=RuntimeError("busy")) as acquire:
            with self.assertRaisesRegex(RuntimeError, "busy"):
                s.locked_put(s.DATA_REPOSITORY, "slot.reserved", b"")
            self.assertEqual(acquire.call_args.kwargs["wait_seconds"], 180)


class DetailDiagnosticsTest(unittest.TestCase):
    def test_missing_and_suspended_responses(self):
        from odds_snapshot import collect_rapid
        client = FakeRapid(n=3)
        responses = iter([{}, {"isLive": True}, {"error": "unavailable"}])
        client.event_odds = lambda *_: next(responses)
        diagnostics = collect_rapid(NOW, client, lambda: NOW)["diagnostics"]
        for reason in ("empty_response", "suspended_or_live", "provider_error_body"):
            self.assertEqual(diagnostics["detail_" + reason], 1)
        self.assertEqual(diagnostics["bulk_pairs_0_6h"], 3)
