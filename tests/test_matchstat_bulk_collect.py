import sys, pathlib
sys.path[:0] = ["api", "scripts"]
import matchstat_bulk_collect as m


class R:
    def __init__(self, status, payload, remaining="40"):
        import json
        self.status_code, self._p = status, payload
        self.content = json.dumps(payload).encode() if payload is not None else b""
        self.headers = {} if remaining is None else {"x-ratelimit-requests-remaining": remaining}
    def json(self):
        return self._p


class H:
    def __init__(self, seq): self.seq, self.calls = list(seq), 0
    def get(self, *a, **k):
        self.calls += 1
        return self.seq.pop(0)


def client(seq, cap=10):
    return m.Client("k", cap, 1, http=H(seq), sleep=lambda s: None)


def test_stop_on_429(tmp_path):
    c = client([R(429, {})])
    rep = m.run(c, {}, tmp_path, 2026, ["atp"], "2026-12-11")
    assert rep["stop_reason"] == "http_429" and rep["requests"] == 1


def test_missing_header_stops(tmp_path):
    c = client([R(200, {"data": []}, remaining=None)])
    assert m.run(c, {}, tmp_path, 2026, ["atp"], "2026-12-11")["stop_reason"] == "provider_remaining_header_missing"


def test_calendar_then_draw_and_no_repeat(tmp_path):
    cal = {"data": [{"id": 5, "date": "2026-11-01"}, {"id": 6, "date": "2026-12-10"}], "hasNextPage": False}
    draw = {"singles": [{"player1": {"stats": {"aces": 1}}, "player2": {"stats": {"aces": 2}}}]}
    state = {}
    c = client([R(200, cal), R(200, draw)])
    rep = m.run(c, state, tmp_path, 2026, ["atp"], "2026-12-11", 0)
    assert rep["requests"] == 2 and rep["draw_with_stats"] == 1
    c2 = client([])
    assert m.run(c2, state, tmp_path, 2026, ["atp"], "2026-12-11", 0)["requests"] == 0


def test_run_cap(tmp_path):
    c = client([R(200, {"data": [{"id": i, "date": "2026-01-01"} for i in range(5)]})], cap=1)
    assert m.run(c, {}, tmp_path, 2026, ["atp"], "2026-12-11")["stop_reason"] == "run_cap_reached"


def test_pair_derive_conservation():
    import matchstat_draws_pair as p
    a = dict(firstServeOf=79, winningOnFirstServe=27, winningOnFirstServeOf=38, winningOnSecondServe=20,
             winningOnSecondServeOf=41, aces=8, doubleFaults=6, breakPointsConverted=3,
             breakPointsConvertedOf=7, totalPointsWon=77, firstServe=38)
    b = dict(firstServeOf=71, winningOnFirstServe=28, winningOnFirstServeOf=40, winningOnSecondServe=13,
             winningOnSecondServeOf=31, aces=2, doubleFaults=6, breakPointsConverted=2,
             breakPointsConvertedOf=4, totalPointsWon=73, firstServe=40)
    d = p.derive(a, b)
    assert d["service_points_total"] == 79 and abs(d["return_points_won"] - 30 / 71) < 1e-9
    assert abs(d["break_point_serve_win"] - 0.5) < 1e-9
    bad = dict(a, totalPointsWon=78)
    assert p.derive(bad, b) is None


def test_falls_back_to_previous_season(tmp_path):
    state = {"calendar": {"atp:2026": {"fetched": "2026-12-11", "editions": []}}}
    c = client([R(200, {"data": [{"id": 9, "date": "2025-05-01"}]}), R(200, {"singles": []})])
    rep = m.run(c, state, tmp_path, 2026, ["atp"], "2026-12-11", 1)
    assert rep["years"] == [2026, 2025] and rep["editions_fetched"] == 1


def test_probe_is_one_whitelisted_call(tmp_path):
    import pytest
    c = client([R(200, {"data": [{"player1": {"stats": {"a": 1}}, "player2": {"stats": {"a": 2}}}]})])
    rep = m.probe(c, "/wta/player/past-matches/25216", 2026, "", tmp_path)
    assert rep["requests"] == 1 and rep["with_both_stats"] == 1
    with pytest.raises(m.Stop):
        m.probe(client([]), "/atp/results/2026-01-01/2026-02-01", 2026, "", tmp_path)


