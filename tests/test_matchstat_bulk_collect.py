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
    return m.Client("k", cap, 1, budget=lambda: None, http=H(seq), sleep=lambda s: None)


def test_stop_on_429(tmp_path):
    c = client([R(429, {})])
    rep = m.run(c, {}, tmp_path, 2026, ["atp"], "2026-12-11")
    assert rep["stop_reason"] == "http_429" and rep["requests"] == 1


def test_missing_header_stops(tmp_path):
    c = client([R(200, {"data": []}, remaining=None)])
    assert m.run(c, {}, tmp_path, 2026, ["atp"], "2026-12-11")["stop_reason"] == "provider_remaining_header_missing"


def test_calendar_then_draw_and_no_repeat(tmp_path):
    cal = {"data": [{"id": 5, "date": "2026-11-01"}, {"id": 6, "date": "2026-12-10"}], "hasNextPage": False}
    draw = {"data": [{"player1": {}, "player2": {}, "stats": {}}]}
    state = {}
    c = client([R(200, cal), R(200, draw)])
    rep = m.run(c, state, tmp_path, 2026, ["atp"], "2026-12-11")
    assert rep["requests"] == 2 and rep["draw_with_stats"] == 1
    c2 = client([])
    assert m.run(c2, state, tmp_path, 2026, ["atp"], "2026-12-11")["requests"] == 0


def test_run_cap(tmp_path):
    c = client([R(200, {"data": [{"id": i, "date": "2026-01-01"} for i in range(5)]})], cap=1)
    assert m.run(c, {}, tmp_path, 2026, ["atp"], "2026-12-11")["stop_reason"] == "run_cap_reached"
