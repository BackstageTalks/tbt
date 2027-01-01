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


def setUpModule():
    """The single-match lane is off in production; its guards stay tested for a later probe."""
    import odds_snapshot
    odds_snapshot.SUPPLEMENT_DETAILS = True


def tearDownModule():
    import odds_snapshot
    odds_snapshot.SUPPLEMENT_DETAILS = False


class DailyBoardOnlyTest(unittest.TestCase):
    def test_no_single_match_requests_and_a_short_window_between_full_scans(self):
        import odds_snapshot
        from odds_snapshot import CATEGORIES, collect_rapid, window_hours
        self.assertEqual([window_hours(NOW.replace(hour=h, minute=m)) for h, m in ((0, 0), (12, 0), (12, 30), (13, 0))],
                         [48, 48, 12, 12])
        odds_snapshot.SUPPLEMENT_DETAILS = False
        try:
            for hour in (12, 13, 21):
                slot = NOW.replace(hour=hour, minute=0)
                client = FakeRapid()
                client.events = [dict(e, startTimestamp=int((slot + timedelta(hours=5)).timestamp())) for e in client.events]
                report = collect_rapid(slot, client, lambda: slot)
                days = days_in_window(slot, window_hours(slot))
                self.assertIsNone(report["error"])
                self.assertEqual(client.request_count, len(days) * (len(CATEGORIES) + 1))
                self.assertEqual(len(report["rows"]), 2 * len(client.events))
        finally:
            odds_snapshot.SUPPLEMENT_DETAILS = True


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
                self.fail("the board already carries every market")
            return [prop_event(i) for i in range(1, 81)], 900
        fake = FakeRapid()
        report = collect(slot_start(NOW), fake, fetch, lambda: NOW)
        self.assertIsNone(report["rapidapi"]["error"])
        self.assertIsNone(report["propline"]["error"])
        self.assertEqual(fake.request_count, MAX_RAPID_CALLS)
        self.assertEqual(len(urls), MAX_PROP_CALLS)
        self.assertLessEqual(MAX_RAPID_CALLS * 49, 2000)
        self.assertEqual(MAX_PROP_CALLS, 1)
        rapid = [r for r in report["rows"] if r["provider"] == "rapidapi"]
        prop = [r for r in report["rows"] if r["provider"] == "propline"]
        self.assertEqual(len([r for r in rapid if r["market"] == "h2h"]), 160)
        self.assertTrue(any(r["market"] == "first_set_winner" for r in rapid))
        self.assertTrue(any(r["market"] == "total_games" and r["line"] == 22.5 for r in rapid))
        self.assertTrue(all(r["bookmaker"] is None for r in rapid))
        self.assertTrue(all(r["market"] in PROP_MARKETS | {"h2h"} for r in prop))
        self.assertEqual(len([r for r in prop if r["market"] != "h2h"]), 160)  # from the single board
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
                self.fail("one board call only")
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

    def test_bounded_missing_probes_then_covered_events(self):
        from odds_snapshot import detail_order, MISSING_PROBES
        ids = {str(i) for i in range(1, 41)}
        covered = {str(i) for i in range(1, 21)}
        probed, detailed = set(), set()
        for offset in range(50):
            order = list(detail_order(ids, covered, NOW + timedelta(minutes=30 * offset)))
            self.assertEqual(set(order), ids)
            self.assertEqual(len(order), len(ids))
            self.assertFalse(set(order[:MISSING_PROBES]) & covered)
            self.assertLessEqual(set(order[MISSING_PROBES:16]), covered)
            probed.update(order[:MISSING_PROBES])
            detailed.update(order[MISSING_PROBES:16])
        self.assertEqual(probed, ids - covered)
        self.assertEqual(detailed, covered)
        self.assertEqual(len(list(detail_order({"1"}, set(), NOW))), 1)
        self.assertEqual(list(detail_order(set(), set(), NOW)), [])

    def test_tier_coverage_is_aggregate_only(self):
        from odds_snapshot import collect_rapid, tier_label
        self.assertEqual(tier_label(785, {"tournament": {"name": "ITF M15 Singapore 5 Men"}}), "M15")
        self.assertEqual(tier_label(3, {}), "category_3")
        client = FakeRapid(n=2)
        client.events[0]["tournament"] = {"name": "ITF W15 X"}
        client.events_with_odds_for_status_day = lambda day: {"odds": {"1": market()}}
        tiers = collect_rapid(NOW, client, lambda: NOW)["diagnostics"]["coverage_by_tier"]
        self.assertEqual(tiers["W15"], [1, 1])
        self.assertEqual(sum(t[0] for t in tiers.values()), 2)

    def test_recovery_and_bulk_errors(self):
        from odds_snapshot import collect_rapid
        client = FakeRapid(n=3)
        responses = iter([None, {"odds": {"1": market(), "2": {"marketId": 1}}}])
        client.events_with_odds_for_status_day = lambda day: next(responses, {"odds": {}})
        from unittest.mock import patch
        with patch("odds_snapshot.window_hours", lambda slot: 48):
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