def test_last_allowed_call_payload_kept_then_blocked(monkeypatch):
    import httpx
    from tbt.providers import guarded_rapidapi as g
    from tbt.providers.budget import RequestBudgetExceeded

    class Budget:
        def __call__(self, *a, **k):
            return None

        def close(self):
            return None

    monkeypatch.setattr(g, "_enforce_provider_day_hard_stop", lambda: None)
    http = g.GuardedRapidApiHttp("k", "tennis-api-atp-wta-itf.p.rapidapi.com",
                                 provider_reserve=0, budget=Budget())
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"data": [1]},
                              headers={"x-ratelimit-requests-remaining": "0"})

    http.client = httpx.Client(transport=httpx.MockTransport(handler))
    url = "https://tennis-api-atp-wta-itf.p.rapidapi.com/tennis/v2/wta/player/past-matches/1"
    assert http.get(url).json() == {"data": [1]}
    try:
        http.get(url)
        raise AssertionError("second call must be blocked")
    except RequestBudgetExceeded:
        pass
    assert len(calls) == 1


def _hist(tmp_path):
    import json
    import pandas as pd
    rows = [
        {"match_id": "a", "tour": "wta", "player1_name": "Anna Gap", "player2_name": "Bea Gap",
         "stats_json": json.dumps({}), "winner_id": "x"},
        {"match_id": "b", "tour": "wta", "player1_name": "Anna Gap", "player2_name": "Cleo Full",
         "stats_json": json.dumps({f"p{i}_{f}": 1 for i in (1, 2) for f in m.MASK_FIELDS}),
         "winner_id": "x"},
    ]
    p = tmp_path / "history-2026.parquet"
    pd.DataFrame(rows).to_parquet(p)
    return p


def test_players_prioritised_by_cdb_gaps_and_not_repeated(tmp_path):
    import json
    raw = tmp_path / "pool"; raw.mkdir(); out = tmp_path / "out"; out.mkdir()
    (raw / "draws-wta-1-2026.json").write_text(json.dumps({"singles": [
        {"player1": {"id": 11, "name": "Anna Gap"}, "player2": {"id": 22, "name": "Cleo Full"}}]}))
    hist = _hist(tmp_path)
    past = {"data": [{"player1": {"id": 11}, "player2": {"id": 22},
                      "stats": {"player1": {"aces": 1}, "player2": {"aces": 0}}}], "hasNextPage": False}
    h = H([R(200, past)])
    c = m.Client("k", 10, 1, http=h, sleep=lambda s: None)
    state = {}
    rep = m.run_players(c, state, out, 2026, raw, hist, "2026-12-12")
    # Cleo has no gap -> only Anna fetched, exactly one call.
    assert rep["players"] == 1 and rep["requests"] == 1 and h.calls == 1
    assert (out / "past-wta-11-2026.json").exists() and rep["matches_with_stats"] == 1
    rep2 = m.run_players(m.Client("k", 10, 1, http=H([]), sleep=lambda s: None),
                         state, out, 2026, raw, hist, "2026-12-13")
    assert rep2["candidates"] == 0 and rep2["requests"] == 0


def test_pair_past_matches_skips_non_winner_first(tmp_path):
    import json
    import matchstat_draws_pair as p
    f = tmp_path / "past-wta-11-2026.json"
    f.write_text(json.dumps({"data": [
        {"match_winner": 11, "player1": {"id": 11, "name": "A"}, "player2": {"id": 22, "name": "B"},
         "result": "6-1 6-1", "date": "2026-01-01", "stats": {"player1": {"x": 1}, "player2": {"x": 2}}},
        {"match_winner": 22, "player1": {"id": 11, "name": "A"}, "player2": {"id": 22, "name": "B"},
         "result": "6-1 6-1", "date": "2026-01-02", "stats": {"player1": {}, "player2": {}}},
    ]}))
    got = list(p.iter_matches(str(f)))
    assert len(got) == 1 and got[0][0]["stats"] == {"x": 1} and got[0][0]["name"] == "A"


