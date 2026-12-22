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
            return ({"matches": [], "player": {"name": params.get("player")}, "next_offset": None}, "ok")
        if path == "/matches":
            assert params["limit"] == 100
            page = int(params.get("cursor") or 0)
            data = [listing(r, i) for i, r in enumerate(rows) if i % pages == page]
            return {"data": data, "meta": {"next_cursor": str(page + 1) if page + 1 < pages else None}}, "ok"
        if path.endswith("/stats"):
            mid = int(path.split("/")[2])
            return {"data": {"match_id": mid, "winner": {"aces": 0, "double_faults": 1}, "loser": {"aces": 2}}}, "ok"
        return {"data": [{"id": 1}]}, "ok"
    return get


@pytest.mark.parametrize("hour", [0, 2, 9, 13, 23])
def test_runs_at_any_hour_once_per_day(hour):
    files, log, when = {}, [], NOW.replace(hour=hour)
    for tick in (when, when + dt.timedelta(minutes=20)):
        out = tc.run(fake_state("nightly", files)[0], [row(0)], ["main"], provider([row(0)], log), lambda: tick)
    assert out == {"status": "already_claimed"} and log


def test_two_autumn_dispatches_run_once():
    first = dt.datetime(2026, 10, 25, 0, 30, tzinfo=dt.timezone.utc)
    files, log = {}, []
    for tick in (first, first + dt.timedelta(hours=1)):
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
    state.data = {"days": {"2026-12-10": {"reserved": {}, "used": {f"{p}:{s}": tc.MONTHLY for p in ("raptor", "ash") for s in tc.SLOTS}}}}
    log = []
    out = tc.run(state, [row(0)], ["main"], provider([row(0)], log), lambda: NOW)
    assert not log and {a["outcome"] for a in out["accounts"].values()} == {"quota"}


def test_unfinished_day_counts_as_spent():
    state, _ = fake_state("nightly")
    state.claim("2026-12-18", 1, {"raptor:main": 30})
    assert state.spent("raptor:main", "2026-12-19") == 30
    assert missed(state, "2026-12-19") and not missed(state, "2027-01-19")
    state.data["days"]["2026-12-18"]["used"] = {}
    assert not missed(state, "2026-12-19") and missed(state, "2026-12-20")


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
    assert out["accounts"]["raptor:L"]["outcome"] == "data" and ("ash", "M") in log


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


def test_ash_purposes_each_on_its_own_key():
    rows = [row(i, tour, "main tour", total_sets=2, p1_set1_games=6, p2_set1_games=2,
                p1_set2_games=6, p2_set2_games=3, p1_aces=2, p2_aces=3,
                p1_double_faults=1, p2_double_faults=1, p1_first_serve_win=.5, p2_first_serve_win=.6)
            for i, tour in ((0, "atp"), (1, "wta"))]
    log, files = [], {}

    def get(prov, slot, path, params):
        log.append((prov, slot, path, dict(params)))
        if path == "player":
            return {"player": {"name": params["player"]}}, "ok"
        if path != "matches":
            return {"rows": [1]}, "ok"
        return {"player": {"name": params["player"]}, "matches": [{"x": 1}],
                "next_offset": None if params.get("offset") else 500}, "ok"
    for day in (0, 1):  # second night must not repeat anything
        out = tc.run(fake_state("nightly", files)[0], rows, ["main"], get, lambda: NOW + dt.timedelta(days=day), have={"w0"})
    ash = [x for x in log if x[0] == "ash"]
    assert len(ash) == len({str(x) for x in ash})
    assert {(x[1], x[2]) for x in ash} == {("main", "matches"), ("B", "matches"), ("BT", "elo"), ("D", "player"),
                                          ("M", "report")}
    assert {x[3]["tour"] for x in ash if x[1] == "main"} == {"atp"} and {x[3]["tour"] for x in ash if x[1] == "B"} == {"wta"}
    assert sorted(x[3].get("offset", 0) for x in ash if x[2] == "matches") == [0] * 4 + [500] * 4
    assert sum(x[2] == "player" for x in ash) == 3  # one of four already archived
    assert out["accounts"]["ash:K"]["not_configured"] == out["accounts"]["ash:L"]["not_configured"] == 1


def test_503_is_asked_again_another_day_and_is_not_a_failure():
    rows, log, files = [row(0)], [], {}
    good = provider(rows, [], 1)

    def get(prov, slot, path, params):
        log.append((prov, path))
        if prov == "raptor" and down:
            return None, "HTTP_503"
        return good(prov, slot, path, params)
    down = True
    out = tc.run(fake_state("nightly", files)[0], rows, ["main", "BT"], get, lambda: NOW)
    assert out["status"] == "ok" and out["accounts"]["raptor:main"]["outcome"] == "unavailable"
    assert sum(x == ("raptor", "/matches") for x in log) <= 3
    down = False
    out = tc.run(fake_state("nightly", files)[0], rows, ["main", "BT"], get, lambda: NOW + dt.timedelta(days=1))
    assert out["accounts"]["raptor:main"]["candidates"] == 3 and out["accounts"]["raptor:BT"]["usable"] == 1