class CreateOnlyArchiveTest(unittest.TestCase):
    def run_put(self, replies, existing):
        """replies: PUT results, existing: path lookups after each PUT."""
        from unittest.mock import patch
        import odds_snapshot as s
        calls = []

        def run(command, **kwargs):
            calls.append(kwargs["input"])
            return replies.pop(0)

        with (patch.object(s.subprocess, "run", run), patch.object(s.time, "sleep"),
              patch.object(s, "remote_sha", lambda *_: existing.pop(0))):
            try:
                return s.put_new(s.DATA_REPOSITORY, "data/odds-snapshot/v1/test", b"x"), calls
            except RuntimeError as exc:
                return str(exc), calls

    @staticmethod
    def reply(code=0, out="", err=""):
        from types import SimpleNamespace
        return SimpleNamespace(returncode=code, stdout=out, stderr=err)

    def test_conflict_retries_then_reads_back(self):
        import hashlib
        import json
        sha = hashlib.sha1(b"blob 1\0x").hexdigest()
        good = self.reply(out=json.dumps({"content": {"sha": sha}}))
        result, calls = self.run_put(
            [self.reply(1, err="gh: (HTTP 409)"), good], [self.reply(1), self.reply(out=sha)])
        self.assertIs(result, True)
        self.assertEqual(len(calls), 2)
        self.assertNotIn('"sha"', calls[0])

    def test_delayed_visibility_only_retries_get(self):
        import hashlib
        import json
        sha = hashlib.sha1(b"blob 1\0x").hexdigest()
        good = self.reply(out=json.dumps({"content": {"sha": sha}}))
        result, calls = self.run_put([good], [self.reply(1, err="HTTP 404"),
                                             self.reply(out="stale"), self.reply(out=sha)])
        self.assertIs(result, True)
        self.assertEqual(len(calls), 1)

    def test_existing_path_is_never_replaced(self):
        result, calls = self.run_put([self.reply(1, err="gh: (HTTP 422)")], [self.reply(out="old")])
        self.assertIs(result, False)
        self.assertEqual(len(calls), 1)

    def test_authorization_failure_is_not_retried(self):
        result, calls = self.run_put([self.reply(1, err="gh: (HTTP 403)")], [self.reply(1)])
        self.assertEqual(result, "Private archive create failed")
        self.assertEqual(len(calls), 1)

    def test_persistent_conflict_is_bounded(self):
        from odds_snapshot import PUT_ATTEMPTS
        result, calls = self.run_put([self.reply(1, err="(HTTP 409)")] * PUT_ATTEMPTS,
                                     [self.reply(1)] * PUT_ATTEMPTS)
        self.assertEqual(result, "Private archive create failed")
        self.assertEqual(len(calls), PUT_ATTEMPTS)


