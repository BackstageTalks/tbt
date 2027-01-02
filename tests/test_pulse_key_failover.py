"""Offline checks: one paid PulseScore key, one call a minute per bookmaker, one retry."""
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError, URLError

import pytest

import pulse_sk_offer as sk


class Store:
    def __init__(self, **data):
        self.data = {"offer": {"captured_at": "2026-12-19T04:00:00+00:00", "events": []}, **data}
        self.archived = []

    def save(self):
        pass

    def archive(self, name, data):
        self.archived.append(name)


NOW = datetime(2026, 12, 23, 5, tzinfo=timezone.utc)


def run(state, get, now=NOW, pause=lambda _: None, **extra):
    return sk.collect(state, now, get, pause=pause, key="paid", **extra)


def month(state):
    return state.data["usage"][sk.KEY]


def test_one_key_reads_pages_in_rounds_with_a_minute_between_calls_to_a_book(monkeypatch):
    clock, calls = [1000.0], []
    monkeypatch.setattr(sk.time, "monotonic", lambda: clock[0])

    def pause(seconds):
        clock[0] += seconds

    def get(book, page, key):
        calls.append((clock[0], book, page, key))
        clock[0] += 1
        return {"events": [], "hasNextPage": page < {"nike-sk": 3, "tipsport": 3, "fortuna-sk": 1}[book]}

    result = run(Store(), get, pause=pause)
    assert [row[1:3] for row in calls] == [("nike-sk", 1), ("tipsport", 1), ("fortuna-sk", 1),
                                           ("nike-sk", 2), ("tipsport", 2), ("nike-sk", 3), ("tipsport", 3)]
    assert {row[3] for row in calls} == {"paid"} and result["status"] == "ok" and result["calls"] == 7
    for book in sk.READ:
        times = [row[0] for row in calls if row[1] == book]
        assert all(later - earlier >= 60 for earlier, later in zip(times, times[1:]))
    assert clock[0] - 1000 < 130


def test_a_key_is_required():
    with pytest.raises(ValueError, match="PULSE_PRO"):
        sk.collect(Store(), NOW, lambda *args: None, key=" ")


def test_minute_limit_and_outage_get_one_retry_a_refused_key_none():
    for error, tries, status in ((lambda: HTTPError("", 429, "", {}, None), 2, "ok"), (lambda: URLError("offline"), 2, "ok"),
                                 (lambda: HTTPError("", 401, "", {}, None), 1, "HTTP_401"),
                                 (lambda: HTTPError("", 403, "", {}, None), 1, "HTTP_403")):
        calls, waits = [], []

        def get(book, page, key):
            calls.append(book)
            if book == "tipsport" and calls.count(book) == 1:
                raise error()
            return {"events": []}

        result = run(Store(), get, pause=waits.append)
        assert calls.count("tipsport") == tries and result["books"]["tipsport"]["status"] == status
        assert (len(waits), all(wait > 60 for wait in waits)) == (tries - 1, True)
        assert result["books"]["nike-sk"]["status"] == result["books"]["fortuna-sk"]["status"] == "ok"


def test_total_outage_keeps_the_last_offer():
    def get(*args):
        raise URLError("offline")

    state = Store()
    before = state.data["offer"].copy()
    result = run(state, get)
    assert (result["status"], result["calls"]) == ("unavailable", 6)
    assert state.data["offer"] == before and not state.archived


def test_month_stop_crash_and_the_former_free_counts():
    def get(*args):
        return {"events": [], "hasNextPage": True}

    state = Store(usage={"PULSE_K": {"2026-12": 42}, "PULSE_M": {"2026-12": 19}}, months={"2026-12": 37})
    assert run(state, get)["calls"] == 15 and month(state) == {"2026-12": 15}
    assert set(state.data["usage"]) == {sk.KEY} and "months" not in state.data
    state.data["usage"] = {sk.KEY: {"2026-12": sk.MONTH_PLAN - 4}}
    assert run(state, get)["calls"] == 4 and run(state, get)["status"] == "plan_reserved"
    assert run(state, get, now=NOW + timedelta(days=9))["calls"] == 15

    def crash(*args):
        raise RuntimeError("interrupted")

    state = Store()
    with pytest.raises(RuntimeError):
        run(state, crash)
    assert month(state) == {"2026-12": 30}


def test_month_change_stops_a_running_scan():
    start = NOW.replace(day=31, hour=23, minute=59)
    times = iter([start] + [start + timedelta(minutes=1)] * 9)
    result = run(Store(), lambda *args: {"events": []}, now=start, clock=lambda: next(times))
    assert result["calls"] == 1 and result["books"]["tipsport"]["status"] == "period_changed"


