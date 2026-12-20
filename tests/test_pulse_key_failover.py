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
    assert len(calls) == result["calls"] == state.data["months"]["2026-12"] == sk.RUN_CAP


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
