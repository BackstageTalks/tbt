"""Cron entry of the nightly API.SH job. Simulated providers and storage only."""
import base64
import datetime as dt
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import tennis_collect as tc
from tennis_state import State, StateError, blob_sha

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


def provider(log):
    def get(slot, path, params):
        log.append((slot, path, dict(params)))
        if path == "player":
            return {"player": {"name": params["player"]}}, "ok"
        if path == "matches":
            return {"matches": [], "player": {"name": params["player"]}, "next_offset": None}, "ok"
        return {"rows": [1]}, "ok"
    return get


def players(count):
    """CDB rows whose players each need one API.SH profile (account D)."""
    return [row(i, group="main tour") for i in range(count)]


@pytest.mark.parametrize("hour", [0, 2, 9, 13, 23])
def test_runs_at_any_hour_once_per_day(hour):
    files, log, when = {}, [], NOW.replace(hour=hour)
    for tick in (when, when + dt.timedelta(minutes=20)):
        out = tc.run(fake_state("nightly", files)[0], [row(0)], ["BT"], provider(log), lambda: tick)
    assert out == {"status": "already_claimed"} and log


def test_two_autumn_dispatches_run_once():
    first = dt.datetime(2026, 10, 25, 0, 30, tzinfo=dt.timezone.utc)
    files, log = {}, []
    for tick in (first, first + dt.timedelta(hours=1)):
        out = tc.run(fake_state("nightly", files)[0], [row(0)], ["BT"], provider(log), lambda: tick)
    assert out == {"status": "already_claimed"} and len({str(x) for x in log}) == len(log)


def test_monthly_budget_exhausted_means_quota():
    state, _ = fake_state("nightly")
    state.data = {"days": {"2026-12-10": {"reserved": {}, "used": {f"{p}:{s}": tc.MONTHLY for p in ("ash",) for s in tc.SLOTS}}}}
    log = []
    out = tc.run(state, [row(0)], tc.SLOTS, provider(log), lambda: NOW)
    assert not log and {a["outcome"] for a in out["accounts"].values()} == {"quota"}


def test_storage_failure_means_no_calls():
    state, _ = fake_state("nightly", hook=lambda path: True)
    log = []
    with pytest.raises(StateError):
        tc.run(state, [row(0)], tc.SLOTS, provider(log), lambda: NOW)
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

    def get(slot, path, params):
        log.append((slot, path, dict(params)))
        if path == "player":
            return {"player": {"name": params["player"]}}, "ok"
        if path != "matches":
            return {"rows": [1]}, "ok"
        return {"player": {"name": params["player"]}, "matches": [{"x": 1}],
                "next_offset": None if params.get("offset") else 500}, "ok"
    for day in (0, 1):  # second night must not repeat anything
        out = tc.run(fake_state("nightly", files)[0], rows, get=get, clock=lambda: NOW + dt.timedelta(days=day), have={"w0"})
    assert len(log) == len({str(x) for x in log})
    assert {(x[0], x[1]) for x in log} == {("main", "matches"), ("B", "matches"), ("BT", "elo"), ("D", "player"),
                                          ("M", "report")}
    assert {x[2]["tour"] for x in log if x[0] == "main"} == {"atp"} and {x[2]["tour"] for x in log if x[0] == "B"} == {"wta"}
    assert sorted(x[2].get("offset", 0) for x in log if x[1] == "matches") == [0] * 4 + [500] * 4
    assert sum(x[1] == "player" for x in log) == 3  # one of four already archived
    assert out["accounts"]["ash:K"]["not_configured"] == out["accounts"]["ash:L"]["not_configured"] == 1


def test_accounts_switch():
    assert tc.accounts("main") == ["main"] and tc.accounts("D, main") == ["main", "D"]
    for bad in ("", "X", "main,main"):
        with pytest.raises(SystemExit):
            tc.accounts(bad)


def test_payment_refusal_is_not_exhaustion_and_is_not_repeated_daily():
    files, attempts = {}, []
    def refused(*args):
        attempts.append(args[0])
        raise tc.Stop("HTTP_402")
    for day, expected in [(0, "refused"), (1, "cooldown"), (6, "cooldown"), (7, "refused")]:
        result = tc.run(fake_state("nightly", files)[0], [], ["BT"], refused,
                        lambda: NOW + dt.timedelta(days=day))
        report = result["accounts"]["ash:BT"]
        assert report["outcome"] == expected
        assert report["calls"] == int(expected == "refused")
    assert attempts == ["BT"] * 2


