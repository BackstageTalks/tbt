import json
from datetime import datetime, timedelta, timezone

import pytest

import function_app as api
from tbt.services import admin_storage, media_storage, readiness

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)


def _feed(monkeypatch, **payload):
    monkeypatch.setattr(readiness, "read_serving_source_cached",
                        lambda path: {"upcoming": [], **payload})


def test_feed_ok_stale_empty_and_missing(monkeypatch):
    row = {"betting_day": "2026-12-20"}
    fresh = (NOW - timedelta(hours=2)).isoformat()
    _feed(monkeypatch, generated_at=fresh, upcoming=[row])
    assert readiness.feed_readiness("x", now=NOW)["status"] == "ok"
    _feed(monkeypatch, generated_at=fresh)
    assert readiness.feed_readiness("x", now=NOW)["reason"] == "no_predictions_today"
    _feed(monkeypatch, generated_at=(NOW - timedelta(hours=31)).isoformat(), upcoming=[row])
    assert readiness.feed_readiness("x", now=NOW)["reason"] == "feed_stale"
    _feed(monkeypatch, generated_at=None)
    assert readiness.feed_readiness("x", now=NOW)["status"] == "unavailable"


def test_unreadable_feed_is_unavailable(tmp_path):
    broken = tmp_path / "feed.json"
    broken.write_text("{", encoding="utf-8")
    assert readiness.feed_readiness(broken)["reason"] == "feed_unreadable"


@pytest.mark.parametrize("feed_status,storage,status,code", [
    ("ok", True, "ok", 200), ("degraded", True, "degraded", 200),
    ("ok", False, "unavailable", 503), ("unavailable", True, "unavailable", 503),
])
def test_status_codes(feed_status, storage, status, code):
    payload, actual = readiness.build_readiness({"status": feed_status}, storage)
    assert (payload["status"], actual) == (status, code)


def test_endpoint_reads_storage_once_per_window(monkeypatch):
    calls = []
    monkeypatch.setattr(api, "_READINESS_CACHE", None)
    monkeypatch.setattr(api, "feed_readiness", lambda path: {"status": "ok"})
    monkeypatch.setattr(api, "load_effective_ui_config",
                        lambda: (calls.append(1) or {}, False, False))
    handler = getattr(api.health_ready, "_function", None)
    call = handler.get_user_function() if handler else api.health_ready
    first, second = call(None), call(None)
    assert first.status_code == second.status_code == 503
    assert json.loads(first.get_body())["storage"]["status"] == "unavailable"
    assert len(calls) == 1


def test_slow_storage_is_not_retried_past_the_window(monkeypatch):
    clock = iter([0.0, 7.0])
    attempts = []

    class Client:
        def get_entity(self, **_):
            attempts.append(1)
            raise TimeoutError("read timed out")

    monkeypatch.setattr(admin_storage, "_table", lambda name: Client())
    monkeypatch.setattr(admin_storage.time, "monotonic", lambda: next(clock))
    with pytest.raises(admin_storage.AdminStorageUnavailable):
        admin_storage._load_runtime_ui_config_and_revision()
    assert len(attempts) == 1


def test_sdk_clients_really_use_bounded_timeouts():
    tables = pytest.importorskip("azure.data.tables")
    blobs = pytest.importorskip("azure.storage.blob")
    conn = ("DefaultEndpointsProtocol=https;AccountName=unit;AccountKey=dW5pdA==;"
            "EndpointSuffix=core.windows.net")
    for cls, opts in ((tables.TableServiceClient, admin_storage._AZURE_TABLE_CLIENT_OPTIONS),
                      (blobs.BlobServiceClient, media_storage._BLOB_CLIENT_OPTIONS)):
        client = cls.from_connection_string(conn, **opts)
        pipeline = getattr(client, "_pipeline", None) or client._client._client._pipeline
        config = pipeline._transport.connection_config
        assert (config.timeout, config.read_timeout) == (opts["connection_timeout"], opts["read_timeout"])
