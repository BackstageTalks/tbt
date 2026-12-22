import pytest

import apish_budget_replay as replay
from test_apish_cdb_pilot import A, src
from test_apish_priority import eligible


def page(offset, match, nxt=None):
    data = {"player": {"name": "John Smith"}, "matches": [match], "next_offset": nxt}
    return {"responses": {f"history/atp/1/{offset}": data}}


def test_only_selected_responses_unlock_continuations(monkeypatch):
    observed = []

    class FirstAvailable:
        def __init__(self, rows):
            self.names = {"1": "John Smith"}

        def pick(self, candidates, limit):
            assert len(candidates) <= 1
            return candidates[:limit]

        def observe(self, pid, data, matched_ids):
            observed.append(matched_ids)

    monkeypatch.setattr(replay.priority, "Planner", FirstAvailable)
    pages = [page(0, src(), 500), page(500, src()), page(1000, src(stats=dict(A, aces=7)))]
    result = replay.compare([eligible()], pages, 3)
    assert observed == [{"m"}, {"m"}]
    assert not result["equal_spend"]
    assert result["old"]["values"] == 0
    assert result["proposed"] == {"responses": 2, "first": 1, "values": 5, "completed": 1}


def test_budget_must_use_archived_chunks():
    chunk = {"responses": {**page(0, src())["responses"], **page(500, src())["responses"]}}
    with pytest.raises(ValueError, match="boundary"):
        replay.compare([eligible()], [chunk], 1)
    with pytest.raises(ValueError, match="duplicate"):
        replay.compare([eligible()], [chunk, chunk], 2)


def test_real_planner_sees_only_initial_cursor_and_cdb_targets():
    pages = [page(500, src(), 1000), page(1000, src(stats=dict(A, aces=7)))]
    result = replay.compare([eligible()], pages, 1)
    assert result["carried_cursors"] == 1
    assert result["equal_spend"]
    assert result["old"] == result["proposed"] == {
        "responses": 1, "first": 0, "values": 5, "completed": 1}
