"""Provider-shaped fixtures only; optional diagnostics cannot change morning picks."""
from copy import deepcopy
import json

import pytest

from test_match_winner_primary_recovery import NOW, row
from tbt.services import market_selection as selection


PRIVATE = "do-not-copy-provider-private-value"
PRICE = 94835123.125


def _good_market():
    return {
        "marketId": "1", "marketName": "Full time", "marketPeriod": "Match",
        "isLive": False, "suspended": False,
        "choices": [{"name": 1, "fractionalValue": "4/5"},
                    {"name": "2", "fractionalValue": "3/2"}],
    }


def _prediction(event_id):
    return {**row(), "event_id": event_id}


def _enrich(rows, payloads):
    class OfflineOnly:
        @staticmethod
        def event_odds(*args, **kwargs):
            pytest.fail("Synthetic diagnostic tests must not call a provider")

    return selection.enrich_current_betting_day_odds(
        OfflineOnly(), rows, now=NOW, prefetched_payloads=payloads,
    )


def test_nominal_native_success_and_other_rejections_do_not_produce_samples(monkeypatch):
    good = _good_market()
    rejected = {**good, "choices": [good["choices"][0]]}
    requests = {
        "good": {"markets": [good]},
        "short": {"markets": [rejected]},
        "other": {"markets": [{**good, "marketId": 11}]},
        "suspended": {"suspended": True, "markets": [good]},
        "legacy": {"markets": []},
    }
    rows = [_prediction(event_id) for event_id in requests]
    rows.append({**_prediction("started"), "scheduled_at": NOW.isoformat()})
    enriched, report = _enrich(rows, requests)
    samples = report["native_winner_shape_samples"]
    assert len(samples) == 1
    winner, = samples[0]["winner_markets"]
    assert winner["choices"] == 1
    assert winner["choice_name_values"] == ["1"]
    assert winner["marketPeriod"] == "match"
    assert enriched[0]["betting"]["odds"] == 1.8
    assert all("betting" not in item for item in enriched[1:])
    assert report["started_predictions_skipped"] == 1
    assert report["unavailable_reasons"] == {
        "invalid_or_incomplete_native_winner": 1, "no_native_winner_market": 1,
        "suspended_payload": 1, "no_match_winner_market": 1,
    }

    # The bounded reporting sidecar cannot change the enriched prediction, the
    # reasons, the eligible cohort, or the pre-match/started accounting.
    monkeypatch.setattr(selection, "_NATIVE_SHAPE_SAMPLE_LIMIT", 0)
    control, original = _enrich(rows, requests)
    assert control == enriched
    assert {k: v for k, v in report.items() if k != "native_winner_shape_samples"} == {
        k: v for k, v in original.items() if k != "native_winner_shape_samples"
    }


def test_mixed_raw_keys_and_values_never_enter_redacted_report():
    private_field = PRIVATE + "-schema-key"
    payload = {
        "eventId": PRIVATE, "bookmaker": PRIVATE, "suspended": 1,
        "isLive": {"odds": PRICE}, private_field: PRIVATE, 77: PRIVATE,
        "markets": [{
            "marketId": 1, "marketName": PRIVATE, "isLive": False,
            "suspended": PRIVATE, "marketPeriod": {"value": PRIVATE},
            "choiceGroup": PRIVATE * 1000, private_field: PRICE,
            "choices": [
                {"name": " 1 ", "choiceCode": "2", "suspended": True, "decimalOdds": PRICE, 17: PRIVATE},
                {"name": True, "suspended": 0, "bookmaker": PRIVATE},
                {"name": "x", "suspended": [PRIVATE], "decimalOdds": PRICE},
                {"name": PRIVATE, "suspended": False, private_field: [PRICE]},
                PRIVATE,
            ],
        }],
    }
    shape = selection._native_winner_shape(payload)
    body = json.dumps(shape, allow_nan=False)
    assert PRIVATE not in body and str(PRICE) not in body
    assert shape["top_keys"] == ["bookmaker", "eventId", "isLive", "markets", "suspended"]
    assert shape["unknown_top_key_count"] == 2
    assert shape["payload_isLive"] is shape["payload_suspended"] is None
    winner, = shape["winner_markets"]
    assert winner["suspended"] is None and winner["isLive"] is False
    assert winner["marketPeriod"] == winner["choiceGroup"] == "other"
    assert winner["choice_name_values"] == ["1", "other", "X", "other"]
    assert winner["choice_suspended"] == [True, None, None, False]
    assert winner["choice_keys"] == ["bookmaker", "choiceCode", "decimalOdds", "name", "suspended"]
    assert winner["selector_conflicts_seen"] == 1
    assert winner["non_object_choices_seen"] == 1
    assert winner["unknown_choice_key_occurrences"] == 2


