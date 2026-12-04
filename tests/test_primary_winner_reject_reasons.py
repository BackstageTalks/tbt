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
    (native(two(sourceId="sample")), {Reason.SOURCE_MISSING_ONE_SIDE}),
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


def with_sources(first, second, *, market_id="1", market_name="Match Winner"):
    market = two()
    market.update(marketId=market_id, marketName=market_name)
    for choice, source in zip(market["choices"], (first, second)):
        if source is not None:
            choice["sourceId"] = source
    return market


@pytest.mark.parametrize("as_native", [True, False])
@pytest.mark.parametrize(("first", "second", "expected"), [
    (None, "synthetic-b", Reason.SOURCE_MISSING_ONE_SIDE),
    ("synthetic-a", "", Reason.SOURCE_MISSING_ONE_SIDE),
    ("synthetic-a", "synthetic-b", Reason.SOURCE_CONFLICT),
    (None, "", None),
    (7, "7", None),
])
def test_provenance_diagnostics_leave_pair_admission_unchanged(as_native, first, second, expected):
    market = with_sources(first, second)
    if not as_native:
        del market["marketId"]
    payload = native(market)
    reasons = set()
    plain = extract_match_winner_odds(payload, "Player A", "Player B")
    diagnosed = extract_match_winner_odds(payload, "Player A", "Player B", reject_reasons=reasons)
    assert diagnosed == plain
    assert (plain is None) == (expected is not None)
    assert reasons == ({expected} if expected else set())


def test_native_winner_label_with_noncontract_id_is_not_accepted():
    reasons = set()
    payload = native(with_sources(None, None, market_id="2"))
    assert extract_match_winner_odds(payload, "Player A", "Player B", reject_reasons=reasons) is None
    assert reasons == {Reason.NO_WINNER_MARKET}


def test_source_reason_counts_are_aggregate_only_and_make_no_new_calls():
    a, b = "synthetic-private-provider-a", "synthetic-private-provider-b"
    requests = {
        "one": native(with_sources(None, a)),
        "conflict": native(with_sources(a, b)),
        "absent": native(with_sources(None, None, market_id="2", market_name="Non-winner")),
        "accepted": native(with_sources(a, a)),
    }
    out, report = _enrich([_prediction(k) for k in requests], requests)
    assert sum("betting" in x for x in out) == 1
    assert report["provider_call_attempts"] == 0
    assert report["primary_winner_reject_reasons"] == {
        "source_missing_one_side": 1, "source_conflict": 1, "no_winner_market": 1,
    }
    assert len(report["native_winner_shape_samples"]) == 2
    assert a not in json.dumps(report)
    assert b not in json.dumps(report)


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


def test_multi_source_response_uses_complete_single_source_pair():
    # Legacy (non-native) shape lists several bookmakers in one market. The
    # first row of each side came from different sources and the whole
    # response was rejected as SOURCE_CONFLICT although complete
    # single-source pairs followed in the same response.
    market = with_sources("book-a", "book-b")
    market["choices"] = market["choices"] + with_sources("book-b", "book-a")["choices"]
    del market["marketId"]
    reasons = set()
    quote = extract_match_winner_odds(native(market), "Player A", "Player B", reject_reasons=reasons)
    assert quote is not None and reasons == set()
    assert str(quote["source_id"]) == "book-a" and quote["source_id_known"] is True
    assert quote["odds_price_basis"] == "primary_single_source_pair"


def test_only_cross_source_sides_still_rejected_as_conflict():
    reasons = set()
    assert extract_match_winner_odds(native(with_sources("book-a", "book-b")), "Player A", "Player B",
                                     reject_reasons=reasons) is None
    assert reasons == {Reason.SOURCE_CONFLICT}
