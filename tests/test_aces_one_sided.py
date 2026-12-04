from copy import deepcopy

import pytest

from tbt.services.projection_odds import _attach_ace, enrich_projection_odds

CAP = "2026-11-01T10:00:00Z"


def card():
    return {"event_id": "123", "market": "aces", "selection_id": "1",
            "player1": {"id": "1", "name": "First Player"},
            "player2": {"id": "2", "name": "Second Player"},
            "scheduled_at": "2026-11-01T12:00:00Z", "projection": 9.5,
            "price_status": "projection_only"}


def quote(**kwargs):
    return {"marketName": "First Player Total Aces", "choiceName": "Over 5,5",
            "decimalOdds": 1.8, **kwargs}


def attach(rows, c=None, cap=CAP, provider=1):
    return _attach_ace(c or card(), {"rows": rows}, CAP, provider, single_capture=cap)


def test_one_real_side_and_conservative_edge(monkeypatch):
    monkeypatch.delenv("TBT_ACES_CUSHION_RULE", raising=False)
    result, ok, reason = attach([quote()])
    assert ok and reason == "priced_player_total_ou_one_sided"
    assert result["one_sided"] is True and result["ou_side"] == "over"
    assert result["market_line"] == 5.5 and result["odds"] == 1.8
    assert result["fair_implied_probability"] is None
    assert result["conservative_market_probability"] == pytest.approx(1/1.8+.02)
    assert "under" not in result


@pytest.mark.parametrize("change", [
    {"choiceName": "6+"}, {"choiceName": "Over 5.25"},
    {"choiceName": "Over 5.5", "line": "6.5"},
    {"playerName": "Second Player"}, {"playerId": "2"},
    {"eventId": "999"}, {"marketName": "First Player Junior Total Aces"},
    {"last_update": "2026-11-01T12:01:00Z"}, {"live": True},
])
def test_bad_single_quote_fails(change):
    assert not attach([quote(**change)])[1]


def test_no_fabricated_missing_side_or_timestamp():
    c = card()
    c["ou_side"] = "under"
    assert not attach([quote()], c)[1]
    assert not attach([quote()], cap=None)[1]
    assert not attach([quote()], cap="2026-11-01T12:00:00Z")[1]
    assert not attach([quote()], provider=2)[1]
    assert not attach([quote(), quote(decimalOdds=1.9)])[1]


def test_pairs_unchanged(monkeypatch):
    monkeypatch.delenv("TBT_ACES_CUSHION_RULE", raising=False)
    rows = [quote(choiceName="Over 5.5"), quote(choiceName="Under 5.5", decimalOdds=1.9)]
    old = attach(rows, cap=None)
    new = attach(rows)
    assert old == new and new[1] and "one_sided" not in new[0]


def test_cached_capture_report_is_not_retimed(monkeypatch):
    monkeypatch.delenv("TBT_ACES_CUSHION_RULE", raising=False)
    payload = {"123": {"rows": [quote()]}}
    a, _, report = enrich_projection_odds(object(), [card()], [], prefetched_payloads=payload,
                                          prefetched_at={"123": CAP})
    assert report["one_sided"] is True and report["one_sided_aces"] == 1
    assert a[0]["captured_at"] == "2026-11-01T10:00:00+00:00"
    a, _, report = enrich_projection_odds(object(), [card()], [], prefetched_payloads=payload)
    assert report["one_sided"] is False and a[0]["price_status"] == "projection_only"


def test_wrong_event_echo_in_cached_payload_rejected(monkeypatch):
    monkeypatch.delenv("TBT_ACES_CUSHION_RULE", raising=False)
    payload = {"123": {"eventId": "999", "rows": [quote()]}}
    a, _, report = enrich_projection_odds(object(), [card()], [], prefetched_payloads=payload,
                                          prefetched_at={"123": CAP})
    assert report["one_sided"] is False
    assert a[0]["price_status"] == "projection_only"
