import pytest
from tbt.services.ace_selection import double_faults_has_value, filter_df_publication_value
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


def test_publication_gate_does_not_change_aces_or_shadow_source():
    import copy

    ace = {"market": "aces", "price_contract": "player_total_ou",
           "model_probability": .4, "odds": 1.8}
    bad = {"market": "double_faults", "price_contract": "player_total_ou",
           "model_probability": .5, "projection_confidence": .8, "odds": 2}
    good = {**bad, "model_probability": .51}
    other = {"market": "sets", "odds": 1.8}
    source = [ace, bad, good, other]
    snapshot = copy.deepcopy(source)
    result = filter_df_publication_value(source)
    assert result == [ace, good, other]
    assert all(result[i] is row for i, row in enumerate([ace, good, other]))
    assert source == snapshot
    assert bad in source


@pytest.mark.parametrize("price,probability,accepted", [
    (2, .5, False), (2, .501, True), (2, None, False),
    (1, .9, False), (2, 1.01, False), ("nan", .7, False),
])
def test_df_total_line_requires_valid_positive_contract_value(price, probability, accepted):
    card = {"price_contract": "player_total_ou", "odds": price,
            "model_probability": probability, "projection_confidence": .99}
    assert double_faults_has_value(card) is accepted
