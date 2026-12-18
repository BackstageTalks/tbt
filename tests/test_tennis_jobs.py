"""Cron entry of the nightly Raptor + API.SH job. Simulated providers and storage only."""
import base64
import datetime as dt
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import tennis_collect as tc
from tennis_state import ROOT, State, StateError, blob_sha, missed

NOW = dt.datetime(2026, 12, 19, 2, 30, tzinfo=tc.TZ)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def blocked(*a, **k):
        raise AssertionError("network")
    monkeypatch.setattr("socket.socket.connect", blocked)
    monkeypatch.setattr(tc.time, "sleep", lambda s: None)


def fake_state(name, files=None, hook=None):
    files = {} if files is None else files

    def api(method, path, body=None):
        if path == "":
            return 200, {"private": True}
        if method == "GET":
            raw = files.get(path)
            return (200, {"sha": blob_sha(raw), "encoding": "base64", "content": base64.b64encode(raw).decode()}) \
                if raw is not None else (404, {})
        if hook and hook(path):
            return 409, {}
        old = files.get(path)
        if (blob_sha(old) if old is not None else None) != body.get("sha"):
            return 422, {}
        files[path] = base64.b64decode(body["content"])
        return 201, {}
    return State(name, api, lambda s: None), files


def row(i, tour="atp", group="Challenger/WTA125", day=dt.date(2026, 11, 10), **st):
    return {"id": f"m{i}", "tour": tour, "day": day, "group": group, "winner": f"w{i}", "gap": True,
            "p": ((f"w{i}", f"Adam Player{chr(97 + i % 26)}{chr(97 + i // 26)}x"), (f"l{i}", f"Boris Other{chr(97 + i % 26)}{chr(97 + i // 26)}y")),
            "st": {"p1_games_won": 12, "p2_games_won": 5, **st}}


def listing(r, i):
    return {"id": 100 + i, "date": r["day"].isoformat(), "has_stats": True, "score": "6-2 6-3",
            "winner": {"name": r["p"][0][1]}, "loser": {"name": r["p"][1][1]}}


def provider(rows, log, pages=2):
    def get(prov, slot, path, params):
        log.append((prov, slot, path, dict(params)))
        if prov == "ash":
            return ({"matches": [], "player": {"name": params.get("player")}, "next_offset": None}, "ok", "None")
        if path == "/matches":
            assert params["limit"] == 100
            page = int(params.get("cursor") or 0)
            data = [listing(r, i) for i, r in enumerate(rows) if i % pages == page]
            return {"data": data, "meta": {"next_cursor": str(page + 1) if page + 1 < pages else None}}, "ok", "900"
        if path.endswith("/stats"):
            mid = int(path.split("/")[2])
            return {"data": {"match_id": mid, "winner": {"aces": 0, "double_faults": 1}, "loser": {"aces": 2}}}, "ok", "900"
        return {"data": [{"id": 1}]}, "ok", "900"
    return get


def test_window_handles_dst():
    utc = dt.timezone.utc
    for stamp, ok in ((dt.datetime(2026, 12, 19, 1, 30, tzinfo=utc), True), (dt.datetime(2026, 7, 1, 0, 30, tzinfo=utc), True),
                      (dt.datetime(2027, 3, 28, 1, 0, tzinfo=utc), True),  # 03:00, 02:30 does not exist
                      (dt.datetime(2026, 12, 19, 0, 30, tzinfo=utc), False), (dt.datetime(2026, 12, 19, 8, 0, tzinfo=utc), False)):
        assert tc.in_window(stamp) is ok
    state, _ = fake_state("nightly")
    assert tc.run(state, [], ["main"], None, lambda: NOW.replace(hour=9)) == {"status": "outside_window"}


def test_two_autumn_dispatches_run_once():
    first = dt.datetime(2026, 10, 25, 0, 30, tzinfo=dt.timezone.utc)
    files, log = {}, []
    for tick in (first, first + dt.timedelta(hours=1)):
        assert tc.in_window(tick)
        out = tc.run(fake_state("nightly", files)[0], [row(0)], ["main"], provider([row(0)], log), lambda: tick)
    assert out == {"status": "already_claimed"} and len({str(x) for x in log}) == len(log)


def test_pagination_details_candidates_and_no_repeat_next_night():
    rows, log = [row(i) for i in range(5)], []
    state, files = fake_state("nightly")
    out = tc.run(state, rows, ["main", "BT"], provider(rows, log), lambda: NOW)
    acc = out["accounts"]["raptor:main"]
    assert acc["outcome"] == "data" and acc["candidates"] == 15 and acc["calls"] == 9  # Nov + Oct (start dates), 2 pages each
    assert out["accounts"]["raptor:BT"]["usable"] == 1
    assert sum(p.startswith(f"/contents/{ROOT}/pages/") for p in files)
    details = [x for x in log if x[2].endswith("/stats")]
    tc.run(fake_state("nightly", files)[0], rows, ["main", "BT"], provider(rows, log), lambda: NOW + dt.timedelta(days=1))
    assert [x for x in log if x[2].endswith("/stats")] == details
    assert all(slot == ("main" if prov == "ash" else slot) for prov, slot, *_ in log)


def test_daily_cap_resumes_queue_next_night():
    rows, log = [row(i) for i in range(50)], []
    _, files = fake_state("nightly")
    for day in range(3):
        before = len(log)
        tc.run(fake_state("nightly", files)[0], rows, ["main"], provider(rows, log, 1), lambda: NOW + dt.timedelta(days=day))
        assert sum(x[0] == "raptor" for x in log[before:]) <= tc.DAILY
    details = [x[2] for x in log if x[2].endswith("/stats")]
    assert len(details) == len(set(details)) == 50


