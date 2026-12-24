from datetime import datetime, timezone
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pbp_archive as p  # noqa: E402
from tbt.providers.budget import RequestBudgetExceeded  # noqa: E402
from tbt.providers.shared_budget import ITF_CANDIDATE  # noqa: E402

NOW = datetime(2026, 12, 24, 21, 30, tzinfo=timezone.utc)
GAME = {"game": 1, "score": {"serving": 1, "scoring": 1, "homeScore": 1, "awayScore": 0},
        "points": [{"homePoint": h, "awayPoint": "0", "pointDescription": 0, "homePointType": 1, "awayPointType": 5}
                   for h in ("15", "30", "40")]}
PAYLOAD = {"pointByPoint": [{"set": 1, "games": [GAME]}]}


def row(event="5", level="ITF Men", stats=None, marker=None, day=1, **extra):
    context = {"_tbt_provider_event_id": event, "_tbt_event_identity": {"event_id": event, "home": "2", "away": "1"}}
    if marker:
        context["_tbt_tennisapi_pbp"] = {"status": marker}
    stats = {"p1_aces": 1, "p1_service_points_total_n": 0, "p2_service_points_total_n": 4, "tiebreak_sets": 0} if stats is None else stats
    return {"scheduled_at": datetime(2026, 12, day, tzinfo=timezone.utc), "tournament_level": level, "status": "finished",
            "player1_id": "1", "player2_id": "2", "player1_name": "A", "player2_name": "B", "stats_json": json.dumps(stats),
            "provider_context_json": json.dumps(context)} | extra


class State:
    def __init__(self):
        self.data, self.files, self.saves = {}, {}, 0

    def archive(self, name, obj):
        assert name not in self.files
        self.files[name] = obj

    def save(self):
        self.saves += 1


class Answer:
    def __init__(self, status, body=None):
        self.status_code, self.body = status, body

    def json(self):
        return self.body


class Client:
    def __init__(self, *answers):
        self.answers, self.itf, self.urls, self.attempts = list(answers), [], [], 0

    def get(self, url):
        self.itf.append(ITF_CANDIDATE.get())
        self.urls.append(url)
        answer = self.answers.pop(0)
        self.attempts += not (isinstance(answer, RequestBudgetExceeded) and not hasattr(answer, "response"))
        if isinstance(answer, Exception):
            raise answer
        return answer


def run(state, client, items, calls=100, clock=lambda: NOW):
    return p.collect(state, client, items, NOW, calls, clock)


def item(event, **extra):
    return p.candidate(row(event, **extra), NOW)


def test_only_matches_that_can_have_points_and_miss_break_points():
    assert item("5")["serve"] == [4, 0]     # home is player 2 of the CDB
    full = {"p1_aces": 1, p.BP[0]: 3, p.BP[1]: 2}
    for bad in (row(stats={}), row(stats=full), row(stats={"p1_aces": 1, "p1_service_points_total_n": 4}), row(level="ATP"), row(marker="unavailable"), row(status="canceled"),
                row(player1_name="A/C"), row(player1_id="9"), row(day=25)):
        assert p.candidate(bad, NOW) is None
    # The old marker holds only counts, so its points must be read once more.
    assert p.candidate(row(marker="available"), NOW)


def test_queue_order_duplicates_and_stored(tmp_path):
    import pandas as pd
    rows = [row("1", day=1), row("2", day=3), row("3", level="Challenger", day=2), row("4"), row("4"), row("6")]
    pd.DataFrame(rows).to_parquet(tmp_path / "history-2026.parquet")
    assert [i["id"] for i in p.queue([tmp_path / "history-2026.parquet"], {6}, NOW)] == [3, 2, 1]


