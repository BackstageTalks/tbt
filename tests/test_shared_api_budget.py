from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import threading
import json
from types import SimpleNamespace

import httpx
import pytest

from tbt.config import Settings
from tbt.errors import ConfigurationError
from tbt.providers import quota_clock, shared_budget
from tbt.providers.budget import RequestBudgetExceeded
from tbt.providers.rapidapi import RapidTennisClient

NOW = datetime(2026, 9, 27, 12, 0, tzinfo=timezone.utc)


def test_all_purposes_share_provider_day_pool_with_500_call_reserve():
    ledger = None
    for purpose, amount in (
        ("live", 3000),
        ("refresh", 3000),
        ("refresh", 2500),
        ("match", 2500),
        ("history", 2500),
        ("history", 1000),
    ):
        ledger, result = shared_budget.calculate(ledger, purpose, amount, now=NOW)

    assert result["provider_plan_limit"] == 15000
    assert result["global_limit"] == 14500
    assert result["global_spent"] == 14500
    assert result["global_remaining"] == 0
    assert result["reserved_provider_headroom"] == 500
    with pytest.raises(shared_budget.SharedBudgetExhausted):
        shared_budget.calculate(ledger, "refresh", 1, now=NOW)


def test_history_can_use_global_headroom_but_never_cross_provider_ceiling():
    ledger = None
    result = None
    for amount in (3000, 3000, 3000, 3000, 1500, 1000):
        ledger, result = shared_budget.calculate(ledger, "history", amount, now=NOW)
    assert result["spent"]["history"] == 14500
    assert result["global_spent"] == 14500
    assert result["global_remaining"] == 0
    assert result["reserved_provider_headroom"] == 500
    with pytest.raises(shared_budget.SharedBudgetExhausted):
        shared_budget.calculate(ledger, "history", 1, now=NOW)

def test_default_provider_client_uses_shared_14500_ceiling():
    client = RapidTennisClient(Settings(rapidapi_key="test"))
    try:
        assert client.request_limit == shared_budget.GLOBAL_CEILING == 14500
    finally:
        client.close()




def test_live_provider_hard_stop_is_still_strict_at_2208(monkeypatch):
    """Fixture freezes ordinary mocks, not actual production rollover policy."""
    from tbt.providers import rapidapi

    class RolloverDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            instant = datetime(2026, 11, 6, 22, 8, tzinfo=timezone.utc)
            return instant.astimezone(tz) if tz is not None else instant.replace(tzinfo=None)

    monkeypatch.setattr(rapidapi, "datetime", RolloverDatetime)
    with pytest.raises(RequestBudgetExceeded, match="22:07"):
        rapidapi._enforce_provider_day_hard_stop()

    class SafeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            instant = datetime(2026, 11, 6, 22, 10, tzinfo=timezone.utc)
            return instant.astimezone(tz) if tz is not None else instant.replace(tzinfo=None)

    monkeypatch.setattr(rapidapi, "datetime", SafeDatetime)
    rapidapi._enforce_provider_day_hard_stop()


def test_mocked_provider_unit_clock_stable_outside_real_reset_window():
    from tbt.providers import rapidapi
    assert rapidapi.datetime.now(timezone.utc) == NOW.replace(
        year=2026, month=11, day=6, hour=12, minute=0
    )


def test_absolute_provider_hard_stop_between_2207_and_2210():
    for minute in (7, 8, 9):
        with pytest.raises(shared_budget.SharedBudgetExhausted, match="22:07"):
            shared_budget.calculate(None, "live", 1,
                                    now=datetime(2026, 9, 27, 22, minute, tzinfo=timezone.utc))
    _, result = shared_budget.calculate(None, "live", 1,
                                        now=datetime(2026, 9, 27, 22, 10, tzinfo=timezone.utc))
    assert result["global_spent"] == 1
    assert result["global_remaining"] == 14499


@pytest.mark.parametrize("day", [(2026, 9, 27), (2026, 10, 25)])
def test_provider_day_resets_at_2209_utc(day):
    before_reset = datetime(*day, 22, 6, tzinfo=timezone.utc)
    at_reset = datetime(*day, 22, 10, tzinfo=timezone.utc)

    ledger, result = shared_budget.calculate(None, "refresh", 1000, now=before_reset)
    assert result["global_spent"] == 1000

    ledger, result = shared_budget.calculate(ledger, "refresh", 1000, now=at_reset)
    assert result["global_spent"] == 1000
    assert result["global_remaining"] == 13500
    assert result["window"] == quota_clock.PROVIDER_BUDGET_WINDOW


def test_exact_provider_day_boundary_and_midnight_are_not_reservation_boundaries():
    utc = timezone.utc
    day = datetime(2026, 12, 5, tzinfo=utc)
    previous = day.replace(hour=22, minute=8, second=59)
    edge = day.replace(hour=22, minute=9)
    assert quota_clock.provider_day_start(previous) == edge - timedelta(days=1)
    assert quota_clock.provider_day_start(edge) == edge
    assert quota_clock.provider_day_start(day + timedelta(days=1)) == edge
    for moment, expected in (
        (day.replace(hour=22, minute=6, second=59), False),
        (day.replace(hour=22, minute=7), True), (previous, True), (edge, True),
        (day.replace(hour=22, minute=9, second=59), True),
        (day.replace(hour=22, minute=10), False),
    ):
        assert quota_clock.rollover_pause(moment) is expected
    # Reading ledger state remains possible even during the paid pause.
    old, _ = shared_budget.calculate(None, "live", 7, now=day.replace(hour=22, minute=6))
    for moment, spent in ((previous, 7), (edge, 0), (day + timedelta(days=1), 0)):
        slot = shared_budget._now_slot(moment)
        assert shared_budget._summary(shared_budget._normalized(old, slot), slot)["global_spent"] == spent