def test_pool_keeps_same_id_on_both_tours_and_any_season(tmp_path):
    import json
    (tmp_path / "draws-atp-1-2025.json").write_text(json.dumps({"singles": [
        {"player1": {"id": 7, "name": "Atp Man"}, "player2": {"id": 8, "name": "X Y"}}]}))
    (tmp_path / "draws-wta-1-2025.json").write_text(json.dumps({"singles": [
        {"player1": {"id": 7, "name": "Wta Woman"}, "player2": {"id": 9, "name": "Z Q"}}]}))
    pool = m._player_pool(tmp_path, 2026)
    assert pool[("atp", 7)] == "Atp Man" and pool[("wta", 7)] == "Wta Woman"


def test_exact_mask_counts_missing_beyond_service_total():
    st = {"p1_service_points_total": 50, "p2_service_points_total": 40}
    # return total missing (pair weight 3) + 8 other fields; zero is not a gap
    assert m.side_gap(st, 1) == 3 + 6 + 2 * 2
    full = {f"p1_{f}": 0 for f in m.MASK_FIELDS}
    assert m.side_gap(full, 1) == 0


def _pool(*seqs, cap=10):
    return m.KeyPool((str(i), client(s, cap)) for i, s in enumerate(seqs))


def test_keys_rotate_and_retry_same_request_once_per_key():
    c = _pool([R(200, {"n": 1}, "5"), R(429, {}, "0")], [R(403, {})], [R(200, {"n": 2}, "49")])
    assert c.get("x", "/a") == {"n": 1}
    assert c.get("x", "/b") == {"n": 2}
    assert c.attempts == 4 and c.by_endpoint == {"x": 4}
    rep = c.key_report()
    assert rep["0"]["stop_reason"] == "http_429" and rep["1"]["stop_reason"] == "http_403"
    assert rep["2"] == {"requests": 1, "remaining": 49, "stop_reason": None}


def test_cap_is_per_key_and_run_ends_when_all_keys_stop():
    import pytest
    c = _pool([R(200, {}), R(200, {})], [R(200, {}), R(200, {})], cap=2)
    for _ in range(4):
        c.get("x", "/a")
    with pytest.raises(m.Stop, match="all_keys_stopped"):
        c.get("x", "/a")
    assert c.attempts == 4


def test_transport_error_moves_to_next_key():
    import httpx

    class Down:
        def get(self, *a, **k):
            raise httpx.ReadTimeout("secret-url")

    c = m.KeyPool([("0", m.Client("k", 5, 1, http=Down(), sleep=lambda s: None)),
                   ("1", client([R(200, {"n": 1})]))])
    assert c.get("x", "/a") == {"n": 1}
    assert c.key_report()["0"]["stop_reason"] == "transport_ReadTimeout"


def test_accounts_skip_blank_and_duplicate_keys():
    env = {"MATCHSTAT_RAPIDAPI_KEY": "a", "RAPIDAPI_KEY_B": "a", "RAPIDAPI_KEY_BT": "bt", "RAPIDAPI_KEY_D": " ",
           "RAPIDAPI_KEY_K": "k", "RAPIDAPI_KEY_L": "l", "RAPIDAPI_KEY_M": "m",
           "RAPIDAPI_KEY_HBTBT": "h", "RAPIDAPI_KEY_TTTBT": "t"}
    assert m.accounts(env) == [("primary", "a"), ("BT", "bt"), ("K", "k"), ("L", "l"), ("M", "m"),
                               ("HBTBT", "h"), ("TTTBT", "t")]


def test_workflow_passes_every_key():
    for flow in ("matchstat-bulk-collect", "rank-weekly"):
        text = pathlib.Path(f".github/workflows/{flow}.yml").read_text()
        for name in m.KEY_ENVS[1:]:
            assert f"{name}: ${{{{ secrets.{name} }}}}" in text


def test_every_key_has_its_own_quota_row():
    from tbt.providers import quota_sample
    from tbt.services import admin_quotas
    slots = [name.replace("RAPIDAPI_KEY_", "") for name in m.KEY_ENVS[1:]]
    assert list(quota_sample.MATCHSTAT) == ["Main", *slots]
    assert all("matchstat" + slot in admin_quotas.POOLS for slot in slots)
    assert not [k for k in quota_sample.TENNIS_ACCOUNTS if k.endswith("TBT")]


def test_matchstat_daily_cap_is_50_per_key():
    daily = pathlib.Path(".github/workflows/matchstat-daily.yml").read_text()
    bulk = pathlib.Path(".github/workflows/matchstat-bulk-collect.yml").read_text()
    assert "-f max_requests=50 " in daily
    assert "default: '50'" in bulk
    assert '--max-requests "$IN_MAX" --keep 0 ' in bulk