@pytest.mark.parametrize("prov,bad", [("raptor", "/matches/100/stats"), ("ash", "player")])
def test_503_detail_is_asked_once_per_run_and_again_next_day(prov, bad):
    group = "Challenger/WTA125" if prov == "raptor" else "main tour"
    rows, log, files = [row(0, group=group), row(1, group=group)], [], {}
    good = provider(rows, [], 1)

    def get(p, slot, path, params):
        key = (path, params.get("player"))
        if p == prov:
            log.append(key)
        if p == prov and path == bad and params.get("player") in (None, rows[0]["p"][0][1]) and down:
            return None, "HTTP_503"
        return good(p, slot, path, params)
    down = True
    target = (bad, None if prov == "raptor" else rows[0]["p"][0][1])
    tc.run(fake_state("nightly", files)[0], rows, ["main"], get, lambda: NOW)
    assert log.count(target) == 1
    assert prov == "ash" or ("/matches/101/stats", None) in log  # the others still run
    down = False
    tc.run(fake_state("nightly", files)[0], rows, ["main"], get, lambda: NOW + dt.timedelta(days=1))
    assert log.count(target) == 2
    tc.run(fake_state("nightly", files)[0], rows, ["main"], get, lambda: NOW + dt.timedelta(days=2))
    assert log.count(target) == 2


def test_months_closed_by_a_503_in_the_first_run_are_reopened():
    rows, log, files = [row(0)], [], {}
    state, _ = fake_state("nightly", files)
    state.data = {"seen": {"raptor:main": {"matches/2026-11/2026-12-18/": "HTTP_503"}},
                  "raptor": {"main": {"queue": {}, "windows": {"2026-11": {"done": "2026-12-18", "incomplete": True}}}}}
    state.save()
    out = tc.run(fake_state("nightly", files)[0], rows, ["main"], provider(rows, log, 1), lambda: NOW)
    assert out["accounts"]["raptor:main"]["candidates"] == 3


def test_level_without_stats_is_probed_weekly_only():
    rows, files, calls = [row(0, group="ITF")], {}, []
    page = [{**listing(rows[0], 0), "has_stats": False}] * 100

    def get(prov, slot, path, params):
        if slot == "D" and prov == "raptor":
            calls.append(path)
            return {"data": page, "meta": {"next_cursor": str(len(calls))}}, "ok"
        return {}, "ok"
    per_day = []
    for day in range(9):
        before = len(calls)
        tc.run(fake_state("nightly", files)[0], rows, ["D"], get, lambda: NOW + dt.timedelta(days=day))
        per_day.append(len(calls) - before)
    assert per_day == [10, 0, 0, 0, 0, 0, 0, 1, 0]


def test_accounts_switch():
    assert tc.accounts("main") == ["main"] and tc.accounts("D, main") == ["main", "D"]
    for bad in ("", "X", "main,main"):
        with pytest.raises(SystemExit):
            tc.accounts(bad)


def test_raptor_goes_through_guarded_adapter(monkeypatch):
    from tbt.providers import guarded_rapidapi as guarded
    monkeypatch.setattr(guarded, "_enforce_provider_day_hard_stop", lambda: None)
    monkeypatch.setenv("RAPIDAPI_KEY", "k")
    sent = []

    def answer(request):
        sent.append(str(request.url))
        status, left = replies.pop(0)
        return httpx.Response(status, json={"data": []}, headers={} if left is None else {"x-ratelimit-requests-remaining": left})
    real = httpx.Client
    monkeypatch.setattr(guarded.httpx, "Client", lambda **k: real(transport=httpx.MockTransport(answer), **k))
    tc.raptor_get.__defaults__[0].clear()
    replies = [(200, "9"), (400, "8"), (403, None), (200, None), (200, "5")]
    get = lambda: tc.http_get("raptor", "main", "/matches", {"limit": 100})
    assert get() == ({"data": []}, "ok") and get() == (None, "HTTP_400")
    with pytest.raises(tc.Stop, match="HTTP_403"):
        get()
    with pytest.raises(tc.UnknownQuota):
        get()
    assert get()[1] == "ok"
    with pytest.raises(tc.Stop, match="quota_reserve"):
        get()
    assert len(sent) == 5 and sent[0] == "https://tennisraptor-data-api.p.rapidapi.com/matches?limit=100"
    tc.raptor_get.__defaults__[0].clear()


