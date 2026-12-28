"""Synthetic winner markets only. No account, release, provider, or DB client."""
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from threading import Event
from types import SimpleNamespace

import pytest

from tbt.services.engine import reconcile_ledger
from tbt.services.market_blend import blend
from tbt.services.market_selection import (
    annotate_market_publication_candidates, attach_market_sections_to_feed, select_market_sections,
)
from tbt.services.match_winner_quote import representative_h2h
from tbt.services.publication import (
    build_daily_offer_snapshot, confirm_market_publications,
    restore_published_market_snapshots, validate_market_publication_candidate,
)
from tbt.services.winner_wave import ENV, Pair, enabled, observed_pair, two_wave
from winner_price_waves import context, decorate, prefetch_board, prepare, price_row, pulse_pairs

NOW = datetime(2026, 12, 21, 7, tzinfo=timezone.utc)
DAY = NOW.date().isoformat()
START = NOW + timedelta(hours=12)
BASE = Pair("e", ("x", "y"), (1.7, 2.2), "book-A", 1, NOW - timedelta(minutes=5), START, "s")
LATER = Pair("e", ("y", "x"), (1.4, 2.9), "book-B", 5, NOW + timedelta(hours=1), START, "t")


def fixture(event="e", model=.72):
    return {"event_id": event, "id": event, "tour": "ATP", "competition": "ATP",
            "tournament": "Test", "model_version": "fixture",
            "created_at": (NOW - timedelta(minutes=10)).isoformat(), "scheduled_at": START.isoformat(),
            "player1": {"id": "x", "name": "Side X", "probability": model, "rank": 50},
            "player2": {"id": "y", "name": "Side Y", "probability": 1-model, "rank": 60},
            "data_depth": 1, "confidence": model, "winner_id": "x",
            "quality": {slot: {"matches": 50, "surface_matches": 8} for slot in ("player1", "player2")}}


def board(pair=LATER):
    return {"book": "tipsport", "event_id": pair.provider_event,
            "players": ["Side Y", "Side X"], "winner": {"0": pair.prices[0], "1": pair.prices[1]},
            "captured_at": pair.captured.isoformat(), "source_updated_at": pair.captured.isoformat(),
            "scheduled_at": pair.start.isoformat()}


