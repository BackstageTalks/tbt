"""Offline checks of the weekly ranking collector: no provider call."""
from datetime import date

import pytest

import _bootstrap  # noqa: F401
import rank_weekly as rw
from matchstat_bulk_collect import Stop
from tennis_state import State, StateError

TODAY = date(2026, 12, 22)


class Store:
    def __init__(self):
        self.data, self.files, self.saves = {}, {}, 0

    def save(self):
        self.saves += 1

    def archive(self, name, obj):
        assert name not in self.files
        self.files[name] = obj


class Api:
    """1,200 players in pages of `cap`; the list of 21 December is not out yet."""
    def __init__(self, cap=500, newest=date(2026, 12, 14), limit=10_000):
        self.cap, self.newest, self.limit, self.calls = cap, newest, limit, []

    def get(self, kind, path, params):
        if len(self.calls) >= self.limit:
            raise Stop("all_keys_stopped")
        self.calls.append((path, params["date"], params["page"]))
        day = min(rw.parse_day(params["date"]), self.newest)
        first = (params["page"] - 1) * self.cap
        return [{"date": f"{day}T00:00:00.000Z", "position": n, "pts": 5000 - n,
                 "player": {"id": 10_000 + n, "name": f"Player {n}", "countryAcr": "SVK"}}
                for n in range(first + 1, min(first + self.cap, 1200) + 1)]


@pytest.mark.parametrize("cap", [500, 100, 400])
def test_a_list_is_complete_whatever_page_size_the_provider_allows(cap):
    listed, rows = rw.read_list(Api(cap), "atp", date(2026, 12, 14))
    assert listed == date(2026, 12, 14) and [row[3] for row in rows] == list(range(1, 1201))
    assert rows[0] == [10_001, "Player 1", "SVK", 1, 4999]


def test_newest_first_each_list_once_and_a_late_monday_is_asked_again():
    state, api = Store(), Api()
    report = rw.collect(state, api, TODAY, 80)
    assert api.calls[0][1] == "21.12.2026" and report["waiting"] == ["wta:2026-12-21", "atp:2026-12-21"]
    assert report["newest"] == {"atp": "2026-12-14", "wta": "2026-12-14"} and report["left"] == 2
    assert len(state.files) == 28 + 13 and not report["errors"]
    calls = Api(newest=TODAY)
    assert rw.collect(state, calls, TODAY, 80)["left"] == 0 and {day for _, day, _ in calls.calls} == {"21.12.2026"}
    assert len(state.files) == 28 + 13 + 2
    idle = Api()
    assert rw.collect(state, idle, date(2026, 12, 26), 80)["left"] == 0 and not idle.calls


def test_a_monday_without_a_new_list_is_final_after_four_days():
    state = Store()
    assert rw.collect(state, Api(), date(2026, 12, 25), 80)["left"] == 0
    assert state.data["checked"]["atp:2026-12-21"] == "2026-12-14" and "atp:2026-12-21" not in state.data["lists"]


def test_quota_stop_keeps_what_is_stored():
    state = Store()
    report = rw.collect(state, Api(newest=TODAY, limit=7), TODAY, 80)
    assert report["stop_reason"] == "all_keys_stopped" and len(state.files) == 2 and state.saves == 2


@pytest.mark.parametrize("change, message", [
    (lambda rows: rows[0].update(position=None), "rank or identity"),
    (lambda rows: rows[0]["player"].update(id=""), "rank or identity"),
    (lambda rows: rows[0].update(date="2026-12-07"), "mixes ranking dates"),
    (lambda rows: rows[0].update(date="soon"), "mixes ranking dates"),
])
def test_unclear_rows_are_refused(change, message):
    rows = Api().get("ranking", "/ranking/atp", {"date": "14.12.2026", "page": 1})
    change(rows)
    with pytest.raises(ValueError, match=message):
        rw.parse(rows)


def test_a_short_list_or_a_future_list_is_never_stored():
    class Short(Api):
        def get(self, *args):
            return super().get(*args)[:90]
    class Future(Api):
        def get(self, kind, path, params):
            return super().get(kind, path, {**params, "date": "28.12.2026"})
    state = Store()
    for api in (Short(), Future(newest=date(2027, 1, 4))):
        assert rw.collect(state, api, TODAY, 1)["errors"]
    assert not state.files and rw.read_list(Api(limit=9), "wta", date(2026, 12, 14))


def test_integer_is_strict():
    assert [rw.integer(v) for v in ("1,250", 7, 7.0, 7.5, True, None, "-3", "12a")] == [1250, 7, 7, None, None, None, None, None]


@pytest.mark.parametrize("broken", [None, {"error": "x"}, "text"])
def test_a_failed_later_page_never_ends_a_list(broken):
    class Broken(Api):
        def get(self, kind, path, params):
            rows = super().get(kind, path, params)
            return broken if params["page"] == 3 else rows
    state = Store()
    report = rw.collect(state, Broken(cap=500), TODAY, 1)
    assert list(report["errors"].values()) == ["unreadable ranking page"] and not state.files and report["left"] == 41 + 2


def test_an_interrupted_run_is_repeated_without_harm():
    """The file was written, its checkpoint was not: the real store accepts the identical file."""
    files = {}

    def github(method, path, body=None):
        if path == "":
            return 200, {"private": True}
        if method == "PUT" and (path not in files or body.get("sha") == files[path]["sha"]):
            import base64
            from tennis_state import blob_sha
            files[path] = {"sha": blob_sha(base64.b64decode(body["content"])), "content": body["content"], "encoding": "base64"}
            return 201, {}
        return (422, {}) if method == "PUT" else (200, files[path]) if path in files else (404, {})

    first = State("rank-weekly", api=github, sleep=lambda _: None)
    first.save = lambda: (_ for _ in ()).throw(StateError("state not saved"))
    with pytest.raises(StateError):
        rw.collect(first, Api(newest=TODAY), TODAY, 1)
    assert len(files) == 1
    report = rw.collect(State("rank-weekly", api=github, sleep=lambda _: None), Api(newest=TODAY), TODAY, 2)
    assert not report["errors"] and len(report["new_lists"]) == 2 and len(files) == 3
