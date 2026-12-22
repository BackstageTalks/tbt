import copy
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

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
        self.assertEqual(flat[("e1", "dk", "h2h", "A", None, None)], -150)
        self.assertEqual(flat[("e1", "dk", "totals", "Over", "2.5", None)], 110)
        self.assertEqual(len(flat), 3)

    def test_wrapped_and_bad(self):
        self.assertEqual(len(s.quotes({"data": PAYLOAD})[1]), 3)
        self.assertEqual(s.quotes({"message": "x"}), ({}, {}))


class Keys(unittest.TestCase):
    def test_keep_hourly_key_until_reserve(self):
        self.assertEqual(s.pick_key({"B": 1, "K": 1}, {"B": 900, "K": 950}), "B")
        self.assertEqual(s.pick_key({"B": 1, "K": 1}, {"B": 50}), "K")
        self.assertIsNone(s.pick_key({"B": 1}, {"B": s.RESERVE}))


class Hourly(unittest.TestCase):
    START = datetime(2026, 12, 14, 8, 6, 30, tzinfo=timezone.utc)

    def simulate(self, *args, start=START, replies=(), env=None, saves=None):
        clock = [start]
        calls = []
        asked = self.asked = []
        def sleep(seconds):
            clock[0] += timedelta(seconds=seconds)

        def get(url, headers, params):
            self.assertEqual(url, s.n.API + "/sports/tennis/odds")
            asked.append(tuple(params["markets"].split(",")))
            self.assertFalse(s.reset_window(clock[0]))
            self.assertNotEqual(headers["X-API-Key"], "primary")
            i = len(calls)
            calls.append((clock[0], headers["X-API-Key"]))
            sleep(1)
            status, left, payload = replies[i] if i < len(replies) else (200, 800, PAYLOAD)
            resp = Mock(status_code=status, headers={"X-Daily-Remaining": str(left)})
            resp.json.return_value = payload
            return resp

        environment = dict(PROPL="primary", PROPL_M="primary", PROPL_L="first", PROPL_BT="second",
                           GITHUB_RUN_ID="123", GITHUB_RUN_ATTEMPT="2")
        with (patch.dict(os.environ, environment if env is None else env, clear=True),
              patch.object(sys, "argv", ["snapshot", *args]),
              patch.object(s.n, "now", lambda: clock[0]),
              patch.object(s.time, "sleep", sleep),
              patch.object(s.httpx, "Client") as client,
              patch.object(s, "store", return_value=123) as save, patch("builtins.print")):
            client.return_value.__enter__.return_value.get.side_effect = get
            if saves is not None:
                def checkpoint(path, data):
                    saves.append(copy.deepcopy(data))
                    return 123
                save.side_effect = checkpoint
            s.main()
            if saves is None:
                save.assert_called_once()
            else:
                self.assertEqual(save.call_count, len(saves))
            path, data = save.call_args.args
            self.assertTrue(path.endswith(start.strftime("/%Y-%m-%d/%H-123-2.json.gz")))
        return calls, data

    def test_quarter_hour_cumulative_and_capped(self):
        saves = []
        calls, data = self.simulate("--quarter-hour", "--snapshots", "30", saves=saves)
        self.assertEqual([t for t, _ in calls], [self.START + timedelta(minutes=5*i) for i in range(12)])
        self.assertEqual([len(x["snapshots"]) for x in saves], [3, 6, 9, 12])
        self.assertEqual([x["slots"] for x in data["checkpoints"]], [3, 6, 9])
        for saved in saves:
            self.assertEqual(saved["base"], data["base"])
            self.assertEqual(saved["snapshots"], data["snapshots"][:len(saved["snapshots"])])

    def test_hour_from_actual_dispatch_and_one_base(self):
        for args in ((), ("--snapshots", "80")):
            calls, data = self.simulate(*args)
            self.assertEqual(set(self.asked), {s.MARKETS})
            self.assertNotIn("evening", data)
            self.assertEqual([t for t, _ in calls], [self.START + timedelta(seconds=i*120) for i in range(30)])
            self.assertEqual(data["attempts"], {"L": 30})
            self.assertEqual(len(data["base"]), 3)
            self.assertEqual(data["changes"], [])
            self.assertEqual(data["base"][0][-1], (self.START + timedelta(seconds=1)).isoformat())

    def test_both_players_props_are_kept_and_winner_reader_is_unchanged(self):
        from tbt.services.propline_movement import build_series
        props = copy.deepcopy(PAYLOAD)
        props[0]["bookmakers"][0]["markets"].append({"key": "player_aces", "outcomes": [
            {"name": "4+ Aces", "description": "A", "price": 1.5},
            {"name": "4+ Aces", "description": "B", "price": 2.5}]})
        moved = copy.deepcopy(props)
        moved[0]["bookmakers"][0]["markets"][-1]["outcomes"][1]["price"] = 2.7
        _, data = self.simulate("--snapshots", "2", replies=[(200, 800, props), (200, 800, moved)])
        aces = [r for r in data["base"] if r[2] == "player_aces"]
        self.assertEqual([(r[3], r[5], r[7]) for r in aces], [("4+ Aces", 1.5, "A"), ("4+ Aces", 2.5, "B")])
        self.assertEqual([(r[2], r[5], r[7]) for r in data["changes"]], [("player_aces", 2.7, "B")])
        self.assertTrue(all(len(r) == 7 for r in data["base"] if r[2] == "h2h"))
        _, plain = self.simulate("--snapshots", "2")
        books = lambda d: build_series([d])["e1"]["books"]
        self.assertEqual(books(data), books(plain))

    def test_one_evening_board_without_extra_requests_or_changed_series(self):
        late = self.START.replace(hour=22)
        full = copy.deepcopy(PAYLOAD)
        full[0]["bookmakers"][0]["markets"] += [
            {"key": "spreads", "outcomes": [{"name": "A", "point": -3.5, "price": -110}]},
            {"key": "player_games_won", "outcomes": [{"name": "Over", "description": "B", "point": 9.5, "price": 105}]}]
        # Ticks at 22:06, 22:11, 22:16 ...; the third is the first one due.
        calls, data = self.simulate("--quarter-hour", start=late, saves=[],
                                    replies=[(200, 800, PAYLOAD)] * 2 + [(200, 800, full)])
        self.assertEqual(len(calls), 12)
        self.assertEqual([i for i, m in enumerate(self.asked) if m != s.MARKETS], [2])
        self.assertEqual(self.asked[2], s.MARKETS + s.EVENING_MARKETS)
        self.assertEqual({(r[2], r[3], r[4], r[5]) for r in data["evening"]["rows"]},
                         {("spreads", "A", "-3.5", -110), ("player_games_won", "Over", "9.5", 105)})
        self.assertEqual((len(data["base"]), data["changes"]), (3, []))
        # Never more than two tries when the provider has none of them or fails.
        for reply in ((200, 800, PAYLOAD), (503, 0, [])):
            self.simulate("--quarter-hour", start=late, saves=[], replies=[(200, 800, PAYLOAD)] * 2 + [reply] * 2)
            self.assertEqual(sum(m != s.MARKETS for m in self.asked), 2)

    def test_reset_skip_resume_and_no_cross_day(self):
        before, _ = self.simulate(start=self.START.replace(hour=23))
        after, _ = self.simulate(start=self.START.replace(hour=0, minute=0))
        self.assertEqual((len(before), len(after)), (25, 27))
        self.assertEqual((before[-1][0].minute, after[0][0].minute), (54, 6))
        with self.assertRaises(SystemExit):
            self.simulate(env=dict(PROPL="primary", PROPL_B="primary"))

    def test_supplemental_admin_cards_are_in_report(self):
        from tbt.services import admin_quotas
        with (patch.object(admin_quotas, "_table") as table,
              patch.object(admin_quotas, "status", return_value=None)):
            table.return_value.query_entities.return_value = []
            pools = {p["id"]: p["name"] for p in admin_quotas.report(self.START)["pools"]}
            self.assertEqual((pools["propL"], pools["propBT"]), ("PropLine L", "PropLine BT"))

    def test_only_account_stops_rotate_on_next_tick(self):
        for status in (401, 403, 429, 200):
            calls, _ = self.simulate("--snapshots", "2", replies=[(status, 50, PAYLOAD)])
            self.assertEqual([k for _, k in calls], ["first", "second"])
        calls, data = self.simulate("--snapshots", "3",
                                    replies=[(200, 600, PAYLOAD), (503, 0, [])])
        self.assertEqual([k for _, k in calls], ["first"] * 3)
        self.assertEqual(data["changes"], [])

    def test_dense_replay_preserves_movement_and_withdrawals(self):
        from tbt.services.propline_movement import build_series, movement_for
        gone = copy.deepcopy(PAYLOAD)
        gone[0]["bookmakers"][0]["markets"][0]["outcomes"].pop()
        changed = copy.deepcopy(PAYLOAD)
        changed[0]["bookmakers"][0]["markets"][0]["outcomes"][0]["price"] = -180
        def replay(interval, count):
            payloads = [PAYLOAD if i*interval < 600 else gone if i*interval < 1200 else changed
                        for i in range(count)]
            _, data = self.simulate("--interval", str(interval), "--snapshots", str(count),
                                    replies=[(200, 800, p) for p in payloads])
            self.assertEqual(len(data["changes"]), 3)
            row = {"player1": {"name": "A", "id": "a"}, "player2": {"name": "B", "id": "b"},
                   "winner_id": "a", "scheduled_at": PAYLOAD[0]["commence_time"]}
            return movement_for(row, build_series([data])["e1"])
        dense = replay(120, 30)
        self.assertEqual(len(dense["history"]), 2)
        self.assertEqual(dense, replay(300, 12))

    def test_thirty_price_changes_keep_endpoints_and_prematch_cutoff(self):
        from tbt.services.propline_movement import build_series, movement_for, MAX_POINTS
        replies = []
        for i in range(30):
            payload = copy.deepcopy(PAYLOAD)
            payload[0]["bookmakers"][0]["markets"][0]["outcomes"][0]["price"] = 120 + i
            replies.append((200, 800, payload))
        _, data = self.simulate(replies=replies)
        row = {"player1": {"name": "A", "id": "a"}, "player2": {"name": "B", "id": "b"},
               "winner_id": "a", "scheduled_at": (self.START + timedelta(minutes=56)).isoformat()}
        mv = movement_for(row, build_series([data])["e1"])
        self.assertEqual(len(mv["history"]), MAX_POINTS)
        self.assertEqual((mv["pick_open_odds"], mv["pick_latest_odds"]), (2.20, 2.47))


if __name__ == "__main__":
    unittest.main()
