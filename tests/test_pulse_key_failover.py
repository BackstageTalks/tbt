"""Offline checks: one PulseScore key per bookmaker, one shared backup for outages."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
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


NOW = datetime(2026, 12, 19, 5, tzinfo=timezone.utc)
KEYS = {"PULSE_K": "nike", "PULSE": "tip", "PULSE_BT": "for", "PULSE_M": "spare"}


def run(state, get, now=NOW, keys=KEYS, **extra):
    return sk.collect(state, now, get, pause=lambda _: None, keys=keys, **extra)


def month(state, alias):
    return sum(state.data["usage"][alias]["months"].values())


def test_each_bookmaker_reads_with_its_own_key():
    assert sk.configured_keys({"PULSE_BT": " two ", "PULSE_K": "two", "PULSE_M": "m"}) == {"PULSE_K": "two", "PULSE_M": "m"}
    calls = []

    def get(book, page, key):
        calls.append((book, key))
        return {"events": []}

    result = run(Store(), get)
    assert calls == [("nike-sk", "nike"), ("tipsport", "tip"), ("fortuna-sk", "for")]
    assert result["status"] == "ok" and result["key_switches"] == []
    result = run(Store(), get, keys={"PULSE": "tip", "PULSE_M": "spare"})
    assert result["books"]["nike-sk"]["status"] == "no_key" and result["calls"] == 1
    with pytest.raises(ValueError, match="credential"):
        run(Store(), get, keys={"PULSE_M": "spare"})


def test_backup_only_in_an_outage_and_only_for_that_bookmaker():
    for error in (lambda: URLError("offline"), lambda: HTTPError("", 503, "", {}, None), lambda: HTTPError("", 401, "", {}, None)):
        calls = []

        def get(book, page, key):
            calls.append((book, key))
            if key == "tip":
                raise error()
            return {"events": []}

        state = Store()
        result = run(state, get)
        assert calls == [("nike-sk", "nike"), ("tipsport", "tip"), ("tipsport", "spare"), ("fortuna-sk", "for")]
        assert result["status"] == "ok" and [row["to"] for row in result["key_switches"]] == ["PULSE_M"]
        assert (month(state, "PULSE"), month(state, "PULSE_M"), result["used_this_month"]) == (1, 1, 1)


def test_a_used_up_limit_never_takes_the_backup():
    calls = []

    def get(book, page, key):
        calls.append(key)
        raise HTTPError("", 429, "", {}, BytesIO(b"monthly quota exceeded"))

    state = Store()
    before = state.data["offer"].copy()
    result = run(state, get)
    assert calls == ["nike", "tip", "for"] and result["status"] == "unavailable"
    assert state.data["offer"] == before and not state.archived


def test_total_outage_keeps_the_last_offer_and_the_backup_limit():
    def get(book, page, key):
        raise URLError("offline")

    state = Store()
    result = run(state, get)
    assert result["status"] == "unavailable" and result["calls"] == 6 and month(state, "PULSE_M") == 3
    state.data["usage"]["PULSE_M"] = {"months": {"2026-12": sk.BACKUP_MONTH}, "days": {}}
    assert run(state, get)["calls"] == 3
    assert month(state, "PULSE_M") == sk.BACKUP_MONTH


def test_page_failure_midway_continues_on_the_backup():
    calls = []

    def get(book, page, key):
        calls.append((book, page, key))
        if key == "tip" and page == 2:
            raise URLError("offline")
        return {"events": [], "hasNextPage": book == "tipsport" and page < 3}

    result = run(Store(), get)
    assert [row for row in calls if row[0] == "tipsport"] == [
        ("tipsport", 1, "tip"), ("tipsport", 2, "tip"), ("tipsport", 2, "spare"), ("tipsport", 3, "spare")]
    assert result["books"]["tipsport"]["status"] == "ok"


def test_daily_cap_and_crash_per_key():
    def get(*args):
        return {"events": [], "hasNextPage": True}

    state = Store()
    assert [run(state, get)["calls"] for _ in range(4)] == [15, 15, 15, 0]
    assert {alias: month(state, alias) for alias in KEYS} == {"PULSE_K": 15, "PULSE": 15, "PULSE_BT": 15, "PULSE_M": 0}

    def crash(*args):
        raise RuntimeError("interrupted")

    state = Store()
    with pytest.raises(RuntimeError):
        run(state, crash)
    assert month(state, "PULSE_K") == 5  # the reservation stays charged


def test_shared_count_from_before_is_charged_to_every_key():
    state = Store(months={"2026-12": 37}, daily_calls={"2026-12-19": 13})
    result = run(state, lambda *args: {"events": [], "hasNextPage": True})
    assert result["calls"] == 6 and "months" not in state.data and "daily_calls" not in state.data
    assert {month(state, alias) for alias in sk.KEYS.values()} == {39} and month(state, "PULSE_M") == 0


def test_local_midnight_month_change_and_rollover():
    state = Store()
    for instant in ("2026-12-31T22:59", "2026-12-31T23:00", "2027-01-01T00:01"):
        run(state, lambda *args: {"events": []}, now=datetime.fromisoformat(instant + "+00:00"))
    assert state.data["usage"]["PULSE"] == {"months": {"2027-01": 1}, "days": {"2027-01-01": 2}}

    start = NOW.replace(hour=22, minute=59)
    times = iter([start] + [start + timedelta(minutes=1)] * 9)
    result = run(Store(), lambda *args: {"events": []}, now=start, clock=lambda: next(times))
    assert result["calls"] == 1 and result["books"]["tipsport"]["status"] == "period_changed"


def test_a_normal_month_fits_the_plan():
    """Three full scans a day, every day, stay within 500 calls per key."""
    state, now = Store(), datetime(2027, 1, 1, 4, tzinfo=timezone.utc)
    for day in range(31):
        for hours in (0, 6, 12):
            run(state, lambda *args: {"events": [], "hasNextPage": True}, now=now + timedelta(days=day, hours=hours))
    assert month(state, "PULSE") == 465


def test_workflow_entry_point_offline(monkeypatch, capsys):
    import tennis_state

    monkeypatch.setattr(sk.time, "sleep", lambda _: None)
    state = Store()
    monkeypatch.setattr(tennis_state, "State", lambda name: state)
    monkeypatch.setattr(sk, "fetch", lambda *args: {"events": [], "hasNextPage": True})
    for key, value in KEYS.items():
        monkeypatch.setenv(key, value)
    for name in ("RUNNER_TEMP", "GITHUB_STEP_SUMMARY"):
        monkeypatch.delenv(name, raising=False)

    class Fixed(datetime):
        @classmethod
        def now(cls, tz):
            return NOW

    monkeypatch.setattr(sk, "datetime", Fixed)
    for expected in [15, 15, 15, 0]:
        sk.main()
        assert sk.json.loads(capsys.readouterr().out)["calls"] == expected
