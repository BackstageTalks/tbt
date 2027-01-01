import json
from types import SimpleNamespace
from unittest.mock import patch

from tbt.providers.quota_sample import record_history_header


def test_history_boundary_and_missing_observation(monkeypatch, capsys):
    monkeypatch.setenv("BLINQ_SHARED_API_BUDGET_PURPOSE", "history")
    client = SimpleNamespace(headers={"secret": "never-log"})
    for n, left in [(1, 2200), (1828, 510), (1829, None), (1830, 335)]:
        client.request_count, client.rate_limit_remaining = n, left
        record_history_header(client, 500)
        assert (client.request_count, client.rate_limit_remaining) == (n, left)
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 2 and "never-log" not in str(lines)
    last = json.loads(lines[-1].split(" ", 1)[1])
    assert last == dict(first_call=1, first_remaining=2200, previous_call=1828,
                        previous_remaining=510, call=1830, remaining=335, reserve=500,
                        shortfall=165, header_drop_minus_client_attempts=36)


def test_other_lanes_silent_and_logging_failure_nonfatal(monkeypatch, capsys):
    client = SimpleNamespace(request_count=1, rate_limit_remaining=500)
    monkeypatch.setenv("BLINQ_SHARED_API_BUDGET_PURPOSE", "morning")
    record_history_header(client, 500)
    assert not capsys.readouterr().out
    monkeypatch.setenv("BLINQ_SHARED_API_BUDGET_PURPOSE", "history")
    with patch("builtins.print", side_effect=BrokenPipeError):
        record_history_header(client, 500)
    assert client.rate_limit_remaining == 500


def test_first_header_already_low(monkeypatch, capsys):
    monkeypatch.setenv("BLINQ_SHARED_API_BUDGET_PURPOSE", "history")
    record_history_header(SimpleNamespace(request_count=1, rate_limit_remaining=335), 500)
    data = json.loads(capsys.readouterr().out.split(" ", 1)[1])
    assert data["previous_remaining"] is None
    assert data["shortfall"] == 165
    assert data["header_drop_minus_client_attempts"] == 0