def test_fifty_call_cap_and_zero_reserve():
    import pytest
    # The per-key ceiling cannot be exceeded, even if the quota header is high.
    clients = [client([R(200, {}, "99")] * 50, cap=50) for _ in range(9)]
    pool = m.KeyPool((str(i), c) for i, c in enumerate(clients))
    for _ in range(450):
        pool.get("x", "/a")
    with pytest.raises(m.Stop, match="all_keys_stopped"):
        pool.get("x", "/a")
    assert pool.attempts == 450
    assert all(c.attempts == 50 for c in clients)

    # Full free quota: the 50th response with remaining=0 is retained.
    guarded = m.Client("k", 50, 0, http=H([R(200, {"ok": True}, str(n))
                                          for n in range(49, -1, -1)]), sleep=lambda s: None)
    for _ in range(50):
        assert guarded.get("x", "/a") == {"ok": True}
    with pytest.raises(m.Stop, match="run_cap_reached"):
        guarded.get("x", "/a")
    assert guarded.attempts == guarded.http.calls == 50 and guarded.remaining == 0

    # When the provider quota runs out earlier, stop before another HTTP call.
    partial = m.Client("k", 50, 0, http=H([R(200, {}, "0")]), sleep=lambda s: None)
    assert partial.get("x", "/a") == {}
    with pytest.raises(m.Stop, match="provider_remaining_reached"):
        partial.get("x", "/a")
    assert partial.http.calls == 1

    # An already exhausted subscription must stop at the provider hard stop.
    exhausted = m.Client("k", 50, 0, http=H([R(429, {}, "0")]), sleep=lambda s: None)
    with pytest.raises(m.Stop, match="http_429"):
        exhausted.get("x", "/a")
    with pytest.raises(m.Stop, match="provider_remaining_reached"):
        exhausted.get("x", "/a")
    assert exhausted.http.calls == 1


def test_bounded_retry_and_reserve():
    import pytest
    from unittest.mock import Mock
    c = client([])
    c.remaining = 5
    c.http.get = Mock(side_effect=[m.httpx.ReadTimeout("timeout"), R(200, {"ok": 1})])
    assert c.get("draws", "/") == {"ok": 1} and c.attempts == 2
    for status, attempts in [(402, 1), (429, 1), (503, 2)]:
        c = client([R(status, {})] * 3)
        with pytest.raises(m.Stop):
            c.get("draws", "/")
        assert c.attempts == attempts
    c = client([R(503, {}, remaining="1")])
    with pytest.raises(m.Stop, match="provider_remaining_reached"):
        c.get("draws", "/")
    assert c.attempts == 1
    assert client([R(200, None)]).get("draws", "/") is None


def test_season_pinned_once_across_midnight():
    wf = pathlib.Path(".github/workflows/matchstat-daily.yml").read_text()
    assert wf.count('local_day="$(TZ=Europe/Bratislava date +%F)"') == 1
    assert wf.count('year="$season"') == 2


def _season_inputs(tmp_path):
    import json
    raw, out = tmp_path / "pool", tmp_path / "out"
    raw.mkdir(); out.mkdir()
    (raw / "draws-wta-1-2026.json").write_text(json.dumps({"singles": [
        {"player1": {"id": 11, "name": "Anna Gap"}, "player2": {"id": 22, "name": "Cleo Full"}}]}))
    past = {"data": [{"player1": {"id": 11}, "player2": {"id": 22},
                      "stats": {"player1": {"aces": 1}, "player2": {"aces": 0}}}]}
    return raw, out, _hist(tmp_path), past


def test_calls_left_by_the_current_season_go_to_the_previous_one(tmp_path):
    raw, out, hist, past = _season_inputs(tmp_path)
    state = {}
    c = m.Client("k", 10, 1, http=H([R(200, past), R(200, past)]), sleep=lambda s: None)
    rep = m.run_seasons(c, state, out, 2027, raw, hist, hist, "2027-01-01")
    assert rep["requests"] == 2 and rep["players"] == 2 and rep["matches_with_stats"] == 2
    assert {y: v["requests"] for y, v in rep["seasons"].items()} == {"2027": 1, "2026": 1}
    assert {f.name for f in out.iterdir()} == {"past-wta-11-2027.json", "past-wta-11-2026.json"}
    assert state["players"] == {"wta:11:2027": "2027-01-01", "wta:11:2026": "2027-01-01"}
    # The running season is asked again after two weeks, the finished one is not.
    c = m.Client("k", 10, 1, http=H([R(200, past)]), sleep=lambda s: None)
    rep = m.run_seasons(c, state, out, 2027, raw, hist, hist, "2027-02-01")
    assert {y: v["requests"] for y, v in rep["seasons"].items()} == {"2027": 1, "2026": 0}


