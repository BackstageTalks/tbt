"""Web routes fail closed with a recoverable response during auth outages."""
import json

import azure.functions as func
import pytest

import function_app as api


ROUTES = (
    ("comparator_players", "GET", "v1/comparator/players", {"q": "Alpha"}),
    ("comparator_compare", "POST", "v1/comparator/compare", {}),
    ("comparator_compare", "POST", "v1/comparator/compare", {"context": "bracket"}),
    ("tournament_brackets", "GET", "v1/brackets", {}),
)


@pytest.mark.parametrize("endpoint,method,path,params", ROUTES)
@pytest.mark.parametrize("outage", (False, True), ids=("signed-out", "auth-outage"))
def test_auth_failure_does_not_read_private_data(
    monkeypatch, endpoint, method, path, params, outage
):
    def verify(_req):
        if outage:
            raise api.AuthUnavailable("internal provider detail must not be exposed")
        return None

    def forbidden(*_args, **_kwargs):
        pytest.fail("Authentication must finish before account, model, or snapshot access")

    monkeypatch.setattr(api, "_verified_user", verify)
    for name in (
        "_profile_for", "public_account", "load_effective_ui_config",
        "_comparator_request_allowed", "_load_comparator_players",
        "load_pair_artifact", "compare_from_artifact", "load_bracket_snapshot",
    ):
        monkeypatch.setattr(api, name, forbidden)

    request = func.HttpRequest(
        method=method,
        url=f"http://localhost/api/{path}",
        params=params,
        body=b'{"player1_id":"11","player2_id":"22"}',
    )
    handler = getattr(api, endpoint).build().get_user_function()
    result = handler(request)

    assert result.status_code == (503 if outage else 401)
    assert json.loads(result.get_body()) == {
        "error": "auth_unavailable" if outage else "unauthorized"
    }
    assert result.mimetype == "application/json"
    assert result.headers["Cache-Control"] == "no-store"
