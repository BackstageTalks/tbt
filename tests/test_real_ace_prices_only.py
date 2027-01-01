"""Owner rule of 2 January 2027: aces enter the offer only at a real price; a Slovak price replaces any other."""
import json
import re
from pathlib import Path

import pytest

import release_store
from pulse_sk_offer import price_most_aces
from tbt.services.ace_market_price import offer_with_real_ace_prices, priced_candidates
from tbt.services.most_aces_pricing import freeze_most_aces_price

ROOT = Path(__file__).resolve().parents[1]
REAL = {"price_status": "priced_projection", "provider_id": 2, "captured_at": "2027-01-02T05:00:00+00:00", "odds": 1.8}
ACE = {"event_id": "1", "market": "aces", **REAL, "odds_source": "propline", "odds_bookmaker": "Example Book",
       "odds_contract_version": "ace_df_real_api_v1"}
MOST = {"event_id": "2", "market": "most_aces", **REAL, "provider_id": 1, "odds_source": "rapidapi"}
OWN_ACE = {"event_id": "3", "market": "aces", "price_status": "projection_only", "odds": None}
OWN_MOST = {"event_id": "4", "market": "most_aces", "price_status": "priced_projection", "odds": 1.59,
            "odds_source": "blinq_statistical", "provider_id": None, "captured_at": None}
DFS = {**ACE, "event_id": "5", "odds_bookmaker": "PrizePicks"}
DOUBLE = {"event_id": "6", "market": "double_faults", "price_status": "projection_only"}


def test_offer_keeps_real_prices_and_other_markets():
    rows = [OWN_ACE, ACE, OWN_MOST, MOST, DFS, DOUBLE]
    feed = {"ace_picks": rows, "results": [{"id": 1}]}
    shown = offer_with_real_ace_prices(feed)
    assert shown["ace_picks"] == [ACE, MOST, DOUBLE]
    assert shown["results"] is feed["results"] and feed["ace_picks"] is rows and len(rows) == 6
    clean = {"ace_picks": [ACE]}
    assert offer_with_real_ace_prices(clean) is clean
    assert offer_with_real_ace_prices({}) == {}


def test_publication_skips_unpriced_but_keeps_an_issued_match():
    assert priced_candidates([OWN_ACE, ACE, OWN_MOST]) == [ACE]
    assert priced_candidates([OWN_ACE, OWN_MOST], {"4"}) == [OWN_MOST]
    assert priced_candidates(None) == []


def test_gate_runs_before_the_own_price_and_the_api_filters_before_access():
    pipeline = (ROOT / "scripts/pipeline.py").read_text(encoding="utf-8")
    assert pipeline.index("ace_winner_picks = priced_candidates(") < pipeline.index("freeze_most_aces_price(row) for row")
    api = (ROOT / "api/function_app.py").read_text(encoding="utf-8")
    assert api.index("source_feed = annotate_most_aces_offer(source_feed)") < api.index(
        "source_feed = offer_with_real_ace_prices(source_feed)") < api.index("issued_results = source_feed.get")
    assert freeze_most_aces_price({**MOST, "issued_at": None})["odds"] == 1.8


def test_slovak_price_replaces_an_api_price():
    from datetime import datetime, timezone
    card = {**MOST, "selection_id": "a", "player1": {"id": "a"}, "player2": {"id": "b"},
            "scheduled_at": "2027-01-02T12:00:00+00:00"}
    event = {"event_id": "sk", "book": next(iter(__import__("pulse_sk_offer").BOOKS)), "captured_at": "2027-01-02T06:00:00+00:00",
             "scheduled_at": card["scheduled_at"], "most": {"0": 1.95, "1": 2.4, "market_id": "m"}}
    rows, counts = price_most_aces([card], {"2": [(event, {0: 0, 1: 1})]}, datetime(2027, 1, 2, 7, tzinfo=timezone.utc))
    assert counts["priced"] == 1 and rows[0]["odds"] == 1.95 and rows[0]["odds_source"] == "pulse_sk"
    assert price_most_aces([card], {}, datetime(2027, 1, 2, 7, tzinfo=timezone.utc))[0] == [card]


def store(monkeypatch, tag, asset):
    def empty_answer(*_args):
        raise RuntimeError("GitHub CLI operation failed: unexpected end of JSON input")
    monkeypatch.setattr(release_store, "gh", empty_answer)
    item = object.__new__(release_store.ReleaseStore)
    item.repository, item.tag = "BackstageTalks/tbt-data", tag
    item._release_asset_inventory = lambda: {asset["name"]: asset}
    return item


@pytest.mark.parametrize("tag", ["tbt-data-v1", "tbt-predictions-v1"])
def test_rename_with_an_empty_answer_is_checked_not_failed(monkeypatch, tag):
    done = {"id": 7, "name": "ledger.json", "state": "uploaded", "digest": "sha256:" + "a" * 64, "size": 3}
    assert store(monkeypatch, tag, done)._asset_api("PATCH", 7, name="ledger.json") == ""
    with pytest.raises(RuntimeError, match="unexpected end"):
        store(monkeypatch, tag, {**done, "id": 8})._asset_api("PATCH", 7, name="ledger.json")
