"""Offline adversarial regressions for the exact Fortuna archive consumer.

HTML below is synthetic test evidence, not a claim of current bookmaker coverage.
"""
from __future__ import annotations

import base64
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from html import escape
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from fortuna_aces_capture import parse_detail
from fortuna_aces_quotes import (
    attach_prices, load_evening_report, validated_events,
)

CAPTURE = datetime(2026, 11, 29, 22, 0, tzinfo=timezone.utc)
MORNING = datetime(2026, 11, 30, 5, 30, tzinfo=timezone.utc)
DAY = "2026-11-30"
URL = "https://www.ifortuna.sk/stavkovanie/tenis/atp/test-turnaj/zverev-shelton"


def option(side, *, line=10.5, price=1.90, market_id="ufo:mkt:100", option_id=None):
    return {"displayType": "OPEN", "longName": f"{'+' if side == 'over' else '-'} {line}",
            "odds": price, "marketId": market_id,
            "id": option_id or f"ufo:outc:{100 if side == 'over' else 101}"}


def html(*, players=("Alexander Zverev", "Ben Shelton"), event_id="ufo:mtch:1234",
         local_start="30. 11. 2026 13:00", markets=None):
    if markets is None:
        markets = [("Zápas: Počet es Ben Shelton", [option("over"), option("under", price=1.85)])]
    result = (f'<div data-testing-selector="DetailPage" data-id="{escape(event_id)}">'
              + ''.join('<span class="participants-panel__participant-label">'
                        + escape(player) + '</span>' for player in players)
              + '<span data-testing-selector="PrematchStartDateTime">'
              + escape(local_start) + '</span>')
    for label, options in markets:
        result += ('<div data-testing-selector="MatchDetailCard" aria-expanded="true" aria-label="'
                   + escape(label, quote=True) + '">'
                   + ''.join('<button data-outcome="'
                             + escape(json.dumps(o, ensure_ascii=False), quote=True) + '"></button>'
                             for o in options) + '</div>')
    return result + '</div>'


def report(source_html=None, *, extra_events=None):
    event = parse_detail(source_html if source_html is not None else html(), URL,
                         CAPTURE + timedelta(seconds=1))
    events = [event, *(extra_events or [])]
    count = sum(len(m["verified_pairs"]) for e in events for m in e["aces_markets"]
                if m["kind"] == "player_aces_ou")
    return {"schema": 2, "source": "public_fortuna_sk", "target_betting_day": DAY,
            "captured_at": CAPTURE.isoformat(),
            "completed_at": (CAPTURE + timedelta(seconds=2)).isoformat(),
            "status": "audited" if count else "no_exact_aces_market_available",
            "coverage_truncated": False, "provider_requests": 1 + len(events),
            "catalog_requests": 1, "detail_requests": len(events),
            "provider_paid_calls": 0, "cdb_writes": 0, "published_picks_changed": 0,
            "errors": [], "events_in_target_window": events, "exact_aces_pairs": count}


def card():
    return {"event_id": "rapidapi-678", "market": "aces",
            "projection_model": "ace-count-projection-v4", "price_status": "projection_only",
            "odds": None, "scheduled_at": "2026-11-30T12:00:00+00:00",
            "player1": {"id": "p1", "name": "Alexander Zverev"},
            "player2": {"id": "p2", "name": "Ben Shelton"}, "selection_id": "p2",
            "projection": 12, "opponent_projection": 9, "projection_confidence": 0.72}


def encoded(value):
    return {"encoding": "base64", "content": base64.b64encode(json.dumps(value).encode()).decode()}


def archive_name(run_id, attempt=1, *, terminal=None):
    stamp = (terminal or CAPTURE + timedelta(seconds=2)).astimezone(timezone.utc)
    return f"fortuna-{stamp.strftime('%Y%m%d%H%M%S%fZ')}-{run_id}-{attempt}.json"