@pytest.mark.parametrize("name", sorted(tc.MANUAL))
def test_manual_cli_one_key(name, monkeypatch, capsys):
    import apish_cdb_pilot
    import json
    state, _ = fake_state("nightly")
    slot = tc.MANUAL[name]
    monkeypatch.setattr(tc, "State", lambda _: state)
    monkeypatch.setattr(apish_cdb_pilot, "load", lambda *_, **kw: [row(0)])
    monkeypatch.setenv(tc.secret(slot), "fake-account")
    monkeypatch.setattr(sys, "argv", ["tennis_collect.py", "--manual", name, "--max-requests", "7", "--check"])
    tc.main()
    out = json.loads(capsys.readouterr().out)
    assert out["manual"] == name and out["accounts"] == 1 and out["provider_calls"] == 0
    assert out["remaining"] == tc.DAILY and out["max_requests"] == 7
    assert not state.data


def test_manual_after_nightly_reserves_only_remainder_on_crash():
    from test_apish_priority import eligible
    state, files = fake_state("nightly")
    day = NOW.date().isoformat()
    state.data["days"] = {day: {"used": {"ash:main": 28}, "report": {}}}
    state.save()
    def die(*args):
        raise RuntimeError("interrupted")
    with pytest.raises(RuntimeError):
        tc.run(state, [eligible("m0")], [], die, lambda: NOW, manual="ash:main")
    restored = fake_state("nightly", files)[0]
    assert restored.spent("ash:main", day) == 30
    assert tc.manual_room(restored, "ash:main", day) == 0
    assert tc.manual_room(restored, "ash:B", day) == 30


def test_manual_respects_refusal_and_rolling_cap():
    state, _ = fake_state("nightly")
    day = NOW.date().isoformat()
    state.data["days"] = {day: {"used": {"ash:BT": 1}, "report": {"ash:BT": {"stop": "HTTP_429"}}}}
    assert tc.manual_room(state, "ash:BT", day) == 0
    state.data["manual"] = {"2026-12-18": {"ash:B": {"used": tc.MONTHLY - 1}}}
    assert tc.manual_room(state, "ash:B", day) == 1


@pytest.mark.parametrize("name", ["ash:M", "ash:BT"])
def test_manual_cli_collect_isolated(monkeypatch, capsys, name):
    import apish_cdb_pilot
    import json
    state, _ = fake_state("nightly")
    log = []
    slot = tc.MANUAL[name]
    monkeypatch.setattr(tc, "State", lambda _: state)
    monkeypatch.setattr(apish_cdb_pilot, "load", lambda *_, **kw: [row(0)])
    monkeypatch.setenv(tc.secret(slot), "fake-account")
    monkeypatch.setattr(sys, "argv", ["tennis_collect.py", "--manual", name])
    run = tc.run
    monkeypatch.setattr(tc, "run", lambda *a, **kw: run(*a, **kw, get=provider(log), clock=lambda: NOW))
    tc.main()
    assert set(json.loads(capsys.readouterr().out)["accounts"]) == {name}
    assert {x[0] for x in log} == {slot}
    assert "days" not in state.data


@pytest.mark.parametrize("requested,used,expected", [(5, 0, 5), (10, 28, 2), (1, 30, 0)])
def test_api_sh_manual_limit(requested, used, expected):
    from test_apish_priority import eligible

    state, _ = fake_state("nightly")
    day = NOW.date().isoformat()
    state.data["days"] = {day: {"used": {"ash:main": used}, "report": {}}}
    log = []
    rows = [eligible(r["id"], p1=r["p"][0], p2=r["p"][1], winner=r["winner"])
            for r in (row(i) for i in range(8))]
    result = tc.run(state, rows, [], provider(log), lambda: NOW,
                    manual="ash:main", max_requests=requested)
    assert len(log) == expected
    assert all(x[0] == "main" for x in log)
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


def test_daily_cap_resumes_with_other_players_next_night():
    rows, log, files = players(40), [], {}
    for day in range(3):
        before = len(log)
        tc.run(fake_state("nightly", files)[0], rows, ["D"], provider(log), lambda: NOW + dt.timedelta(days=day))
        assert len(log) - before <= tc.DAILY
    asked = [x[2]["player"] for x in log]
    assert len(asked) == len(set(asked)) == 80