def test_nested_shapes_are_bounded_and_malformed_payloads_do_not_abort_enrichment():
    bad_keys = {f"{PRIVATE}-{number}": PRICE for number in range(1200)}
    choice = {"name": PRIVATE * 8000, "suspended": {"price": PRICE},
              "decimalOdds": PRICE, **bad_keys}
    rejected = {**_good_market(), "choiceGroup": "22.5",
                "choices": [choice] * 1200, **bad_keys}
    huge = {"markets": [rejected] * 1200, **bad_keys}
    payloads = {f"bad-{i}": huge for i in range(7)}
    payloads["bad-1"] = {"markets": [{**_good_market(), "choices": {"invalid": PRIVATE}}]}
    payloads["bad-2"] = {"markets": [{"marketId": 1}]}
    payloads["good-last"] = {"markets": [_good_market()]}
    predictions = [_prediction(event_id) for event_id in payloads]
    enriched, report = _enrich(predictions, payloads)
    assert report["errors"] == 0
    assert report["odds_available"] == 1
    assert report["provider_call_attempts"] == 0
    assert report["unavailable_reasons"]["invalid_or_incomplete_native_winner"] == 7
    assert all("betting" not in item for item in enriched[:-1])
    assert enriched[-1]["betting"]["odds"] == 1.8
    samples = report["native_winner_shape_samples"]
    assert len(samples) == 5
    assert samples[0]["market_count"] == samples[0]["unknown_top_key_count"] == 999
    assert samples[0]["market_scan_truncated"] is samples[0]["winner_markets_truncated"] is True
    assert len(samples[0]["winner_markets"]) == 3
    sample = samples[0]["winner_markets"][0]
    assert sample["choices"] == sample["unknown_key_count"] == sample["unknown_choice_key_occurrences"] == 999
    assert sample["choiceGroup"] == "other"
    assert sample["choice_scan_truncated"] is True
    assert sample["choice_name_values"] == ["other"] * 8
    assert sample["choice_suspended"] == [None] * 8
    assert samples[1]["winner_markets"][0]["choices_shape"] == "non_list"
    assert samples[2]["winner_markets"][0]["choices_shape"] == "missing"
    encoded = json.dumps(samples, allow_nan=False)
    assert PRIVATE not in encoded and str(PRICE) not in encoded
    assert len(encoded) < 10_000

    beyond_scan = selection._native_winner_shape({
        "markets": [{"marketId": 11}] * 64 + [_good_market()],
    })
    assert beyond_scan["market_scan_truncated"] is True
    assert beyond_scan["winner_markets"] == []


def test_unexpected_diagnostic_error_is_bounded_and_fail_open(monkeypatch):
    samples_attempted = 0

    def explode(payload):
        nonlocal samples_attempted
        samples_attempted += 1
        raise RuntimeError(PRIVATE)

    monkeypatch.setattr(selection, "_native_winner_shape", explode)
    rejected = {**_good_market(), "choices": []}
    payloads = {f"reject-{i}": {"markets": [deepcopy(rejected)]} for i in range(8)}
    payloads["good"] = {"markets": [_good_market()]}
    enriched, report = _enrich([_prediction(event_id) for event_id in payloads], payloads)
    assert report["errors"] == 0 and report["odds_available"] == 1
    assert report["unavailable_reasons"]["invalid_or_incomplete_native_winner"] == 8
    assert enriched[-1]["betting"]["odds"] == 1.8
    assert samples_attempted == 5
    assert report["native_winner_shape_samples"] == [{"diagnostic_unavailable": True}] * 5
    assert PRIVATE not in json.dumps(report)