class FortunaQuoteAttachment(unittest.TestCase):
    def attach(self, rows=None, source=None, now=MORNING):
        return attach_prices(rows if rows is not None else [card()],
                             source if source is not None else report(), now=now, betting_day=DAY)

    def test_replays_public_evidence_and_attaches_exact_pair(self):
        source = report()
        original = card()
        before = deepcopy((original, source))
        rows, stats = self.attach([original], source)
        self.assertEqual((original, source), before)
        self.assertEqual(stats["matched_aces"], 1)
        row = rows[0]
        self.assertEqual((row["event_id"], row["selection_id"]), ("rapidapi-678", "p2"))
        self.assertEqual((row["projection"], row["opponent_projection"]), (12, 9))
        self.assertEqual((row["market_line"], row["ou_side"], row["odds"]), (10.5, "over", 1.90))
        self.assertEqual((row["odds_source"], row["provider_id"], row["odds_bookmaker"]),
                         ("fortuna_sk", 4, "Fortuna SK"))
        self.assertEqual(row["odds_pair"], {"over": 1.90, "under": 1.85})
        self.assertEqual(row["odds_source_sha256"], source["events_in_target_window"][0]["source_sha256"])
        self.assertEqual(row["odds_source_url"], URL)
        self.assertEqual(row["odds_scheduled_at"], "2026-11-30T12:00:00+00:00")
        self.assertEqual(row["odds_over_option_id"], "ufo:outc:100")

    def test_explicit_under_contract_preserved_exactly(self):
        selected = {**card(), "price_contract": "player_total_ou", "market_line": 10.5,
                    "ou_side": "under", "selection": "Ben Shelton Under 10.5 Aces",
                    "pick": "Ben Shelton Under 10.5 Aces", "model_probability": 0.67}
        rows, stats = self.attach([selected])
        self.assertEqual(stats["matched_aces"], 1)
        for key in ("selection", "pick", "market_line", "ou_side", "model_probability"):
            self.assertEqual(rows[0][key], selected[key])
        self.assertEqual(rows[0]["odds"], 1.85)

    def test_explicit_other_line_partial_or_incompatible_contract_never_replaced(self):
        for fields in ({"price_contract": "player_total_ou", "market_line": 9.5, "ou_side": "over"},
                       {"market_line": 10.5, "ou_side": "over"},
                       {"price_contract": "player_total_ou", "market_line": 10, "ou_side": "over"},
                       {"price_contract": "player_total_ou", "market_line": True, "ou_side": "over"},
                       {"price_contract": "player_superiority"}):
            with self.subTest(fields=fields):
                selected = {**card(), **fields}
                self.assertEqual(self.attach([selected])[0], [selected])

    def test_published_priced_issued_and_other_markets_remain_unchanged(self):
        rows = [{**card(), **change} for change in (
            {"issued_at": "2026-11-30T05:00:00Z"}, {"publication_status": "published"},
            {"published_at": "2026-11-30T05:00:00Z"},
            {"odds": 1.75, "price_status": "priced_projection", "odds_source": "propline"},
            {"market": "most_aces"}, {"market": "double_faults"})]
        rows.extend([None, "diagnostic"])
        self.assertEqual(self.attach(rows)[0], rows)

    def test_source_reversed_abbreviated_players_match_exact_selected_player(self):
        source = html(players=("Shelton B.", "Zverev A."), markets=[
            ("Zápas: Počet es Shelton B.", [option("over"), option("under", price=1.85)])])
        rows, stats = self.attach(source=report(source))
        self.assertEqual(stats["matched_aces"], 1)
        self.assertEqual(rows[0]["selection_id"], "p2")

    def test_other_player_missing_ids_wrong_initial_and_wrong_time_rejected(self):
        variants = []
        other_player = card()
        other_player["selection_id"] = "p1"
        variants.append(other_player)
        same_ids = card()
        same_ids["player1"]["id"] = "p2"
        variants.append(same_ids)
        missing_id = card()
        missing_id["player1"]["id"] = ""
        variants.append(missing_id)
        wrong_initial = card()
        wrong_initial["player2"]["name"] = "Charles Shelton"
        variants.append(wrong_initial)
        wrong_time = {**card(), "scheduled_at": "2026-11-30T13:00:00+00:00"}
        variants.append(wrong_time)
        for selected in variants:
            with self.subTest(selected=selected):
                self.assertEqual(self.attach([selected])[0], [selected])

    def test_one_sided_and_wrong_player_markets_never_priced(self):
        for label, options in (("Zápas: Počet es Ben Shelton", [option("over")]),
                               ("Zápas: Počet es Alexander Zverev", [option("over"), option("under")])):
            with self.subTest(label=label, options=options):
                self.assertEqual(self.attach(source=report(html(markets=[(label, options)])))[0], [card()])

    def test_duplicate_source_fixtures_and_native_ids_are_ambiguous(self):
        for duplicate in (parse_detail(html(), URL, CAPTURE + timedelta(seconds=1)),
                          parse_detail(html(event_id="ufo:mtch:9999"), URL,
                                       CAPTURE + timedelta(seconds=1))):
            with self.subTest(duplicate_id=duplicate["event_id"]):
                self.assertEqual(self.attach(source=report(extra_events=[duplicate]))[0], [card()])

    def test_corrupted_duplicate_source_does_not_leave_valid_copy_usable(self):
        duplicate = parse_detail(html(), URL, CAPTURE + timedelta(seconds=1))
        duplicate["source_sha256"] = "0" * 64
        self.assertEqual(self.attach(source=report(extra_events=[duplicate]))[0], [card()])

    def test_one_source_cannot_price_two_canonical_fixtures_or_duplicate_cards(self):
        for event_id in (card()["event_id"], "rapidapi-999"):
            with self.subTest(event_id=event_id):
                second = {**card(), "event_id": event_id}
                rows = [card(), second]
                self.assertEqual(self.attach(rows)[0], rows)

    def test_duplicate_market_line_is_ambiguous_even_with_different_price(self):
        markets = [("Zápas: Počet es Ben Shelton", [option("over"), option("under")]),
                   ("Zápas: Počet es Ben Shelton", [
                       option("over", market_id="ufo:mkt:200", option_id="ufo:outc:200", price=2.20),
                       option("under", market_id="ufo:mkt:200", option_id="ufo:outc:201")])]
        rows, stats = self.attach(source=report(html(markets=markets)))
        self.assertEqual(rows, [card()])
        self.assertEqual(stats["ambiguous_market"], 1)

    def test_changed_price_identity_and_raw_evidence_cannot_pass_replay(self):
        for change in ("price", "player", "event_id", "scheduled_at", "sha", "raw"):
            source = report()
            event = source["events_in_target_window"][0]
            if change == "price":
                event["aces_markets"][0]["verified_pairs"][0]["over"] = 4.99
            elif change == "player":
                event["players"][1] = "Charles Shelton"
            elif change == "event_id":
                event["event_id"] = "ufo:mtch:9999"
            elif change == "scheduled_at":
                event["scheduled_at"] = "2026-11-30T13:00:00+00:00"
            elif change == "sha":
                event["source_sha256"] = "0" * 64
            else:
                event["source_html_gzip_b64"] = "not-base64"
            with self.subTest(change=change):
                self.assertEqual(self.attach(source=source)[0], [card()])

    def test_unsafe_live_url_and_source_are_rejected(self):
        for url in (URL.replace("www.ifortuna.sk", "example.com"),
                    URL.replace("/stavkovanie/", "/live-stavky/"),
                    "https://[invalid-ipv6/stavkovanie/tenis/a/b/c",
                    "https://www.ifortuna.sk/stavkovanie/tenis?tab=matches"):
            source = report()
            source["events_in_target_window"][0]["source_url"] = url
            with self.subTest(url=url):
                self.assertEqual(self.attach(source=source)[0], [card()])

    def test_truncated_compressed_raw_page_fails_closed(self):
        source = report()
        event = source["events_in_target_window"][0]
        compressed = base64.b64decode(event["source_html_gzip_b64"])
        event["source_html_gzip_b64"] = base64.b64encode(compressed[:-6]).decode()
        self.assertEqual(self.attach(source=source)[0], [card()])

    def test_stale_future_partial_failed_or_misaccounted_reports_rejected(self):
        for change in ({"captured_at": "2026-11-28T22:00:00+00:00"},
                       {"completed_at": "2026-11-30T06:00:00+00:00"},
                       {"completed_at": "2026-11-29T21:59:00+00:00"},
                       {"coverage_truncated": True}, {"errors": [{"error": "TimeoutError"}]},
                       {"provider_requests": 3}, {"provider_requests": True},
                       {"provider_paid_calls": 1}, {"cdb_writes": 1},
                       {"exact_aces_pairs": 7}, {"status": "source_unavailable"},
                       {"source": "propline_free"}, {"schema": 1},
                       {"target_betting_day": "2026-12-01"}):
            source = {**report(), **change}
            with self.subTest(change=change):
                self.assertEqual(self.attach(source=source)[0], [card()])

    def test_started_source_or_model_fixture_not_attached(self):
        # Source starts at 12:00; model may have an older start within tolerance.
        self.assertEqual(self.attach(now=datetime(2026, 11, 30, 12, tzinfo=timezone.utc))[0], [card()])
        selected = {**card(), "scheduled_at": "2026-11-30T11:45:00+00:00"}
        self.assertEqual(self.attach([selected], now=datetime(2026, 11, 30, 11, 50,
                                                             tzinfo=timezone.utc))[0], [selected])

    def test_event_capture_must_be_inside_completed_scan_and_before_start(self):
        for timestamp in (CAPTURE - timedelta(seconds=1), CAPTURE + timedelta(seconds=3),
                          datetime(2026, 11, 30, 12, tzinfo=timezone.utc)):
            source = report()
            source["events_in_target_window"][0] = parse_detail(html(), URL, timestamp)
            with self.subTest(timestamp=timestamp):
                self.assertEqual(self.attach(source=source)[0], [card()])

    def test_six_am_betting_day_boundary(self):
        source = report(html(local_start="01. 12. 2026 05:59"))
        self.assertEqual(len(validated_events(source, betting_day=DAY, now=MORNING)), 1)
        source = report(html(local_start="01. 12. 2026 06:00"))
        self.assertEqual(validated_events(source, betting_day=DAY, now=MORNING), [])

    def test_existing_price_floor_and_two_decimal_guard_preserved(self):
        for price in (1.49, 2.0):
            source = report(html(markets=[("Zápas: Počet es Ben Shelton", [
                option("over", price=price), option("under")])]))
            with self.subTest(price=price):
                self.assertEqual(self.attach(source=source)[0], [card()])