def test_monthly_budget_exhausted_means_quota():
    state, _ = fake_state("nightly")
    state.data = {"days": {"2026-12-10": {"reserved": {}, "used": {"raptor:main": tc.MONTHLY, "ash:main": tc.MONTHLY}}}}
    log = []
    out = tc.run(state, [row(0)], ["main"], provider([row(0)], log), lambda: NOW)
    assert not log and {a["outcome"] for a in out["accounts"].values()} == {"quota"}


def test_unfinished_day_counts_as_spent():
    state, _ = fake_state("nightly")
    state.claim("2026-12-18", 1, {"raptor:main": 30})
    assert state.spent("raptor:main", "2026-12-19") == 30
    assert missed(state, "2026-12-18", "2026-12-19") and not missed(state, "2026-12-18", "2027-01-19")


@pytest.mark.parametrize("failure,outcome", [(tc.Stop("HTTP_429"), "quota"), (tc.Stop("HTTP_403"), "failure")])
def test_refusal_stops_only_that_account(failure, outcome):
    log, ok = [], provider([row(0)], [])

    def get(prov, slot, path, params):
        log.append((prov, slot))
        if (prov, slot) == ("raptor", "main"):
            raise failure
        return ok(prov, slot, path, params)
    state, _ = fake_state("nightly")
    out = tc.run(state, [row(0)], ["main", "L"], get, lambda: NOW)
    assert out["accounts"]["raptor:main"]["outcome"] == outcome and log.count(("raptor", "main")) == 1
    assert out["accounts"]["raptor:L"]["outcome"] == "data" and ("ash", "main") in log


def test_timeout_is_never_repeated():
    rows, log, files = [row(0)], [], {}
    good = provider(rows, [], 1)

    def get(prov, slot, path, params):
        log.append(path)
        if path.endswith("/stats"):
            raise httpx.ReadTimeout("x")
        return good(prov, slot, path, params)
    for day in (0, 4, 8):
        tc.run(fake_state("nightly", files)[0], rows, ["main"], get, lambda: NOW + dt.timedelta(days=day))
    assert log.count("/matches/100/stats") == 1


def test_killed_runner_keeps_claim_and_sent_requests():
    rows, log, files = [row(0)], [], {}

    def die(prov, slot, path, params):
        log.append(path)
        raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        tc.run(fake_state("nightly", files)[0], rows, ["main"], die, lambda: NOW)
    assert tc.run(fake_state("nightly", files)[0], rows, ["main"], die, lambda: NOW)["status"] == "already_claimed"
    assert len(log) == 1
    assert "?" in fake_state("nightly", files)[0].data["seen"]["raptor:main"].values()


def test_storage_failure_means_no_calls():
    state, _ = fake_state("nightly", hook=lambda path: True)
    log = []
    with pytest.raises(StateError):
        tc.run(state, [row(0)], ["main"], provider([row(0)], log), lambda: NOW)
    assert not log


def test_concurrent_commit_is_retried_but_changed_state_is_not():
    busy = iter([True, True])
    state, files = fake_state("nightly", hook=lambda path: next(busy, False))
    assert state.claim("2026-12-19", 1, {}) and files
    stale, _ = fake_state("nightly", files)
    state.claim("2026-12-20", 2, {})
    with pytest.raises(StateError):
        stale.claim("2026-12-20", 3, {})


def test_ash_follows_next_offset_on_the_single_key():
    rows = [row(i, group="main tour") for i in range(2)]
    log = []

    def get(prov, slot, path, params):
        log.append((prov, slot, path, dict(params)))
        if path != "matches":
            return {"rows": [1]}, "ok", "None"
        nxt = 500 if not params.get("offset") else None
        return {"player": {"name": params["player"]}, "matches": [{"x": 1}], "next_offset": nxt}, "ok", "None"
    tc.run(fake_state("nightly")[0], rows, ["main"], get, lambda: NOW)
    calls = [x for x in log if x[0] == "ash" and x[2] == "matches"]
    assert {x[1] for x in log if x[0] == "ash"} == {"main"}
    assert sorted(x[3].get("offset", 0) for x in calls) == [0] * 4 + [500] * 4 and len(calls) == len({str(x) for x in calls})


def test_accounts_switch():
    assert tc.accounts("main") == ["main"] and tc.accounts("D, main") == ["main", "D"]
    for bad in ("", "X", "main,main"):
        with pytest.raises(SystemExit):
            tc.accounts(bad)


def test_http_get_status_handling(monkeypatch):
    monkeypatch.setenv("RAPIDAPI_KEY", "k")
    seen = []

    def fake(url, **kw):
        seen.append(url)
        return httpx.Response(codes.pop(0), json={"data": []}, headers={"x-ratelimit-requests-remaining": "5"})
    monkeypatch.setattr(tc.httpx, "get", fake)
    codes = [200, 400, 429]
    assert tc.http_get("raptor", "main", "/matches", {}) == ({"data": []}, "ok", "5")
    assert tc.http_get("raptor", "main", "/matches", {})[:2] == (None, "HTTP_400")
    with pytest.raises(tc.Stop):
        tc.http_get("raptor", "main", "/matches", {})
    assert seen[0] == "https://tennisraptor-data-api.p.rapidapi.com/matches"
