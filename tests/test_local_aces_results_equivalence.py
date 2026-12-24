"""BlinQ's own Aces prices grade the pick but never enter average odds, units or ROI."""
from copy import deepcopy
from datetime import datetime, timezone

from tbt.services.local_ace_results import local_ace_result_odds
from tbt.services.dashboard_kpis import published_results_metrics
from tbt.services.engine import betting_performance


def _row(event, selection, correct, *, day="2026-11-02", odds=None,
         price_status="projection_only", basis=None, line=4.5, contract="player_total_ou"):
    pub = {
        "market": "aces", "section": "ace", "selection_id": selection,
        "price_contract": contract, "ou_side": "over", "market_line": line,
        "price_status": price_status, "odds": odds, "price_basis": basis,
        "issued_at": f"{day}T07:30:00Z", "publication_status": "published",
        "result": {"correct": correct, "status": "hit" if correct else "miss"},
    }
    return {"event_id": event, "scheduled_at": f"{day}T14:00:00Z",
            "market_publications": [pub]}


def test_local_aces_count_in_hit_rate_but_not_in_roi():
    won = _row("17467964", "270414", True, odds=1.79,
               price_status="priced_projection", basis="local_aces_statistical_v1")
    lost = _row("17468525", "289146", False)
    original = deepcopy([won, lost])
    expected_price = local_ace_result_odds(lost, lost["market_publications"][0])
    assert expected_price is not None and 1.60 <= expected_price <= 1.80
    rows = [won, lost]
    backend = published_results_metrics({"results": rows}, "7",
                now=datetime(2026, 11, 5, tzinfo=timezone.utc))
    engine = betting_performance(rows)["overall"]
    for result in (backend, engine):
        assert result["wins"] == 1 and result["losses"] == 1
        assert result["staked_units"] == 0 and result["profit_units"] == 0
        assert result["roi"] is None and result["avg_odds"] is None
    assert rows == original


def test_local_aces_refuse_old_or_ambiguous_contracts_without_changing_history():
    prior = _row("legacy", "person", True, day="2026-10-31")
    no_line = _row("new", "person", True, line=None)
    wrong = _row("new", "person", True, contract="player_superiority")
    late = _row("new", "person", True)
    late["market_publications"][0]["issued_at"] = "2026-11-02T15:30:00Z"
    for row in (prior, no_line, wrong, late):
        pub = row["market_publications"][0]
        assert local_ace_result_odds(row, pub) is None
        assert betting_performance([row])["overall"]["staked_units"] == 0


def test_only_the_market_priced_pick_is_in_overall_roi():
    local = _row("a", "a-pick", True, odds=1.73,
                 price_status="priced_projection", basis="local_aces_statistical_v1")
    winner = {"event_id": "b", "scheduled_at": "2026-11-02T14:00:00Z",
              "market_publications": [{
                  "market": "match_winner", "section": "top_daily",
                  "selection_id": "b-pick", "issued_at": "2026-11-02T07:30:00Z",
                  "price_status": "priced", "odds": 1.98,
                  "result": {"correct": True, "staked_units": 1.0, "profit_units": .98},
              }]}
    rows = [local, winner]
    overall = betting_performance(rows)["overall"]
    assert overall["n"] == 2 and overall["staked_units"] == 1
    assert abs(overall["profit_units"] - .98) < 1e-9
    dashboard = published_results_metrics({"results": rows}, "7",
               now=datetime(2026, 11, 5, tzinfo=timezone.utc))
    assert dashboard["sample"] == 2 and dashboard["stake_count"] == 1
    assert abs(dashboard["roi"] - .98) < 1e-9


def test_pickem_multiplier_and_placeholder_are_not_odds():
    row = _row("a", "p", True, odds=1.9, price_status="priced_projection")
    pub = row["market_publications"][0]
    pub.update(provider_id=2, odds_source="propline", odds_bookmaker="DraftKings", captured_at="2026-11-02T06:00:00Z",
               odds_contract_version="ace_df_real_api_v1")
    pub["result"].update(staked_units=1.0, profit_units=.9)
    assert abs(betting_performance([row])["overall"]["roi"] - .9) < 1e-9
    for change in ({"odds_bookmaker": "PrizePicks"}, {"odds_bookmaker": "Underdog Fantasy"}, {"odds": 2.0}):
        other = deepcopy(row)
        other["market_publications"][0].update(change)
        metrics = betting_performance([other])["overall"]
        assert metrics["wins"] == 1 and metrics["staked_units"] == 0 and metrics["roi"] is None


def test_separate_frozen_ou_lines_count_once_each_but_duplicate_receipt_dedupes():
    first = _row("same", "player", True, odds=1.72,
                 price_status="priced_projection", basis="local_aces_statistical_v1", line=4.5)
    second = deepcopy(first)
    second["market_publications"][0]["market_line"] = 5.5
    duplicate = deepcopy(first)
    for source in (betting_performance,):
        metrics = source([first, second, duplicate])["overall"]
        assert metrics["n"] == 2
        assert metrics["staked_units"] == 0
    backend = published_results_metrics({"results": [first, second, duplicate]}, "7",
              now=datetime(2026, 11, 5, tzinfo=timezone.utc))
    assert backend["sample"] == 2 and backend["stake_count"] == 0
