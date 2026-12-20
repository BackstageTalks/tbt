import json
import sys
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
from tbt.services import market_blend as mb  # noqa: E402
from tbt.services.market_selection import attach_match_winner_market  # noqa: E402

NOW = datetime(2026, 12, 21, 4, 30, tzinfo=timezone.utc)


def row(model=0.7, fair=0.6, depth=0.5, start=5):
    r = {"event_id": "e", "scheduled_at": (NOW + timedelta(hours=start)).isoformat(),
         "player1": {"id": "a", "name": "A", "probability": model},
         "player2": {"id": "b", "name": "B", "probability": 1 - model},
         "winner_id": "a", "data_depth": depth, "confidence": model}
    return attach_match_winner_market(r, {
        "player1_odds": 0.95 / fair, "player2_odds": 0.95 / (1 - fair),
        "player1_implied_probability": fair, "player2_implied_probability": 1 - fair},
        captured_at=NOW - timedelta(minutes=5), betting_day="2026-12-21")


def test_coefficients_match_registered_config():
    c = json.loads((ROOT / "scripts/blend_shadow_config.json").read_text())
    assert c["version"] == mb.VERSION
    assert c["coefficients"] == {"model": mb.W_MODEL, "market": mb.W_MARKET, "intercept": mb.INTERCEPT}
    assert c["logit_epsilon"] == mb.EPS


def test_same_side_is_consistent_and_input_untouched():
    source = row()
    before = deepcopy(source)
    (got,), report = mb.apply_market_blend([source], [], now=NOW)
    p = mb.blend(0.7, 0.6)
    assert source == before and report["blended"] == 1 and report["side_changed"] == 0
    assert got["player1"]["probability"] == got["confidence"] == got["betting"]["model_probability"] == p
    assert got["betting"]["blinq_probability"] == pytest.approx(0.5 + (p - 0.5) * 0.5)
    assert got["blinq_probability"] == got["betting"]["blinq_probability"]
    assert got["player1"]["probability"] + got["player2"]["probability"] == pytest.approx(1)
    assert got["market_blend"]["model_probability"] == 0.7


def test_side_change_moves_price_and_selection():
    (got,), report = mb.apply_market_blend([row(0.65, 0.3)], [], now=NOW)
    assert report["side_changed"] == 1 and got["winner_id"] == got["betting"]["selection_id"] == "b"
    assert got["betting"]["selection"] == "B"
    assert got["betting"]["odds"] == pytest.approx(0.95 / 0.7)
    assert got["betting"]["fair_implied_probability"] == pytest.approx(0.7)
    assert got["confidence"] > 0.5


def test_issued_opposite_side_is_never_contradicted():
    ledger = [{"event_id": "e", "winner_id": "a", "issued_at": "2026-12-20T17:00:00+00:00"}]
    (got,), report = mb.apply_market_blend([row(0.65, 0.3)], ledger, now=NOW)
    assert report["issued_side_kept"] == 1 and got["winner_id"] == "a" and "betting" not in got
    (same,), report = mb.apply_market_blend([row()], ledger, now=NOW)
    assert report["blended"] == 1 and same["winner_id"] == "a"
    ledger[0]["issued_at"] = None
    assert mb.apply_market_blend([row(0.65, 0.3)], ledger, now=NOW)[1]["side_changed"] == 1


@pytest.mark.parametrize("change", ["no_quote", "started", "future_quote", "one_sided", "bad_sum"])
def test_incomplete_evidence_keeps_model(change):
    r = row(start=-1 if change == "started" else 5)
    if change == "no_quote":
        r.pop("betting")
    if change == "future_quote":
        r["match_winner_market"]["captured_at"] = (NOW + timedelta(minutes=1)).isoformat()
    if change == "one_sided":
        r["match_winner_market"]["player2_odds"] = None
    if change == "bad_sum":
        r["match_winner_market"]["player2_implied_probability"] = 0.9
    (got,), report = mb.apply_market_blend([r], [], now=NOW)
    assert got is r and report["model_only"] == 1


def test_off_by_default():
    assert not mb.enabled({})
    assert mb.enabled({"TBT_MARKET_BLEND": "true"})
    text = (ROOT / ".github/workflows/data.yml").read_text()
    assert "vars.TBT_MARKET_BLEND_OWNER_APPROVED == 'true' && vars.TBT_MARKET_BLEND == 'true'" in text


def test_blended_row_passes_top_consistency_check():
    from tbt.services.top_policy import rejection_reasons
    from tbt.services.market_selection import _market_card
    (got,), _ = mb.apply_market_blend([row(0.65, 0.3)], [], now=NOW)
    got["quality"] = {"player1": {"surface_matches": 9, "matches": 40}, "player2": {"surface_matches": 9, "matches": 40}}
    assert "inconsistent_probability_evidence" not in rejection_reasons(_market_card(got))


def test_value_uses_raw_model_even_when_blend_changes_probability():
    import os
    from unittest.mock import patch
    from tbt.services.market_selection import select_market_sections
    r = row(0.70, 0.495, depth=1.0)                # coin flip: odds 1.92 / 1.88
    r.update(scheduled_at=(NOW + timedelta(hours=5)).isoformat(), tour="ATP", competition="ATP",
             tournament="Test", surface="hard", created_at=NOW.isoformat(), model_version="t",
             quality={"player1": {"surface_matches": 12, "matches": 50}, "player2": {"surface_matches": 12, "matches": 50}})
    (blended,), _ = mb.apply_market_blend([r], [], now=NOW)
    assert blended["confidence"] < 0.6              # blend alone would never reach VALUE
    with patch.dict(os.environ, {"TBT_VALUE_LEVELS": ""}):
        out = select_market_sections([blended], public_offer_day=None)
    (value,) = out["value_picks"]
    assert value["probability"] == pytest.approx(0.70) and "market_blend" not in value
