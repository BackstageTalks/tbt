"""Read-only worker GET verifies persisted heartbeat and exact shared quota."""
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import function_app


class Request:
    def __init__(self, token="secret"):
        self.headers = {"X-Blinq-Worker-Token": token}


def payload(reply):
    return json.loads(reply.get_body())


def budget():
    return {
        "provider_plan_limit": 15000,
        "reserved_provider_headroom": 500,
        "global_limit": 14500,
        "global_spent": 2100,
        "global_remaining": 12400,
        "schema": 2,
        "window": "provider_day_22_09_utc",
        "spent": {"live": 300, "match": 0, "refresh": 0, "history": 1800},
        "purpose_limits": {"live": 3000},
        "next_reset_utc": "2026-10-26T22:09:00+00:00",
        "next_reset_bratislava": "2026-10-26T23:09:00+01:00",
        "next_reset_bratislava_time": "23:09",
        "next_reset_bratislava_zone": "CET",
    }


def setup(monkeypatch, status=None, *, shared=None):
    monkeypatch.setenv("BLINQ_LIVE_WORKER_TOKEN", "secret")
    now = datetime.now(timezone.utc).isoformat()
    record = status if status is not None else {
        "scanned_at": now, "last_success_at": now,
        "updated_at": now, "budget_paused": False,
    }
    monkeypatch.setattr(function_app, "load_live_worker_status", lambda: record)
    monkeypatch.setattr(function_app, "shared_api_budget_status", lambda: shared or budget())


def test_authorized_readback_is_fresh_and_makes_no_scan(monkeypatch):
    setup(monkeypatch)
    monkeypatch.setattr(function_app, "_run_live_radar", lambda **kwargs: (_ for _ in ()).throw(AssertionError("paid scan")))
    response = function_app.internal_live_radar_status(Request())
    value = payload(response)
    assert response.status_code == 200 and value["ok"] is True
    assert value["heartbeat"]["fresh"] is True
    assert value["budget"]["global_limit"] == 14500
    assert value["budget"]["live_spent"] == 300


def test_bad_token_and_missing_token_do_not_reveal_budget(monkeypatch):
    setup(monkeypatch)
    for token in ("bad", ""):
        response = function_app.internal_live_radar_status(Request(token))
        assert response.status_code == 403
        assert "budget" not in payload(response)


def test_stale_heartbeat_and_budget_corruption_fail_closed(monkeypatch):
    age = (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat()
    setup(monkeypatch, {"last_success_at": age, "scanned_at": age})
    assert function_app.internal_live_radar_status(Request()).status_code == 503
    setup(monkeypatch, shared={**budget(), "global_spent": 14701})
    assert payload(function_app.internal_live_radar_status(Request()))["error"] == "api_budget_invalid"
    setup(monkeypatch, shared={**budget(), "window": "provider_day_17_09_utc"})
    assert payload(function_app.internal_live_radar_status(Request()))["error"] == "api_budget_invalid"


def test_unavailable_persistent_heartbeat_fails_closed(monkeypatch):
    setup(monkeypatch, {})
    monkeypatch.setattr(function_app, "load_live_worker_status", lambda: None)
    assert payload(function_app.internal_live_radar_status(Request()))["error"] == "live_heartbeat_missing"

def test_provider_stop_preserves_last_good_scan(monkeypatch):
    from unittest.mock import Mock
    app = function_app
    client = Mock()
    client.live_events.side_effect = app.RequestBudgetExceeded("rollover")
    monkeypatch.setattr(app, "RapidTennisClient", lambda *a, **kw: client)
    monkeypatch.setattr(app, "read_feed", lambda *_: {"prime_picks": [{}]})
    monkeypatch.setattr(app, "prime_radar_eligible", lambda _: True)
    monkeypatch.setattr(app, "scan_comeback_radar", lambda *_: {"scanned_at": "test"})
    monkeypatch.setattr(app, "publish_radar_signals", Mock())
    cached = app._LIVE_RADAR_CACHE
    result = app._run_live_radar(force=True, publish=True)
    assert result["budget_paused"]
    assert app._LIVE_RADAR_CACHE is cached
    app.publish_radar_signals.assert_not_called()
    client.live_events.assert_called_once()
