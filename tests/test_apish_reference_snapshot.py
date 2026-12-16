import datetime as dt

import apish_reference_snapshot as s

NOW = dt.datetime(2026, 12, 16, tzinfo=dt.timezone.utc)


def board(n=300, updated="2026-12-14", **kw):
    return {"updated": updated, "next_offset": None,
            "ratings": [{"player": f"Player {i}", "elo": 2000 - i, "hard_elo": 1900, "clay_elo": 1800,
                         "grass_elo": None, **kw} for i in range(n)]}


def go(mode="elo", **kw):
    calls, stored = [], {}

    def get(key, path, params):
        calls.append((path, params))
        if path == "elo":
            return board(**kw)
        if path == "report":
            return {"columns": ["Event", "Speed"], "rows": [["X", 1.1], ["Y", 0.8]], "updated": "z"}
        return {"sections": [{"id": "tour-years", "columns": ["Year"], "rows": [[2026]]}]}

    def put(path, obj):
        stored[path] = obj
        return "stored"
    return s.run(mode, "k", get, put, NOW), calls, stored


def test_weekly_elo_two_calls_and_archive():
    r, calls, stored = go()
    assert len(calls) == r["calls"] == 2 and not r["problems"]
    assert sorted(stored) == ["research/apish/2026-12-16/elo-atp.json.gz", "research/apish/2026-12-16/elo-wta.json.gz"]


def test_bad_snapshots_are_not_archived():
    for kw in ({"n": 20}, {"updated": "2026-06-01"}, {"updated": None}, {"hard_elo": None}, {"elo": 9999}):
        r, _, stored = go(**kw)
        assert r["problems"] and not stored


def test_probe_is_six_calls_and_reports_columns_only():
    r, calls, stored = go("probe")
    assert len(calls) == 6 and len(stored) == 6 and not r["problems"]
    assert r["surface-speed-atp"]["columns"]["Speed"] == {"n": 2, "min": 0.8, "max": 1.1}


def test_one_tour_failure_keeps_the_other():
    def get(key, path, params):
        if params["tour"] == "atp":
            raise RuntimeError("elo HTTP_503")
        return board()
    stored = []
    r = s.run("elo", "k", get, lambda p, o: stored.append(p) or "stored", NOW)
    assert r["problems"] == ["atp:elo HTTP_503"] and len(stored) == 1


def test_store_waits_for_github_read_lag_and_checks_digest(monkeypatch):
    import base64
    import json
    import propline_nightly_closeout as n
    import pytest
    monkeypatch.setattr(s, "sleep", lambda _: None)

    def fake(lag, corrupt=False):
        state = {"reads": 0}

        def github(path, method="GET", content=None, optional=False):
            if method == "PUT":
                state["raw"] = base64.b64decode(json.loads(content)["content"])
                return {}
            if "raw" not in state:
                return None
            state["reads"] += 1
            return {"sha": "bad" if corrupt else n.blob_sha(state["raw"])} if state["reads"] > lag else None
        monkeypatch.setattr(n, "github", github)
    fake(2)
    assert s.store("x", {"a": 1}) == "stored"
    for bad in (dict(lag=99), dict(lag=0, corrupt=True)):
        fake(**bad)
        with pytest.raises(RuntimeError):
            s.store("x", {"a": 1})
