from datetime import datetime, timezone
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pbp_archive as p  # noqa: E402
from tbt.providers.budget import RequestBudgetExceeded  # noqa: E402
from tbt.providers.shared_budget import ITF_CANDIDATE  # noqa: E402

NOW = datetime(2026, 12, 24, tzinfo=timezone.utc)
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
        self.answers, self.itf, self.urls = list(answers), [], []

    def get(self, url):
        self.itf.append(ITF_CANDIDATE.get())
        self.urls.append(url)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def item(event, **extra):
    return p.candidate(row(event, **extra), NOW)


def test_only_matches_that_can_have_points_and_miss_break_points():
    assert item("5")["serve"] == [4, 0]     # home is player 2 of the CDB
    full = {"p1_aces": 1, p.BP[0]: 3, p.BP[1]: 2}
    for bad in (row(stats={}), row(stats=full), row(level="ATP"), row(marker="unavailable"), row(status="canceled"),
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
    report = p.collect(state, client, [item("5", level="Challenger"), item("6"), item("7"), item("8")], NOW, 100)
    assert (report["status"], report["calls"], report["stored"], report["empty"], report["agrees"]) == ("daily_budget", 2, 1, 1, 1)
    assert client.itf == [False, True, True] and ITF_CANDIDATE.get() is False
    assert state.data == {"done": [5], "empty": [6]}
    (stored,), = [f["matches"] for f in state.files.values()]
    assert stored["sets"] == [[1, [[1, 1, 1, 1, 0, "15:0:0:1:5 30:0:0:1:5 40:0:0:1:5"]]]]


def test_failed_answers_stay_in_the_queue_and_stop_the_run():
    state = State()
    report = p.collect(state, Client(*[Answer(500)] * 9), [item(str(n)) for n in range(1, 10)], NOW, 100)
    assert (report["status"], report["calls"]) == ("provider_errors", p.MAX_ERRORS)
    assert state.data == {"done": [], "empty": []} and not state.files


def test_run_cap_and_other_match():
    state = State()
    report = p.collect(state, Client(Answer(200, PAYLOAD | {"eventId": 99}), Answer(200, PAYLOAD)), [item(n) for n in "123"], NOW, 2)
    assert (report["status"], state.data["done"]) == ("run_cap", [2])


def test_difference_from_the_cdb_is_reported():
    assert p.check(PAYLOAD, item("5") | {"serve": [5, 0]}) == "differs"
    assert p.check(PAYLOAD, item("5") | {"tiebreaks": 1}) == "not_compared"
    assert p.check({"pointByPoint": []}, item("5")) == "not_replayed"
