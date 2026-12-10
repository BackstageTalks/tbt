import pytest
from tbt.services.ace_selection import double_faults_has_value
from scripts.audit_df_opening_bands import opening_band


@pytest.mark.parametrize("contract,accepted", [("player_superiority", True), ("player_total_ou", False), ("", False)])
def test_df_value_is_strict_and_bound_to_contract(contract, accepted):
    card = {"price_contract": contract, "projection_confidence": .7, "model_probability": .5, "odds": 2}
    assert double_faults_has_value(card) is accepted


def test_equal_opening_prices_have_zero_mismatch():
    market = {"marketId": 1, "isLive": False, "choices": [
        {"name": side, "initialFractionalValue": "9/10"} for side in ("1", "2")]}
    assert opening_band(market) == 0
    assert opening_band({**market, "isLive": True}) is None
