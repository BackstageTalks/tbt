"""Offline replay of the ITF boundary through the authenticated route and client."""
from datetime import datetime, timezone
import json
from types import SimpleNamespace

import httpx
import pytest

from tbt.providers import shared_budget as budget


def test_itf_stop_keeps_other_capacity(monkeypatch):
    import function_app
    night = datetime(2026, 12, 21, 0, 5, tzinfo=timezone.utc)
    evening = night.replace(hour=21)
    ledger = None
    for requests in (2900, 3000, 3000):
        ledger, _ = budget.calculate(ledger, "itf", requests, now=night, staged=True)
    for count in (3000, 1200):
        ledger, _ = budget.calculate(ledger, "refresh", count, now=evening)
    ledger, status = budget.calculate(ledger, "history", 50, now=evening, staged=True)
    ledger, status = budget.calculate(ledger, "itf", 100, now=evening, staged=True)
    assert (status["itf_spent"], status["global_remaining"]) == (9000, 1250)
    calls = []

    def reserve(purpose, count, *, paced, staged):
        calls.append((purpose, count, paced, staged))
        return budget.calculate(ledger, purpose, count, now=evening, staged=staged)[1]

    def handler(request):
        req = SimpleNamespace(method="POST", headers={"X-Blinq-Worker-Token": "mock-worker-token"},
                              get_json=lambda: json.loads(request.content))
        out = function_app.internal_api_budget_reserve(req)
        assert out.status_code == 429
        assert json.loads(out.get_body()) == {
            "error": "api_budget_exhausted", "reason": "itf_daily_limit",
            "global_remaining": 1250, "purpose_remaining": 1250,
            "itf_remaining": 0, "observed_at_utc": evening.isoformat(),
        }
        return httpx.Response(429, content=out.get_body())

    monkeypatch.setattr(function_app, "reserve_shared_api_budget", reserve)
    monkeypatch.setenv("BLINQ_LIVE_WORKER_TOKEN", "mock-worker-token")
    run_client(monkeypatch, handler, budget.ItfDailyExhausted)
    assert calls == [("itf", 1, True, True)]
    for purpose in ("history", "refresh"):
        assert budget.calculate(ledger, purpose, now=evening, staged=True)[1]["global_remaining"] == 1249


def run_client(monkeypatch, handler, expected, itf=True):
    monkeypatch.setenv("BLINQ_CDB_FILL_AUTO", "1")
    client = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(httpx, "Client", lambda **kw: client)
    reserve = budget.HttpReservation("https://example.test/api/v1/internal/api-budget/reserve", "dummy", "history")
    token = budget.ITF_CANDIDATE.set(itf)
    try:
        with pytest.raises(expected) as caught:
            reserve()
        assert type(caught.value) is expected
        assert reserve.reservations == 0
        assert "private" not in str(caught.value)
    finally:
        budget.ITF_CANDIDATE.reset(token)
        reserve.close()


@pytest.mark.parametrize("itf,body", [
    (True, {"error": "api_budget_exhausted"}),
    (True, {"error": "api_budget_exhausted", "reason": "private"}),
    (False, {"error": "api_budget_exhausted", "reason": "itf_daily_limit"}),
    (True, {"error": "other", "reason": "itf_daily_limit"}),
    (True, []),
])
def test_unconfirmed_denial_still_stops(monkeypatch, itf, body):
    run_client(monkeypatch, lambda req: httpx.Response(429, json=body), budget.SharedBudgetExhausted, itf)


@pytest.mark.parametrize("remaining", [0, 1199])
def test_only_isolated_itf_denial_is_recoverable(remaining):
    night = datetime(2026, 12, 21, 0, 5, tzinfo=timezone.utc)
    evening = night.replace(hour=21)
    ledger = None
    for requests in (3000, 3000, 3000):
        ledger, _ = budget.calculate(ledger, "itf", requests, now=night, staged=True)
    for count in (3000, 2500 - remaining):
        ledger, state = budget.calculate(ledger, "refresh", count, now=evening)
    assert state["global_remaining"] == remaining
    with pytest.raises(budget.SharedBudgetExhausted) as exc:
        budget.calculate(ledger, "itf", 1, now=evening, staged=True)
    assert type(exc.value) is (budget.ItfDailyExhausted if remaining else budget.SharedBudgetExhausted)


def test_evening_regular_reservation_after_daytime_stop():
    before = datetime(2026, 12, 21, 20, 59, tzinfo=timezone.utc)
    ledger = None
    for n in (3000, 3000, 3000, 2500):
        ledger, _ = budget.calculate(ledger, "refresh", n, now=before)
    with pytest.raises(budget.SharedBudgetExhausted) as exc:
        budget.calculate(ledger, "history", 1, now=before, staged=True)
    assert exc.value.denial["reason"] == "daytime_limit"
    _, state = budget.calculate(ledger, "history", 1, now=before.replace(hour=21, minute=0), staged=True)
    assert state["global_remaining"] == 2999


def test_pace_retry_then_unknown_stops(monkeypatch):
    waits = []
    monkeypatch.setattr(budget.time, "sleep", waits.append)
    replies = iter([httpx.Response(429, json={"error": "api_rate_busy"}, headers={"Retry-After": "0.12"}),
                    httpx.Response(429, json={"error": "unknown"})])
    run_client(monkeypatch, lambda req: next(replies), budget.SharedBudgetExhausted)
    assert waits == [0.12]
