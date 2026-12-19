"""Offline checks for PulseScore credential failover."""
from datetime import datetime, timezone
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
            assert set(calls) == {"one"}
        else:
            assert calls[:3] == ["one", "two", "three"]
