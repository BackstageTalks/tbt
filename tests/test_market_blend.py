import json
import os
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

from tbt.services import market_blend as mb
from tbt.services.market_selection import _market_card, attach_match_winner_market, select_market_sections

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 9, 7, 6, 0, tzinfo=timezone.utc)
ON = {"TBT_MARKET_BLEND": "true", "TBT_VALUE_LEVELS": ""}


def row(event, model, fair, *, depth=1.0, tour="ATP"):
    r = {"event_id": event, "id": event, "scheduled_at": "2026-09-07T12:00:00+00:00", "created_at": NOW.isoformat(),
         "tour": tour, "competition": tour, "tournament": "Test", "surface": "hard", "model_version": "t",
         "player1": {"id": f"{event}a", "name": "A", "probability": model},
         "player2": {"id": f"{event}b", "name": "B", "probability": 1 - model},
         "winner_id": f"{event}a", "data_depth": depth, "confidence": model,
         "quality": {"player1": {"surface_matches": 12, "matches": 50}, "player2": {"surface_matches": 12, "matches": 50}}}
    return attach_match_winner_market(r, {
        "player1_odds": 0.95 / fair, "player2_odds": 0.95 / (1 - fair),
        "player1_implied_probability": fair, "player2_implied_probability": 1 - fair},
        captured_at=NOW - timedelta(minutes=5), betting_day="2026-09-07")


def sections(rows, env):
    with patch.dict(os.environ, env):
        return select_market_sections(deepcopy(rows), public_offer_day="2026-09-07")


def ids(out, key):
    return [(c["event_id"], c["betting"]["selection_id"]) for c in out[key]]


def test_coefficients_match_registered_config():
    c = json.loads((ROOT / "scripts/blend_shadow_config.json").read_text())
    assert c["version"] == mb.VERSION
    assert c["coefficients"] == {"model": mb.W_MODEL, "market": mb.W_MARKET, "intercept": mb.INTERCEPT}


def test_off_by_default_and_workflow_double_gate():
    assert not mb.enabled({}) and mb.enabled({"TBT_MARKET_BLEND": "true"})
    card = row("x", 0.8, 0.3)
    assert mb.blend_gate_view(card, {}) == (card, card)
    text = (ROOT / ".github/workflows/data.yml").read_text()
    assert "vars.TBT_MARKET_BLEND_OWNER_APPROVED == 'true' && vars.TBT_MARKET_BLEND == 'true'" in text


def test_gate_is_never_looser_than_champion():
    for model in (0.6, 0.7, 0.85):
        for fair in (0.35, 0.55, 0.75, 0.9):
            card = _market_card(row("g", model, fair, depth=0.6))
            _, gate = mb.blend_gate_view(card, {"TBT_MARKET_BLEND": "true"})
            if gate is not None:
                assert gate["probability"] <= card["probability"] + 1e-12
                assert gate["betting"]["selection_id"] == card["betting"]["selection_id"]


def test_opposite_market_favourite_leaves_top_and_locks_but_not_value():
    rows = [row("t", 0.75, 0.30)]                  # champion pick, market strongly against
    off, on = sections(rows, {"TBT_VALUE_LEVELS": ""}), sections(rows, ON)
    assert ids(off, "top_daily_picks") and not ids(on, "top_daily_picks")
    assert not ids(on, "prime_picks")
    for out in (off, on):                         # never the other player of the match
        assert all(sel == "ta" for _, sel in ids(out, "top_daily_picks") + ids(out, "prime_picks"))
    assert on["market_selection"]["top_rejection_counts"]["market_blend_disagrees"] == 1


def test_value_is_identical_with_and_without_blend(monkeypatch):
    coin = row("v", 0.60, 0.494)
    coin["serve_return_edge"] = 0.12
    env = {"TBT_VALUE_SERVE_RETURN": "true", "TBT_VALUE_LEVELS": "ATP,ITF-M"}
    off, on = sections([coin], env), sections([coin], {**env, "TBT_MARKET_BLEND": "true"})
    assert len(off["value_picks"]) == 1 and on["value_picks"] == off["value_picks"]


def test_issued_top_and_locks_cards_keep_champion_numbers():
    rows = [row("p", 0.80, 0.78), row("q", 0.82, 0.62)]
    off, on = sections(rows, {"TBT_VALUE_LEVELS": ""}), sections(rows, ON)
    keep = ("probability", "odds", "fair_implied_probability", "edge", "expected_value")
    for key in ("top_daily_picks", "prime_picks"):
        before = {c["event_id"]: c for c in off[key]}
        for c in on[key]:
            assert {k: c[k] for k in keep} == {k: before[c["event_id"]][k] for k in keep}
            assert c["betting"] == before[c["event_id"]]["betting"]
