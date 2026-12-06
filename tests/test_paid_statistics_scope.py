import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "api")]

import download_tennis_history as d
from tbt.tour_scope import match_is_250_plus, match_is_250_plus_or_native_itf


def test_scheduled_primary_paid_statistics_skip_native_itf():
    assert d.paid_statistics_scope("primary") is match_is_250_plus


def test_itf_opt_in_and_other_phases_keep_previous_scope():
    assert d.paid_statistics_scope("primary", "true") is match_is_250_plus_or_native_itf
    for phase in (None, "fallback", "historical"):
        assert d.paid_statistics_scope(phase) is match_is_250_plus_or_native_itf


def test_extras_mode_keeps_previous_scope():
    assert d.paid_statistics_scope("primary", mode="extras") is match_is_250_plus_or_native_itf


def test_early_extras_is_250_plus_only_and_bound_to_its_verified_plan():
    import pytest
    from hourly_extras_fallback import EARLY_EMPTY_QUEUE_REASON
    plan = {"reason": EARLY_EMPTY_QUEUE_REASON, "run_id": "123", "max_requests": 50, "allowed": True}
    assert d.fallback_extras_scope(plan, "123", 50) is match_is_250_plus
    assert d.fallback_extras_scope({}, "123", 50) is match_is_250_plus_or_native_itf
    for run_id, maximum, override in (
        ("stale", 50, {}), ("123", 51, {"max_requests": 51}), ("123", 49, {}),
        ("123", 50, {"allowed": False}), (None, 50, {"run_id": None}),
    ):
        with pytest.raises(ValueError, match="same-run early extras plan"):
            d.fallback_extras_scope({**plan, **override}, run_id, maximum)