class ArchiveBudgetTest(unittest.TestCase):
    def test_budget_boundary_and_sanitized_errors(self):
        import json
        import odds_snapshot as s
        from unittest.mock import patch
        with (patch.dict(s.os.environ, {"GH_TOKEN": "fixture"}, clear=True),
              patch.object(s.time, "time", return_value=1000),
              patch.object(s.subprocess, "run") as run):
            def core(left=19, reset=1200):
                return json.dumps(dict(limit=5000, remaining=left, reset=reset))

            run.return_value.stdout = core()
            s.require_archive_capacity()
            self.assertEqual(run.call_args.args[0], ["gh", "api", "rate_limit", "--jq", ".resources.core"])
            self.assertTrue(run.call_args.kwargs["check"])
            with self.assertRaisesRegex(RuntimeError, "insufficient"):
                s.require_archive_capacity(before_reservation=True)
            run.return_value.stdout = core(40)
            s.require_archive_capacity(before_reservation=True)
            for raw in (core(18), core(5001), core(True), core(reset=999), "fixture", "{}", "null"):
                run.return_value.stdout = raw
                with self.assertRaises(RuntimeError) as err:
                    s.require_archive_capacity()
                self.assertNotIn("fixture", str(err.exception))
            run.side_effect = s.subprocess.TimeoutExpired("fixture", 10)
            with self.assertRaisesRegex(RuntimeError, "quota unavailable"):
                s.require_archive_capacity()
            del s.os.environ["GH_TOKEN"]
            run.reset_mock()
            with self.assertRaisesRegex(RuntimeError, "credential missing"):
                s.require_archive_capacity()
            run.assert_not_called()

    def test_no_reservation_on_403_or_low_capacity_and_no_replay(self):
        import odds_snapshot as s
        from unittest.mock import patch
        reply = CreateOnlyArchiveTest.reply
        with (patch.dict(s.os.environ, dict(GITHUB_REF="refs/heads/main", DATA_REPO=s.DATA_REPOSITORY)),
              patch.object(s, "current_time", return_value=NOW), patch.object(s, "put_new") as put,
              patch.object(s, "require_archive_capacity", side_effect=RuntimeError("low")) as check,
              patch.object(s, "remote_sha") as remote, patch.object(s, "collect") as collect):
            remote.return_value = reply(1, err="(HTTP 403)")
            with self.assertRaisesRegex(RuntimeError, "lookup failed"):
                s.main()
            remote.return_value = reply(1, err="(HTTP 404)")
            with self.assertRaisesRegex(RuntimeError, "low"):
                s.main()
            check.assert_called_once_with(before_reservation=True)
            remote.side_effect = [reply(out="sha"), reply(1), reply(out="sha"), reply(out="blob")]
            with self.assertRaisesRegex(RuntimeError, "incomplete"):
                s.main()
            s.main()
            put.assert_not_called()
            collect.assert_not_called()

    def test_quota_drop_after_offer_stops_both_providers(self):
        import odds_snapshot as s
        from unittest.mock import Mock, patch
        client = Mock()
        client.cfg.rapidapi_host = "tennisapi1.p.rapidapi.com"
        client.cfg.rapidapi_base_url = "https://tennisapi1.p.rapidapi.com"
        missing = CreateOnlyArchiveTest.reply(1, err="(HTTP 404)")
        with (patch.dict(s.os.environ, dict(GITHUB_REF="refs/heads/main", DATA_REPO=s.DATA_REPOSITORY)),
              patch.object(s, "current_time", return_value=NOW), patch.object(s, "put_new") as put,
              patch.object(s, "require_archive_capacity", side_effect=[None, RuntimeError("low")]),
              patch.object(s, "remote_sha", return_value=missing), patch.object(s, "collect") as collect,
              patch.dict(sys.modules, {"tbt.providers.rapidapi": Mock(RapidTennisClient=lambda: client)}),
              patch("closing_receipts.confirmed_offer", return_value=[]) as offer,
              self.assertRaisesRegex(RuntimeError, "low")):
            s.main()
        offer.assert_called_once()
        put.assert_called_once()
        self.assertTrue(put.call_args.args[1].endswith(".reserved"))
        collect.assert_not_called()
        client.close.assert_called_once()

    def test_successful_put_requires_matching_independent_blob(self):
        import hashlib
        import json
        helper = CreateOnlyArchiveTest()
        sha = hashlib.sha1(b"blob 1\0x").hexdigest()
        good = helper.reply(out=json.dumps({"content": {"sha": sha}}))
        result, calls = helper.run_put([good], [helper.reply(out="wrong")] * 4)
        self.assertIn("readback mismatch", result)
        self.assertEqual(len(calls), 1)