def test_unfinished_day_counts_as_spent():
    state, _ = fake_state("nightly")
    state.claim("2026-12-18", 1, {"ash:main": 30})
    assert state.spent("ash:main", "2026-12-19") == 30


@pytest.mark.parametrize("status,outcome", [("HTTP_429", "quota"), ("HTTP_403", "failure")])
def test_refusal_stops_only_that_account(status, outcome):
    log, ok = [], provider([])

    def get(slot, path, params):
        log.append(slot)
        if slot == "D":
            raise tc.Stop(status)
        return ok(slot, path, params)
    out = tc.run(fake_state("nightly")[0], players(3), ["D", "M"], get, lambda: NOW)
    assert out["accounts"]["ash:D"]["outcome"] == outcome and log.count("D") == 1
    assert out["accounts"]["ash:M"]["outcome"] == "data"


def test_timeout_is_never_repeated():
    log, files = [], {}

    def get(slot, path, params):
        log.append(params["player"])
        raise httpx.ReadTimeout("x")
    for day in range(3):
        tc.run(fake_state("nightly", files)[0], players(1), ["D"], get, lambda: NOW + dt.timedelta(days=day))
    assert len(log) == len(set(log)) == 2


def test_killed_runner_keeps_claim_and_sent_requests():
    log, files = [], {}

    def die(slot, path, params):
        log.append(path)
        raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        tc.run(fake_state("nightly", files)[0], players(1), ["D"], die, lambda: NOW)
    assert tc.run(fake_state("nightly", files)[0], players(1), ["D"], die, lambda: NOW)["status"] == "already_claimed"
    assert len(log) == 1
    assert "?" in fake_state("nightly", files)[0].data["seen"]["ash:D"].values()


def test_503_is_asked_once_per_run_and_again_next_day():
    log, files, down, ok = [], {}, True, provider([])
    rows = players(2)
    target = rows[0]["p"][0][1]

    def get(slot, path, params):
        log.append(params["player"])
        return (None, "HTTP_503") if down and params["player"] == target else ok(slot, path, params)
    out = tc.run(fake_state("nightly", files)[0], rows, ["D"], get, lambda: NOW)
    assert out["status"] == "ok" and log.count(target) == 1 and len(log) == 4  # the others still run
    down = False
    for day in (1, 2):
        tc.run(fake_state("nightly", files)[0], rows, ["D"], get, lambda: NOW + dt.timedelta(days=day))
    assert log.count(target) == 2 and len(log) == 5


def test_manual_and_nightly_share_quota_and_preserve_other_accounts():
    _, files = fake_state("nightly")
    log, rows, day = [], players(40), NOW.date().isoformat()

    def collect(manual=None):
        return tc.run(fake_state("nightly", files)[0], rows, ["D", "BT"], provider(log),
                      lambda: NOW, run_id=str(len(log)), manual=manual)
    assert set(collect("ash:BT")["accounts"]) == {"ash:BT"}
    assert set(collect()["accounts"]) == {"ash:D"}
    assert collect("ash:BT")["calls"] == collect("ash:D")["calls"] == 0
    assert fake_state("nightly", files)[0].spent("ash:D", day) == tc.DAILY
    assert collect()["status"] == "already_claimed"


def test_older_state_of_retired_sources_is_ignored():
    state, _ = fake_state("nightly")
    state.data = {"seen": {"raptor:main": {"matches/2026-11/x/": "?"}}, "raptor": {"main": {"queue": {"1": ["m0", 1]}}},
                  "days": {"2026-12-18": {"used": {"raptor:main": 30}, "report": {"raptor:main": {"stop": "HTTP_402"}}}}}
    log = []
    out = tc.run(state, [], ["BT"], provider(log), lambda: NOW)
    assert set(out["accounts"]) == {"ash:BT"} and {x[0] for x in log} == {"BT"}


def two_keys(files, rows, get, day=0, **kw):
    return tc.run(fake_state("nightly", files)[0], rows, get=get, clock=lambda: NOW + dt.timedelta(days=day),
                  run_id=str(day), two_keys=True, **kw)


