"""Offline checks for PulseScore credential failover."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
from urllib.error import HTTPError, URLError

import pulse_sk_offer as sk


class Store:
    def __init__(self):
        self.data = {"offer": {"captured_at": "2026-12-19T04:00:00+00:00", "events": []}}
        self.archived = []

    def save(self):
        pass

    def archive(self, name, data):
        self.archived.append(name)


NOW = datetime(2026, 12, 19, 5, tzinfo=timezone.utc)
KEYS = {"PULSE": "one", "PULSE_BT": "two", "PULSE_K": "three"}


def test_missing_and_duplicate_keys_are_skipped():
    assert sk.configured_keys({"PULSE_BT": " two ", "PULSE_K": "two"}) == {"PULSE_BT": "two"}


def test_failure_then_explicit_monthly_limit_advances_within_existing_cap():
    calls = []

    def get(book, page, key):
        calls.append((book, page, key))
        if key == "one":
            raise URLError("offline")
        if key == "two":
            raise HTTPError("", 429, "", {}, BytesIO(b'{"error":"Monthly quota exceeded"}'))
        return {"events": [], "hasNextPage": True}

    state = Store()
    result = sk.collect(state, NOW, get, pause=lambda _: None, keys=KEYS)
    assert calls[:3] == [("nike-sk", 1, key) for key in ("one", "two", "three")]
    assert all(key == "three" for _, _, key in calls[3:])
    assert [row["to"] for row in result["key_switches"]] == ["PULSE_BT", "PULSE_K"]
    assert len(calls) == result["calls"] == state.data["months"]["2026-12"] == 22


def test_short_rate_limit_does_not_rotate_and_outage_keeps_last_snapshot():
    for error in (
        lambda: HTTPError("", 429, "", {"Retry-After": "60"}, BytesIO(b"monthly quota exceeded")),
        lambda: HTTPError("", 429, "", {}, BytesIO(b"rate limit")),
        lambda: HTTPError("", 503, "", {}, None),
    ):
        calls = []

        def get(book, page, key):
            calls.append(key)
            raise error()

        state = Store()
        before = state.data["offer"].copy()
        result = sk.collect(state, NOW, get, pause=lambda _: None, keys=KEYS)
        assert result["status"] == "unavailable"
        assert state.data["offer"] == before and not state.archived
        if result["books"]["nike-sk"]["status"] == "HTTP_429":
            assert calls == ["one"] and result["calls"] == state.data["months"]["2026-12"] == 1
            assert result["books"]["tipsport"]["status"] == "skipped_rate_limit"
        else:
            assert calls[:3] == ["one", "two", "three"]


def test_partial_capture_keeps_unseen_book_timestamp_and_only_archives_new_pages():
    before = NOW - timedelta(hours=2)
    state = Store()
    state.data["offer"] = {"captured_at": before.isoformat(), "events": [
        {"book": book, "event_id": book, "captured_at": before.isoformat(),
         "scheduled_at": (NOW + sk.MAX_AGE + timedelta(hours=1)).isoformat()}
        for book in ("nike-sk", "fortuna-sk")
    ]}
    calls = []

    def get(book, page, key):
        calls.append((book, page, key))
        if book == "tipsport":
            raise HTTPError("", 429, "", {"Retry-After": "60"}, None)
        return {"events": [], "hasNextPage": False}

    result = sk.collect(state, NOW, get, pause=lambda _: None, keys=KEYS)
    assert calls == [("nike-sk", 1, "one"), ("tipsport", 1, "one")]
    assert result["status"] == "partial" and result["successful_pages"] == 1
    saved = state.data["offer"]
    assert saved["coverage"]["fortuna-sk"] == "skipped_rate_limit" and state.archived
    assert [(row["book"], row["captured_at"]) for row in sk.load_offer(state, NOW)] == [
        ("fortuna-sk", before.isoformat())
    ]
    expires = before + sk.MAX_AGE
    assert sk.load_offer(state, expires)
    assert sk.load_offer(state, expires + timedelta(seconds=1)) == []


def test_rate_limit_on_last_alias_stops_all_books():
    state = Store()
    calls = []

    def get(book, page, key):
        calls.append((book, page, key))
        raise HTTPError("", 429, "", {}, BytesIO(b"monthly quota exceeded"))

    result = sk.collect(state, NOW, get, pause=lambda _: None, keys=KEYS)
    assert calls == [("nike-sk", 1, key) for key in KEYS.values()]
    assert result["status"] == "unavailable"
    assert result["books"]["tipsport"]["status"] == "skipped_rate_limit"



def test_rotation_local_midnight_and_month_change():
    state = Store()
    for instant, expected in [
        ("2026-12-19T22:59", "one"), ("2026-12-19T23:00", "two"),
        ("2026-12-20T05:00", "two"), ("2026-12-21T05:00", "one"),
        ("2026-12-31T22:59", "one"), ("2026-12-31T23:00", "two"),
        ("2027-01-01T00:01", "two"),
    ]:
        calls = []

        def get(book, page, key):
            calls.append(key)
            return {"events": []}

        sk.collect(state, datetime.fromisoformat(instant + "+00:00"), get, lambda _: None, KEYS)
        assert calls == [expected] * 4
    assert state.data["daily_calls"] == {"2027-01-01": 8}
    assert state.data["months"] == {"2026-12": 24, "2027-01": 4}


def test_shared_day_including_retries_and_crash():
    state = Store()

    def get(book, page, key):
        if key != "three":
            raise URLError("offline")
        return {"events": [], "hasNextPage": True}

    def run():
        return sk.collect(state, NOW, get, lambda _: None, KEYS)["calls"]

    assert [run(), run(), run()] == [22, 8, 0]
    assert state.data["months"] == {"2026-12": 30}
    state = Store()

    def crash(*args):
        raise RuntimeError("interrupted")

    try:
        sk.collect(state, NOW, crash, lambda _: None, KEYS)
    except RuntimeError:
        pass
    assert run() == 8
    assert state.data["months"] == {"2026-12": 30}


def test_legacy_and_last_monthly_attempt():
    state = Store()
    state.data.update(months={"2026-12": 499}, runs={"2026-12-29": 1})
    end = NOW.replace(day=31)

    def get(*args):
        return {"events": []}

    assert sk.collect(state, end, get, lambda _: None)["calls"] == 1
    assert sk.collect(state, end, get, lambda _: None)["calls"] == 0
    assert state.data["months"] == {"2026-12": 500}
    state = Store()
    state.data.update(months={"2026-12": 100}, runs={"2026-12-19": 1})
    assert sk.collect(state, NOW, get)["calls"] == 0
    assert sk.collect(state, NOW + timedelta(days=1), get, lambda _: None)["calls"] == 4
    assert state.data["months"] == {"2026-12": 104}


def test_mid_run_rollover_stops_before_retry():
    state = Store()
    start = NOW.replace(hour=22, minute=59)

    def get(*args):
        raise URLError("offline")

    times = iter([start] + [start + timedelta(minutes=1)] * 4)
    result = sk.collect(state, start, get, lambda _: None, KEYS, clock=lambda: next(times))
    assert result["calls"] == 1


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
    for expected in [20, 10, 0]:
        sk.main()
        assert sk.json.loads(capsys.readouterr().out)["calls"] == expected


def test_k_cannot_start_alone():
    import pytest

    with pytest.raises(ValueError, match="primary"):
        sk.collect(Store(), NOW, lambda *args: None, keys={"PULSE_K": "three"})