class FortunaArchiveRead(unittest.TestCase):
    def runner(self, snapshots, *, blob=False):
        calls = []

        def run(args):
            calls.append(args)
            path = args[-1]
            if path.endswith("/" + DAY):
                return json.dumps([{"name": name, "type": "file"} for name in snapshots])
            if "/git/blobs/" in path:
                return json.dumps(encoded(snapshots[max(snapshots)]))
            if blob:
                return json.dumps({"encoding": "none", "sha": "a" * 40, "size": 1200000})
            return json.dumps(encoded(snapshots[path.rsplit("/", 1)[-1]]))

        return run, calls

    def test_reads_fixed_private_path_without_bookmaker_calls(self):
        run, calls = self.runner({archive_name(100): report()})
        loaded, status = load_evening_report(betting_day=DAY, now=MORNING, runner=run)
        self.assertEqual(status, "loaded")
        self.assertEqual(loaded, report())
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(args[:2] == ["gh", "api"] for args in calls))
        self.assertTrue(all("repos/BackstageTalks/tbt-data/contents/research/fortuna-aces/" in args[-1]
                            for args in calls))

    def test_newest_empty_capture_does_not_resurrect_older_prices(self):
        empty = report(html(markets=[("Zápas: Víťaz zápasu", [])]))
        run, calls = self.runner({archive_name(100): report(), archive_name(101): empty})
        loaded, status = load_evening_report(betting_day=DAY, now=MORNING, runner=run)
        self.assertEqual(status, "loaded")
        self.assertEqual(loaded["exact_aces_pairs"], 0)
        self.assertFalse(any(args[-1].endswith(archive_name(100)) for args in calls))

    def test_newest_invalid_capture_does_not_fall_back_to_older_positive(self):
        invalid = {**report(), "coverage_truncated": True}
        run, calls = self.runner({archive_name(100): report(), archive_name(101): invalid})
        loaded, status = load_evening_report(betting_day=DAY, now=MORNING, runner=run)
        self.assertIsNone(loaded)
        self.assertEqual(status, "invalid_latest_snapshot")
        self.assertEqual(len(calls), 2)

    def test_run_and_attempt_sorted_numerically(self):
        invalid = {**report(), "status": "source_unavailable"}
        run, calls = self.runner({archive_name(99, 10): report(), archive_name(100, 2): report(),
                                  archive_name(100, 12): invalid})
        self.assertIsNone(load_evening_report(betting_day=DAY, now=MORNING, runner=run)[0])
        self.assertTrue(calls[-1][-1].endswith(archive_name(100, 12)))

    def test_large_github_contents_uses_blob_read(self):
        run, calls = self.runner({archive_name(100): report()}, blob=True)
        loaded, status = load_evening_report(betting_day=DAY, now=MORNING, runner=run)
        self.assertEqual(status, "loaded")
        self.assertEqual(loaded, report())
        self.assertEqual(len(calls), 3)
        self.assertIn("/git/blobs/", calls[-1][-1])

    def test_later_rerun_of_older_action_invalidates_earlier_positive_quote(self):
        later = CAPTURE + timedelta(minutes=3)
        old_name = archive_name(900)
        rerun_name = archive_name(100, 2, terminal=later)
        empty = report(html(markets=[("Zápas: Víťaz zápasu", [])]))
        empty["completed_at"] = later.isoformat()
        failed = {**report(), "captured_at": later.isoformat(), "status": "source_unavailable"}
        failed.pop("completed_at")  # browser startup failure has no completion
        for latest, expected_status in ((empty, "loaded"), (failed, "invalid_latest_snapshot")):
            with self.subTest(expected_status=expected_status):
                run, calls = self.runner({old_name: report(), rerun_name: latest})
                loaded, status = load_evening_report(betting_day=DAY, now=MORNING, runner=run)
                self.assertEqual(status, expected_status)
                self.assertTrue(loaded is None or loaded["exact_aces_pairs"] == 0)
                self.assertEqual(len(calls), 2)
                self.assertTrue(calls[-1][-1].endswith(rerun_name))
                self.assertFalse(any(args[-1].endswith(old_name) for args in calls))

    def test_latest_actual_positive_capture_can_have_lower_run_id(self):
        later = CAPTURE + timedelta(minutes=3)
        latest = {**report(), "completed_at": later.isoformat()}
        older_empty = report(html(markets=[("Zápas: Víťaz zápasu", [])]))
        name = archive_name(100, 2, terminal=later)
        run, calls = self.runner({archive_name(900): older_empty, name: latest})
        loaded, status = load_evening_report(betting_day=DAY, now=MORNING, runner=run)
        self.assertEqual(status, "loaded")
        self.assertEqual(loaded["exact_aces_pairs"], 1)
        self.assertEqual(len(validated_events(loaded, betting_day=DAY, now=MORNING)), 1)
        self.assertTrue(calls[-1][-1].endswith(name))

    def test_filename_timestamp_must_match_report_terminal_clock(self):
        false_name = archive_name(100, 2, terminal=CAPTURE + timedelta(minutes=3))
        run, calls = self.runner({archive_name(99): report(), false_name: report()})
        loaded, status = load_evening_report(betting_day=DAY, now=MORNING, runner=run)
        self.assertIsNone(loaded)
        self.assertEqual(status, "invalid_latest_snapshot")
        self.assertEqual(len(calls), 2)

    def test_filename_terminal_clock_normalizes_timezone_and_keeps_microseconds(self):
        terminal = CAPTURE + timedelta(seconds=2, microseconds=12345)
        source = {**report(), "completed_at": terminal.astimezone(timezone(timedelta(hours=1))).isoformat()}
        name = archive_name(100, terminal=terminal)
        run, _ = self.runner({name: source})
        loaded, status = load_evening_report(betting_day=DAY, now=MORNING, runner=run)
        self.assertEqual(status, "loaded")
        self.assertEqual(loaded, source)

    def test_unavailable_invalid_date_and_untrusted_repo_fail_closed(self):
        def unavailable(args):
            raise OSError("offline")

        loaded, status = load_evening_report(betting_day=DAY, now=MORNING, runner=unavailable)
        self.assertIsNone(loaded)
        self.assertTrue(status.startswith("unavailable:"))
        for overrides in ({"betting_day": "2026-02-30"}, {"repo": "someone/other"},
                          {"now": MORNING.replace(tzinfo=None)}):
            with self.subTest(overrides=overrides):
                args = {"betting_day": DAY, "now": MORNING, "runner": unavailable, **overrides}
                self.assertEqual(load_evening_report(**args), (None, "invalid_source"))


if __name__ == "__main__":
    unittest.main()
