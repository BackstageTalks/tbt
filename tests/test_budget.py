from dataclasses import replace
from datetime import date, datetime, timezone

import httpx
import pytest

from tbt.config import Settings
from tbt.providers.budget import RequestBudgetExceeded
from tbt.providers.rapidapi import RapidTennisClient
from tbt.errors import ProviderError


def test_bad_envelopes_are_not_treated_as_empty_history():
    with pytest.raises(ProviderError):
        RapidTennisClient._response_rows({"message": "not authorized"}, "events")
    assert RapidTennisClient._response_rows({"data": {"events": []}}, "events") == []


def client(handler):
    cfg = replace(Settings(), rapidapi_key="test")
    provider = RapidTennisClient(cfg)
    provider.client.close()
    provider.client = httpx.Client(transport=httpx.MockTransport(handler))
    provider._throttle = lambda: None
    return provider


@pytest.fixture
def provider_clock(monkeypatch):
    class FixedClock(datetime):
        observed = datetime(2026, 12, 1, 17, 6, tzinfo=timezone.utc)

        @classmethod
        def now(cls, tz=None):
            return cls.observed.astimezone(tz) if tz else cls.observed.replace(tzinfo=None)

    def set_minute(minute):
        FixedClock.observed = FixedClock.observed.replace(minute=minute)
        monkeypatch.setattr("tbt.providers.rapidapi.datetime", FixedClock)

    set_minute(6)
    return set_minute


def test_denied_budget_sends_no_upstream_request(provider_clock):
    calls = []
    def handler(request):
        calls.append(request.url.host)
        return httpx.Response(200, json={})
    provider = client(handler)
    def deny(*args, **kwargs):
        raise RequestBudgetExceeded("test exhausted")
    provider.request_budget = deny
    with pytest.raises(RequestBudgetExceeded, match="test exhausted"):
        provider._get("/api/tennis/event/123")
    assert calls == []
    assert provider.request_count == 0
    provider.client.close()


def test_every_retry_reserves_and_respects_run_limit(monkeypatch, provider_clock):
    calls = []
    def handler(request):
        calls.append(request.url.host)
        return httpx.Response(200, json=True) if request.url.host == "db.invalid" else httpx.Response(503)
    monkeypatch.setattr("tbt.providers.rapidapi.time.sleep", lambda _: None)
    provider = client(handler)
    provider.request_limit = 2
    provider.request_budget = lambda *a, **kw: calls.append("reservation")
    with pytest.raises(RequestBudgetExceeded, match="Per-run request limit exhausted"):
        provider._get("/api/tennis/event/123")
    assert calls == ["reservation", "tennisapi1.p.rapidapi.com"] * 2
    assert provider.request_count == 2
    provider.client.close()


@pytest.mark.parametrize("method", ["_get", "_get_bytes"])
@pytest.mark.parametrize("minute", [7, 8, 9])
def test_rollover_stops_before_budget_reservation_or_http(provider_clock, minute, method):
    calls = []

    def handler(request):
        calls.append("http")
        return httpx.Response(204)

    provider = client(handler)
    provider.request_budget = lambda *a, **kw: calls.append("reserve")
    try:
        provider_clock(minute)
        with pytest.raises(RequestBudgetExceeded, match="Provider rollover safety stop"):
            getattr(provider, method)("/api/tennis/event/123")
        assert calls == []
        assert provider.request_count == 0

        provider_clock(10)
        getattr(provider, method)("/api/tennis/event/123")
        assert calls == ["reserve", "http"]
        assert provider.request_count == 1
    finally:
        provider.client.close()


def test_settlement_uses_only_requested_days(match_factory):
    provider = RapidTennisClient.__new__(RapidTennisClient)
    days = []
    def matches(tour, day, historical):
        days.append(day)
        assert historical
        return [match_factory(str(day), "A", "B", "A", day=day.day)]
    provider.matches_for_day = matches
    results = provider.historical_period("atp", date(2025, 1, 2), date(2025, 1, 4))
    assert len(results) == 3
    assert days == [date(2025, 1, d) for d in (2, 3, 4)]