def test_workflow_entry_point_offline(monkeypatch, capsys):
    import tennis_state

    monkeypatch.setattr(sk.time, "sleep", lambda _: None)
    state = Store()
    monkeypatch.setattr(tennis_state, "State", lambda name: state)
    monkeypatch.setattr(sk, "fetch", lambda *args: {"events": [], "hasNextPage": True})
    for name in ("RUNNER_TEMP", "GITHUB_STEP_SUMMARY", sk.KEY):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(SystemExit, match="PULSE_PRO"):
        sk.main()
    monkeypatch.setenv(sk.KEY, "paid")
    sk.main()
    assert sk.json.loads(capsys.readouterr().out)["calls"] == 15
    monkeypatch.setenv("PULSE_TENNIS_BOOK", "first")
    sk.main()
    assert sk.json.loads(capsys.readouterr().out)["calls"] == 3


def test_first_page_read_keeps_fresh_rows_of_unseen_matches():
    def row(name, book="nike-sk"):
        return {"book": book, "event_id": name, "captured_at": (NOW - timedelta(hours=2)).isoformat(),
                "scheduled_at": (NOW + timedelta(hours=9)).isoformat()}

    def get(book, page, key):
        assert page == 1
        return {"events": [{"eventId": "seen"}] if book == "nike-sk" else [], "hasNextPage": True}

    def store():
        return Store(offer={"captured_at": (NOW - timedelta(hours=2)).isoformat(), "events": [row("seen"), row("later")]})

    state = store()
    assert run(state, get, pages_cap=1)["calls"] == 3 and month(state) == {"2026-12": 3}
    assert [item["event_id"] for item in state.data["offer"]["events"]] == ["later"]
    # The bookmaker has no other page: the missing match was withdrawn.
    state = store()
    run(state, lambda *args: {**get(*args), "hasNextPage": False}, pages_cap=1)
    assert state.data["offer"]["events"] == []


def test_daytime_read_leaves_the_remaining_mornings_untouched():
    def get(*args):
        return {"events": [], "hasNextPage": True}

    limit = sk.MONTH_PLAN - 8 * sk.MORNING  # NOW is 23 December: eight mornings remain
    state = Store(usage={sk.KEY: {"2026-12": limit - 3}})
    assert run(state, get, pages_cap=1)["calls"] == 3
    assert run(state, get, pages_cap=1) == {"status": "morning_reserved", "used_this_month": limit, "calls": 0}
    assert run(state, get)["calls"] == 15  # the morning read itself is not held back

    def refused(book, page, key):  # retries cannot eat the reserve either
        raise HTTPError("", 429, "", {}, None)

    state = Store(usage={sk.KEY: {"2026-12": limit - 4}})
    assert run(state, refused, pages_cap=1)["calls"] == 4 and month(state) == {"2026-12": limit}


def test_a_used_up_month_is_a_failed_run_and_a_skipped_daytime_read_a_warning(monkeypatch, capsys):
    import tennis_state

    used = {}
    monkeypatch.setattr(tennis_state, "State", lambda name: Store(usage={sk.KEY: used}))
    for name in ("RUNNER_TEMP", "GITHUB_STEP_SUMMARY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(sk.KEY, "paid")
    used[datetime.now(timezone.utc).strftime("%Y-%m")] = sk.MONTH_PLAN
    with pytest.raises(SystemExit, match="calls of this month are used"):
        sk.main()
    monkeypatch.setattr(sk, "collect", lambda *a, **k: {"status": "morning_reserved", "used_this_month": 1, "calls": 0})
    sk.main()
    assert "::warning::" in capsys.readouterr().out


def test_one_bookmaker_read_costs_one_call_and_keeps_the_others():
    old = {"book": "nike-sk", "event_id": "n", "captured_at": (NOW - timedelta(hours=2)).isoformat(),
           "scheduled_at": (NOW + timedelta(hours=9)).isoformat()}
    state = Store(offer={"captured_at": old["captured_at"], "events": [old], "coverage": {"nike-sk": "ok", "tipsport": "ok"}})
    asked = []

    def get(book, page, key):
        asked.append((book, page))
        return {"events": [], "hasNextPage": True}

    assert run(state, get, pages_cap=1, books=("tipsport",))["calls"] == 1
    assert asked == [("tipsport", 1)]
    assert state.data["offer"]["events"] == [old]
    assert state.data["offer"]["coverage"] == {"nike-sk": "ok", "tipsport": "page_cap"}


def test_hourly_read_on_the_old_key_stays_one_page(monkeypatch, capsys):
    import tennis_state
    monkeypatch.setattr(tennis_state, "State", lambda name: Store())
    monkeypatch.setattr(sk, "fetch", lambda *args: {"events": [], "hasNextPage": True})
    monkeypatch.setattr(sk, "MORNING", 0)
    for name in ("RUNNER_TEMP", "GITHUB_STEP_SUMMARY", "BLINQ_PULSE_FREE_KEYS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(sk.KEY, "paid")
    monkeypatch.setenv("PULSE_TENNIS_BOOK", "hourly")
    sk.main()
    assert sk.json.loads(capsys.readouterr().out)["calls"] == 3


def test_price_collection_has_no_second_scheduler():
    from pathlib import Path
    text = (Path(__file__).resolve().parents[1] / ".github/workflows/pulse-sk-offer.yml").read_text(encoding="utf-8")
    assert "schedule:" not in text  # AGENTS.md: the external cron is the sole production scheduler