def history_rows(count, tours):
    from test_apish_priority import eligible
    out = []
    for i in range(count):
        tour, x = tours[i % len(tours)], chr(97 + i // 26) + chr(97 + i % 26)
        a, b = f"a{i}", f"b{i}"
        item = eligible(f"h{i}", p1=(a, f"Adam Player{x}x"), p2=(b, f"Boris Other{x}y"), winner=a)
        out.append({**item, "tour": tour})
    return out


def test_two_keys_have_fixed_tasks_and_separate_limits():
    rows, files = history_rows(400, ["atp", "wta"]), {}
    for day in range(3):
        log = []
        out = two_keys(files, rows, provider(log), day)
        assert {k: sum(x[0] == k for x in log) for k in ("main", "B")} == {"main": tc.DAILY, "B": tc.DAILY}
        assert sum(a["calls"] for a in out["accounts"].values()) == len(log)
        assert {x[2]["tour"] for x in log if x[0] == "main" and x[1] == "matches"} == {"atp"}
        assert {x[2]["tour"] for x in log if x[0] == "B" and x[1] == "matches"} == {"wta"}
        assert sum(x[1] == "player" for x in log if x[0] == "B") == tc.PROFILES
        # 19 December 2026 is a Saturday: the boards come once in this week and once from Monday.
        assert [x[1] for x in log if x[0] == "main" and x[1] != "matches"] == (["report", "elo", "elo"] if day != 1 else [])
    state, today = fake_state("nightly", files)[0], (NOW + dt.timedelta(days=2)).date().isoformat()
    for key in tc.KEYS:
        assert tc.key_spent(state, key, today) == 3 * tc.DAILY and tc.manual_room(state, "ash:" + key, today) == 0


@pytest.mark.parametrize("status", ["HTTP_401", "HTTP_402", "HTTP_429"])
def test_a_refused_key_is_asked_once_and_never_replaced(status):
    files, rows, log = {}, history_rows(200, ["atp", "wta"]), []
    ok = provider([])

    def get(key, path, params):
        log.append((key, path))
        if key == "B":
            raise tc.Stop(status)
        return ok(key, path, params)
    out = two_keys(files, rows, get)
    assert sum(k == "B" for k, _ in log) == 1 and sum(k == "main" for k, _ in log) == tc.DAILY
    assert out["accounts"]["ash:main"]["outcome"] != "failure" and "ash:B" not in out["accounts"]
    two_keys(files, rows, get, 1)
    assert sum(k == "B" for k, _ in log) == (1 if status == "HTTP_402" else 2)


def test_two_keys_count_only_their_own_calls():
    state, _ = fake_state("nightly")
    state.data = {"days": {"2026-12-18": {"used": {"ash:B": 9, "ash:main": 10, "ash:D": 500}, "report": {"ash:D": {"stop": "HTTP_402"}}},
                           "2026-12-17": {"two_keys": True, "used": {"ash:main": 20, "ash:BT": 2, "ash:D": 5, "ash:B": tc.MONTHLY - 18},
                                          "report": {}}}}
    assert [tc.key_spent(state, k, "2026-12-19") for k in ("main", "B")] == [32, tc.MONTHLY - 4]
    assert not tc.payment_cooldown(state, "ash:B", NOW.date())
    log = []
    tc.run(state, history_rows(200, ["atp", "wta"]), get=provider(log), clock=lambda: NOW, two_keys=True)
    assert sum(x[0] == "B" for x in log) == 4


def test_two_keys_killed_run_counts_as_fully_spent():
    files = {}

    def die(*args):
        raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        two_keys(files, history_rows(4, ["atp", "wta"]), die)
    state = fake_state("nightly", files)[0]
    assert [tc.key_spent(state, k, NOW.date().isoformat()) for k in tc.KEYS] == [tc.DAILY] * 2


def test_two_keys_cli_needs_exactly_two_secrets(monkeypatch, capsys):
    import apish_cdb_pilot
    import json
    state, _ = fake_state("nightly")
    monkeypatch.setattr(tc, "State", lambda _: state)
    monkeypatch.setattr(apish_cdb_pilot, "load", lambda *_, **kw: [row(0)])
    for slot in tc.SLOTS:
        monkeypatch.delenv(tc.secret(slot), raising=False)
    monkeypatch.setenv("ASH", "fake-atp")
    monkeypatch.setattr(sys, "argv", ["tennis_collect.py", "--two-keys", "--check"])
    with pytest.raises(SystemExit, match="ASH_B"):
        tc.main()
    monkeypatch.setenv("ASH_B", "fake-atp")
    with pytest.raises(SystemExit, match="share one key"):
        tc.main()
    monkeypatch.setenv("ASH_B", "fake-wta")
    tc.main()
    assert json.loads(capsys.readouterr().out)["accounts"] == 2 and not state.data
