from copy import deepcopy
from dataclasses import replace
from datetime import timedelta

from test_winner_waves import BASE, LATER, NOW, DAY, fixture
from winner_price_waves import decorate, prepare, price_row
from tbt.services.market_selection import select_market_sections, annotate_market_publication_candidates
from tbt.services.top_blend import ENV, late_context, ranked, ADDED_TOP_LIMIT
from tbt.services.engine import reconcile_ledger
from tbt.services.publication import restore_published_market_snapshots, validate_market_publication_candidate
from tbt.services.market_selection import attach_market_sections_to_feed


def test_b2_off_is_exact_and_no_floor_or_tier_when_on(monkeypatch):
    a = price_row(fixture("a", model=.70), replace(BASE, event="a", prices=(1.9, 2.0)), DAY)
    b = price_row({**fixture("b", model=.58), "competition": "Challenger"},
                  replace(BASE, event="b", prices=(1.5, 3.0)), DAY)
    rows = [a,b]
    quotes, _ = prepare(rows, [], {}, now=NOW, day=DAY)
    monkeypatch.delenv(ENV, raising=False)
    off = select_market_sections(rows, winner_quotes=quotes)
    assert [r["event_id"] for r in off["top_daily_picks"]] == ["a"]
    monkeypatch.setenv(ENV, "true")
    on = select_market_sections(rows, winner_quotes=quotes)
    assert [r["event_id"] for r in on["top_daily_picks"]] == ["b", "a"]
    assert all(r["added"] is False for r in on["top_daily_picks"])
    assert on["value_picks"] == off["value_picks"]
    assert not select_market_sections(rows, winner_quotes={})["top_daily_picks"]
    assert select_market_sections(rows) == select_market_sections(rows, winner_quotes=None)


def test_late_has_independent_budget_and_preserves_ledger_flag(monkeypatch):
    monkeypatch.setenv(ENV, "true")
    rows = []
    history = {"upcoming": []}
    quotes = {}
    for i in range(7):
        row = fixture(str(i), model=.72)
        history["upcoming"].append(deepcopy(row))
        pair = replace(BASE, event=str(i), provider=5, prices=(1.70,2.2), captured=LATER.captured)
        card = price_row(row, pair, DAY)
        rows.append(card)
        quotes[str(i)] = {"betting": card["betting"], "match_winner_market": card["match_winner_market"],
                          "issued_probability": .7}
    decorate(history, {}, {}, now=NOW)
    ledger = [{"event_id": "old"+str(i), "market_publications": [{
        "market":"match_winner", "section":"top_daily", "betting_day":DAY,
        "issued_at":NOW.isoformat(), "publication_status":"published", "added":False
    }]} for i in range(5)]
    context = late_context(history, ledger, DAY, morning=False)
    selected = select_market_sections(rows, winner_quotes=quotes, top_late_context=context)
    assert len(selected["top_daily_picks"]) == ADDED_TOP_LIMIT
    assert all(card["added"] is True for card in selected["top_daily_picks"])
    annotated = annotate_market_publication_candidates(rows, winner_quotes=quotes, top_late_context=context)
    candidate_ledger = reconcile_ledger([], annotated, [], LATER.captured)
    feed = attach_market_sections_to_feed({}, annotated, winner_quotes=quotes, top_late_context=context)
    feed = restore_published_market_snapshots(feed, candidate_ledger)
    validate_market_publication_candidate(feed, candidate_ledger)
    assert all(r["added"] is True for r in feed["top_daily_picks"])
    assert sum(p.get("added") is True for r in candidate_ledger for p in r["market_publications"]) == 5
    later_ledger = ledger + [{"event_id": str(i), "market_publications": [{
        "market":"match_winner", "section":"top_daily", "betting_day":DAY,
        "issued_at":LATER.captured.isoformat(), "publication_status":"published", "added":True
    }]} for i in range(5)]
    saturated = late_context(history, later_ledger, DAY, morning=False)
    assert not select_market_sections(rows, winner_quotes=quotes, top_late_context=saturated)["top_daily_picks"]
