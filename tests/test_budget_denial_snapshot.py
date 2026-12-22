"""Read the same atomic reservation inputs for diagnostics, without provider calls."""
from datetime import datetime, timezone
from types import SimpleNamespace
import json

import httpx
import pytest

from tbt.providers import shared_budget as budget


@pytest.mark.parametrize("remaining,reason", [(1199, "itf_daily_limit"), (0, "global_limit")])
def test_authenticated_denial_readback(monkeypatch, remaining, reason):
    import function_app
    night = datetime(2026, 12, 21, 0, 5, tzinfo=timezone.utc)
    evening = night.replace(hour=21)
    ledger = None
    for _ in range(3):
        ledger, _ = budget.calculate(ledger, "itf", 3000, now=night, staged=True)
    for count in (3000, 2500 - remaining):
        ledger, _ = budget.calculate(ledger, "refresh", count, now=evening)
    monkeypatch.setenv("BLINQ_LIVE_WORKER_TOKEN", "mock-worker-token")
    monkeypatch.setenv("BLINQ_CDB_FILL_AUTO", "1")
    monkeypatch.setattr(function_app, "reserve_shared_api_budget",
                        lambda p, n, **kw: budget.calculate(ledger, p, n, now=evening, staged=kw["staged"])[1])

    def handler(request):
        req = SimpleNamespace(method="POST", headers={"X-Blinq-Worker-Token": "mock-worker-token"},
                              get_json=lambda: json.loads(request.content))
        out = function_app.internal_api_budget_reserve(req)
        return httpx.Response(out.status_code, content=out.get_body())

    http = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(httpx, "Client", lambda **kw: http)
    client = budget.HttpReservation("https://example.test/api/v1/internal/api-budget/reserve", "dummy", "itf")
    try:
        with pytest.raises(budget.SharedBudgetExhausted) as exc:
            client()
        assert type(exc.value) is (budget.ItfDailyExhausted if remaining else budget.SharedBudgetExhausted)
        assert exc.value.denial == dict(reason=reason, global_remaining=remaining,
                                        purpose_remaining=remaining, itf_remaining=0,
                                        observed_at_utc=evening.isoformat())
        assert not client.reservations and client.last_budget is None
    finally:
        client.close()


def test_rollover_has_time_but_no_fabricated_balance():
    at = datetime(2026, 12, 21, 22, 8, tzinfo=timezone.utc)
    with pytest.raises(budget.SharedBudgetExhausted) as exc:
        budget.calculate(None, "history", now=at, staged=True)
    assert exc.value.denial == dict(reason="rollover", observed_at_utc=at.isoformat(),
                                    global_remaining=None, purpose_remaining=None, itf_remaining=None)


@pytest.mark.parametrize("overrides", [dict(reason="secret"), dict(global_remaining=True),
                                       dict(global_remaining=0), dict(itf_remaining=4),
                                       dict(itf_remaining=-1), dict(observed_at_utc="secret")])
def test_unknown_diagnostics_are_redacted(overrides):
    data = dict(reason="itf_daily_limit", error="api_budget_exhausted", global_remaining=1199,
                itf_remaining=0, purpose_remaining=1199, observed_at_utc="2026-12-21T21:05:00+00:00")
    detail = budget._read_denial({**data, **overrides})
    assert detail["reason"] == "unknown" and detail["global_remaining"] is None
    assert "secret" not in repr(detail)
