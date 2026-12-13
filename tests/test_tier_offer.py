import pytest
from tbt.services import offer_flags as flags, offer_shadow, tier_results
from tbt.services.market_selection import value_level_ok


def test_gate():
    assert flags.eligible(dict(n=100, lower=.001), 100, 0)
    for n, lower in [(99, .1), (100, 0), (101, -.01), (101, None)]:
        assert not flags.eligible(dict(n=n, lower=lower), 100, 0)
    assert not flags.eligible(dict(n=100, lower=.01), 100, 1)
    with pytest.raises(ValueError):
        flags._validate(flags.MIN_N, 1.5)


def test_tier_write_checks_value_and_preserves_flags(monkeypatch):
    saved = {flags.LEVELS: {"value": "ATP,ITF-M"}, flags.PINS: {"value": "WTA 500"}}
    monkeypatch.setattr(flags, "load_offer_flags", lambda: saved)
    monkeypatch.setattr(offer_shadow, "load_months", lambda: {})
    rows = [dict(tier="WTA 500", market="top", windows={"90": dict(n=120, lower=.02)})]
    monkeypatch.setattr(tier_results, "rolling", lambda _: rows)
    action = dict(tier="WTA 500", days=90, add=True)
    with pytest.raises(ValueError, match="tier_below_threshold"):
        flags.change_tier(action, saved)
    with pytest.raises(ValueError, match="use_tier_action"):
        flags.set_offer_flags({flags.LEVELS: "WTA 500"}, "admin")
    rows[0]["market"] = "value"
    assert flags.change_tier(action, saved) == "ATP,ITF-M,WTA 500"
    saved[flags.MIN_N] = {"value": 121}
    with pytest.raises(ValueError, match="tier_below_threshold"):
        flags.change_tier(action, saved)
    assert flags.as_env(saved) == {flags.LEVELS: "ATP,ITF-M"}
    result = flags.change_tier(dict(tier="ATP 500", days=90, add=False), saved)
    assert "ATP 500" not in flags.effective_levels(result)
    assert "ATP 250" in flags.effective_levels(result)
    assert "ITF-M" in flags.effective_levels(result)
    monkeypatch.setenv(flags.LEVELS, "WTA 500")
    assert value_level_ok(dict(tournament_level="WTA", tournament_id="172137", tour="WTA"))
    assert not value_level_ok(dict(tournament_level="WTA", tournament_id="123", tour="WTA"))
    assert not value_level_ok(dict(tournament_level="WTA", tournament_id="172137", tour="WTA",
                                   tournament="Junior exhibition"))


def test_last_removal_does_not_open_all(monkeypatch):
    result = flags.change_tier(dict(tier="ITF-M", days=14, add=False),
                               {flags.LEVELS: {"value": "ITF-M"}})
    assert result == "NONE"
    monkeypatch.setenv(flags.LEVELS, result)
    assert not value_level_ok(dict(tournament_level="ATP 250", tour="ATP"))
