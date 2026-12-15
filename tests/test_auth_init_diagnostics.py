import json
import logging

import pytest

from tbt.services import auth


class _Cfg:
    firebase_project_id = "synthetic-project"
    firebase_client_email = "svc@synthetic-project.iam.gserviceaccount.com"
    firebase_private_key = "-----BEGIN PRIVATE KEY-----\\nnot-a-key\\n-----END PRIVATE KEY-----\\n"


def test_certificate_failure_logs_category_only(caplog, monkeypatch):
    monkeypatch.setattr(auth, "_FIREBASE_APP", None)
    with caplog.at_level(logging.WARNING, logger="blinq.auth"):
        with pytest.raises(auth.AuthUnavailable):
            auth.firebase_app(_Cfg())
    text = caplog.text
    assert "BLINQ_AUTH_INIT_FAILURE stage=certificate_parse" in text
    assert "not-a-key" not in text and "synthetic-project" not in text


def test_public_auth_config_has_no_diagnostics(monkeypatch):
    function_app = pytest.importorskip("function_app")
    monkeypatch.setattr(auth, "_FIREBASE_APP", None)
    monkeypatch.setattr(function_app, "settings", _Cfg())
    body = json.loads(function_app.auth_config(None).get_body())
    assert body["error"] == "firebase_server_config_invalid"
    assert set(body) <= {"enabled", "provider", "release", "server_ready", "project_id", "auth_domain", "error"}