@pytest.mark.parametrize(
    ("month", "night_stop", "start_morning"),
    [(12, 3, 4), (7, 2, 3)],
)
def test_history_window_protects_local_morning_and_preserves_critical_purposes(
    month, night_stop, start_morning
):
    utc = timezone.utc
    reset_day = datetime(2026, month, 5, tzinfo=utc)
    night_day = reset_day + timedelta(days=1)
    night_start = reset_day.replace(hour=22, minute=30)
    stop = night_day.replace(hour=night_stop)
    morning = night_day.replace(hour=start_morning, minute=15)
    day_stop = night_day.replace(hour=22, minute=7)
    assert quota_clock.nightly_history_window(night_start) == (night_start, stop)
    assert quota_clock.morning_offer_start(night_start) == morning
    for blocked in (
        night_start - timedelta(seconds=1), stop,
        morning - timedelta(seconds=1),
    ):
        with pytest.raises(shared_budget.SharedBudgetExhausted, match="Historical collection"):
            shared_budget.calculate(None, "history", 1, now=blocked)
        for critical in ("live", "match", "refresh"):
            shared_budget.calculate(None, critical, 1, now=blocked)
    for allowed in (night_start, stop - timedelta(seconds=1), morning,
                    night_day.replace(hour=21, minute=30),
                    day_stop - timedelta(seconds=1)):
        shared_budget.calculate(None, "history", 1, now=allowed)
    # The history cutoff now coincides with the existing universal pause.
    assert quota_clock.history_window(day_stop) == "protected"
    for purpose in ("history", "live", "match", "refresh"):
        with pytest.raises(shared_budget.SharedBudgetExhausted, match="22:07"):
            shared_budget.calculate(None, purpose, 1, now=day_stop)


def test_night_history_same_provider_day_cap_including_after_midnight():
    utc = timezone.utc
    first = datetime(2026, 12, 5, 22, 30, tzinfo=utc)
    midnight = datetime(2026, 12, 6, 0, 0, tzinfo=utc)
    ledger, _ = shared_budget.calculate(None, "history", 3000, now=first)
    for amount in (3000, 3000, 1000):
        ledger, usage = shared_budget.calculate(ledger, "history", amount, now=midnight)
    assert usage["spent"]["history"] == 10000
    assert usage["global_remaining"] == 4500
    with pytest.raises(shared_budget.SharedBudgetExhausted, match="Night history allocation"):
        shared_budget.calculate(ledger, "history", 1, now=midnight)
    _, daytime = shared_budget.calculate(
        ledger, "history", 1, now=midnight.replace(hour=5),
    )
    assert daytime["spent"]["history"] == 10001


def test_night_history_leaves_daytime_share_after_other_spending():
    night = datetime(2026, 12, 6, 0, 0, tzinfo=timezone.utc)
    ledger, _ = shared_budget.calculate(None, "refresh", 700, now=night)
    for amount in (3000, 3000, 3000, 300):
        ledger, usage = shared_budget.calculate(ledger, "history", amount, now=night)
    assert usage["global_remaining"] == 4500
    for purpose in ("history", "itf"):
        with pytest.raises(shared_budget.SharedBudgetExhausted, match="daytime allocation"):
            shared_budget.calculate(ledger, purpose, 1, now=night)
    # Predictions are never limited by the night history floor.
    shared_budget.calculate(ledger, "refresh", 1, now=night)


def test_corrupt_ledger_and_bad_request_fail_closed():
    with pytest.raises(shared_budget.SharedBudgetUnavailable):
        shared_budget.calculate({"schema": 99}, "live", 1, now=NOW)
    with pytest.raises(ValueError):
        shared_budget.calculate(None, "live", True, now=NOW)
    with pytest.raises(ValueError):
        shared_budget.calculate(None, "typo", 1, now=NOW)


class Conflict(Exception):
    def __init__(self, code=412):
        super().__init__("etag changed")
        self.status_code = code


class VersionedRow(dict):
    def __init__(self, values, version):
        super().__init__(values)
        self.metadata = {"etag": version}


class AtomicFakeTable:
    def __init__(self):
        self.row = None
        self.version = 0
        self.lock = threading.Lock()

    def get_entity(self, *, partition_key, row_key):
        with self.lock:
            if self.row is None:
                raise KeyError("not created")
            return VersionedRow(self.row, self.version)

    def create_entity(self, entity):
        with self.lock:
            if self.row is not None:
                raise Conflict(409)
            self.row = dict(entity)
            self.version += 1

    def update_entity(self, entity, *, mode, etag, match_condition):
        with self.lock:
            if int(etag) != self.version:
                raise Conflict()
            self.row.update(entity)
            self.version += 1



def _seed_budget_table(ledger):
    table = AtomicFakeTable()
    table.create_entity({
        "PartitionKey": shared_budget.PARTITION,
        "RowKey": shared_budget.ROW,
        "payload": json.dumps(ledger, separators=(",", ":")),
    })
    return table


def _budget_get(monkeypatch, table):
    import function_app
    monkeypatch.setenv("BLINQ_LIVE_WORKER_TOKEN", "mock-worker-token")
    monkeypatch.setattr(function_app, "shared_api_budget_status",
                        lambda: shared_budget.status(now=NOW, table=table))
    req = SimpleNamespace(method="GET", headers={"X-Blinq-Worker-Token": "mock-worker-token"})
    out = function_app.internal_api_budget_reserve(req)
    return out.status_code, json.loads(out.get_body())


@pytest.mark.parametrize("schema,counter,expected_itf", [
    (2, {}, 20),  # Keep the existing conservative attribution for schema 2.
    (3, {}, 0),
    (3, {"itf_day": shared_budget._provider_day_start_slot(shared_budget._now_slot(NOW - timedelta(days=1))),
         "itf_spent": 999}, 0),
    (3, {"itf_day": shared_budget._provider_day_start_slot(shared_budget._now_slot(NOW)),
         "itf_spent": 7}, 7),
])
def test_budget_get_legacy_and_current_ledger_is_read_only(monkeypatch, schema, counter, expected_itf):
    ledger = {"schema": schema, "buckets": [[shared_budget._now_slot(NOW), 11, 0, 0, 20]], **counter}
    table = _seed_budget_table(ledger)
    original = dict(table.row)
    code, body = _budget_get(monkeypatch, table)
    assert code == 200 and body["ok"] is True
    budget = body["budget"]
    assert budget["global_limit"] == 14500 and budget["itf_daily_limit"] == 9000
    assert budget["global_spent"] == 31 and budget["global_remaining"] == 14469
    assert budget["spent"]["history"] == 20 and budget["itf_spent"] == expected_itf
    assert table.row == original and table.version == 1


