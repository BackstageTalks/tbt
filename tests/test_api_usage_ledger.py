from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from threading import Barrier

import httpx
import pytest

from tbt.config import Settings
from tbt.providers import api_usage_ledger as usage
from tbt.providers import guarded_rapidapi, rapidapi
from tbt.providers.budget import RequestBudgetExceeded

HOST = "tennisapi1.p.rapidapi.com"
STAT = "/api/tennis/event/12345/statistics"
ODDS = "/api/tennis/event/54321/odds/1/all"
DATA = {"statistics": [{"period": "ALL", "groups": [{"private_course": "never persist"}]}]}


def spool_at(path):
    return usage.UsageSpool(path, workflow="BlinQ morning", run_id=770001, run_attempt=2, job="refresh")


@pytest.fixture
def runner_spool(tmp_path, monkeypatch):
    path = tmp_path / "usage.sqlite"
    for key, value in {
        "GITHUB_ACTIONS": "true", "RUNNER_TEMP": str(tmp_path), "GITHUB_WORKFLOW": "BlinQ morning",
        "GITHUB_RUN_ID": "770001", "GITHUB_RUN_ATTEMPT": "2", "GITHUB_JOB": "refresh",
        "BLINQ_API_USAGE_SPOOL": str(path),
    }.items():
        monkeypatch.setenv(key, value)
    for key in ("RAPIDAPI_KEY", "BLINQ_REQUIRE_PROVIDER_RATE_LIMIT_HEADER",
                "BLINQ_TENNIS_RAW_CACHE_V2_VERIFIED", "BLINQ_API_AUTOFILL_STOP_AT_UTC"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(rapidapi, "_enforce_provider_day_hard_stop", lambda: None)
    monkeypatch.setattr(guarded_rapidapi, "_enforce_provider_day_hard_stop", lambda: None)
    monkeypatch.setattr(rapidapi.time, "sleep", lambda _: None)
    return path


def test_private_spool_identifies_provider_day_at_exact_reset(tmp_path):
    path = tmp_path / "usage.sqlite"
    spool = spool_at(path)
    for second in ("2026-12-05T22:08:59", "2026-12-05T22:09:00"):
        stamp = datetime.fromisoformat(second).replace(tzinfo=timezone.utc)
        key = spool.begin(STAT, HOST, now=stamp)
        spool.finish(key, status=200, outcome="data", remaining="14000", missing_header=False)
        spool.finish(key, status=503, outcome="http")  # repeated finalization cannot replace proof
    rows = usage.read_usage(path)
    assert [row["provider_day"] for row in rows] == ["2026-12-04", "2026-12-05"]
    assert {row["status"] for row in rows} == {200}
    assert {row["workflow"] for row in rows} == {"BlinQ morning"}
    assert {row["endpoint"] for row in rows} == {"/api/tennis/event/{event}/statistics"}
    assert {row["event_id"] for row in rows} == {"12345"}
    assert {row["rate_limit_remaining"] for row in rows} == {14000}


@pytest.mark.parametrize("preinitialized", [False, True])
def test_parallel_writers_and_interrupted_request_do_not_disappear(tmp_path, preinitialized):
    path = tmp_path / "usage.sqlite"
    if preinitialized:
        spool_at(path)
    first_wave = Barrier(6, timeout=5)

    def send(i):
        if i < 6:
            first_wave.wait()
        spool = usage.UsageSpool(path, workflow="ITF collection", run_id=770002, run_attempt=1, job="worker")
        key = spool.begin(f"/api/tennis/event/{1000 + i}/statistics", HOST)
        if i != 0:
            spool.finish(key, status=204, outcome="empty", missing_header=True)

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(send, range(60)))
    rows = usage.read_usage(path)
    assert len({row["id"] for row in rows}) == len({row["event_id"] for row in rows}) == 60
    assert sum(row["outcome"] == "unknown" for row in rows) == 1
    assert sum(row["missing_rate_limit_header"] is True for row in rows) == 59


def test_spool_bound_never_reports_partial_as_complete(tmp_path, monkeypatch):
    path = tmp_path / "usage.sqlite"
    spool = spool_at(path)
    monkeypatch.setattr(usage, "MAX_ROWS", 2)
    assert spool.begin(STAT, HOST)
    assert spool.begin(STAT, HOST)
    assert spool.begin(STAT, HOST) is None
    with pytest.raises(ValueError):
        usage.read_usage(path)


def test_refuse_symlink_and_outside_runner_temp(runner_spool, monkeypatch):
    target = runner_spool.parent / "secret.txt"
    target.write_text("unchanged")
    runner_spool.symlink_to(target)
    assert usage.UsageSpool.from_environment() is None
    monkeypatch.setenv("BLINQ_API_USAGE_SPOOL", "/tmp/direct-provider-usage.sqlite")
    assert usage.UsageSpool.from_environment() is None
    assert target.read_text() == "unchanged"


