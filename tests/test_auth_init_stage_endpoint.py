import json

import pytest


class _Req:
    def __init__(self, token=""):
        self.headers = {"X-Blinq-Worker-Token": token} if token else {}


class _Cfg:
    firebase_project_id = "synthetic-project"
    firebase_client_email = "svc@synthetic-project.iam.gserviceaccount.com"
    firebase_private_key = "-----BEGIN PRIVATE KEY-----\\nnot-a-key\\n-----END PRIVATE KEY-----\\n"


def test_stage_endpoint_requires_token_and_returns_category_only(monkeypatch):
    function_app = pytest.importorskip("function_app")
    from tbt.services import auth
    monkeypatch.setenv("BLINQ_LIVE_WORKER_TOKEN", "t0k")
    monkeypatch.setattr(auth, "_FIREBASE_APP", None)
    monkeypatch.setattr(function_app, "settings", _Cfg())
    assert function_app.internal_auth_init_stage(_Req()).status_code == 401
    body = json.loads(function_app.internal_auth_init_stage(_Req("t0k")).get_body())
    assert body == {"ready": False, "stage": "certificate_parse"}
