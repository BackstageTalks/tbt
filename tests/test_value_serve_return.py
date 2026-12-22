"""VALUE has no serve + return condition (owner decision 2026-12-22)."""
from pathlib import Path

import pytest

from morning_offer_flags import validated
from tbt.services.market_selection import select_market_sections
from tbt.services.offer_flags import BY_KEY
from test_market_selection import row

ROOT = Path(__file__).parents[1]


@pytest.mark.parametrize("edge", [None, 0, 0.01, -0.09, 0.09])
def test_serve_return_edge_never_decides_value(monkeypatch, edge):
    # A switch left over in some environment must have no effect either.
    monkeypatch.setenv("TBT_VALUE_SERVE_RETURN", "true")
    monkeypatch.setenv("TBT_VALUE_SERVE_RETURN_MIN", "0.3")
    monkeypatch.setenv("TBT_VALUE_LEVELS", "ATP,ITF-M")
    card = dict(row("coin", .70, 1.90, 1.92), serve_return_edge=edge)
    assert [r["event_id"] for r in select_market_sections([card])["value_picks"]] == ["coin"]


@pytest.mark.parametrize("change", [
    dict(args=("p", .55, 1.90, 1.92)), dict(args=("o", .70, 1.70, 1.72)),
    dict(args=("s", .70, 1.90, 2.10)), dict(args=("w", .70, 1.90, 1.92), tour="WTA", competition="WTA"),
])
def test_other_value_rules_still_apply(monkeypatch, change):
    monkeypatch.setenv("TBT_VALUE_LEVELS", "ATP,ITF-M")
    card = dict(row(*change.pop("args")), **change)
    assert select_market_sections([card])["value_picks"] == []


def test_switch_is_gone_from_code_and_admin():
    assert not [key for key in BY_KEY if "SERVE_RETURN" in key]
    for folder, pattern in (("api/tbt", "*.py"), ("scripts", "*.py"), (".github/workflows", "*.yml")):
        for path in (ROOT / folder).rglob(pattern):
            assert "VALUE_SERVE_RETURN" not in path.read_text(encoding="utf-8"), path


def test_old_saved_switch_does_not_discard_other_admin_settings():
    flags = validated({"ok": True, "env": {"TBT_VALUE_SERVE_RETURN": "true",
                                           "TBT_VALUE_SERVE_RETURN_MIN": "0.06",
                                           "TBT_VALUE_LEVELS": "ATP,ITF-M"}})
    assert flags == {"TBT_VALUE_LEVELS": "ATP,ITF-M"}