def test_rapidapi_attempts_including_retry_header_empty_and_negative_results(runner_spool):
    paid = []
    results = iter([
        httpx.Response(429, headers={"x-ratelimit-requests-remaining": "14999"}),
        httpx.Response(503),
        httpx.Response(200, json=DATA),
        httpx.Response(200, json=DATA),
        httpx.Response(200, json={"statistics": []}),
        httpx.Response(200, text="unparseable private value"),
    ])
    client = rapidapi.RapidTennisClient(
        Settings(rapidapi_key="test-key-do-not-store"),
        request_budget=lambda *args, **kwargs: paid.append(1),
    )
    client.client.close()
    with httpx.Client(transport=httpx.MockTransport(lambda _: next(results))) as client.client:
        client._get(STAT, params={"api_key": "do-not-store-query"})
        client._get(STAT, params={"api_key": "do-not-store-query"})
        client.event_statistics(12345)
        client.retry_attempts = 1
        with pytest.raises(rapidapi.ProviderError):
            client.event_statistics(12345)

    rows = usage.read_usage(runner_spool)
    assert len(rows) == client.request_count == len(paid) == 6
    assert [row["status"] for row in rows] == [429, 503, 200, 200, 200, 200]
    assert [row["outcome"] for row in rows] == ["http", "http", "data", "unchanged", "empty", "invalid_json"]
    assert rows[0]["rate_limit_remaining"] == 14999
    assert rows[1]["missing_rate_limit_header"] is True
    assert all(not row["cache_hit"] for row in rows)
    raw = Path(runner_spool).read_bytes()
    for marker in (b"test-key-do-not-store", b"api_key", b"do-not-store-query", b"private_course",
                   b"unparseable private value", b"never persist", b"https://"):
        assert marker not in raw


def test_remote_and_memory_cache_hits_never_debit_budget(runner_spool):
    client = rapidapi.RapidTennisClient(
        Settings(rapidapi_key="test"),
        request_budget=lambda *_args, **_kw: pytest.fail("No paid call for cache"),
    )

    class Cache:
        def get_or_load_verified(self, **kwargs):
            return {"markets": [{"choices": [{"secret-synthetic-odds": 1.77}]}]}, 3

    client._verified_raw_cache = Cache()
    assert client._verified_json(ODDS, kind="prematch_odds_v2")[1] == 3
    client._verified_raw_cache = None
    day = datetime(2026, 12, 4, tzinfo=timezone.utc).date()
    client._category_cache[day.isoformat()] = [{"secret-category": 37}]
    client.calendar_categories(day)
    client.close()
    rows = usage.read_usage(runner_spool)
    assert len(rows) == 2 and all(row["cache_hit"] and row["status"] is None for row in rows)
    assert rows[0]["event_id"] == "54321"
    assert client.request_count == 0
    assert b"secret-" not in runner_spool.read_bytes()


def test_refused_budget_does_not_create_paid_attempt(runner_spool):
    def refuse(*_args, **_kwargs):
        raise RequestBudgetExceeded("refused")
    client = rapidapi.RapidTennisClient(Settings(rapidapi_key="test"), request_budget=refuse)
    try:
        with pytest.raises(RequestBudgetExceeded):
            client.event_statistics(12345)
    finally:
        client.close()
    assert client.request_count == 0
    assert usage.read_usage(runner_spool) == []


def test_guarded_transport_failure_and_binary_response(runner_spool):
    class Budget:
        def __call__(self):
            pass
        def close(self):
            pass

    def network_error(request):
        raise httpx.ConnectError("unavailable", request=request)

    with guarded_rapidapi.GuardedRapidApiHttp("test", HOST, budget=Budget()) as guard:
        guard.client.close()
        guard.client = httpx.Client(transport=httpx.MockTransport(network_error))
        with pytest.raises(httpx.ConnectError):
            guard.get("https://" + HOST + STAT + "?credential=sentinel")

    client = rapidapi.RapidTennisClient(Settings(rapidapi_key="test"))
    client.client.close()
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(
            200, content=b"secret-img-data", headers={"content-type": "image/png"}))) as client.client:
        assert client.player_image(42)[1] == "image/png"
    failed, binary = usage.read_usage(runner_spool)
    assert failed["event_id"] == "12345" and failed["outcome"] == "transport"
    assert binary["event_id"] is None and binary["outcome"] == "data"
    assert b"credential" not in runner_spool.read_bytes()
    assert b"secret-img-data" not in runner_spool.read_bytes()


def test_shape_classification_is_conservative_and_paths_allowlisted():
    assert usage.payload_outcome(STAT, {"statistics": [{"period": "3RD", "groups": []}]}) == "unknown"
    assert usage.payload_outcome(STAT, {"status": "ok"}) == "unknown"
    assert usage.payload_outcome(ODDS, {"markets": []}) == "empty"
    assert usage.payload_outcome(ODDS, {"error": "removed"}) == "unknown"
    assert usage.endpoint_identity("/token/abc-unsafe?secret=xyz") == ("unclassified", None)
    assert usage.endpoint_identity("/api/tennis/event/private-h2h-token/h2h") == (
        "/api/tennis/event/{token}/h2h", None)

def test_initialization_locks_before_schema_statements(tmp_path, monkeypatch):
    # Trace the real SQLite statements, not only the eventual successful writes.
    statements = []
    connect = usage.sqlite3.connect

    def traced(*args, **kwargs):
        con = connect(*args, **kwargs)
        con.set_trace_callback(lambda statement: statements.append(statement.strip()))
        return con

    monkeypatch.setattr(usage.sqlite3, "connect", traced)
    spool_at(tmp_path / "usage.sqlite")
    assert statements[0] == "BEGIN IMMEDIATE;"
    assert [statement.split()[0] for statement in statements[1:]] == ["CREATE", "CREATE", "COMMIT"]