def test_payment_refusal_is_not_exhaustion_and_is_not_repeated_daily():
    files, attempts = {}, []
    def refused(*args):
        attempts.append(args[:2])
        raise tc.Stop("HTTP_402")
    for day, expected in [(0, "refused"), (1, "cooldown"), (6, "cooldown"), (7, "refused")]:
        result = tc.run(fake_state("nightly", files)[0], [], [], refused,
                        lambda: NOW + dt.timedelta(days=day), ash_accounts=["BT"])
        report = result["accounts"]["ash:BT"]
        assert report["outcome"] == expected
        assert report["calls"] == int(expected == "refused")
    assert attempts == [("ash", "BT")] * 2


@pytest.mark.parametrize("name", sorted(tc.MANUAL))
def test_manual_cli_one_key(name, monkeypatch, capsys):
    import apish_cdb_pilot
    import json
    state, _ = fake_state("nightly")
    prov, slot = tc.MANUAL[name]
    monkeypatch.setattr(tc, "State", lambda _: state)
    monkeypatch.setattr(apish_cdb_pilot, "load", lambda *_, **kw: [row(0)])
    monkeypatch.setenv(tc.secret(prov, slot), "fake-account")
    monkeypatch.setattr(sys, "argv", ["tennis_collect.py", "--manual", name, "--max-requests", "7", "--check"])
    tc.main()
    out = json.loads(capsys.readouterr().out)
    assert out["manual"] == name and out["accounts"] == 1 and out["provider_calls"] == 0
    assert out["remaining"] == tc.DAILY and out["max_requests"] == 7
    assert not state.data


def test_manual_and_nightly_share_quota_and_preserve_other_accounts():
    state, files = fake_state("nightly")
    log, rows = [], [row(i) for i in range(50)]
    day = NOW.date().isoformat()
    def collect(manual=None):
        return tc.run(fake_state("nightly", files)[0], rows, ["main", "BT"], provider(rows, log),
                      lambda: NOW, run_id=str(len(log)), ash_accounts=["BT"], manual=manual)
    assert set(collect("raptor:BT")["accounts"]) == {"raptor:BT"}
    assert set(collect()["accounts"]) == {"raptor:main", "ash:BT"}
    assert collect("raptor:BT")["calls"] == 0
    assert collect("raptor:main")["calls"] == 0
    assert fake_state("nightly", files)[0].spent("raptor:main", day) == tc.DAILY
    assert collect()["status"] == "already_claimed"


def test_manual_after_nightly_reserves_only_remainder_on_crash():
    state, files = fake_state("nightly")
    day = NOW.date().isoformat()
    state.data["days"] = {day: {"used": {"raptor:main": 28}, "report": {}}}
    state.save()
    def die(*args):
        raise RuntimeError("interrupted")
    with pytest.raises(RuntimeError):
        tc.run(state, [row(0)], [], die, lambda: NOW, manual="raptor:main")
    restored = fake_state("nightly", files)[0]
    assert restored.spent("raptor:main", day) == 30
    assert tc.manual_room(restored, "raptor:main", day) == 0
    assert tc.manual_room(restored, "ash:main", day) == 30


def test_manual_respects_refusal_and_rolling_cap():
    state, _ = fake_state("nightly")
    day = NOW.date().isoformat()
    state.data["days"] = {day: {"used": {"ash:BT": 1}, "report": {"ash:BT": {"stop": "HTTP_429"}}}}
    assert tc.manual_room(state, "ash:BT", day) == 0
    state.data["manual"] = {"2026-12-18": {"ash:B": {"used": tc.MONTHLY - 1}}}
    assert tc.manual_room(state, "ash:B", day) == 1


@pytest.mark.parametrize("name", ["raptor:BT", "ash:BT"])
def test_manual_cli_collect_isolated(monkeypatch, capsys, name):
    import apish_cdb_pilot
    import json
    state, _ = fake_state("nightly")
    log = []
    prov, slot = tc.MANUAL[name]
    monkeypatch.setattr(tc, "State", lambda _: state)
    monkeypatch.setattr(apish_cdb_pilot, "load", lambda *_, **kw: [row(0)])
    monkeypatch.setenv(tc.secret(prov, slot), "fake-account")
    monkeypatch.setattr(sys, "argv", ["tennis_collect.py", "--manual", name])
    run = tc.run
    monkeypatch.setattr(tc, "run", lambda *a, **kw: run(*a, **kw, get=provider([], log), clock=lambda: NOW))
    tc.main()
    assert set(json.loads(capsys.readouterr().out)["accounts"]) == {name}
    assert {(p, s) for p, s, *_ in log} == {(prov, slot)}
    assert "days" not in state.data


