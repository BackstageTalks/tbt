"""Private measurement of ITF women W35+ as TOP; the live TOP stays closed for ITF."""
from copy import deepcopy
from datetime import datetime, timezone

import pytest

from tbt.services import offer_shadow as osh
from tbt.services.market_selection import _market_card
from tbt.services.top_policy import rejection_reasons


EVIDENCE = {"serve_return_known_both": True, "surface_serve_return_known_both": True}
SAMPLES = {"player1": {"surface_matches": 30}, "player2": {"surface_matches": 30}}


def _pick(**changes):
    row = {
        "event_id": "1", "id": "m1", "tour": "WTA", "competition": "ITF Women",
        "tournament": "ITF W50 Heraklion Women", "surface": "hard", "winner_id": "a",
        "scheduled_at": "2026-12-24T12:00:00+00:00", "created_at": "2026-12-24T05:00:00+00:00",
        "model_version": "v", "data_depth": 1.0,
        "player1": {"id": "a", "name": "A", "probability": .64},
        "player2": {"id": "b", "name": "B", "probability": .36},
        "quality": {"feature_evidence": EVIDENCE, "player1": {"matches": 60, "surface_matches": 30},
                    "player2": {"matches": 60, "surface_matches": 30}},
        "betting": {"market": "match_winner", "selection": "A", "selection_id": "a", "odds": 1.75,
                    "model_probability": .64, "blinq_probability": .64,
                    "fair_implied_probability": .54, "provider_id": 1,
                    "captured_at": "2026-12-24T05:01:00+00:00", "betting_day": "2026-12-24"},
        "match_winner_market": {"player1_odds": 1.75, "player2_odds": 2.05, "provider_id": 1},
    }
    for key, value in changes.items():
        if key in row["betting"]:
            row["betting"][key] = value
        else:
            row[key] = value
    return row


def test_w35plus_is_measured_but_live_top_still_refuses_it():
    source = _pick()
    before = deepcopy(source)
    rows = osh.itf_w35_rows([source])
    assert source == before
    assert [(r["selected_player_id"], r["odds"], r["category"], r["published"]) for r in rows] == [
        ("a", 1.75, "ITF-W", False)]
    assert rows[0]["quote_at"] == "2026-12-24T05:01:00+00:00"
    assert "competition_not_approved" in rejection_reasons(_market_card(source))


@pytest.mark.parametrize("changes", [
    {"tournament": "ITF W15 Monastir Women"},
    {"tournament": "ITF M25 Heraklion Men", "competition": "ITF Men", "tour": "ATP"},
    {"tournament": "ITF Heraklion Women"},
    {"odds": 1.49},
    {"captured_at": "2026-12-24T12:01:00+00:00"},
    {"quality": {**SAMPLES, "feature_evidence": EVIDENCE, "player2": {"surface_matches": 4}}},
    {"quality": {**SAMPLES, "feature_evidence": {**EVIDENCE, "surface_serve_return_known_both": False}}},
    {"quality": SAMPLES},
])
def test_other_grades_and_weak_evidence_stay_out(changes):
    assert osh.itf_w35_rows([_pick(**changes)]) == []


def test_capture_contains_and_settles_the_variant():
    from types import SimpleNamespace
    capture = osh.build_offer_shadow([_pick()], observed_at=datetime(2026, 12, 24, 6, tzinfo=timezone.utc),
                                     public_offer_day="2026-12-24")
    assert len(capture["variants"]["top_itf_w35"]) == 1
    assert capture["variants"]["top_market_guard"] == []
    match = SimpleNamespace(is_completed=True, match_id="m1", player1_id="a", player2_id="b", winner_id="a")
    report = osh.settle_month({"snapshots": [{"offer_shadow": capture}]}, [match],
                              asof=datetime(2026, 12, 25, tzinfo=timezone.utc))
    row = report["variants"]["top_itf_w35"]["ITF-W"]
    assert (row["issued"], row["settled"], row["correct"], row["returned"]) == (1, 1, 1, 1.75)
    assert any("W35+" in r["label"] for r in osh.summarize({"2026-12": report})["rows"])
