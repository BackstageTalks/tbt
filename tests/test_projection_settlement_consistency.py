import json
from datetime import datetime, timedelta, timezone

import pytest

from tbt.schemas import MatchRecord
from tbt.services.engine import _betting_metrics, _settle_projection_publications

START = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
NOW = START + timedelta(hours=5)


def _match(stats, status="finished"):
    return MatchRecord(
        match_id="1", tour="atp", scheduled_at=START, player1_id="a", player1_name="A",
        player2_id="b", player2_name="B", winner_id="a", surface="hard",
        tournament="T", tournament_level="ATP 250", stats=stats, status=status,
    )


def _pub(**extra):
    return {
        "market": "aces", "section": "ace", "selection_id": "a", "odds": 1.9,
        "issued_at": "2026-12-20T05:00:00+00:00", "price_contract": "player_total_ou",
        "ou_side": "over", "market_line": 5.5, "price_status": "priced_projection", **extra,
    }


def _settle(pub, match, now=NOW):
    _settle_projection_publications({"market_publications": [pub]}, match, now)
    return pub["result"]


def test_missing_opponent_count_is_strict_json_and_never_a_false_correction():
    pub = _pub()
    first = _settle(pub, _match({"p1_aces": 8}))
    assert (first["status"], first["opponent_actual_count"]) == ("hit", None)
    json.dumps(first, allow_nan=False)
    # The pipeline stores and reloads the ledger between two refreshes.
    pub = json.loads(json.dumps(pub, allow_nan=False))
    assert "corrected_at" not in _settle(pub, _match({"p1_aces": 8}), NOW + timedelta(hours=1))


def test_newly_supplied_opponent_count_is_still_recorded_as_a_correction():
    pub = _pub()
    _settle(pub, _match({"p1_aces": 8}))
    again = _settle(pub, _match({"p1_aces": 8, "p2_aces": 3}), NOW + timedelta(hours=1))
    assert again["opponent_actual_count"] == 3 and again["corrected_at"]


@pytest.mark.parametrize("side,count,status,profit", [
    ("over", 7, "hit", 0.9), ("under", 7, "miss", -1.0),
    ("over", 5, "void", 0.0), ("under", 5, "void", 0.0),
])
def test_retirement_keeps_a_crossed_aces_line_and_voids_the_rest(side, count, status, profit):
    pub = _pub(ou_side=side)
    result = _settle(pub, _match({"p1_aces": count, "p2_aces": 1}, status="retired"))
    assert result["status"] == status
    assert result["profit_units"] == pytest.approx(profit)
    assert (result.get("retirement_line_decided") is True) == (status != "void")
    metrics = _betting_metrics([pub])
    assert (metrics["n"], metrics["voids"]) == ((0, 1) if status == "void" else (1, 0))


@pytest.mark.parametrize("extra,stats,status", [
    ({}, {}, "retired"),
    ({}, {"p1_aces": 9}, "walkover"),
    ({"market": "double_faults"}, {"p1_double_faults": 9}, "retired"),
    ({"market": "most_aces", "price_contract": "player_superiority", "market_line": None,
      "ou_side": None}, {"p1_aces": 9, "p2_aces": 1}, "retired"),
])
def test_retirement_without_a_proven_crossed_line_stays_void(extra, stats, status):
    assert _settle(_pub(**extra), _match(stats, status=status))["status"] == "void"