def test_default_off_and_off_selector_identical(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    assert not enabled()
    predictions = [price_row(fixture(), BASE, DAY)]
    current = select_market_sections(predictions)
    assert current == select_market_sections(deepcopy(predictions), winner_quotes=None)
    assert "issued_probability" not in current["top_daily_picks"][0]
    monkeypatch.setenv(ENV, "true")
    assert enabled()


def test_single_origin_side_stays_even_below_half():
    args = context(fixture(), LATER.captured)
    first = two_wave(.72, BASE, **args)
    assert first["wave"] == 1 and first["probability"] == pytest.approx(blend(.72, 2.2/3.9))
    second = two_wave(.72, BASE, LATER, **args)
    assert second["wave"] == 2 and second["odds"] == LATER.prices[1]
    assert second["probability"] == pytest.approx(blend(.72, 1.4/4.3))  # original prior
    assert second["probability"] < .5
    assert second == two_wave(.72, BASE, LATER, **args)
    assert two_wave(.72, None, LATER, **args)["wave"] == 1
    assert two_wave(.72, None, LATER, issued_at=NOW, **args)["wave"] == 2
    assert two_wave(.72, None, **args)["probability"] == .72
    assert two_wave(.72, BASE, replace(LATER, captured=NOW), issued_at=NOW, **args) == first


@pytest.mark.parametrize("change", [
    {"event": "other"}, {"players": ("x", "other")}, {"prices": (2,)},
    {"prices": (1.3, None)}, {"prices": (1.5, True)}, {"prices": (1.5, float("nan"))},
    {"book": ""}, {"book": "median"}, {"captured": START}, {"captured": BASE.captured},
    {"captured": NOW - timedelta(hours=8)}, {"start": START + timedelta(minutes=31)},
    {"price_at": NOW - timedelta(hours=2)}, {"price_at": START}, {"provider": 1},
])
def test_bad_update_is_not_a_wave(change):
    args = context(fixture(), LATER.captured)
    assert two_wave(.72, BASE, replace(LATER, **change), **args) == two_wave(.72, BASE, **args)


def test_late_no_market_or_refresh():
    assert two_wave(.72, None, LATER, **context(fixture(), START))["wave"] == 0
    assert not pulse_pairs([board()], [fixture()], START)
    assert not pulse_pairs([dict(board(), players=["Side Y", "Other Z"])], [fixture()], LATER.captured)
    assert not pulse_pairs([dict(board(), winner={"0": 2})], [fixture()], LATER.captured)
    assert not pulse_pairs([board(), board()], [fixture()], LATER.captured)
    assert not pulse_pairs([board()], [fixture(), fixture("other")], LATER.captured)
    [p] = pulse_pairs([board()], [fixture()], LATER.captured)["e"]
    assert p.players == LATER.players and p.price("x") == LATER.price("x")


def test_stalled_board_does_not_hold_publication():
    started, release = Event(), Event()

    def slow():
        started.set()
        release.wait(3)
        return SimpleNamespace(data={"offer": {}})

    try:
        read = prefetch_board(slow)
        assert started.wait(1)
        assert read().data == {}
        assert not release.is_set()
    finally:
        release.set()


def test_pulse_at_issue_equals_an_api_pair_without_a_mark():
    pulse = replace(LATER, prices=(2.2, 1.7), captured=BASE.captured)
    priced = price_row(fixture(), pulse, DAY)
    prices, links = prepare([priced], [board(pulse)], {}, now=NOW, day=DAY)
    api, _ = prepare([price_row(fixture(), BASE, DAY)], [], {}, now=NOW, day=DAY)
    assert prices["e"]["issued_probability"] == api["e"]["issued_probability"]
    feed = select_market_sections([priced], winner_quotes=prices)
    decorate(feed, {}, links, now=NOW)
    assert feed["top_daily_picks"][0]["winner_wave"]["wave"] == 1


def test_prefer_api_and_choose_one_latest_pulse_not_median():
    direct = price_row(fixture(), BASE, DAY)
    other = dict(board(), book="fortuna-sk", winner={"0": 1.7, "1": 2.2})
    prices, links = prepare([direct], [board(), other], {}, now=LATER.captured, day=DAY)
    assert prices["e"]["betting"]["odds"] == BASE.price("x")
    feed = {"upcoming": [fixture()]}
    decorate(feed, {}, {}, now=NOW)
    assert feed["upcoming"][0]["winner_wave"]["wave"] == 0
    refreshed = {"upcoming": [fixture()]}
    decorate(refreshed, feed, links, now=LATER.captured)
    wave = refreshed["upcoming"][0]["winner_wave"]
    assert wave["odds"] == LATER.price("x") and wave["wave"] == 2 and wave["issued_odds"] is None
    assert "betting" not in refreshed["upcoming"][0]


def test_lock_display_and_value_keeps_model(monkeypatch):
    monkeypatch.setenv("TBT_VALUE_LEVELS", "ATP")
    locks_price = replace(BASE, prices=(1.3, 3.8))
    value_price = replace(BASE, event="f", prices=(1.93, 1.93))
    rows = [price_row(fixture(), locks_price, DAY), price_row(fixture("f"), value_price, DAY)]
    original = deepcopy(rows)
    off = select_market_sections(rows)
    quotes, links = prepare(rows, [], {}, now=NOW, day=DAY)
    selected = select_market_sections(rows, winner_quotes=quotes)
    decorate(selected, {}, links, now=NOW)
    assert rows == original and len(off["value_picks"]) == 1
    assert selected["value_picks"] == off["value_picks"]
    assert selected["prime_picks"][0]["winner_wave"]["probability"] == quotes["e"]["issued_probability"]


def test_direct_book_propline_ledger_and_dynamic_refresh_are_disjoint(monkeypatch):
    row = fixture()
    payload = {"bookmakers": [
        {"key": key, "markets": [{"key": "h2h", "updated_at": BASE.captured.isoformat(),
                                   "outcomes": [{"name": "Side X", "price": x},
                                                {"name": "Side Y", "price": y}]}]}
        for key, x, y in (("one", 1.62, 2.34), ("two", 1.72, 2.11))]}
    monkeypatch.delenv(ENV, raising=False)
    off, _ = representative_h2h(payload, row, captured_at=BASE.captured, provider_event_id="prop")
    assert "winner_pairs" not in off
    monkeypatch.setenv(ENV, "true")
    actual, _ = representative_h2h(payload, row, captured_at=BASE.captured, provider_event_id="prop")
    assert len(actual["winner_pairs"]) == 2 and actual["provenance"] == off["provenance"]
    median = price_row(row, replace(BASE, provider=2, book="median", prices=(1.67, 2.225)), DAY)
    median["betting"].update(actual["provenance"])
    assert observed_pair(median) is None  # these prices are not the stored median
    quotes, _ = prepare([median], [], {"e": actual["winner_pairs"]}, now=NOW, day=DAY)
    assert quotes["e"]["betting"]["odds"] == 1.72
    annotated = annotate_market_publication_candidates([median], winner_quotes=quotes, public_offer_day=DAY)
    ledger = reconcile_ledger([], annotated, [], NOW)
    feed = attach_market_sections_to_feed({}, annotated, winner_quotes=quotes, public_offer_day=DAY)
    feed = restore_published_market_snapshots(feed, ledger)
    validate_market_publication_candidate(feed, ledger)
    [pub] = ledger[0]["market_publications"]
    assert pub["odds"] == 1.72 and pub["issued_probability"] == quotes["e"]["issued_probability"]
    assert pub["model_probability"] == row["player1"]["probability"]
    before = build_daily_offer_snapshot(feed, now=NOW)
    decorate(feed, {}, {}, now=NOW)
    ledger, count = confirm_market_publications(ledger, feed, now=NOW)
    assert count == 1
    immutable = json.dumps(ledger, sort_keys=True)
    links = pulse_pairs([board()], [row], LATER.captured)
    updated = deepcopy(feed)
    decorate(updated, feed, links, now=LATER.captured)
    validate_market_publication_candidate(updated, ledger)
    after = build_daily_offer_snapshot(updated, now=NOW)
    assert after == before
    assert json.dumps(ledger, sort_keys=True) == immutable
    [card] = updated["top_daily_picks"]
    assert card["winner_id"] == "x" and card["winner_wave"]["odds"] == LATER.price("x")
    assert card["winner_wave"]["issued_odds"] == 1.72 and card["winner_wave"]["wave"] == 2
    again = deepcopy(updated)
    decorate(again, updated, links, now=LATER.captured + timedelta(minutes=1))
    assert again == updated
    late = deepcopy(feed)
    decorate(late, feed, links, now=START)
    assert late == feed


@pytest.mark.parametrize("have_api", [False, True])
def test_fresh_pulse_can_reach_top_from_unpriced_or_incomplete_api(have_api):
    row = fixture()
    if have_api:
        row = price_row(row, BASE, DAY)
        row["match_winner_market"].pop("player1_odds")
    pulse = replace(LATER, prices=(2.2, 1.7), captured=BASE.captured)
    quotes, links = prepare([row], [board(pulse)], {}, now=NOW, day=DAY)
    annotated = annotate_market_publication_candidates([row], winner_quotes=quotes, public_offer_day=DAY)
    ledger = reconcile_ledger([], annotated, [], NOW)
    feed = attach_market_sections_to_feed({}, annotated, winner_quotes=quotes, public_offer_day=DAY)
    validate_market_publication_candidate(feed, ledger)
    decorate(feed, {}, links, now=NOW)
    assert ledger[0]["market_publications"][0]["provider_id"] == 5
    assert feed["top_daily_picks"][0]["winner_wave"]["wave"] == 1
    assert not feed["value_picks"]
    broken = deepcopy(feed)
    broken["top_daily_picks"][0]["issued_probability"] += .001
    with pytest.raises(RuntimeError):
        validate_market_publication_candidate(broken, ledger)


@pytest.mark.parametrize("field,value", [
    ("odds_source_id", "different"), ("odds_provider_event_id", "different"),
    ("odds_price_basis", "classical_median"), ("odds_bookmaker_count", 2),
    ("odds_bookmaker", "other"), ("odds_bookmakers", ["book-A", "book-B"]),
])
def test_ambiguous_provenance_never_enters_a_blend(field, value):
    row = price_row(fixture(), BASE, DAY)
    row["match_winner_market"][field] = value
    assert observed_pair(row) is None


def consensus_row():
    row = price_row(fixture(), replace(BASE, provider=2, prices=(1.67, 2.225)), DAY)
    books = {"odds_price_basis": "classical_median", "odds_bookmaker": None,
             "odds_bookmakers": ["one", "two"], "odds_bookmaker_count": 2,
             "odds_market_median": {"player1": 1.67, "player2": 2.225}}
    row["betting"].update(books)
    for key in ("odds_price_basis", "odds_bookmaker", "odds_bookmakers", "odds_bookmaker_count"):
        row["match_winner_market"].pop(key, None)  # the stored two-way market omits them
    return row


def test_verified_median_is_issued_whole_and_beats_the_best_single_price():
    row = consensus_row()
    pair = observed_pair(row)
    assert pair.consensus and pair.prices == (1.67, 2.225)
    single = {"players": ["x", "y"], "prices": [1.72, 2.11], "book": "two", "provider_event": "s",
              "scheduled_at": START.isoformat(), "captured_at": BASE.captured.isoformat(),
              "price_at": BASE.captured.isoformat()}
    quotes, _ = prepare([row], [], {"e": [single]}, now=NOW, day=DAY)
    assert quotes["e"]["betting"] == row["betting"]
    fair = (1/1.67) / (1/1.67 + 1/2.225)
    assert quotes["e"]["issued_probability"] == pytest.approx(blend(.72, fair))


@pytest.mark.parametrize("place,field,value", [
    ("betting", "odds_bookmakers", ["one"]), ("betting", "odds_bookmakers", ["one", "one"]),
    ("betting", "odds_bookmakers", None), ("betting", "odds_bookmaker_count", 3),
    ("betting", "odds_market_median", None),
    ("betting", "odds_market_median", {"player1": 1.8, "player2": 2.225}),
    ("match_winner_market", "odds_bookmaker_count", 1),
    ("match_winner_market", "odds_bookmakers", ["one", "three"]),
])
def test_unverifiable_median_is_refused(place, field, value):
    row = consensus_row()
    row[place][field] = value
    assert observed_pair(row) is None


@pytest.mark.parametrize("field,value", [
    ("actual_start", NOW.isoformat()), ("original_scheduled_at", NOW.isoformat()),
    ("status", "canceled"), ("status", "IN_PROGRESS"), ("runtime_match_started", True),
])
def test_no_update_when_another_clock_or_status_says_closed(field, value):
    row = {**fixture(), field: value}
    assert not pulse_pairs([board()], [row], LATER.captured)


def test_pulse_outage_and_expiration():
    row = price_row(fixture(), BASE, DAY)
    prices, links = prepare([row], [None, {"winner": True}], {}, now=NOW, day=DAY)
    assert prices["e"]["betting"] == row["betting"]
    feed = select_market_sections([row], winner_quotes=prices)
    decorate(feed, {}, links, now=NOW)
    later = deepcopy(feed)
    decorate(later, feed, {"e": [LATER]}, now=LATER.captured)
    assert later["top_daily_picks"][0]["winner_wave"]["wave"] == 2
    stale = deepcopy(later)
    decorate(stale, later, {}, now=NOW+timedelta(hours=10))
    assert stale == feed


def test_original_model_survives_upcoming_refresh():
    feed = {"upcoming": [fixture()]}
    decorate(feed, {}, {}, now=NOW)
    refreshed = {"upcoming": [fixture(model=.85)]}
    decorate(refreshed, feed, {"e": [LATER]}, now=LATER.captured)
    wave = refreshed["upcoming"][0]["winner_wave"]
    assert wave["model_probability"] == .72
    assert wave["probability"] == pytest.approx(blend(.72, 1.4/4.3))


def test_old_issued_card_without_frozen_wave_stays_legacy():
    card = price_row(fixture(), BASE, DAY)
    card["market_publications"] = [{"market": "match_winner", "selection_id": "x",
                                   "issued_at": NOW.isoformat(), "model_probability": .72}]
    feed = {"top_daily_picks": [card]}
    old = deepcopy(feed)
    decorate(feed, {}, {"e": [LATER]}, now=LATER.captured)
    assert feed == old
