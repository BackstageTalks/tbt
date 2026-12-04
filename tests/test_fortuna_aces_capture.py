"""Offline source-shape regressions; synthetic HTML never proves live coverage."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import io
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from fortuna_aces_capture import (
    INDEX, MAX_EVENTS, Links, _validate_navigation, collect, decode_source_html, is_detail_url,
    main, parse_detail, select_diverse_urls,
)
from test_fortuna_aces_quotes import CAPTURE, URL, html, option


class FortunaCapture(unittest.TestCase):
    def parse(self, source=None):
        return parse_detail(source if source is not None else html(), URL, CAPTURE)

    def test_raw_evidence_roundtrips_and_replays(self):
        event = self.parse()
        self.assertEqual(decode_source_html(event), html())
        self.assertEqual(parse_detail(decode_source_html(event), URL, CAPTURE), event)
        self.assertEqual(event["aces_markets"][0]["verified_pairs"][0]["over"], 1.9)

    def test_real_responsive_start_shape_keeps_full_time_and_ignores_countdown(self):
        source = html().replace('30. 11. 2026 13:00',
            '9:27:46<span>30. 11. 2026</span>13:00')
        source = source.replace('</div>', '<span data-testing-selector="PrematchStartDateTime">13:00</span>'
            '<span data-testing-selector="PrematchStartDateTime">30. 11. 2026</span></div>', 1)
        self.assertEqual(self.parse(source)["scheduled_at"], "2026-11-30T12:00:00+00:00")

    def test_conflicting_full_starts_and_partial_only_fail(self):
        with self.assertRaises(ValueError):
            self.parse(html().replace('30. 11. 2026 13:00', '13:00'))
        with self.assertRaises(ValueError):
            self.parse(html() + '<span data-testing-selector="PrematchStartDateTime">30. 11. 2026 14:00</span>')

    def test_ambiguous_dst_source_is_rejected(self):
        for local in ("25. 10. 2026 02:30", "29. 3. 2026 02:30"):
            with self.assertRaises(ValueError):
                self.parse(html(local_start=local))

    def test_actual_slovak_worded_ou_shape_is_explicit_not_a_derived_price(self):
        over, under = option("over"), option("under", price=1.85)
        over["longName"], under["longName"] = "Viac ako 10,5", "Menej ako 10,5"
        pairs = self.parse(html(markets=[("Zápas: Ben Shelton počet es", [over, under])]))["aces_markets"][0]["verified_pairs"]
        self.assertEqual([(p["line"], p["over"], p["under"]) for p in pairs], [(10.5, 1.9, 1.85)])

    def test_game_total_set_aces_and_most_aces_never_become_player_ou(self):
        for label in ("Počet gemov v zápase", "Zápas: Ben Shelton viac es",
                      "1. set: Ben Shelton počet es", "Zápas: Ben Shelton počet es v sete"):
            self.assertEqual(self.parse(html(markets=[(label, [option("over"), option("under")])]))["aces_markets"], [])
        total = self.parse(html(markets=[("Zápas: počet es", [option("over"), option("under")])]))
        self.assertEqual(total["aces_markets"][0]["verified_pairs"], [])

    def test_one_sided_different_lines_suspended_duplicate_and_bad_prices_fail(self):
        over, under = option("over"), option("under")
        mutations = [[over], [over, {**under, "longName": "- 9.5"}],
                     [over, {**under, "displayType": "CLOSED"}], [over, under, under],
                     [{**over, "odds": True}, under], [{**over, "odds": float("nan")}, under],
                     [over, {**under, "id": over["id"]}],
                     [over, {**under, "marketId": "ufo:mkt:another"}],
                     [over, {**under, "longName": "11+ Aces"}]]
        for outcomes in mutations:
            with self.subTest(outcomes=outcomes):
                event = self.parse(html(markets=[("Zápas: Ben Shelton počet es", outcomes)]))
                self.assertEqual(event["aces_markets"][0]["verified_pairs"], [])

    def test_rejects_live_missing_cards_ambiguous_names_and_wrong_url(self):
        for source in (html().replace('data-id=', 'data-is-live="true" data-id=', 1),
                       html(markets=[]), html(players=("Ben Shelton", "Ben Shelton"))):
            with self.assertRaises(ValueError):
                self.parse(source)
        for url in (URL.replace('www.ifortuna.sk', 'evil.example'), URL + '?live=true',
                    URL.replace('/stavkovanie/', '/live/'), 'https://[broken'):
            self.assertFalse(is_detail_url(url))

    def test_collapsed_cards_and_player_substrings_fail_closed(self):
        self.assertEqual(self.parse(html().replace('aria-expanded="true"', 'aria-expanded="false"'))
                         ["aces_markets"][0]["verified_pairs"], [])
        source = html(players=("Ann Lee", "Betty Doe"), markets=[("Zápas: Joann Lee počet es", [option("over"), option("under")])])
        self.assertEqual(self.parse(source)["aces_markets"][0]["verified_pairs"], [])

    def test_discovery_includes_challenger_and_wta125_but_excludes_outrights(self):
        links = Links()
        links.feed('<a href="/stavkovanie/tenis/atp?tab=outrights">ATP</a>'
                   '<a href="/stavkovanie/tenis/wta-125?tab=matches">WTA</a>'
                   '<a href="/stavkovanie/tenis/atp-challenger/chisinau/player-player">Match</a>'
                   '<a href="https://evil.example/stavkovanie/tenis/atp/t/x">Bad</a>')
        self.assertEqual(links.categories, ['https://www.ifortuna.sk/stavkovanie/tenis/wta-125?tab=matches'])
        self.assertEqual(len(links.urls), 1)
        self.assertIn('/atp-challenger/', links.urls[0])

    def test_simulated_reality_league_is_never_a_candidate(self):
        # 2026-12-01 capture: SRL virtual matches raised errors and marked the
        # whole real-tennis capture as truncated/unavailable.
        srl = "https://www.ifortuna.sk/stavkovanie/tenis/srl-1/simulated-reality-league-1/townsend-t-srl-gibson-t-srl"
        self.assertFalse(is_detail_url(srl))
        links = Links()
        links.feed('<a href="/stavkovanie/tenis/srl-1?tab=matches">SRL</a>'
                   '<a href="/stavkovanie/tenis/srl-1/simulated-reality-league-1/a-srl-b-srl">V</a>'
                   '<a href="/stavkovanie/tenis/itf-muzi/m-itf-lima-dvojhra/monges-s-giraldo-d">M</a>')
        self.assertEqual(links.categories, [])
        self.assertEqual(links.urls, ['https://www.ifortuna.sk/stavkovanie/tenis/itf-muzi/m-itf-lima-dvojhra/monges-s-giraldo-d'])

    def test_sampling_spreads_across_tournaments(self):
        a, b = URL + '-2', URL.replace('/atp/test-turnaj/', '/wta-125/other/')
        self.assertEqual(select_diverse_urls([URL, a, b], 2), [URL, b])

    def capture(self, getter, **kwargs):
        return collect(date(2026, 11, 30), get=getter, now=CAPTURE, sleep_seconds=0, **kwargs)

    def test_capture_accounts_requests_and_exact_target_day(self):
        seen = []
        def get(url):
            seen.append(url)
            return f'<a href="{URL}">Match</a>' if url == INDEX else html()
        report = self.capture(get)
        self.assertEqual(report["status"], "audited")
        self.assertEqual(report["provider_requests"], len(seen))
        self.assertEqual(report["catalog_requests"] + report["detail_requests"], 2)
        self.assertEqual(report["exact_aces_pairs"], 1)
        self.assertFalse(report["coverage_truncated"])
        self.assertEqual(report["provider_paid_calls"], 0)

    def test_cap_allows_125_and_200_inventory_but_201_is_incomplete(self):
        for size in (125, 200, 201):
            with self.subTest(size=size):
                seen = []
                index = ''.join(f'<a href="{URL}-{i}">Match</a>' for i in range(size))
                def get(url):
                    seen.append(url)
                    return index if url == INDEX else html()
                report = self.capture(get)
                self.assertEqual(report["detail_limit"], 200)
                self.assertEqual(report["detail_requests"], min(size, 200))
                self.assertEqual(report["detail_cap_skipped"], max(0, size - 200))
                self.assertEqual(report["detail_stop_skipped"], 0)
                self.assertEqual(report["provider_requests"], len(seen))
                self.assertEqual(report["coverage_truncated"], size == 201)
                for key in ("provider_paid_calls", "cdb_writes", "published_picks_changed"):
                    self.assertEqual(report[key], 0)
        with self.assertRaisesRegex(ValueError, "1_to_200"):
            self.capture(lambda _: self.fail("must reject before navigation"), max_events=201)

    def test_cli_default_and_runtime_bounds_before_browser(self):
        day = "2026-11-30"
        with TemporaryDirectory() as work:
            args = ["capture", "--target-day", day, "--out", str(Path(work) / "report.json")]
            def offline(*a, **kw):
                return {"status": "no_exact_aces_market_available", "coverage_truncated": False, "errors": []}
            with patch("fortuna_aces_capture.collect_rendered", side_effect=offline) as rendered:
                with patch.object(sys, "argv", args), redirect_stdout(io.StringIO()):
                    main()
                self.assertEqual(rendered.call_args.kwargs["max_events"], MAX_EVENTS)
                self.assertEqual(rendered.call_args.kwargs["max_seconds"], 300)
                with patch.object(sys, "argv", args + ["--max-events", "200", "--max-seconds", "600"]), redirect_stdout(io.StringIO()):
                    main()
                self.assertEqual(rendered.call_args.kwargs["max_seconds"], 600)
                rendered.reset_mock()
                for bad_args in (["--max-events", "201"], ["--max-seconds", "601"],
                                 ["--allow-same-day", "--max-seconds", "301"],
                                 ["--max-seconds", "0"]):
                    with self.subTest(bad_args=bad_args), patch.object(sys, "argv", args + bad_args), redirect_stderr(io.StringIO()):
                        with self.assertRaises(SystemExit) as exc:
                            main()
                        self.assertEqual(exc.exception.code, 2)
                rendered.assert_not_called()

    def test_capped_clock_stops_after_pacing_before_next_request(self):
        seen, sleeps, instant = [], [], [0.]
        index = f'<a href="{URL}">Match</a><a href="{URL}-2">More</a>'
        def sleep(seconds):
            sleeps.append(seconds)
            instant[0] += seconds
        def get(url):
            seen.append(url)
            return index if url == INDEX else html()
        with patch("fortuna_aces_capture.clock.monotonic", side_effect=lambda: instant[0]), patch("fortuna_aces_capture.clock.sleep", side_effect=sleep):
            report = collect(date(2026, 11, 30), get=get, now=CAPTURE, sleep_seconds=0.6, max_seconds=1)
        self.assertEqual(seen, [INDEX, URL])
        self.assertEqual(sleeps, [0.6, 0.6])
        self.assertEqual(report["detail_requests"], 1)
        self.assertEqual(report["detail_stop_skipped"], 1)
        self.assertEqual(report["status"], "source_unavailable")
        self.assertTrue(report["coverage_truncated"])
        self.assertEqual(report["errors"][0]["reason"], "capture_time_budget_exceeded")

    def test_access_denial_or_rate_limit_stops_without_another_request(self):
        first_detail = URL
        category = "https://www.ifortuna.sk/stavkovanie/tenis/atp?tab=matches"
        for status, reason in ((403, "public_access_denied"), (429, "public_rate_limited")):
            for first_limit, prefix in ((INDEX, [INDEX]), (category, [INDEX, category]),
                                        (first_detail, [INDEX, category, first_detail])):
                with self.subTest(first_limit=first_limit, status=status):
                    seen = []
                    urls = (first_detail, first_detail + "-2", category)
                    def get(url):
                        seen.append(url)
                        _validate_navigation(SimpleNamespace(status=status if url == first_limit else 200), url)
                        return ''.join(f'<a href="{link}">Match</a>' for link in urls) if url == INDEX else ""
                    report = self.capture(get)
                    self.assertEqual(seen, prefix)
                    self.assertEqual(report["provider_requests"], len(prefix))
                    self.assertEqual(report["errors"][0]["reason"], reason)
                    self.assertEqual(report["status"], "source_unavailable")
                    self.assertTrue(report["coverage_truncated"])
                    self.assertEqual(report["exact_aces_pairs"], 0)

    def test_shell_outage_and_verified_empty_category_are_different(self):
        shell = self.capture(lambda _: '<html><body>Loading...</body></html>')
        self.assertEqual(shell["status"], "source_unavailable")
        empty = '<div data-testing-selector="OfferSportCategoryContainer"><div data-testing-selector="EmptyStateCard"></div></div>'
        self.assertEqual(self.capture(lambda _: empty)["status"], "no_exact_aces_market_available")
        betslip = '<div data-testing-selector="EmptyStateCard">Empty betslip</div>'
        self.assertEqual(self.capture(lambda _: betslip)["status"], "source_unavailable")

    def test_bounded_or_failed_scan_never_claims_complete_coverage(self):
        index = f'<a href="{URL}">1</a><a href="{URL}-2">2</a>'
        report = self.capture(lambda url: index if url == INDEX else html(), max_events=1)
        self.assertTrue(report["coverage_truncated"])
        def outage(url):
            if url == INDEX:
                return index
            raise RuntimeError('public_markets_not_rendered')
        report = self.capture(outage)
        self.assertEqual(report["status"], "source_unavailable")
        self.assertTrue(report["coverage_truncated"])
        self.assertEqual(report["errors"][0]["reason"], "public_markets_not_rendered")

    def test_finished_and_loaded_non_ace_details_do_not_block_an_exact_pair(self):
        finished_url, no_start_url = URL + '-finished', URL + '-no-start'
        finished = ('<div data-testing-selector="DetailPage">'
                    '<section data-testing-selector="FinishedMatchSubpage">'
                    '<div data-testing-selector="EmptyStateCard">Zápas skončil</div>'
                    '</section></div>')
        no_start = html(markets=[("Víťaz zápasu", [option("over"), option("under")])]).replace(
            '<span data-testing-selector="PrematchStartDateTime">30. 11. 2026 13:00</span>',
            '<section data-testing-selector="FixtureStripeContent" is-loading="false"></section>')
        pages = {INDEX: ''.join(f'<a href="{url}">Match</a>' for url in (finished_url, no_start_url, URL)),
                 finished_url: finished, no_start_url: no_start, URL: html()}
        scan = {}
        report = self.capture(pages.__getitem__, private_scan=scan)
        self.assertEqual(report["status"], "audited")
        self.assertFalse(report["coverage_truncated"])
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["finished_events"], 1)
        self.assertEqual(report["no_aces_without_start_events"], 1)
        self.assertEqual(report["exact_aces_pairs"], 1)
        self.assertEqual([e["source_url"] for e in report["events_in_target_window"]], [URL])
        self.assertCountEqual(scan["scanned_urls"], [finished_url, no_start_url, URL])
        self.assertEqual([e["source_url"] for e in scan["bindings"]], [URL])

    def test_missing_start_can_only_skip_a_rendered_offer_without_any_ace_label(self):
        time_tag = '<span data-testing-selector="PrematchStartDateTime">30. 11. 2026 13:00</span>'
        loaded = '<section data-testing-selector="FixtureStripeContent" is-loading="false"></section>'
        loading = loaded.replace('"false"', '"true"')
        regular_markets = [("Víťaz zápasu", [option("over"), option("under")])]
        for source, reason in (
            (html().replace(time_tag, loaded), "ambiguous_bookmaker_start_time"),
            (html(markets=[("Počet es v 1. sete", [])]).replace(time_tag, loaded), "ambiguous_bookmaker_start_time"),
            (html(markets=[("", [])]).replace(time_tag, loaded), "ambiguous_bookmaker_start_time"),
            (html(markets=regular_markets).replace(time_tag, loading), "ambiguous_bookmaker_start_time"),
            (html(markets=[]).replace(time_tag, loaded), "public_market_cards_missing"),
            (html(markets=regular_markets).replace(time_tag, loaded + time_tag)
             + time_tag.replace('13:00', '14:00'), "ambiguous_bookmaker_start_time"),
        ):
            with self.subTest(reason=reason, source=source):
                report = self.capture(lambda url: f'<a href="{URL}">Match</a>' if url == INDEX else source)
                self.assertEqual(report["status"], "source_unavailable")
                self.assertTrue(report["coverage_truncated"])
                self.assertEqual(report["errors"][0]["reason"], reason)
                self.assertEqual(report["no_aces_without_start_events"], 0)

    def test_empty_state_outside_the_finished_detail_never_masks_a_failure(self):
        source = ('<div data-testing-selector="DetailPage"></div>'
                  '<section data-testing-selector="FinishedMatchSubpage">'
                  '<div data-testing-selector="EmptyStateCard"></div></section>')
        report = self.capture(lambda url: f'<a href="{URL}">Match</a>' if url == INDEX else source)
        self.assertEqual(report["finished_events"], 0)
        self.assertEqual(report["status"], "source_unavailable")

    def test_finished_marker_conflicting_with_market_cards_cannot_supply_a_quote(self):
        terminal = ('<section data-testing-selector="FinishedMatchSubpage">'
                    '<div data-testing-selector="EmptyStateCard"></div></section>')
        source = html().removesuffix('</div>') + terminal + '</div>'
        report = self.capture(lambda url: f'<a href="{URL}">Match</a>' if url == INDEX else source)
        self.assertEqual(report["finished_events"], 0)
        self.assertEqual(report["status"], "source_unavailable")
        self.assertEqual(report["exact_aces_pairs"], 0)

    def test_already_started_and_outside_target_never_enter_consumer_list(self):
        for start in ("29. 11. 2026 21:00", "1. 12. 2026 13:00"):
            report = self.capture(lambda url: f'<a href="{URL}">1</a>' if url == INDEX else html(local_start=start))
            self.assertEqual(report["events_in_target_window"], [])
            self.assertEqual(report["exact_aces_pairs"], 0)

    def test_same_day_requires_opt_in_and_never_backdates_capture(self):
        now = datetime(2026, 11, 30, 6, tzinfo=timezone.utc)
        get = lambda url: f'<a href="{URL}">1</a>' if url == INDEX else html()
        with self.assertRaises(ValueError):
            collect(date(2026, 11, 30), get=get, now=now)
        report = collect(date(2026, 11, 30), get=get, now=now, allow_same_day=True, sleep_seconds=0)
        self.assertEqual(report["events_in_target_window"][0]["captured_at"], now.isoformat())


if __name__ == '__main__':
    unittest.main()
