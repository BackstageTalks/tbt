"""Owner 2026-12-22: SETS and GAMES are published only with a Slovak price."""
import pytest

from tbt.services import offer_flags, sg_selection


@pytest.mark.parametrize("market", ["sets", "games"])
def test_admin_switch_never_opens_other_prices(monkeypatch, market):
    key = f"TBT_{market.upper()}_SUSPENDED"
    suspended = getattr(sg_selection, market + "_suspended")
    env = offer_flags.as_env({key: {"value": False}})
    assert env == {key: "sk"}
    monkeypatch.setenv(key, env[key])
    # Paused by default; only a Slovak-priced pick is released later.
    assert suspended() and sg_selection.slovak_only(market)

    env = offer_flags.as_env({key: {"value": True}})
    monkeypatch.setenv(key, env[key])
    assert env == {key: "true"} and suspended() and not sg_selection.slovak_only(market)


def test_other_switches_keep_plain_values():
    assert offer_flags.as_env({"TBT_VALUE_SERVE_RETURN": {"value": False}}) == {"TBT_VALUE_SERVE_RETURN": "false"}
