"""Synthetic and network-free; never read native credentials or archives."""
from copy import deepcopy
from datetime import timedelta
import hashlib
import json

import pytest

from ace_pairing_shadow import audit_day, line, plan_fortuna_details, summarize
from propline_evening_odds import _single_book_quotes, SOURCE_URL
from test_fortuna_aces_quotes import CAPTURE, DAY, MORNING, URL, card, html, option, report


def prop(*book_sides, scheduled="2026-11-30T12:00:00+00:00", captured=CAPTURE):
    raw = {"id": 1234, "home_team": "Alexander Zverev", "away_team": "Ben Shelton",
           "commence_time": scheduled, "bookmakers": []}
    for idx, sides in enumerate(book_sides):
        raw["bookmakers"].append({"key": "book-" + str(idx), "markets": [
            {"key": "player_aces", "outcomes": [
                {"name": side, "description": "Ben Shelton", "point": point, "price": -110}
                for side, point in sides]}]})
    event = {"event_id": "1234", "provider": "propline", "source_url": SOURCE_URL,
             "players": [raw["home_team"], raw["away_team"]], "scheduled_at": scheduled,
             "captured_at": captured.isoformat(), "provider_raw_event": raw,
             "source_sha256": hashlib.sha256(json.dumps(raw, ensure_ascii=False,
             sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
             "aces_markets": [g for b in raw["bookmakers"] for g in _single_book_quotes(raw, b)[0]]}
    return {"schema": 1, "source": "propline_free", "target_betting_day": DAY,
            "captured_at": CAPTURE.isoformat(), "status": "audited", "coverage_truncated": False,
            "provider_requests": 1, "cdb_writes": 0, "published_picks_changed": 0,
            "provider_paid_calls": 0, "events_in_target_window": [event]}


def bundle(fortuna=None, propline=None, planned=None):
    value = {"day": DAY, "as_of": MORNING.isoformat(), "planned": [card()] if planned is None else planned,
             "sources": {}}
    for key, r in (("fortuna_sk", fortuna), ("propline", propline)):
        if r is not None:
            value["sources"][key] = {"report": r}
    return value


def fortuna(*options):
    return report(html(markets=[("Zápas: Počet es Ben Shelton", options)]))


@pytest.mark.parametrize("value", ["5,5", "5.5", 5.5, "05.500"])
def test_normalized_line(value):
    assert str(line(value)) == "5.5"


@pytest.mark.parametrize("value", [True, "5.50+", "5", "5.5000000001", "5e0", float("inf"),
                                   "5.4999999999", "-5.5", "100.5"])
def test_no_rounding_or_synthetic_lines(value):
    assert line(value) is None


def test_exact_pair_same_contract_both_providers_and_no_mutation_double_count():
    frozen = bundle(report(), prop([("Over", 10.5), ("Under", 10.5)]))
    before = deepcopy(frozen)
    summary = audit_day(frozen)
    assert frozen == before
    assert summary["qualification_complete"]
    assert summary["qualified"] == 1
    assert summary["issued"] is None
    assert summary["incremental_provider_requests"] == 0
    assert "rapidapi" not in json.dumps(summary)


def test_no_cross_provider_or_bookmaker_pairing():
    f = fortuna(option("under"))
    p = prop([("Over", 10.5)], [("Under", 10.5)])
    stats = audit_day(bundle(f, p))
    assert stats["qualified"] == 0
    assert stats["missing_side"] == 1


def test_no_cross_native_market():
    f = fortuna(option("over", market_id="ufo:mkt:100"),
                option("under", market_id="ufo:mkt:101"))
    stats = audit_day(bundle(f))
    assert stats["qualified"] == 0 and stats["missing_side"] == 1


def test_different_line_and_distinct_match_counts():
    stats = audit_day(bundle(fortuna(option("over"), option("under", line=11.5)),
                             prop([("Over", 10.5), ("Under", 11.5)])))
    assert stats["missing_side"] == stats["different_line"] == 1
    assert stats["qualified"] == 0


def test_duplicates_conflicting_fixture_and_sides():
    a, b = card(), {**card(), "event_id": "second-fixture"}
    stats = audit_day(bundle(report(), planned=[a, b]))
    assert stats["qualified"] == 0 and stats["ambiguous_identity"] == 2
    stats = audit_day(bundle(fortuna(option("over"), option("over", option_id="other"), option("under"))))
    assert stats["qualified"] == 0 and stats["missing_side"] == 1


def test_truncated_source_cannot_qualify_even_with_both_sides():
    f = report()
    f["coverage_truncated"] = True
    stats = audit_day(bundle(f))
    assert stats["qualified"] == 0 and not stats["qualification_complete"]
    assert stats["scan_truncated"] is None


def test_pre_kickoff_both_clocks_and_no_future_capture():
    p = prop([("Over", 10.5), ("Under", 10.5)], captured=MORNING + timedelta(seconds=1))
    stats = audit_day(bundle(None, p))
    assert stats["qualified"] == 0 and stats["late_capture"] == 1
    b = bundle(report(), p)
    b["planned"][0]["scheduled_at"] = "2026-11-30T11:59:00+00:00"
    b["as_of"] = "2026-11-30T11:59:00+00:00"
    stats = audit_day(b)
    assert stats["qualified"] == 0 and stats["late_capture"] == 1


def test_corrupt_native_report_and_issued_observed_only_from_separate_ledger():
    f = report()
    f["events_in_target_window"][0]["source_sha256"] = "b" * 64
    b = bundle(f)
    b["issued"] = {"verified_ledger_sha256": "a" * 64, "match_ids": ["A", "A", "B"]}
    stats = audit_day(b)
    assert stats["qualified"] == 0 and not stats["qualification_complete"]
    assert stats["issued"] == 2


def test_priority_before_cap_requires_unique_verified_catalogue_not_slug_guess():
    b = report()["events_in_target_window"][0]
    other = URL.replace("zverev-shelton", "different")
    assert plan_fortuna_details([other, URL], [b], [card()], limit=1) == ([URL], set())
    assert plan_fortuna_details([other, URL], [b, {**b, "source_url": other}],
                               [card()], limit=1) == ([other], set())
    f = report()
    f.update(candidate_urls=2, coverage_truncated=True)
    daily = bundle(f)
    daily["sources"]["fortuna_sk"]["detail_scan"] = {
        "urls": [other, URL], "catalog_bindings": [{**b, "source_url": other}],
        "limit": 1, "scanned_urls": [URL],
    }
    stats = audit_day(daily)
    assert stats["scan_truncated"] == 1 and stats["scan_truncated_exact"]
    assert stats["fortuna_priority_replay"]["planned_matches_scanned_original"] == 0
    assert stats["fortuna_priority_replay"]["planned_matches_at_same_limit_with_priority"] == 1


def test_week_tracks_unknown_and_never_uses_issued_as_qualified():
    week = summarize([{"day": DAY, "qualification_complete": True, "qualified": 0, "issued": 6}],
                     first_day=DAY)
    assert week["days_ge_3_confirmed"] == 0
    assert week["days_unknown"] == 6 and week["days_ge_3_exact"] is None
    week = summarize([{"day": DAY, "qualification_complete": False, "qualified": 3}], first_day=DAY)
    assert week["days_ge_3_confirmed"] == 1 and week["days_unknown"] == 6
    with pytest.raises(ValueError):
        summarize([{"day": DAY}, {"day": DAY}], first_day=DAY)


def test_premorning_real_clock_and_opened_inventory_does_not_invent_missing_identities():
    b = bundle(report())
    b["as_of"] = "2026-11-30T04:30:00+00:00"
    assert audit_day(b)["qualified"] == 1
    f = b["sources"]["fortuna_sk"]["report"]
    f.update(candidate_urls=2, coverage_truncated=True)
    b["sources"]["fortuna_sk"]["detail_scan"] = {
        "urls": [URL, URL.replace("zverev-shelton", "not-known")],
        "scanned_urls": [URL], "bindings": f["events_in_target_window"], "limit": 1,
    }
    out = audit_day(b)
    assert out["scan_truncated"] is None and not out["scan_truncated_exact"]
    assert out["fortuna_priority_replay"] is None
    assert out["qualified"] == 0 and not out["qualification_complete"]


def test_fortuna_detail_cap_and_mid_scan_timeout_are_not_conflated():
    f = report()
    original_urls = [URL, URL.replace("zverev-shelton", "synthetic-other"),
                     URL.replace("zverev-shelton", "synthetic-third")]
    daily = bundle(f)
    scan = dict(urls=original_urls, scanned_urls=[URL], limit=1)
    daily["sources"]["fortuna_sk"]["detail_scan"] = scan
    f.update(candidate_urls=3, coverage_truncated=True, detail_requests=1, errors=[])
    observed = audit_day(daily)["fortuna_detail_budget"]
    assert observed["not_opened"] == observed["excluded_by_detail_cap"] == 2
    assert observed["not_opened_inside_cap"] == 0
    assert observed["detail_deadline_observed"] is False
    scan["limit"] = 2
    f["errors"] = [{"url": original_urls[1], "reason": "capture_time_budget_exceeded"}]
    observed = audit_day(daily)["fortuna_detail_budget"]
    assert observed["not_opened"] == 2
    assert observed["excluded_by_detail_cap"] is None
    assert observed["not_opened_inside_cap"] == 1
    assert observed["detail_deadline_observed"] is True


def test_fortuna_budget_with_unverified_order_or_mismatched_metadata():
    f = report()
    other = URL.replace("zverev-shelton", "synthetic-other")
    daily = bundle(f)
    f.update(candidate_urls=2, detail_requests=1, coverage_truncated=True)
    daily["sources"]["fortuna_sk"]["detail_scan"] = {
        "urls": [other, URL], "scanned_urls": [URL], "limit": 1,
    }
    observed = audit_day(daily)["fortuna_detail_budget"]
    assert not observed["historical_order_verified"]
    assert observed["excluded_by_detail_cap"] is None
    f["detail_requests"] = 2
    assert audit_day(daily)["fortuna_detail_budget"] is None
