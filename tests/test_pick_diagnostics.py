import json
from unittest.mock import Mock

from tbt.services.issued_authority import filter_unissued_offers, row_authority_key
from tbt.services.pick_diagnostics import confirmed_pick_diagnostics

DAY = "2026-11-30"


def card(event="123", probability=.619):
    return {
        "event_id": event, "betting_day": DAY, "market": "match_winner", "model_version": "frozen-1",
        "scheduled_at": DAY + "T11:00:00+00:00", "created_at": DAY + "T04:34:00+00:00",
        "player1": {"id": "a", "name": "Hráč A"}, "player2": {"id": "b", "name": "Hráč B"},
        "competition": "Challenger", "tour": "ATP", "data_depth": .85, "selection_tier": "sports_0.60",
        "betting": {"betting_day": DAY, "market": "match_winner", "selection_id": "b",
                    "odds": 2.925, "model_probability": .64, "blinq_probability": probability,
                    "captured_at": DAY + "T04:47:00+00:00", "odds_source": "propline", "secret": "DO_NOT_LEAK"},
        "quality": {"player1": {"surface_matches": 12}, "player2": {"surface_matches": 17},
                    "feature_evidence": {"rank_values_known_both": False}},
        "signals": [{"label": "Sila na povrchu", "player_id": "b"},{"label": "Forma", "player_id": "a"}],
    }


def test_only_authoritatively_published_with_allowlisted_evidence():
    row = card()
    feed = {"daily_offer_day": DAY, "top_daily_picks": [row, card("not-issued")]}
    manifest = {"schema": 1, "betting_day": DAY, "confirmed_only": True,
                "keys": [row_authority_key(row, "top_daily_picks")]}
    result = confirmed_pick_diagnostics(filter_unissued_offers(feed, manifest))
    item, = result["items"]
    assert item["selection"] == "Hráč B" and item["display_probability"] == .619
    assert item["raw_probability"] == .64 and item["adjustment_consistent"] is True
    assert item["prematch_times"] is True
    assert item["signals"] == [{"label": "Sila na povrchu", "selected_side": True},
                               {"label": "Forma", "selected_side": False}]
    assert "DO_NOT_LEAK" not in json.dumps(result)
    assert confirmed_pick_diagnostics(filter_unissued_offers(feed, None))["items"] == []


def test_missing_inputs_not_inferred_and_value_gap_is_original_pair():
    row = card()
    row["betting"].pop("model_probability")
    row["betting"].pop("captured_at")
    row["match_winner_market"] = {"player1_odds": 1.8, "player2_odds": 2.0}
    feed = {"daily_offer_day": DAY, "publication_authority_status": "confirmed", "value_picks": [row]}
    item, = confirmed_pick_diagnostics(feed)["items"]
    assert item["section"] == "VALUE"
    assert item["raw_probability"] is None and item["adjustment_consistent"] is None
    assert item["prematch_times"] is None and item["feature_availability"]["rank_values_known_both"] is False
    assert abs(item["two_way_odds_gap"] - .2/1.9) < 1e-12


def test_route_auth_before_any_access_and_no_store(monkeypatch):
    import function_app as app
    source = Mock(return_value={})
    monkeypatch.setattr(app, "read_serving_source_cached", source)
    monkeypatch.setattr(app, "_admin_user", lambda req: (None, app.response({}, 403)))
    assert app.admin_pick_diagnostics(object()).status_code == 403
    source.assert_not_called()
    monkeypatch.setattr(app, "_admin_user", lambda req: ({"id": "admin"}, None))
    monkeypatch.setattr(app, "_visible_issued_feed", lambda raw: {"publication_authority_status": "unavailable"})
    reply = app.admin_pick_diagnostics(object())
    assert reply.status_code == 200 and reply.headers["Cache-Control"] == "no-store"
    assert json.loads(reply.get_body())["status"] == "unconfirmed"
