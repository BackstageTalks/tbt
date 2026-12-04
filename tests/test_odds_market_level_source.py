from tbt.services.market_selection import (
    WinnerRejectReason, _extract_legacy_winner, extract_match_winner_odds)


def _choice(name, frac, sid):
    return {"initialFractionalValue": frac, "fractionalValue": frac, "sourceId": sid,
            "name": name, "winning": False, "change": 0}


def _market(source, c1, c2, market_id=1, name="Full time"):
    return {"sourceId": source, "fid": source, "structureType": 1, "marketId": market_id,
            "marketName": name, "isLive": False, "suspended": False, "marketGroup": "Home/Away",
            "marketPeriod": "Match", "choices": [c1, c2]}


def test_native_shape_with_per_choice_selection_ids_pairs_by_market_source():
    # Mirrors a real /event/{id}/odds response: one market, two choices whose
    # selection sourceIds differ. Must NOT be a source conflict.
    payload = {"markets": [_market(178243793, _choice("1", "73/100", 1223181719),
                                   _choice("2", "11/10", 1223181728))]}
    reasons = set()
    q = _extract_legacy_winner(payload, "Alpha Player", "Beta Player", reasons)
    assert q is not None, reasons
    assert round(q["player1_odds"], 2) == 1.73 and round(q["player2_odds"], 2) == 2.10
    assert q["source_id"] == "178243793" and q["source_id_known"] is True
    assert WinnerRejectReason.SOURCE_CONFLICT not in reasons


def test_two_market_sources_are_never_mixed():
    payload = {"markets": [
        {"sourceId": 1, "marketName": "Full time", "marketId": 1,
         "choices": [_choice("1", "1/2", 11)]},
        {"sourceId": 2, "marketName": "Full time", "marketId": 1,
         "choices": [_choice("2", "6/4", 22)]},
    ]}
    reasons = set()
    assert _extract_legacy_winner(payload, "Alpha Player", "Beta Player", reasons) is None
    assert WinnerRejectReason.SOURCE_CONFLICT in reasons


def test_flat_rows_without_container_keep_row_source_behaviour():
    payload = [{"marketName": "Full time", "name": "1", "fractionalValue": "1/2", "sourceId": 5},
               {"marketName": "Full time", "name": "2", "fractionalValue": "6/4", "sourceId": 5}]
    q = _extract_legacy_winner(payload, "Alpha Player", "Beta Player", set())
    assert q is not None and q["source_id"] == 5


def test_production_entry_point_keeps_market_provenance():
    payload = {"markets": [_market(178243793, _choice("1", "73/100", 1223181719),
                                   _choice("2", "11/10", 1223181728))], "eventId": 14232981}
    reasons = set()
    q = extract_match_winner_odds(payload, "Alpha Player", "Beta Player", reject_reasons=reasons)
    assert q is not None, reasons
    assert round(q["player1_odds"], 2) == 1.73 and round(q["player2_odds"], 2) == 2.10
    assert str(q["source_id"]) == "178243793"