def test_finished_season_closes_only_after_its_end(tmp_path):
    import json
    raw, out, hist, past = _season_inputs(tmp_path)
    for seen, today, asked in (("2026-12-16", "2026-12-31", 1), ("2026-12-31", "2027-01-10", 0),
                               ("2026-12-31", "2027-01-15", 1), ("2027-01-01", "2027-03-01", 0)):
        c = m.Client("k", 10, 1, http=H([R(200, past)] * asked), sleep=lambda s: None)
        rep = m.run_players(c, {"players": {"wta:11:2026": seen}}, out, 2026, raw, hist, today)
        assert rep["requests"] == asked, (seen, today)
    # Never asked first, although the other player has the same gap and the lower ID.
    (raw / "draws-wta-2-2026.json").write_text(json.dumps({"singles": [
        {"player1": {"id": 33, "name": "Anna Gap"}, "player2": {"id": 22, "name": "Cleo Full"}}]}))
    state = {"players": {"wta:11:2026": "2026-12-20"}}
    c = m.Client("k", 1, 0, http=H([R(200, past)]), sleep=lambda s: None)
    m.run_players(c, state, out, 2026, raw, hist, "2027-01-20")
    assert state["players"] == {"wta:11:2026": "2026-12-20", "wta:33:2026": "2027-01-20"}


def test_unanswered_request_never_closes_a_player(tmp_path):
    raw, out, hist, past = _season_inputs(tmp_path)
    state = {}
    for today, reply, asked in (("2027-01-02", R(404, {}), 1), ("2027-01-10", None, 0),
                                ("2027-01-20", R(200, past), 1), ("2027-03-01", None, 0)):
        c = m.Client("k", 10, 1, http=H([reply] if reply else []), sleep=lambda s: None)
        assert m.run_players(c, state, out, 2026, raw, hist, today)["requests"] == asked, today
    assert state["players"] == {"wta:11:2026": "2027-01-20"} and not state["players_unanswered"]


def test_previous_season_gets_nothing_without_calls_or_history(tmp_path):
    raw, out, hist, past = _season_inputs(tmp_path)
    c = m.Client("k", 10, 1, http=H([R(429, {})]), sleep=lambda s: None)
    rep = m.run_seasons(c, {}, out, 2027, raw, hist, hist, "2027-01-01")
    assert rep["stop_reason"] == "http_429" and list(rep["seasons"]) == ["2027"] and c.attempts == 1
    c = m.Client("k", 10, 1, http=H([R(200, past)]), sleep=lambda s: None)
    rep = m.run_seasons(c, {}, out, 2027, raw, hist, None, "2027-01-01")
    assert list(rep["seasons"]) == ["2027"] and rep["requests"] == 1


def test_season_queues_share_the_cap_of_each_key(tmp_path):
    raw, out, hist, past = _season_inputs(tmp_path)
    c = m.KeyPool([("A", m.Client("k", 1, 0, http=H([R(200, past)]), sleep=lambda s: None))])
    rep = m.run_seasons(c, {}, out, 2027, raw, hist, hist, "2027-01-01")
    assert rep["requests"] == 1 and rep["stop_reason"] == "all_keys_stopped"
    assert rep["seasons"]["2026"]["players"] == 0 and not (out / "past-wta-11-2026.json").exists()


def test_unknown_key_prevents_false_zero_total():
    from unittest.mock import Mock
    import pytest
    a, b = client([]), client([])
    a.remaining, b.remaining = 0, 3
    b.http.get = Mock(side_effect=m.httpx.ReadTimeout("timeout"))
    with pytest.raises(m.Stop):
        b.get("draws", "/")
    assert b.remaining is None and b.attempts == 2
    assert m.KeyPool([("B", a), ("L", b)]).remaining is None