def test_independent_tda_alert(monkeypatch):
    monkeypatch.setattr(tc, "State", lambda name: None)
    monkeypatch.setattr(tc, "missed", lambda state, date: True)
    with pytest.raises(SystemExit, match="ALERT: TDA"):
        tc.check_tda()


def test_raptor_window_planner_skips_impossible_join_and_prefers_set_evidence():
    from raptor_priority import pairable, windows
    incomplete = row(0, day=dt.date(2026, 11, 21))
    viable = row(1, day=dt.date(2026, 3, 21), total_sets=2, p1_set1_games=6,
                 p1_set2_games=6, p2_set1_games=2, p2_set2_games=3)
    assert pairable(viable, tc.full)
    assert not pairable(row(2, p1_games_won=None), tc.full)
    assert not pairable(dict(viable, winner="unknown"), tc.full)
    assert not pairable(dict(viable, p=(("w1", "A Name"), viable["p"][1])), tc.full)
    periods = windows(tc.months(NOW.date()), [incomplete, viable], tc.gaps)
    assert [a.month for a, _ in periods] == [3, 11]


def test_raptor_no_games_no_listing_credit():
    def forbidden(*args):
        raise AssertionError("unpairable cards must not use a credit")

    for slot, tour in (("main", "atp"), ("B", "wta")):
        acc = tc.Account(fake_state("nightly")[0], "raptor", slot, 30, forbidden, lambda: NOW, NOW.isoformat())
        tc.raptor_matches(acc, [row(0, tour, p2_games_won=None)], NOW.date())
        assert acc.c["raw_gap_cards"] == 1 and not acc.c["pairable_gap_cards"] and not acc.c["calls"]


def test_raptor_only_spends_detail_on_consistent_round_and_rejects_conflict():
    rows = [dict(row(i, day=dt.date(2026, 11, 21), p1_aces=1), round_name="Round of 16") for i in range(2)]
    calls = []

    def get(prov, slot, path, params):
        calls.append(path)
        if path == "/matches":
            return {"data": [dict(listing(r, i), **{"round": "r16" if i else "qf"})
                             for i, r in enumerate(rows)]}, "ok"
        return {"data": {"match_id": 101, "winner": {"aces": 7, "double_faults": 1}}}, "ok"

    acc = tc.Account(fake_state("nightly")[0], "raptor", "main", 30, get, lambda: NOW, NOW.isoformat())
    tc.raptor_matches(acc, rows, NOW.date())
    assert calls == ["/matches", "/matches/101/stats"]
    assert acc.c["inconsistent_listing"] == acc.c["detail_conflict"] == 1
    assert acc.c["candidates"] == 0


def test_raptor_set_conflict_despite_identical_total_games():
    from raptor_priority import consistent_listing
    r = row(0, p1_set1_games=6, p2_set1_games=3, p1_set2_games=6, p2_set2_games=2)
    item = listing(r, 0)
    assert not consistent_listing(item, r, 1, "atp", "challenger")
    item["score"] = "6-3 6-2"
    assert consistent_listing(item, r, 1, "atp", "challenger")


@pytest.mark.parametrize("requested,used,expected", [(5, 0, 5), (10, 28, 2), (1, 30, 0)])
def test_api_sh_manual_limit(requested, used, expected):
    from test_apish_priority import eligible

    state, _ = fake_state("nightly")
    day = NOW.date().isoformat()
    state.data["days"] = {day: {"used": {"ash:main": used}, "report": {}}}
    log = []
    rows = [eligible(r["id"], p1=r["p"][0], p2=r["p"][1], winner=r["winner"])
            for r in (row(i) for i in range(8))]
    result = tc.run(state, rows, [], provider(rows, log), lambda: NOW,
                    manual="ash:main", max_requests=requested)
    assert len(log) == expected
    assert all((p, s) == ("ash", "main") for p, s, *_ in log)
    if expected:
        assert result["accounts"]["ash:main"]["calls"] == expected
        assert state.data["manual"][day]["ash:main"]["reserved"] == expected
    else:
        assert result["status"] == "already_claimed_or_blocked"
        assert not state.data.get("manual")


@pytest.mark.parametrize("value", ["0", "31", "-1", "3.5", "NaN"])
def test_manual_cli_rejects_bad_limit_before_storage(monkeypatch, value):
    monkeypatch.setattr(sys, "argv", ["tennis_collect.py", "--manual", "ash:main", "--max-requests", value])
    monkeypatch.setattr(tc, "State", lambda *_: pytest.fail("storage reached with bad limit"))
    with pytest.raises(SystemExit) as exc:
        tc.main()
    assert exc.value.code == 2
