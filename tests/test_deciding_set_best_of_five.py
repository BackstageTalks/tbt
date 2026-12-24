from datetime import datetime, timezone

import pytest

from tbt.models.feature_builder import FeatureBuilder
from tbt.providers.score import parse_event_score
from tbt.schemas import MatchRecord

A, B = (6, 4), (4, 6)


@pytest.mark.parametrize("sets, best_of, expected", [
    ([A, A], None, 0), ([A, B, A], None, 1), ([A, B, A], 3, 1),
    ([A, A, A], None, 0), ([A, A, A], 5, 0),
    ([A, B, A, A], None, 0), ([A, B, A, B, A], None, 1), ([A, B, A, B, A], 5, 1),
])
def test_decider_follows_sets_even_without_best_of(sets, best_of, expected):
    home = {f"period{i}": h for i, (h, _) in enumerate(sets, 1)}
    away = {f"period{i}": a for i, (_, a) in enumerate(sets, 1)}
    home["current"] = sum(h > a for h, a in sets)
    away["current"] = sum(a > h for h, a in sets)
    score = parse_event_score({"homeScore": home, "awayScore": away},
                              home_is_player1=True, best_of=best_of)
    assert score["deciding_set"] == expected


@pytest.mark.parametrize("loser, stored, expected", [
    (0, 1.0, 0.0), (1, 0.0, 0.0), (2, 0.0, 1.0), (2, None, None),
])
def test_model_reads_stored_best_of_five_flag_correctly(loser, stored, expected):
    stats = {"p1_sets_won": 3.0, "p2_sets_won": float(loser),
             "total_sets": 3.0 + loser, "deciding_set": stored}
    match = MatchRecord("m", "atp", datetime(2024, 1, 15, tzinfo=timezone.utc),
                        "1", "A", "2", "B", surface="hard", winner_id="1",
                        status="finished", best_of=5, stats=stats)
    builder = FeatureBuilder()
    builder.update(match)
    played = [item.deciding_set_played for item in _items(builder)]
    assert played and set(played) == {expected}
    assert match.stats["deciding_set"] == stored


def _items(builder):
    states = [state for value in vars(builder).values() if isinstance(value, dict)
              for state in value.values()]
    names = lambda state: list(getattr(state, "__dict__", ())) + list(getattr(state, "__slots__", ()))
    return [item for state in states for name in names(state)
            if hasattr(getattr(state, name), "__iter__")
            for item in getattr(state, name) if hasattr(item, "deciding_set_played")]