def test_points_are_stored_empty_is_remembered_and_budget_ends_the_run():
    state, client = State(), Client(Answer(200, PAYLOAD), Answer(204), RequestBudgetExceeded("x"))
    report = run(state, client, [item("5", level="Challenger"), item("6"), item("7"), item("8")])
    assert (report["status"], report["calls"], report["stored"], report["empty"], report["agrees"]) == ("daily_budget", 2, 1, 1, 1)
    assert client.itf == [False, True, True] and ITF_CANDIDATE.get() is False
    assert state.data == {"verified": [5], "review": [], "empty": [6]}
    (stored,), = [f["matches"] for f in state.files.values()]
    assert stored["sets"] == [[1, [[1, 1, 1, 1, 0, "15:0:0:1:5 30:0:0:1:5 40:0:0:1:5"]]]]


def test_failed_answers_stay_in_the_queue_and_stop_the_run():
    state = State()
    report = run(state, Client(*[Answer(500)] * 9), [item(str(n)) for n in range(1, 10)])
    assert (report["status"], report["calls"]) == ("provider_errors", p.MAX_ERRORS)
    assert state.data == {"verified": [], "review": [], "empty": []} and not state.files


def test_run_cap_and_other_match():
    state = State()
    report = run(state, Client(Answer(200, PAYLOAD | {"eventId": 99}), Answer(200, PAYLOAD)), [item(n) for n in "123"], 2)
    assert (report["status"], state.data["verified"]) == ("run_cap", [2])


def test_difference_from_the_cdb_is_reported():
    assert p.check(PAYLOAD, item("5") | {"serve": [5, 0]}) == "differs"
    assert p.check(PAYLOAD, item("5") | {"tiebreaks": 1}) == "tiebreak"
    assert p.check({"pointByPoint": []}, item("5")) == "not_replayed"


def test_paid_answer_that_came_with_a_stop_is_counted_and_kept():
    state, stop = State(), RequestBudgetExceeded("reserve reached")
    stop.response = Answer(200, PAYLOAD)
    report = run(state, Client(stop, Answer(200, PAYLOAD)), [item("1"), item("2")])
    assert (report["status"], report["calls"], state.data["verified"]) == ("daily_budget", 1, [1])


def test_unverified_points_are_kept_apart_and_not_bought_again():
    state = State()
    run(state, Client(Answer(200, PAYLOAD), Answer(200, {"pointByPoint": []})), [item("1") | {"serve": [5, 0]}, item("2")])
    assert state.data == {"verified": [], "review": [1], "empty": []}      # an empty 200 proves nothing, 2 is asked again
    assert [m["check"] for f in state.files.values() for m in f["matches"]] == ["differs"]


def test_window_in_winter_and_summer():
    at = lambda month, hour, minute: datetime(2026, month, 24, hour, minute, tzinfo=timezone.utc)
    assert [p.in_window(at(12, *t)) for t in ((20, 59), (21, 0), (22, 4), (22, 5), (22, 10), (9, 0))] == [False, True, True, False, False, False]
    assert [p.in_window(at(7, *t)) for t in ((19, 59), (20, 0), (22, 4), (22, 5), (22, 10))] == [False, True, True, False, False]


def test_run_stops_when_the_window_closes():
    times = iter([NOW, NOW, datetime(2026, 12, 24, 22, 5, tzinfo=timezone.utc)])
    client = Client(Answer(200, PAYLOAD), Answer(200, PAYLOAD))
    assert run(State(), client, [item("1"), item("2")], clock=lambda: next(times))["status"] == "outside_window"
    assert client.attempts == 1


def test_the_real_adapter_hands_over_the_paid_answer(monkeypatch):
    import httpx
    import pytest
    from tbt.providers import guarded_rapidapi as g
    monkeypatch.setattr(g, "_enforce_provider_day_hard_stop", lambda: None)

    class Budget:
        def __call__(self):
            pass

        def close(self):
            pass
    for headers in ({}, {"x-ratelimit-requests-remaining": "400"}):
        with g.GuardedRapidApiHttp("k", p.HOST, budget=Budget()) as client:
            client.client = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=PAYLOAD, headers=headers)))
            with pytest.raises(RequestBudgetExceeded) as error:
                client.get(f"https://{p.HOST}/x")
            assert error.value.response.json() == PAYLOAD and client.attempts == 1
