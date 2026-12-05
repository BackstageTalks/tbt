from copy import deepcopy

import pytest

from tbt.services.projection_odds import extract_match_total_odds


def native():
    return {"eventId": 1, "markets": [{
        "marketId": 12, "fid": 19, "sourceId": 19, "marketName": "Total games won",
        "marketPeriod": "Match", "marketGroup": "Total sets/games", "choiceGroup": "23.5",
        "choices": [{"name": "Over", "fractionalValue": "4/5", "sourceId": 10},
                    {"name": "Under", "fractionalValue": "9/10", "sourceId": 11}],
    }]}


def test_native_market_level_choice_group_and_distinct_selection_ids():
    assert extract_match_total_odds(native(), "games") == [
        {"line": 23.5, "market_name": "Total games won", "over": 1.8, "under": 1.9}
    ]


@pytest.mark.parametrize("key,value", [
    ("choiceGroup", "24.5"), ("line", 24.5), ("marketPeriod", "1st set"),
    ("isLive", True), ("suspended", True), ("name", "Under 24.5"),
    ("odds_source", "source-b"), ("captured_at", "2026-01-01T06:01:00Z"),
])
def test_choice_cannot_override_parent_or_opposite_contract(key, value):
    payload = native()
    parent = payload["markets"][0]
    parent["odds_source"] = "source-a"
    parent["captured_at"] = "2026-01-01T06:00:00Z"
    parent["choices"][1][key] = value
    assert extract_match_total_odds(payload, "games") == []


@pytest.mark.parametrize("different", ["market", "book", "period", "clock", "provider"])
def test_separate_native_markets_never_combine_even_at_identical_line(different):
    payload = native()
    first = payload["markets"][0]
    second = deepcopy(first)
    first["choices"] = first["choices"][:1]
    second["choices"] = second["choices"][1:]
    if different == "book":
        first["bookmaker"], second["bookmaker"] = "first", "second"
    elif different == "period":
        second["marketPeriod"] = "1st set"
    elif different == "clock":
        first["observed_at"], second["observed_at"] = "2026-01-01T06:00:00Z", "2026-01-01T06:01:00Z"
    elif different == "provider":
        first["providerId"], second["providerId"] = 1, 2
    payload["markets"].append(second)
    assert extract_match_total_odds(payload, "games") == []


def test_legacy_flat_rows_keep_unambiguous_pair_but_not_different_sources():
    left = {"marketName": "Total sets", "choiceName": "Over 2.5", "decimalOdds": 1.9}
    right = {"marketName": "Total sets", "choiceName": "Under 2.5", "decimalOdds": 1.8}
    assert extract_match_total_odds({"markets": [left, right]}, "sets")[0]["line"] == 2.5
    for field in ("bookmaker", "sourceId", "providerId", "snapshotId"):
        assert extract_match_total_odds(
            {"markets": [{**left, field: "A"}, {**right, field: "B"}]}, "sets") == []


def test_no_price_from_a_named_set_or_conflicting_complete_pair():
    payload = native()
    different = deepcopy(payload["markets"][0])
    different["choices"][0]["fractionalValue"] = "1/2"
    payload["markets"].append(different)
    assert extract_match_total_odds(payload, "games") == []
    payload = native()
    payload["markets"][0]["marketName"] = "Total sets in first set"
    assert extract_match_total_odds(payload, "sets") == []


def test_nested_named_market_without_native_ids_treats_choice_source_ids_as_selection_ids():
    payload = native()
    parent = payload["markets"][0]
    del parent["marketId"], parent["fid"]
    assert len(extract_match_total_odds(payload, "games")) == 1
    # Ancestor vs parent source conflicts still invalidate nested markets.
    payload["sourceId"] = 20
    assert extract_match_total_odds(payload, "games") == []


@pytest.mark.parametrize("where", ["parent", "choice"])
def test_nonnumeric_specifier_is_ignored_when_numeric_line_is_independent(where):
    payload = native()
    parent = payload["markets"][0]
    target = parent if where == "parent" else parent["choices"][1]
    target["specifier"] = "total-set-count=all"
    assert len(extract_match_total_odds(payload, "games")) == 1
    del parent["choiceGroup"]
    assert extract_match_total_odds(payload, "games") == []


def test_numeric_specifier_must_still_agree_and_invalid_line_is_not_ignored():
    payload = native()
    first = payload["markets"][0]["choices"][0]
    first["specifier"] = "22.5"
    assert extract_match_total_odds(payload, "games") == []
    first["specifier"] = "23,5"
    assert len(extract_match_total_odds(payload, "games")) == 1
    first["line"] = "bad"
    assert extract_match_total_odds(payload, "games") == []