@pytest.mark.parametrize("purpose,expected_itf", [("history", 0), ("itf", 1)])
def test_first_reservation_migrates_missing_itf_fields_using_etag(monkeypatch, purpose, expected_itf):
    from azure.core import MatchConditions

    slot = shared_budget._now_slot(NOW)
    day = shared_budget._provider_day_start_slot(slot)
    table = _seed_budget_table({"schema": 3, "buckets": [[slot, 11, 0, 0, 20]]})
    original_update = table.update_entity
    writes = []

    def update(entity, *, mode, etag, match_condition):
        writes.append((mode, etag, match_condition))
        original_update(entity, mode=mode, etag=etag, match_condition=match_condition)

    monkeypatch.setattr(table, "update_entity", update)
    result = shared_budget.reserve(purpose, now=NOW, table=table)
    assert writes == [("merge", 1, MatchConditions.IfNotModified)]
    assert result["global_spent"] == 32 and result["itf_spent"] == expected_itf
    assert json.loads(table.row["payload"]) == {
        "schema": 3, "buckets": [[slot, 11, 0, 0, 21]],
        "itf_day": day, "itf_spent": expected_itf,
    }
    assert table.version == 2
    assert shared_budget.status(now=NOW, table=table)["itf_spent"] == expected_itf


def test_migration_retries_etag_race_without_resetting_concurrent_itf_counter(monkeypatch):
    slot = shared_budget._now_slot(NOW)
    day = shared_budget._provider_day_start_slot(slot)
    table = _seed_budget_table({"schema": 3, "buckets": [[slot, 0, 0, 0, 20]]})
    original_update = table.update_entity
    etags = []

    def update(entity, *, mode, etag, match_condition):
        etags.append(etag)
        if len(etags) == 1:
            # Another writer wins migration and its first ITF reservation.
            other = dict(table.row, payload=json.dumps({
                "schema": 3, "buckets": [[slot, 0, 0, 0, 21]],
                "itf_day": day, "itf_spent": 1,
            }))
            original_update(other, mode=mode, etag=etag, match_condition=match_condition)
        original_update(entity, mode=mode, etag=etag, match_condition=match_condition)

    monkeypatch.setattr(table, "update_entity", update)
    monkeypatch.setattr(shared_budget.time, "sleep", lambda _: None)
    result = shared_budget.reserve("itf", now=NOW, table=table)
    assert etags == [1, 2]
    assert table.version == 3
    assert result["global_spent"] == 22 and result["itf_spent"] == 2


@pytest.mark.parametrize("ledger,reason", [
    ({"schema": 99, "buckets": []}, "unknown_schema"),
    (None, "unknown_schema"),
    ({"schema": 3, "buckets": "private-data"}, "invalid_bucket"),
    ({"schema": 3, "buckets": [[shared_budget._now_slot(NOW), -1, 0, 0, 0]]}, "invalid_bucket"),
    ({"schema": 3, "buckets": [[shared_budget._now_slot(NOW), "private-data", 0, 0, 0]]}, "invalid_bucket"),
    ({"schema": 3, "buckets": [], "itf_spent": 0}, "missing_itf_counter"),
    ({"schema": 3, "buckets": [], "itf_day": shared_budget._provider_day_start_slot(shared_budget._now_slot(NOW))}, "missing_itf_counter"),
    ({"schema": 3, "buckets": [], "itf_day": None, "itf_spent": None}, "invalid_itf_counter"),
    ({"schema": 3, "buckets": [], "itf_day": -1, "itf_spent": 0}, "invalid_itf_counter"),
    ({"schema": 3, "buckets": [], "itf_day": shared_budget._provider_day_start_slot(shared_budget._now_slot(NOW)) + 288, "itf_spent": 0}, "invalid_itf_counter"),
    ({"schema": 3, "buckets": [], "itf_day": shared_budget._provider_day_start_slot(shared_budget._now_slot(NOW)), "itf_spent": -1}, "invalid_itf_counter"),
    ({"schema": 3, "buckets": [], "itf_day": shared_budget._provider_day_start_slot(shared_budget._now_slot(NOW)), "itf_spent": 14501}, "invalid_itf_counter"),
])
def test_budget_get_corrupt_ledger_has_safe_reason_and_post_stays_closed(monkeypatch, caplog, ledger, reason):
    table = _seed_budget_table(ledger)
    original = dict(table.row)
    code, body = _budget_get(monkeypatch, table)
    assert code == 503 and body == {"error": "api_budget_unavailable", "reason": reason}
    assert f"reason={reason}" in caplog.text
    assert "private-data" not in caplog.text
    with pytest.raises(shared_budget.SharedBudgetUnavailable) as err:
        shared_budget.reserve("history", now=NOW, table=table)
    assert err.value.reason == reason
    assert table.row == original and table.version == 1


def test_budget_get_unreadable_json_reports_only_safe_reason(monkeypatch, caplog):
    table = _seed_budget_table({})
    table.row["payload"] = "{private-data"
    code, body = _budget_get(monkeypatch, table)
    assert code == 503 and body == {"error": "api_budget_unavailable", "reason": "unreadable"}
    assert "reason=unreadable" in caplog.text and "private-data" not in caplog.text
    assert table.version == 1


@pytest.mark.parametrize("failure", ["table_factory", "get_entity"])
def test_budget_get_storage_failure_reports_only_safe_reason(monkeypatch, caplog, failure):
    from tbt.services import admin_storage

    def fail(*args, **kwargs):
        raise OSError("private-data")

    table = None
    if failure == "table_factory":
        monkeypatch.setattr(admin_storage, "_table", fail)
    else:
        table = SimpleNamespace(get_entity=fail)
    code, body = _budget_get(monkeypatch, table)
    assert code == 503 and body == {"error": "api_budget_unavailable", "reason": "storage"}
    assert "reason=storage" in caplog.text and "private-data" not in caplog.text


def test_budget_get_diagnostics_stay_worker_authenticated(monkeypatch):
    import function_app
    monkeypatch.setenv("BLINQ_LIVE_WORKER_TOKEN", "mock-worker-token")
    monkeypatch.setattr(function_app, "shared_api_budget_status",
                        lambda: pytest.fail("Unauthorized GET must not read storage"))
    out = function_app.internal_api_budget_reserve(SimpleNamespace(method="GET", headers={}))
    assert out.status_code == 403
    assert json.loads(out.get_body()) == {"error": "forbidden"}


