"""Diagnostic reasons never alter Match Winner acceptance or expose payload data."""
import json

import pytest

from test_native_winner_shape_diagnostics import _enrich, _good_market, _prediction
from tbt.providers.native_winner import WinnerRejectReason as Reason
from tbt.services.market_selection import extract_match_winner_odds


def native(*markets, **fields):
    return {"markets": list(markets), **fields}


def two(**changes):
    market = _good_market()
    market["choices"][1].update(changes)
    return market


@pytest.mark.parametrize(("payload", "expected"), [
    (None, {Reason.EMPTY_RESPONSE}),
    (native(two() | {"marketId": 2}), {Reason.NO_WINNER_MARKET}),
    (native(two() | {"isLive": True}), {Reason.UNAVAILABLE}),
    (native(two() | {"suspended": True}), {Reason.UNAVAILABLE}),
    (native(two(suspended=True)), {Reason.UNAVAILABLE}),
    (native(two(), isLive=True), {Reason.UNAVAILABLE}),
    (native(two() | {"choices": {}}), {Reason.INVALID_MARKET_SHAPE}),
    (native(two() | {"choices": [_good_market()["choices"][0]]}), {Reason.INCOMPLETE_PAIR}),
    (native(two(choiceCode="1")), {Reason.SIDE_MISMATCH}),
    (native(two(name="Unknown")), {Reason.SIDE_MISMATCH}),
    (native(two(fractionalValue=None)), {Reason.MISSING_PRICE, Reason.INCOMPLETE_PAIR}),
    (native(two(fractionalValue="n/a")), {Reason.INVALID_PRICE, Reason.INCOMPLETE_PAIR}),
    (native(two(fractionalValue=None, decimalOdds=1)), {Reason.INVALID_PRICE, Reason.INCOMPLETE_PAIR}),
    (native(two(sourceId="sample")), {Reason.SOURCE_MISMATCH}),
    (native(two(), two()), {Reason.MULTIPLE_PAIRS}),
    ({"markets": [{"marketName": "Match Winner", "choices": [
        {"name": "1", "decimalOdds": 1.8}, {"name": "2"}
    ]}]}, {Reason.MISSING_PRICE, Reason.INCOMPLETE_PAIR}),
    ({"markets": [{"marketName": "Match Winner", "choices": [
        {"name": "1", "decimalOdds": 1.8}, {"name": "unrecognized", "decimalOdds": 2.2}
    ]}]}, {Reason.SIDE_MISMATCH, Reason.INCOMPLETE_PAIR}),
])
def test_rejected_quote_reasons_are_typed_and_opt_in(payload, expected):
    reasons = set()
    plain = extract_match_winner_odds(payload, "Player A", "Player B")
    assert plain is None
    assert extract_match_winner_odds(payload, "Player A", "Player B", reject_reasons=reasons) is plain
    assert reasons == expected


def test_one_complete_native_pair_never_reports_rejected_alternatives():
    payload = native(two(fractionalValue=None), two())
    expected = extract_match_winner_odds(payload, "Player A", "Player B")
    why = set()
    assert expected is not None
    assert extract_match_winner_odds(payload, "Player A", "Player B", reject_reasons=why) == expected
    assert why == set()


def test_enrichment_counts_once_per_response_and_keeps_samples_bounded():
    private = "private-event-name-not-for-logging"
    bad = two(fractionalValue=private)
    requests = {
        **{f"reject-{i}": native(bad, bad, eventId=f"reject-{i}") for i in range(7)},
        "ok": native(bad, two()),
        "identity": native(two(), eventId=private),
    }
    out, report = _enrich([_prediction(k) for k in requests], requests)
    assert sum("betting" in x for x in out) == 1
    assert report["odds_available"] == 1
    assert report["odds_unavailable"] == 8
    assert report["provider_call_attempts"] == 0
    assert report["primary_winner_reject_reasons"] == {
        "event_identity_mismatch": 1, "invalid_price": 7, "incomplete_pair": 7,
    }
    assert len(report["native_winner_shape_samples"]) == 5
    assert private not in json.dumps(report)


def test_defensive_reason_if_implied_total_cannot_be_computed(monkeypatch):
    from tbt.services import market_selection

    # Synthetic injection of an impossible parser result exercises the old
    # fail-closed total check without changing the public odds parser.
    monkeypatch.setattr(market_selection, "_price", lambda row: float("inf"))
    reasons = set()
    assert extract_match_winner_odds(native(two()), "A", "B", reject_reasons=reasons) is None
    assert reasons == {Reason.INVALID_IMPLIED_TOTAL}


def test_defensive_fallback_is_fixed_not_payload_text(monkeypatch):
    from tbt.services import market_selection

    monkeypatch.setattr(market_selection, "winner_markets", lambda payload, **kw: [])
    reasons = set()
    assert extract_match_winner_odds(native(two()), "A", "B", reject_reasons=reasons) is None
    assert reasons == {Reason.OTHER}
