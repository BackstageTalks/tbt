"""Standard library offline tests: no provider, private storage, or Admin requests."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest import TestCase, mock
from urllib.error import HTTPError, URLError

import pulse_free_keys as free
import pulse_sk_offer as sk

UTC = timezone.utc
NOW = datetime(2026, 12, 31, 8, tzinfo=UTC)
T = "PULSE_TENNIS_TIPSPORT"
F = "PULSE_TENNIS_FORTUNA"
N = "PULSE_TENNIS_NIKE"
ENV = {T: "synthetic-t", F: "synthetic-f", free.FLAG: "true"}
TIP = "tipsport"
FORT = "fortuna-sk"


class Store:
    def __init__(self, data=None):
        self.data = deepcopy(data or {})
        self.saved = []
        self.archived = []

    def save(self):
        self.saved.append(deepcopy(self.data))

    def archive(self, name, data):
        self.archived.append((name, data))


def event(identity, offered=True):
    return {"eventId": identity, "home": "Fixture Alpha", "away": "Fixture Beta",
            "startTime": (NOW + timedelta(hours=5)).isoformat(),
            "updatedAt": NOW.isoformat(), "live": False,
            "markets": [{"marketId": "synthetic", "canonicalMarket": "MATCH_RESULT",
                         "period": "FULL_TIME", "isActive": True,
                         "selections": [{"canonicalOutcome": "HOME", "odds": 1.8, "isActive": True},
                                        {"canonicalOutcome": "AWAY", "odds": 2.0, "isActive": True}]}] if offered else []}


class FreeKeysTests(TestCase):
    def run_collect(self, state, get, env=ENV, **kw):
        return free.collect(state, NOW, get, pause=lambda _: None, env=env, **kw)

    def test_default_off_configuration(self):
        self.assertFalse(free.enabled({}))
        self.assertFalse(free.enabled({free.FLAG: "TRUE"}))
        self.assertEqual(free.settings(ENV), ((TIP, FORT, "nike-sk"), 4))
        self.assertEqual(free.settings({**ENV, "PULSE_TENNIS_BOOK": "first"}), ((TIP, FORT, "nike-sk"), 1))
        self.assertEqual(free.settings({**ENV, "PULSE_TENNIS_BOOK": FORT}), ((FORT,), 1))
        self.assertEqual(free.settings({**ENV, "PULSE_TENNIS_BOOKS": "nike-sk,fortuna-sk"}), (("nike-sk", FORT), 4))
        for bad in ("tipsport,tipsport", "not-a-book"):
            with self.assertRaises(ValueError):
                free.settings({**ENV, "PULSE_TENNIS_BOOKS": bad})
        with self.assertRaises(ValueError):
            free.settings({**ENV, "PULSE_TENNIS_BOOKS": "tipsport", "PULSE_TENNIS_BOOK": "nike-sk"})

    def test_morning_hard_cap_independent(self):
        state = Store({"free_usage": {T: {"2026-12": 499}}})
        calls = []

        def get(book, page, key):
            slot = T if book == TIP else F
            self.assertEqual(state.saved[-1]["free_usage"][slot]["2026-12"],
                             (499 if slot == T else 0) + len([c for c in calls if c[0] == book]) + 1)
            calls.append((book, page, key))
            return {"events": [], "hasNextPage": True}

        result = self.run_collect(state, get)
        self.assertEqual(calls, [(TIP, 1, "synthetic-t"), (FORT, 1, "synthetic-f"), (FORT, 2, "synthetic-f"),
                                 (FORT, 3, "synthetic-f"), (FORT, 4, "synthetic-f")])
        self.assertEqual(result["books"][TIP]["status"], "month_cap")
        self.assertEqual(state.data["free_usage"][T]["2026-12"], 500)
        self.assertEqual(state.data["free_usage"][F]["2026-12"], 4)

    def test_month_boundary_and_crash(self):
        state = Store({"free_usage": {T: {"2026-12": 500}}})
        next_month = NOW + timedelta(days=1)
        result = free.collect(state, next_month, lambda *_: {"events": []}, pause=lambda _: None, env=ENV)
        self.assertEqual(result["calls"], 2)
        self.assertEqual(state.data["free_usage"][T], {"2026-12": 500, "2027-01": 1})
        state = Store()
        with self.assertRaises(RuntimeError):
            self.run_collect(state, mock.Mock(side_effect=RuntimeError("crash")))
        self.assertEqual(state.saved[-1]["free_usage"][T]["2026-12"], 1)
        state = Store()
        get = mock.Mock(return_value={"events": []})
        times = iter([NOW, next_month, next_month])
        result = self.run_collect(state, get, clock=lambda: next(times))
        get.assert_not_called()
        self.assertEqual(result["calls"], 0)
        self.assertEqual(state.saved[-1]["free_usage"][T]["2026-12"], 1)

    def test_refused_key_no_failover_and_other_runs(self):
        state = Store()
        calls = []

        def get(book, page, key):
            calls.append((book, page, key))
            if book == TIP:
                raise HTTPError("", 401, "", {}, None)
            return {"events": []}

        result = self.run_collect(state, get, {**ENV, free.KEY: "synthetic-fallback"})
        self.assertEqual(calls, [(TIP, 1, "synthetic-t"), (FORT, 1, "synthetic-f")])
        self.assertEqual(result["books"][TIP]["status"], "HTTP_401")
        self.assertEqual(result["books"][FORT]["status"], "ok")

    def test_missing_key_is_skipped_and_never_replaced(self):
        get = mock.Mock(return_value={"events": []})
        result = self.run_collect(Store(), get, {F: "synthetic-f", free.KEY: "synthetic-old"})
        get.assert_called_once_with(FORT, 1, "synthetic-f")
        self.assertEqual(result["books"][TIP]["status"], "missing_key")
        self.assertEqual(result["books"][FORT]["status"], "ok")
        self.assertEqual(self.run_collect(Store(), get, {})["status"], "unavailable")

    def test_hourly_windows_follow_local_time(self):
        for hour, books in ((6, ()), (7, ("nike-sk",)), (9, (FORT, "nike-sk")), (11, (TIP, FORT, "nike-sk")),
                            (18, (TIP, FORT)), (21, (TIP,)), (22, ())):
            stamp = datetime(2027, 1, 10, hour, 5, tzinfo=UTC)
            self.assertEqual(free.settings({**ENV, "PULSE_TENNIS_BOOK": "hourly"}, stamp), (books, 1))
        get = mock.Mock()
        result = free.collect(Store(), datetime(2027, 1, 10, 22, 5, tzinfo=UTC), get, env={**ENV, "PULSE_TENNIS_BOOK": "hourly"})
        self.assertEqual((result["status"], result["calls"]), ("outside_hours", 0))
        self.assertTrue(all(len(hours) == 11 for hours in free.HOURS.values()))
        self.assertLessEqual((free.PAGES + 11 + 1) * 31, free.LIMIT)

    def test_daytime_read_leaves_the_coming_mornings(self):
        stamp = datetime(2027, 1, 21, 12, tzinfo=UTC)  # ten mornings remain, 40 calls
        get = mock.Mock(return_value={"events": []})
        env = {**ENV, "PULSE_TENNIS_BOOK": TIP}
        for used, status in ((460, "morning_reserved"), (459, "ok")):
            state = Store({"free_usage": {T: {"2027-01": used}}})
            result = free.collect(state, stamp, get, pause=lambda _: None, env=env)
            self.assertEqual(result["books"][TIP]["status"], status)
        self.assertEqual(get.call_count, 1)

    def test_duplicate_slot_keys_quarantined(self):
        get = mock.Mock(return_value={"events": []})
        result = self.run_collect(Store(), get, {T: "same", F: "same", free.KEY: "other"})
        get.assert_not_called()
        self.assertEqual(result["accounts"], {})
        self.assertEqual(result["books"][TIP]["status"], "duplicate_key")

    def test_former_common_key_may_belong_to_one_bookmaker_with_its_calls(self):
        state = Store({"usage": {free.KEY: {"2026-12": 22}}})
        get = mock.Mock(return_value={"events": []})
        env = {T: "former", F: "synthetic-f", free.KEY: "former"}
        for used in (23, 24):
            result = self.run_collect(state, get, env)
            self.assertEqual(result["accounts"]["pulseTennisTipsport"]["used_this_month"], used)
        self.assertEqual(state.data["free_usage"][F]["2026-12"], 2)
        self.assertEqual(self.run_collect(Store(), get, {T: "former", F: "former", free.KEY: "former"})["calls"], 0)

    def test_retry_charged_at_most_once(self):
        get = mock.Mock(side_effect=[URLError("offline"), {"events": [], "hasNextPage": True}])
        result = self.run_collect(Store(), get, {**ENV, "PULSE_TENNIS_BOOK": TIP})
        self.assertEqual(get.call_count, 2)
        self.assertEqual(get.call_args_list, [mock.call(TIP, 1, "synthetic-t")] * 2)
        self.assertEqual(result["accounts"]["pulseTennisTipsport"]["used_this_month"], 2)

    def test_intraday_preserves_later_and_other_book_not_old_seen_price(self):
        old = NOW - timedelta(hours=1)
        rows = [sk.compact(book, [event(identity)], NOW)[0]
                for book, identity in ((TIP, "later"), (TIP, "removed"), (FORT, "other"))]
        for row in rows:
            row["captured_at"] = old.isoformat()
        state = Store({"offer": {"captured_at": old.isoformat(), "events": rows}})
        result = self.run_collect(state, lambda *_: {"events": [event("removed", False), event("fresh")], "hasNextPage": True},
                                  {**ENV, "PULSE_TENNIS_BOOK": TIP})
        kept = {row["event_id"]: row for row in state.data["offer"]["events"]}
        self.assertEqual(set(kept), {"later", "other", "fresh"})
        self.assertEqual(kept["later"]["captured_at"], old.isoformat())
        self.assertEqual(kept["other"]["captured_at"], old.isoformat())
        self.assertEqual(kept["fresh"]["captured_at"], NOW.isoformat())
        self.assertEqual(result["successful_pages"], 1)
        self.assertEqual(len(state.archived), 1)

    def test_complete_read_withdraws_only_missing_matches_of_that_book(self):
        rows = [sk.compact(book, [event(identity)], NOW)[0] for book, identity in ((TIP, "gone"), (FORT, "other"))]
        for more, left in ((False, {"other"}), (True, {"gone", "other"})):
            state = Store({"offer": {"captured_at": NOW.isoformat(), "events": deepcopy(rows)}})
            self.run_collect(state, lambda *_: {"events": [], "hasNextPage": more}, {**ENV, "PULSE_TENNIS_BOOK": TIP})
            self.assertEqual({row["event_id"] for row in state.data["offer"]["events"]}, left)

    def test_lag_shadow_runs_with_response_times_only_when_enabled(self):
        import sk_lag_live
        with mock.patch.object(sk_lag_live, "after_archive", return_value={"status": "x"}) as hook:
            get = mock.Mock(return_value={"events": [event("a")]})
            self.assertNotIn("sk_lag_shadow", self.run_collect(Store(), get))
            result = self.run_collect(Store(), get, {**ENV, "BLINQ_SK_LAG_V1_ENABLED": "true"})
        self.assertEqual((hook.call_count, result["sk_lag_shadow"]), (1, {"status": "x"}))
        self.assertTrue(all(row["captured_at"] == NOW.isoformat() for row in hook.call_args.args[2]["sections"]["vitaz"]))

    def test_malformed_ledger_stops_before_get(self):
        get = mock.Mock()
        with self.assertRaises(ValueError):
            self.run_collect(Store({"free_usage": {F: {"2026-12": True}}}), get)
        get.assert_not_called()

    def test_actual_entrypoint_off_and_on_and_archive_pause(self):
        import contextlib
        from io import StringIO
        import os
        import pulse_results
        import tennis_state
        state = Store()
        with mock.patch.dict(os.environ, {**ENV, "PULSE_TENNIS_BOOK": TIP}, clear=True), \
             mock.patch.object(tennis_state, "State", return_value=state), \
             mock.patch.object(sk, "fetch", return_value={"events": []}) as get, \
             contextlib.redirect_stdout(StringIO()):
            sk.main()
            get.assert_called_once_with(TIP, 1, "synthetic-t")
            pulse_results.main()  # No State construction or provider request in free mode.
        with mock.patch.dict(os.environ, {free.KEY: "paid"}, clear=True), \
             mock.patch.object(tennis_state, "State", return_value=Store()), \
             mock.patch.object(sk, "fetch", return_value={"events": []}) as get, \
             contextlib.redirect_stdout(StringIO()):
            sk.main()
            self.assertEqual(get.call_count, 3)
            self.assertEqual({call.args[2] for call in get.call_args_list}, {"paid"})

    def test_duplicate_native_identity_conflict_is_quarantined(self):
        state = Store()
        changing = {**event("contradiction"), "away": "Fixture Gamma"}
        get = mock.Mock(return_value={"events": [event("contradiction"), changing]})
        self.run_collect(state, get, {**ENV, "PULSE_TENNIS_BOOK": TIP})
        self.assertEqual(state.data["offer"]["events"], [])

    def test_same_month_daily_budget_and_retries(self):
        state = Store()
        get = mock.Mock(return_value={"events": [], "hasNextPage": True})
        common = {T: "synthetic-t", F: "synthetic-f", free.FLAG: "true"}
        for day in range(1, 32):
            stamp = NOW.replace(day=day)
            free.collect(state, stamp, get, pause=lambda _: None, env=common)
            for _ in range(10):
                for book in (TIP, FORT):
                    free.collect(state, stamp, get, pause=lambda _: None, env={**common, "PULSE_TENNIS_BOOK": book})
        self.assertEqual(state.data["free_usage"][T]["2026-12"], 434)
        self.assertEqual(state.data["free_usage"][F]["2026-12"], 434)
        for _ in range(34):
            free.collect(state, NOW, mock.Mock(side_effect=URLError("offline")), pause=lambda _: None,
                         env={**common, "PULSE_TENNIS_BOOK": TIP})
        self.assertEqual(state.data["free_usage"][T]["2026-12"], 500)
        self.assertEqual(state.data["free_usage"][F]["2026-12"], 434)

    def test_admin_accept_and_report_separate_monthly_local_counters(self):
        from tbt.services import admin_quotas as q
        rows = {}
        table = mock.Mock()
        table.query_entities.side_effect = lambda _: list(rows.values())

        def write(_, key, old, **values):
            rows[key] = {"RowKey": key, **values}

        with mock.patch.object(q, "_table", return_value=table), \
             mock.patch.object(q, "read", side_effect=lambda _, key: rows.get(key)), \
             mock.patch.object(q, "write", side_effect=write), \
             mock.patch.object(q, "status", return_value=None):
            before = q.report(NOW)["pools"]
            self.assertFalse(any(row["id"] in q.PULSE_FREE_POOLS for row in before))
            result = {"accounts": {
                "pulseTennisTipsport": {"used_this_month": 500, "calls": 2, "successful_pages": 1},
                "pulseTennisFortuna": {"used_this_month": 434, "calls": 1, "successful_pages": 1}}}
            q.accept(free.quota_samples(result, NOW), NOW)
            after = {row["id"]: row for row in q.report(NOW + timedelta(hours=5))["pools"]}
            self.assertEqual((after["pulseTennisTipsport"]["plan"], after["pulseTennisTipsport"]["used"],
                              after["pulseTennisTipsport"]["left"]), (500, 500, 0))
            self.assertEqual((after["pulseTennisFortuna"]["used"], after["pulseTennisFortuna"]["left"]), (434, 66))
            self.assertEqual(after["pulseTennisTipsport"]["state"], "Posledné meranie")
            self.assertEqual(after["pulseTennisTipsport"]["reset"], "2027-01-01T00:00:00+00:00")
            self.assertNotIn("pulseFallback", after)
            after_reset = {row["id"]: row for row in q.report(NOW + timedelta(days=1))["pools"]}
            self.assertIsNone(after_reset["pulseTennisTipsport"]["used"])