def test_parallel_reservations_never_overspend(monkeypatch):
    table = AtomicFakeTable()
    monkeypatch.setattr(shared_budget, "GLOBAL_CEILING", 10)
    monkeypatch.setattr(shared_budget, "PURPOSE_CAPS",
                        {"live": 10, "match": 10, "refresh": 10, "history": 10})
    monkeypatch.setattr(shared_budget, "MAX_RETRIES", 40)

    def attempt(_):
        try:
            return shared_budget.reserve("live", now=NOW, table=table)
        except shared_budget.SharedBudgetExhausted:
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(attempt, range(24)))
    assert len([value for value in outcomes if value is not None]) == 10
    assert shared_budget.status(now=NOW, table=table)["global_spent"] == 10
    assert table.version == 10


def test_parallel_history_calls_cannot_overspend_night_cap(monkeypatch):
    cap = 9
    table = AtomicFakeTable()
    monkeypatch.setattr(shared_budget, "NIGHT_HISTORY_CAP", cap)
    monkeypatch.setattr(shared_budget, "MAX_RETRIES", 40)
    now = datetime(2026, 12, 5, 23, 0, tzinfo=timezone.utc)

    def attempt(_):
        try:
            return shared_budget.reserve("history", now=now, table=table)
        except shared_budget.SharedBudgetExhausted:
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(attempt, range(24)))
    assert len([value for value in outcomes if value is not None]) == cap
    assert shared_budget.status(now=now, table=table)["spent"]["history"] == cap


def test_budget_storage_outage_blocks_paid_provider_calls():
    calls = []

    class BrokenStorage:
        def get_entity(self, **kwargs):
            raise OSError("storage offline")

    cfg = Settings(rapidapi_key="test")
    client = RapidTennisClient(
        cfg, request_budget=lambda *a, **kw: shared_budget.reserve(
            "live", now=NOW, table=BrokenStorage()
        ),
    )
    client.client.close()
    client.client = httpx.Client(transport=httpx.MockTransport(
        lambda req: (calls.append(req.url) or httpx.Response(200, json={}))
    ))
    client._throttle = lambda: None
    try:
        with pytest.raises(shared_budget.SharedBudgetUnavailable):
            client.live_events()
        assert client.request_count == 0
        assert calls == []
    finally:
        client.close()


def test_environment_requires_all_remote_credentials(monkeypatch):
    monkeypatch.setenv("BLINQ_SHARED_API_BUDGET_URL",
                       "https://example.test/api/v1/internal/api-budget/reserve")
    monkeypatch.delenv("BLINQ_SHARED_API_BUDGET_TOKEN", raising=False)
    monkeypatch.setenv("BLINQ_SHARED_API_BUDGET_PURPOSE", "history")
    with pytest.raises(shared_budget.SharedBudgetUnavailable):
        shared_budget.from_environment()


def test_remote_429_stops_before_provider_request(monkeypatch):
    from tbt.providers.shared_budget import HttpReservation
    calls = []

    def handler(req):
        calls.append(req.url.host)
        return httpx.Response(429, json={"error": "api_budget_exhausted"})

    monkeypatch.setattr(httpx, "Client", lambda *a, **kw:
                        RealClient(transport=httpx.MockTransport(handler)))
    budget = HttpReservation(
        "https://quota.example.test/api/v1/internal/api-budget/reserve",
        "test-secret", "live",
    )
    with pytest.raises(shared_budget.SharedBudgetExhausted):
        budget()


RealClient = httpx.Client


def test_batch_provider_rate_can_be_raised_to_six_rps_without_changing_default(monkeypatch):
    monkeypatch.delenv("BLINQ_RAPIDAPI_MAX_RPS", raising=False)
    default_client = RapidTennisClient(Settings(rapidapi_key="test"))
    try:
        assert default_client._min_request_interval == pytest.approx(0.66)
    finally:
        default_client.close()

    monkeypatch.setenv("BLINQ_RAPIDAPI_MAX_RPS", "6")
    batch_client = RapidTennisClient(Settings(rapidapi_key="test"))
    try:
        assert batch_client._min_request_interval == pytest.approx(1 / 6)
    finally:
        batch_client.close()


def test_batch_provider_rate_rejects_values_above_six_rps(monkeypatch):
    monkeypatch.setenv("BLINQ_RAPIDAPI_MAX_RPS", "6.1")
    with pytest.raises(ConfigurationError):
        RapidTennisClient(Settings(rapidapi_key="test"))


def test_provider_header_guard_stops_at_configured_reserve(monkeypatch):
    monkeypatch.setenv("BLINQ_PROVIDER_REQUEST_RESERVE", "1500")
    monkeypatch.setenv("BLINQ_REQUIRE_PROVIDER_RATE_LIMIT_HEADER", "true")
    client = RapidTennisClient(Settings(rapidapi_key="test"))
    calls = []
    client.client.close()
    client.client = httpx.Client(transport=httpx.MockTransport(
        lambda req: (
            calls.append(req.url)
            or httpx.Response(
                200,
                headers={"x-ratelimit-requests-remaining": "1500"},
                json={"events": []},
            )
        )
    ))
    client._throttle = lambda: None
    client.request_limit = 10000
    try:
        assert client.live_events() == []
        assert client.request_count == 1
        with pytest.raises(RequestBudgetExceeded, match="keeping 1500"):
            client.live_events()
        assert client.request_count == 1
        assert len(calls) == 1
    finally:
        client.close()


def test_provider_header_guard_fails_closed_when_remaining_header_missing(monkeypatch):
    monkeypatch.setenv("BLINQ_PROVIDER_REQUEST_RESERVE", "1500")
    monkeypatch.setenv("BLINQ_REQUIRE_PROVIDER_RATE_LIMIT_HEADER", "true")
    client = RapidTennisClient(Settings(rapidapi_key="test"))
    client.client.close()
    client.client = httpx.Client(transport=httpx.MockTransport(
        lambda req: httpx.Response(200, json={"events": []})
    ))
    client._throttle = lambda: None
    try:
        with pytest.raises(RequestBudgetExceeded, match="remaining header missing"):
            client.live_events()
        assert client.request_count == 1
    finally:
        client.close()


