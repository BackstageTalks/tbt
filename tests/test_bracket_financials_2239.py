"""#2239: bracket financials are admin-only unless a level is explicitly enabled."""
import json

import azure.functions as func
import pytest

import function_app as app
from tbt.services import bracket
from tbt.services.bracket import BRACKET_FINANCIAL_KEYS, strip_bracket_financials

LEVELS = ("rookie", "pro", "elite", "legend", "goat")


def _keys(value):
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from _keys(v)
    elif isinstance(value, list):
        for v in value:
            yield from _keys(v)


def _payload():
    match = {"event_id": "1", "players": [{"id": "a", "name": "A", "match_winner_odds": 1.5, "score": "6 6"},
                                          {"id": "b", "name": "B", "match_winner_odds": 2.6}],
             "prediction": {"predicted_winner_id": "a", "probability": 0.7, "outcome": "correct",
                            "odds": 1.3, "player_prices": {"a": 1.3, "b": 3.4}, "odds_kind": "prematch"}}
    return {"schema": 1, "tournaments": [{"id": "t", "name": "T",
            "draws": [{"rounds": [{"name": "F", "matches": [match]}]}],
            "prediction_summary": {"correct": 1, "incorrect": 0, "yield_units": 0.3, "yield_sample": 1},
            "tournament_stats": {"items": [{"label": "x", "value": 1, "odds": 2.0}]}}]}


def test_strip_removes_every_financial_key_and_keeps_sport():
    out = strip_bracket_financials(_payload())
    assert not set(_keys(out)) & BRACKET_FINANCIAL_KEYS
    t = out["tournaments"][0]
    m = t["draws"][0]["rounds"][0]["matches"][0]
    assert m["prediction"] == {"predicted_winner_id": "a", "probability": 0.7, "outcome": "correct"}
    assert m["players"][0]["score"] == "6 6" and t["prediction_summary"] == {"correct": 1, "incorrect": 0}


def _account(plan, status="active"):
    return {"plan": plan, "status": status}


@pytest.mark.parametrize("runtime", [None, {}, {"dashboard": {}}, {"dashboard": {"bracket_financials": "bad"}},
                                     {"dashboard": {"bracket_financials": {"plans": []}}}])
def test_default_off_for_all_levels_on_missing_or_invalid_config(runtime):
    assert not any(app._bracket_financials_access(_account(level), runtime) for level in LEVELS)


@pytest.mark.parametrize("enabled", LEVELS)
def test_only_the_explicit_level_is_on_without_inheritance(enabled):
    runtime = {"dashboard": {"bracket_financials": {"plans": {enabled: True}}}}
    assert [app._bracket_financials_access(_account(l), runtime) for l in LEVELS] == [l == enabled for l in LEVELS]


def test_trial_maps_to_rookie_and_expired_is_locked():
    runtime = {"dashboard": {"bracket_financials": {"plans": {l: True for l in LEVELS}}}}
    assert app._bracket_financials_access(_account("pro", "trial"), runtime)
    assert not app._bracket_financials_access(_account("goat", "expired"), runtime)
    assert not app._bracket_financials_access({"plan": "admin", "status": "active", "is_admin": True}, {})


def test_admin_projection_units_and_yield(monkeypatch):
    def pred(outcome, odds):
        return {"predicted_winner_id": "a", "outcome": outcome, **({"odds": odds} if odds else {})}
    matches = [{"event_id": str(i), "players": [], "prediction": p} for i, p in
               enumerate([pred("correct", 1.3), pred("incorrect", 2.1), pred("correct", None), pred("pending", 1.8)])]
    payload = {"schema": 1, "tournaments": [{"id": "t", "name": "T", "draws": [{"rounds": [{"matches": matches}]}],
               "prediction_summary": {"yield_units": -0.7, "yield_sample": 2}}]}
    monkeypatch.setattr(bracket, "public_brackets", lambda *a, **k: payload)
    out = bracket.admin_brackets({}, None)["tournaments"][0]
    assert [m["prediction"].get("units") for m in matches] == [0.3, -1.0, None, None]
    assert out["prediction_summary"]["yield_percent"] == -35.0
    payload["tournaments"][0]["prediction_summary"] = {"yield_units": None, "yield_sample": 0}
    assert bracket.admin_brackets({}, None)["tournaments"][0]["prediction_summary"]["yield_percent"] is None


def _request(path):
    return func.HttpRequest(method="GET", url="http://localhost/api/" + path, body=b"")


def test_admin_endpoint_is_admin_only(monkeypatch):
    endpoint = app.admin_tournament_brackets.build().get_user_function()
    monkeypatch.setattr(app, "load_bracket_snapshot", lambda: {"tournaments": []})
    monkeypatch.setattr(app, "_verified_user", lambda req: None)
    assert endpoint(_request("v1/admin/brackets")).status_code == 401
    monkeypatch.setattr(app, "_verified_user", lambda req: {"id": "m", "email_verified": True})
    monkeypatch.setattr(app, "is_suspended", lambda user: False)
    monkeypatch.setattr(app, "is_admin", lambda user, cfg: False)
    assert endpoint(_request("v1/admin/brackets")).status_code == 403
    monkeypatch.setattr(app, "is_admin", lambda user, cfg: True)
    assert endpoint(_request("v1/admin/brackets")).status_code == 200


@pytest.mark.parametrize("financials", [False, True])
def test_member_endpoint_strips_unless_level_enabled(monkeypatch, financials):
    endpoint = app.tournament_brackets.build().get_user_function()
    monkeypatch.setattr(app, "load_bracket_snapshot", lambda: {})
    monkeypatch.setattr(app, "public_brackets", lambda *a, **k: _payload())
    monkeypatch.setattr(app, "enrich_draws", lambda payload, index: None)
    monkeypatch.setattr(app, "load_bracket_index", lambda path: {})
    monkeypatch.setattr(app, "_verified_user", lambda req: {"id": "m", "email_verified": True})
    monkeypatch.setattr(app, "is_suspended", lambda user: False)
    monkeypatch.setattr(app, "_profile_for", lambda user, required=False: {})
    monkeypatch.setattr(app, "public_account", lambda user, cfg=None, profile=None: _account("pro"))
    runtime = {"dashboard": {"bracket_analysis": {"plans": {l: True for l in LEVELS}},
                             "bracket_financials": {"plans": {"pro": financials}}}}
    monkeypatch.setattr(app, "load_effective_ui_config", lambda: (runtime, None, None))
    body = json.loads(endpoint(_request("v1/brackets")).get_body())
    assert body["financials_allowed"] is financials
    assert bool(set(_keys(body)) & BRACKET_FINANCIAL_KEYS) is financials
