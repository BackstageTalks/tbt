"""Admin → Zobrazenie → Pavúk turnaja decides who may open the tournament draw."""
import json
from types import SimpleNamespace

import pytest

import function_app as fa

LEVELS = ("rookie", "pro", "elite", "legend", "goat")


def access(plan, status="active", plans=None, **more):
    ui = {"dashboard": {} if plans is None else {"bracket_page": {"plans": plans}}}
    return fa._bracket_page_access({"plan": plan, "status": status, **more}, ui)


def test_every_member_is_open_until_admin_closes_the_level():
    assert all(access(plan) == (True, "") for plan in LEVELS)
    plans = dict.fromkeys(LEVELS, True) | {"rookie": False, "pro": False}
    assert access("rookie", plans=plans) == (False, "elite")
    assert access("elite", plans=plans) == (True, "")
    assert access("rookie", "trial", plans) == (False, "elite")


def test_expired_and_unknown_accounts_are_closed_and_admin_is_open():
    assert access("goat", "expired") == (False, "rookie")
    assert access("", "active") == (False, "rookie")
    assert fa._bracket_page_access({}, {}) == (False, "rookie")
    assert access("goat", "expired", dict.fromkeys(LEVELS, False)) == (False, "goat")
    assert access("rookie", "expired", dict.fromkeys(LEVELS, False), role="admin") == (True, "")


@pytest.mark.parametrize("status,role,ready,code", [("active", "", True, 200), ("expired", "", True, 403),
                                                    ("active", "", False, 503), ("expired", "", False, 403), ("active", "admin", False, 200)])
def test_endpoint_serves_no_draw_without_access(monkeypatch, status, role, ready, code):
    monkeypatch.setattr(fa, "_verified_user", lambda req: {"id": "u", "email_verified": True})
    monkeypatch.setattr(fa, "_profile_for", lambda user, required=False: None)
    monkeypatch.setattr(fa, "public_account", lambda user, **kw: {"plan": "pro", "status": status, "role": role})
    monkeypatch.setattr(fa, "load_effective_ui_config", lambda: ({"dashboard": {}}, ready, ready))
    monkeypatch.setattr(fa, "is_suspended", lambda user: False)
    monkeypatch.setattr(fa, "load_bracket_snapshot", lambda: {})
    monkeypatch.setattr(fa, "public_brackets", lambda *a, **kw: {"schema": 1, "tournaments": []})
    monkeypatch.setattr(fa, "load_bracket_index", lambda path: {})
    monkeypatch.setattr(fa, "enrich_draws", lambda payload, index: None)
    monkeypatch.setattr(fa, "strip_bracket_financials", lambda payload: payload)
    answer = fa.tournament_brackets.build().get_user_function()(SimpleNamespace(headers={}, params={}))
    body = json.loads(answer.get_body())
    assert answer.status_code == code
    assert ("tournaments" in body) == (code == 200)
    if code == 403:
        assert body == {"error": "bracket_access_required", "required_level": "rookie"}