class PropPoolTest(unittest.TestCase):
    ENV = dict(PROPL="main", PROPL_B="b", PROPL_M="m", PROPL_L="l", PROPL_BT="b")

    def call(self, replies, now=NOW):
        from odds_snapshot import pooled_fetch
        used = []

        def fetch(url, *, key, observe):
            used.append(key)
            reply = replies.get(key, ("ok", 900))
            if isinstance(reply, Exception):
                raise reply
            return reply
        try:
            return pooled_fetch(self.ENV, fetch, lambda: now)("u"), used
        except RuntimeError as exc:
            return str(exc), used

    def test_hours_spread_over_supplemental_keys_never_primary(self):
        used = [self.call({}, NOW + timedelta(hours=i))[1] for i in range(6)]
        self.assertTrue(all(len(u) == 1 for u in used))
        self.assertEqual({u[0] for u in used}, {"b", "m", "l"})

    def test_stopped_keys_fail_over_once_and_primary_is_last(self):
        stop = {k: RuntimeError("prop_line_http_429") for k in "bml"}
        result, used = self.call(stop)
        self.assertEqual(result, ("ok", 900))
        self.assertEqual(used[-1], "main")
        self.assertEqual(sorted(used[:-1]), ["b", "l", "m"])
        stop["main"] = RuntimeError("prop_line_daily_reserve_reached")
        self.assertEqual(self.call(stop)[0], "prop_line_daily_reserve_reached")

    def test_report_counts_every_account_attempt(self):
        from odds_snapshot import pooled_fetch

        def fetch(url, *, key, observe):
            if key != "main":
                raise RuntimeError("prop_line_http_429")
            return [prop_event()], 900
        r = collect_prop(slot_start(NOW), fetch=pooled_fetch(self.ENV, fetch, lambda: NOW), clock=lambda: NOW)
        self.assertIsNone(r["error"])
        self.assertEqual(r["requests"], 4)

    def test_outage_does_not_burn_other_keys(self):
        down = {k: RuntimeError("prop_line_http_503") for k in "bml"}
        result, used = self.call(down)
        self.assertEqual((result, len(used)), ("prop_line_http_503", 1))


class ScheduleRetryTest(unittest.TestCase):
    def test_one_transient_failure_keeps_the_capture(self):
        from unittest.mock import patch
        from odds_snapshot import collect_rapid
        with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "api"), *sys.path]):
            from tbt.errors import ProviderError
        for code, failures, fatal in [(503, 1, False), (503, 2, True), (429, 1, True)]:
            client = FakeRapid(n=3)
            original, left = client.category_events, [failures]

            def events(category, day):
                if left[0]:
                    left[0] -= 1
                    client.hit()
                    raise ProviderError(f"RapidAPI HTTP {code} for private")
                return original(category, day)

            client.category_events = events
            with patch("odds_snapshot.time.sleep"):
                report = collect_rapid(NOW, client, lambda: NOW)
            self.assertEqual(bool(report["error"]), fatal, (code, failures))
            self.assertLessEqual(client.request_count, MAX_RAPID_CALLS)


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


if __name__ == "__main__":
    unittest.main()


def test_budget_reason():
    from odds_snapshot import budget_reason
    assert budget_reason(Exception("TennisAPI returned HTTP 429")) == "provider_http_429"
    assert budget_reason(Exception("Provider reserve reached")) == "planned_reserve"
    assert budget_reason(Exception("Invalid provider remaining header")) == "unknown_provider_quota"
    assert budget_reason(Exception("unknown")) == "budget_stop_unknown"