def test_refresh_can_use_available_shared_pool_up_to_14500():
    ledger = None
    for amount in (3000, 3000, 3000, 3000, 2500):
        ledger, result = shared_budget.calculate(ledger, "refresh", amount, now=NOW)
    assert result["global_spent"] == 14500
    assert result["remaining"]["refresh"] == 0
    assert result["reserved_provider_headroom"] == 500
    with pytest.raises(shared_budget.SharedBudgetExhausted):
        shared_budget.calculate(ledger, "history", 1, now=NOW)


def test_real_environment_rapidapi_key_cannot_start_without_shared_ledger(monkeypatch):
    monkeypatch.setenv("RAPIDAPI_KEY", "real-provider-key-for-test")
    for name in ("BLINQ_SHARED_API_BUDGET_URL", "BLINQ_SHARED_API_BUDGET_TOKEN",
                 "BLINQ_SHARED_API_BUDGET_PURPOSE"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(shared_budget.SharedBudgetUnavailable, match="Unmetered"):
        RapidTennisClient(Settings(rapidapi_key="real-provider-key-for-test"))
    # A metered caller remains supported (as do offline synthetic test keys).
    client = RapidTennisClient(
        Settings(rapidapi_key="real-provider-key-for-test"),
        request_budget=lambda *_args, **_kwargs: None,
    )
    client.close()


@pytest.mark.parametrize("override", ["0", "250", "299", "300", "499", "-1", "15000"])
def test_provider_reserve_cannot_be_weakened_with_environment_override(monkeypatch, override):
    from tbt.providers.rapidapi import _provider_request_reserve
    monkeypatch.setenv("BLINQ_PROVIDER_REQUEST_RESERVE", override)
    with pytest.raises(ConfigurationError, match="500"):
        _provider_request_reserve()


def test_provider_reserve_can_be_stricter_but_not_looser(monkeypatch):
    from tbt.providers.rapidapi import _provider_request_reserve
    monkeypatch.setenv("BLINQ_PROVIDER_REQUEST_RESERVE", "500")
    assert _provider_request_reserve() == 500
    monkeypatch.setenv("BLINQ_PROVIDER_REQUEST_RESERVE", "1500")
    assert _provider_request_reserve() == 1500


def test_provider_remaining_header_is_mandatory_for_paid_workers(monkeypatch):
    from tbt.providers.rapidapi import _require_provider_remaining_header
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("RAPIDAPI_KEY", "fake-runner-secret")
    monkeypatch.setenv("BLINQ_REQUIRE_PROVIDER_RATE_LIMIT_HEADER", "false")
    assert _require_provider_remaining_header() is True
    monkeypatch.delenv("RAPIDAPI_KEY")
    monkeypatch.setenv("GITHUB_ACTIONS", "false")
    monkeypatch.setenv("FUNCTIONS_WORKER_RUNTIME", "python")
    assert _require_provider_remaining_header() is True


def test_binary_image_provider_request_requires_quota_header(monkeypatch):
    monkeypatch.setenv("BLINQ_REQUIRE_PROVIDER_RATE_LIMIT_HEADER", "true")
    monkeypatch.delenv("RAPIDAPI_KEY", raising=False)
    calls = []
    client = RapidTennisClient(Settings(rapidapi_key="test"))
    client.client.close()
    client.client = httpx.Client(transport=httpx.MockTransport(
        lambda request: (
            calls.append(str(request.url))
            or httpx.Response(200, content=b"image-bytes",
                              headers={"content-type": "image/png"})
        )
    ))
    client._throttle = lambda: None
    try:
        with pytest.raises(RequestBudgetExceeded, match="remaining header missing"):
            client.player_image("123")
        assert client.request_count == 1
        assert len(calls) == 1
    finally:
        client.close()


def test_remote_budget_receipt_must_confirm_live_500_reserve_contract(monkeypatch):
    from tbt.providers.shared_budget import HttpReservation
    current = {
        "schema": 2,
        "window": quota_clock.PROVIDER_BUDGET_WINDOW,
        "provider_plan_limit": 15000,
        "global_limit": 14500,
        "reserved_provider_headroom": 500,
        "global_spent": 12835,
        "global_remaining": 1665,
    }
    responses = [
        {"ok": True},  # An old API that says only "ok" is not safe.
        {"ok": True, "budget": {**current, "global_limit": 14450}},
        {"ok": True, "budget": {**current, "reserved_provider_headroom": 750}},
        {"ok": True, "budget": {**current, "global_remaining": 1700}},
        {"ok": True, "budget": current},
    ]
    reply = {"value": responses[0]}
    attempts = []
    def handler(request):
        attempts.append(str(request.url))
        return httpx.Response(200, json=reply["value"])

    monkeypatch.setattr(httpx, "Client", lambda *a, **k:
                        RealClient(transport=httpx.MockTransport(handler)))
    remote = HttpReservation(
        "https://quota.example.test/api/v1/internal/api-budget/reserve",
        "test-secret", "history",
    )
    try:
        for candidate in responses[:4]:
            reply["value"] = candidate
            with pytest.raises(shared_budget.SharedBudgetUnavailable,
                               match="contract mismatch"):
                remote()
        reply["value"] = responses[-1]
        remote()
        assert len(attempts) == len(responses)
    finally:
        remote.close()


def test_live_and_batch_workflows_enforce_identical_daily_limits():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    live = (root / ".github/workflows/live-radar.yml").read_text()
    data = (root / ".github/workflows/data.yml").read_text()
    history = (root / ".github/workflows/player-enrichment.yml").read_text()
    assert "budget['global_spent'] <= 14500 == budget['global_limit']" in live
    assert "budget['reserved_provider_headroom'] == 500" in live
    assert "BLINQ_REQUIRE_PROVIDER_RATE_LIMIT_HEADER: 'true'" in data
    assert "BLINQ_REQUIRE_PROVIDER_RATE_LIMIT_HEADER: 'true'" in history
    assert "unset BLINQ_SHARED_API_BUDGET_URL" not in data


@pytest.mark.parametrize("method", ["json", "image", "optional"])
def test_malformed_provider_remaining_header_blocks_further_calls(monkeypatch, method):
    monkeypatch.setenv("BLINQ_REQUIRE_PROVIDER_RATE_LIMIT_HEADER", "true")
    monkeypatch.delenv("RAPIDAPI_KEY", raising=False)
    sent = []
    def handler(request):
        sent.append(str(request.url))
        return httpx.Response(
            200, headers={"x-ratelimit-requests-remaining": "not-a-number",
                          "content-type": "image/png"},
            content=b"image" if method == "image" else b'{"events":[],"player":{}}',
        )
    client = RapidTennisClient(Settings(rapidapi_key="test"))
    client.client.close()
    client.client = httpx.Client(transport=httpx.MockTransport(handler))
    client._throttle = lambda: None
    try:
        with pytest.raises(RequestBudgetExceeded, match="Invalid provider remaining header"):
            if method == "image":
                client.player_image("123")
            elif method == "optional":
                client.player_details("123")
            else:
                client.live_events()
        assert len(sent) == 1
        assert client.request_count == 1
    finally:
        client.close()


def test_no_direct_rapidapi_key_header_outside_canonical_client():
    """Prevent new unmetered HTTP clients from bypassing the single quota adapter."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    canonical = {root / "api/tbt/providers/rapidapi.py",
                 root / "api/tbt/providers/guarded_rapidapi.py"}
    # A separate, provider-specific, centrally metered research transport.
    # Pin its reviewed exact portable bytes, not a general new exemption:
    # any modification requires a fresh review of its reserve/GET/finish tests.
    import hashlib
    allsports = root / "api/tbt/providers/allsports_quota_client.py"
    assert hashlib.sha256(allsports.read_bytes()).hexdigest() == (
        "3c28793f1646d519e681f1ecb80cbea6f27938a407df184c93da72456c08777b"
    ), "AllSports metered transport changed; review its quota boundary"
    canonical.add(allsports)
    unauthorized = []
    for parent in ("api", "scripts"):
        for path in (root / parent).rglob("*.py"):
            if path in canonical:
                continue
            source = path.read_text(encoding="utf-8").lower()
            if "x-rapidapi-key" in source or "x-rapidapi-host" in source:
                unauthorized.append(str(path.relative_to(root)))
    for path in (root / ".github/workflows").glob("*.yml"):
        source = path.read_text(encoding="utf-8").lower()
        if "x-rapidapi-key" in source or "x-rapidapi-host" in source:
            unauthorized.append(str(path.relative_to(root)))
    assert unauthorized == [], (
        "Unmetered direct RapidAPI headers outside approved adapters: "
        + ", ".join(sorted(unauthorized))
    )


def test_guarded_research_http_stops_on_provider_reserve(monkeypatch):
    from tbt.providers.guarded_rapidapi import GuardedRapidApiHttp
    class Budget:
        count = 0
        def __call__(self):
            self.count += 1
        def close(self):
            pass
    quota = Budget()
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(200, headers={
            "x-ratelimit-requests-remaining": "300"
        }, json={})
    monkeypatch.setattr(httpx, "Client", lambda *a, **k:
                        RealClient(transport=httpx.MockTransport(handler)))
    with GuardedRapidApiHttp("test", "tennisapi1.p.rapidapi.com",
                             budget=quota) as client:
        with pytest.raises(ValueError, match="outside configured"):
            client.get("https://other.example.com/x")
        assert quota.count == 0
        with pytest.raises(RequestBudgetExceeded, match="reserve"):
            client.get("https://tennisapi1.p.rapidapi.com/api/tennis/live")
        with pytest.raises(RequestBudgetExceeded, match="reserve"):
            client.get("https://tennisapi1.p.rapidapi.com/api/tennis/live")
        assert quota.count == 1
        assert client.attempts == len(calls) == 1

def test_schema1_rolling_bucket_migration_at_new_2209_boundary():
    legacy = int(datetime(2026, 10, 25, 22, 5, tzinfo=timezone.utc).timestamp()) // 300
    ledger = {"schema": 1, "buckets": [[legacy, 30, 0, 0, 0]]}
    for now in (datetime(2026, 10, 25, 22, 10, 0, tzinfo=timezone.utc),
                datetime(2026, 10, 25, 22, 10, 50, tzinfo=timezone.utc)):
        migrated, status = shared_budget.calculate(ledger, "refresh", 1, now=now)
        assert migrated["schema"] == 3
        assert status["schema"] == 2
        assert status["global_spent"] == 31
        assert status["next_reset_utc"] == "2026-10-26T22:09:00+00:00"


def test_dst_local_clock_has_the_same_utc_provider_reset():
    from zoneinfo import ZoneInfo
    zone = ZoneInfo("Europe/Bratislava")
    for moment, expected in (
        (datetime(2026, 9, 27, 22, 9, tzinfo=timezone.utc), "00:09"),
        (datetime(2026, 10, 25, 22, 9, tzinfo=timezone.utc), "23:09"),
    ):
        assert moment.astimezone(zone).strftime("%H:%M") == expected
        assert shared_budget._provider_day_next_reset(shared_budget._now_slot(moment)) == moment + timedelta(days=1)

@pytest.mark.parametrize(
    "before_reset, local_time, zone_name, utc_offset",
    [
        (datetime(2026, 7, 15, 22, 0, tzinfo=timezone.utc), "00:09", "CEST", "+02:00"),
        (datetime(2026, 10, 25, 22, 0, tzinfo=timezone.utc), "23:09", "CET", "+01:00"),
        (datetime(2027, 3, 28, 22, 0, tzinfo=timezone.utc), "00:09", "CEST", "+02:00"),
        (datetime(2027, 10, 31, 22, 0, tzinfo=timezone.utc), "23:09", "CET", "+01:00"),
    ],
)
def test_provider_budget_exposes_bratislava_dst_display_without_changing_utc(
    before_reset, local_time, zone_name, utc_offset
):
    snap = shared_budget._summary([], shared_budget._now_slot(before_reset))
    assert snap["next_reset_utc"] == before_reset.replace(minute=9).isoformat()
    assert snap["next_reset_bratislava_time"] == local_time
    assert snap["next_reset_bratislava_zone"] == zone_name
    assert snap["next_reset_bratislava"].endswith(utc_offset)
    assert snap["display_timezone"] == "Europe/Bratislava"
    assert snap["global_limit"] == 14500
    assert snap["reserved_provider_headroom"] == 500


def test_provider_budget_local_reset_date_rolls_over_without_drift():
    for before, expected_utc in (
        (datetime(2026, 7, 15, 22, 11, tzinfo=timezone.utc), "2026-07-16T22:09:00+00:00"),
        (datetime(2026, 10, 25, 22, 11, tzinfo=timezone.utc), "2026-10-26T22:09:00+00:00"),
    ):
        snap = shared_budget._summary([], shared_budget._now_slot(before))
        assert snap["next_reset_utc"] == expected_utc
        assert datetime.fromisoformat(snap["next_reset_bratislava"]).astimezone(timezone.utc).isoformat() == expected_utc



def test_direct_azure_runtime_implicitly_reserves_global_pace(monkeypatch):
    from tbt.providers import shared_rate
    from tbt.services import admin_storage

    table = AtomicFakeTable()
    pacing_calls = []
    monkeypatch.setenv("FUNCTIONS_WORKER_RUNTIME", "python")
    monkeypatch.setattr(admin_storage, "_table", lambda name: table)
    monkeypatch.setattr(shared_rate, "reserve_pace",
                        lambda **kwargs: (
                            pacing_calls.append(kwargs)
                            or {"pace_schema": 1, "max_rps": 6}
                        ))
    result = shared_budget.reserve("history", now=NOW)
    assert pacing_calls == [{"table": None}]
    assert result["rate_pace"] == {"schema": 1, "max_rps": 6}
    assert result["global_spent"] == 1
    assert table.version == 1


def test_injected_offline_budget_still_does_not_require_remote_pace(monkeypatch):
    from tbt.providers import shared_rate

    monkeypatch.setenv("FUNCTIONS_WORKER_RUNTIME", "python")
    def must_not_call_pace(**kwargs):
        raise AssertionError("Injected budget table must not require Azure pacing")
    monkeypatch.setattr(shared_rate, "reserve_pace", must_not_call_pace)
    table = AtomicFakeTable()
    result = shared_budget.reserve("history", now=NOW, table=table)
    assert "rate_pace" not in result
    assert result["global_spent"] == 1


def test_implicit_azure_pace_failure_never_writes_daily_budget(monkeypatch):
    from tbt.providers import shared_rate
    from tbt.services import admin_storage

    table = AtomicFakeTable()
    monkeypatch.setenv("FUNCTIONS_WORKER_RUNTIME", "python")
    monkeypatch.setattr(admin_storage, "_table", lambda name: table)
    def denied(**kwargs):
        raise shared_rate.SharedRateUnavailable("Coordinator unavailable")
    monkeypatch.setattr(shared_rate, "reserve_pace", denied)
    with pytest.raises(shared_rate.SharedRateUnavailable):
        shared_budget.reserve("history", now=NOW)
    assert table.version == 0


def test_direct_runtime_busy_slot_retries_before_daily_reservation(monkeypatch):
    from tbt.providers import shared_rate
    from tbt.services import admin_storage

    table = AtomicFakeTable()
    attempts = []
    waits = []
    monkeypatch.setenv("FUNCTIONS_WORKER_RUNTIME", "python")
    monkeypatch.setattr(admin_storage, "_table", lambda name: table)
    monkeypatch.setattr(shared_budget.time, "sleep", lambda delay: waits.append(delay))

    def temporarily_busy(**kwargs):
        attempts.append(table.version)
        if len(attempts) < 3:
            raise shared_rate.SharedRateBusy(0.18)
        return {"pace_schema": 1, "max_rps": 6}

    monkeypatch.setattr(shared_rate, "reserve_pace", temporarily_busy)
    result = shared_budget.reserve("match", now=NOW)
    # A busy pace slot must not consume any provider-day budget.
    assert attempts == [0, 0, 0]
    assert waits == [0.18, 0.18]
    assert table.version == 1
    assert result["global_spent"] == 1
    assert result["spent"]["match"] == 1
    assert result["rate_pace"] == {"schema": 1, "max_rps": 6}


def test_direct_runtime_persistent_busy_slot_fails_closed_without_daily_spend(monkeypatch):
    from tbt.providers import shared_rate
    from tbt.services import admin_storage

    table = AtomicFakeTable()
    attempts = []
    monkeypatch.setenv("FUNCTIONS_WORKER_RUNTIME", "python")
    monkeypatch.setattr(admin_storage, "_table", lambda name: table)
    monkeypatch.setattr(shared_budget.time, "sleep", lambda delay: None)

    def always_busy(**kwargs):
        attempts.append(table.version)
        raise shared_rate.SharedRateBusy(0.18)

    monkeypatch.setattr(shared_rate, "reserve_pace", always_busy)
    with pytest.raises(shared_rate.SharedRateBusy):
        shared_budget.reserve("match", now=NOW)
    assert attempts == [0] * 12
    assert table.version == 0


class _FakeShared:
    def __call__(self, *a, **k):
        return None

    def close(self):
        pass


def _header_client(monkeypatch, responses):
    monkeypatch.setenv("BLINQ_PROVIDER_REQUEST_RESERVE", "500")
    monkeypatch.setenv("BLINQ_REQUIRE_PROVIDER_RATE_LIMIT_HEADER", "true")
    client = RapidTennisClient(Settings(rapidapi_key="test"))
    client.client.close()
    seq = iter(responses)
    client.client = httpx.Client(transport=httpx.MockTransport(
        lambda req: httpx.Response(200, headers=next(seq), json={"events": []})))
    client._throttle = lambda: None
    client.request_limit = 10000
    return client


def test_missing_header_tolerated_only_with_shared_budget_and_bounded(monkeypatch):
    # T24 4. 12.: one response without the header stopped a whole collection
    # at 71/15 000 although every request was reserved in the shared budget.
    client = _header_client(monkeypatch, [{}, {}, {}])
    client.request_budget = client._shared_reservation = _FakeShared()  # shared ledger active
    try:
        assert client.live_events() == []
        assert client.live_events() == []
        with pytest.raises(RequestBudgetExceeded, match="remaining header missing"):
            client.live_events()  # third consecutive miss still stops
    finally:
        client.close()


def test_local_only_budget_never_relaxes_header_guard(monkeypatch):
    # Codex review #2086 P1: LocalRequestBudget is not a shared reservation.
    client = _header_client(monkeypatch, [{}])
    client.request_budget = lambda *a, **k: None
    client._shared_reservation = None
    try:
        with pytest.raises(RequestBudgetExceeded, match="remaining header missing"):
            client.live_events()
    finally:
        client.close()


def test_tolerated_miss_debits_last_known_remaining(monkeypatch):
    # Codex review #2086 P2: 1501 left with reserve 1500 -> one headerless
    # request uses the last unit and the pre-request guard stops the next.
    monkeypatch.setenv("BLINQ_PROVIDER_REQUEST_RESERVE", "1500")
    client = _header_client(monkeypatch, [{"x-ratelimit-requests-remaining": "1501"}, {}, {}])
    monkeypatch.setenv("BLINQ_PROVIDER_REQUEST_RESERVE", "1500")
    client.request_budget = client._shared_reservation = _FakeShared()
    try:
        assert client.live_events() == []
        assert client.live_events() == []
        assert client.rate_limit_remaining == 1500
        with pytest.raises(RequestBudgetExceeded):
            client.live_events()
    finally:
        client.close()


def test_header_presence_resets_tolerance_and_low_remaining_never_tolerated(monkeypatch):
    client = _header_client(monkeypatch, [{}, {"x-ratelimit-requests-remaining": "9000"}, {}, {}])
    client.request_budget = client._shared_reservation = _FakeShared()
    try:
        for _ in range(4):
            assert client.live_events() == []
    finally:
        client.close()
    low = _header_client(monkeypatch, [{"x-ratelimit-requests-remaining": "600"}, {}])
    low.request_budget = low._shared_reservation = _FakeShared()
    low.rate_limit_remaining = None
    try:
        assert low.live_events() == []
        low.rate_limit_remaining = 400  # last known below the 500 reserve
        with pytest.raises(RequestBudgetExceeded):
            low.live_events()
    finally:
        low.close()

def test_two_harvests_cannot_cross_itf_or_global_limit():
    table = AtomicFakeTable()
    for amount in (3000, 3000, 3000, 3000, 1500):
        shared_budget.reserve("refresh", amount, now=NOW, table=table)
    shared_budget.reserve("itf", 999, now=NOW, table=table)

    def attempt(_):
        try:
            return shared_budget.reserve("itf", now=NOW, table=table)
        except shared_budget.SharedBudgetExhausted:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        accepted = [item for item in pool.map(attempt, range(2)) if item]
    assert len(accepted) == 1
    assert accepted[0]["itf_spent"] == 1000
    assert accepted[0]["global_spent"] == 14500
    tomorrow = NOW + timedelta(days=1)
    assert shared_budget.reserve("itf", now=tomorrow, table=table)["itf_spent"] == 1


def test_itf_limit_preserves_headroom_for_atp_wta_and_refresh():
    ledger, status = shared_budget.calculate(None, "itf", 1000, now=NOW)
    with pytest.raises(shared_budget.SharedBudgetExhausted, match="ITF"):
        shared_budget.calculate(ledger, "itf", now=NOW)
    assert shared_budget.calculate(ledger, "history", now=NOW)[1]["itf_spent"] == 1000
    night = datetime(2026, 12, 6, 23, tzinfo=timezone.utc)
    ledger, _ = shared_budget.calculate(None, "history", 3000, now=night)
    for amount in (3000, 3000, 1000):
        ledger, _ = shared_budget.calculate(ledger, "history", amount, now=night)
    with pytest.raises(shared_budget.SharedBudgetExhausted, match="Night"):
        shared_budget.calculate(ledger, "history", now=night)
    assert shared_budget.calculate(ledger, "refresh", now=night)[1]["global_remaining"] == 4499


def test_itf_9000_is_paced_in_daytime_and_open_at_night():
    night = datetime(2026, 12, 6, 0, tzinfo=timezone.utc)
    day = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)
    ledger, _ = shared_budget.calculate(None, "itf", 1000, now=night)
    with pytest.raises(shared_budget.SharedBudgetExhausted, match="ITF daytime"):
        shared_budget.calculate(ledger, "itf", now=day)
    # The cdb-fill job may use more, but only below the cumulative hourly ceiling.
    ceiling = quota_clock.daytime_collection_ceiling(day)
    staged = ledger
    for amount in (3000, 3000, 1500):
        staged, _ = shared_budget.calculate(staged, "itf", amount, now=day, staged=True)
    staged, _ = shared_budget.calculate(staged, "history", ceiling - 8500, now=day, staged=True)
    with pytest.raises(shared_budget.SharedBudgetExhausted, match="hourly allocation"):
        shared_budget.calculate(staged, "history", now=day, staged=True)
    shared_budget.calculate(staged, "refresh", 3000, now=day)  # predictions are not held back
    for amount in (3000, 3000, 2000):
        ledger, status = shared_budget.calculate(ledger, "itf", amount, now=night)
    assert status["itf_spent"] == status["spent"]["history"] == 9000
    with pytest.raises(shared_budget.SharedBudgetExhausted, match="ITF daily"):
        shared_budget.calculate(ledger, "itf", now=night)
    # ATP/WTA history and predictions keep working after a full ITF night.
    shared_budget.calculate(ledger, "history", 1000, now=night)
    for purpose in ("history", "refresh"):
        assert shared_budget.calculate(ledger, purpose, now=day)[1]["itf_spent"] == 9000


def test_auto_provider_429_stops_with_one_paid_attempt(monkeypatch):
    monkeypatch.setenv("BLINQ_CDB_FILL_AUTO", "1")
    calls = []
    client = RapidTennisClient(Settings(rapidapi_key="test"))
    client.client.close()
    client.client = httpx.Client(transport=httpx.MockTransport(
        lambda req: calls.append(req.url) or httpx.Response(
            429, headers={"x-ratelimit-requests-remaining": "12000"})))
    client._throttle = lambda: None
    try:
        with pytest.raises(RequestBudgetExceeded, match="429"):
            client.live_events()
        assert len(calls) == client.request_count == 1
    finally:
        client.close()
