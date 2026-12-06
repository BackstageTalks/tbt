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
