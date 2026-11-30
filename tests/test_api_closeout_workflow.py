"""Replay the real guard step with fake clocks/network, never a paid API call."""

from datetime import datetime as real_datetime, timezone
from io import BytesIO
import json
from pathlib import Path
from urllib.request import Request

import pytest

from scripts.api_hourly_evening import (
    early_collection_mode,
    external_clock_gapfill_decision,
    provider_launch_deadline,
)


def at(time, day="2026-11-30"):
    return real_datetime.fromisoformat(f"{day}T{time}+00:00")


def test_external_clock_gives_reset_its_own_deduplicated_slot():
    def finished(time):
        return {"event": "workflow_dispatch", "status": "completed", "conclusion": "success",
                "created_at": at(time).isoformat()}

    assert external_clock_gapfill_decision(at("17:09"), [])[0] is False
    assert external_clock_gapfill_decision(at("17:10"), [finished("16:35")])[0] is True
    assert external_clock_gapfill_decision(at("17:20"), [finished("17:11")])[1] == (
        "already_dispatched_this_slot"
    )
    assert external_clock_gapfill_decision(at("17:30"), [])[0] is False
    assert provider_launch_deadline(at("17:10")) == at("17:30")
    assert provider_launch_deadline(at("16:35")) == at("16:52")


def test_adaptive_collection_starts_at_15_local_instead_of_second_450_call_slot():
    assert early_collection_mode(14, final_topup=False, new_day_start=False) == "extras"
    assert early_collection_mode(16, final_topup=False, new_day_start=False) == "statistics"
    assert early_collection_mode(14, final_topup=True, new_day_start=False) == "statistics"
    assert early_collection_mode(14, final_topup=False, new_day_start=True) == "statistics"


def run_guard(monkeypatch, *, created, current, spent, busy=False):
    import datetime
    import urllib.request

    clock = [current]

    class Time(real_datetime):
        @classmethod
        def now(cls, tz=None):
            assert tz == timezone.utc
            return clock[0]

    monkeypatch.setattr(datetime, "datetime", Time)
    from scripts import api_writer_wait
    monkeypatch.setattr(api_writer_wait, "datetime", Time)
    if busy:
        from datetime import timedelta
        real_wait = api_writer_wait.wait_for_writer

        def step(seconds):
            clock[0] += timedelta(seconds=seconds)

        def no_sleep(*args, **kwargs):
            return real_wait(*args, pause=step, **kwargs)

        monkeypatch.setattr(api_writer_wait, "wait_for_writer", no_sleep)
    for key, value in {
        "GITHUB_REPOSITORY": "example/tbt", "GITHUB_RUN_ID": "123", "GH_TOKEN": "fake",
        "CDB_READ_TOKEN": "fake", "WORKER_TOKEN": "fake", "BUDGET_URL": "https://test.invalid/status",
        "DRY_RUN": "false", "TICK_500_SMOKE": "false", "ONEOFF_5000": "false",
    }.items():
        monkeypatch.setenv(key, value)

    requests = []

    def fake_urlopen(req: Request, **_):
        assert isinstance(req, Request)
        url = req.full_url
        requests.append((url, json.loads(req.data) if req.data else None))
        if url.endswith("/runs/123"):
            data = {"id": 123, "created_at": created.isoformat()}
        elif url == "https://test.invalid/status":
            next_day = at("17:09") if current < at("17:09") else at("17:09", "2026-12-01")
            data = {"ok": True, "budget": {
                "global_spent": spent, "global_limit": 14500, "global_remaining": 14500 - spent,
                "provider_plan_limit": 15000, "reserved_provider_headroom": 500,
                "schema": 2, "window": "provider_day_17_09_utc", "next_reset_utc": next_day.isoformat(), "remaining": {"history": 14500 - spent},
            }}
        elif "/actions/runs?" in url:
            runs = [{"path": ".github/workflows/data.yml", "id": 456}] if busy else []
            data = {"total_count": len(runs), "workflow_runs": runs}
        elif url.endswith("/dispatches"):
            data = {}
            response = BytesIO()
            response.status = 204
            return response
        elif url.endswith("/git/ref/heads/main"):
            data = {"ref": "refs/heads/main", "object": {"type": "commit"}}
        elif url.endswith("/git/ref/tags/blinq-cdb-global-writer"):
            from urllib.error import HTTPError
            raise HTTPError(url, 404, "not found", None, None)
        else:
            raise AssertionError(url)
        return BytesIO(json.dumps(data).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    source = (Path(__file__).resolve().parents[1] /
              ".github/workflows/data-hourly-quota-gapfill.yml").read_text()
    inline = source.split("          python - <<'PY'\n", 1)[1].split("\n          PY", 1)[0]
    from textwrap import dedent
    try:
        exec(compile(dedent(inline), "data-hourly-quota-gapfill.yml", "exec"), {})
    except SystemExit as stop:
        assert stop.code in (None, 0), stop.code
    return requests


def test_real_guard_never_checks_new_ledger_or_dispatches_after_queue_rollover(monkeypatch):
    seen = run_guard(monkeypatch, created=at("16:35:12"), current=at("17:10:22"), spent=2)
    assert seen == [("https://api.github.com/repos/example/tbt/actions/runs/123", None)]


def test_real_guard_expires_a_busy_writer_before_the_next_day(monkeypatch, capsys):
    seen = run_guard(
        monkeypatch, created=at("16:35:12"), current=at("16:51:45"), spent=8700, busy=True,
    )
    assert not any(url.endswith("/dispatches") for url, _ in seen)
    assert sum(url == "https://test.invalid/status" for url, _ in seen) == 1
    assert "Original provider-day launch window expired waiting for CDB" in capsys.readouterr().out


@pytest.mark.parametrize("created,current,spent,mode,cap,cutoff", [
    ("12:01", "12:02", 4500, "extras", "450", "2026-11-30T17:07:00+00:00"),
    ("14:01", "14:02", 4600, "statistics", "5000", "2026-11-30T17:07:00+00:00"),
    ("14:01", "14:02", 13250, "statistics", "250", "2026-11-30T17:07:00+00:00"),
    ("17:11", "17:12", 2, "statistics", "2998", "2026-12-01T17:07:00+00:00"),
])
def test_real_guard_dispatches_only_with_staged_limits(monkeypatch, created, current, spent, mode, cap, cutoff):
    seen = run_guard(monkeypatch, created=at(created), current=at(current), spent=spent)
    launches = [body for url, body in seen if url.endswith("/dispatches")]
    assert len(launches) == 1
    assert launches[0]["ref"] == "main"
    inputs = launches[0]["inputs"]
    assert inputs["mode"] == mode
    assert inputs["max_requests"] == cap
    assert inputs["autofill_stop_at_utc"] == cutoff
    assert inputs["promote"] == "false"
