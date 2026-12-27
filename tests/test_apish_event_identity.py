from datetime import datetime, timezone
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from apish_event_identity import exact_event


MATCH = dict(tournament="Miami Masters", date="2025-03-19", round="R128",
             surface="Hard", best_of=3, score="6-7(3) 7-6(5) 6-4")
ROW = dict(scheduled_at=datetime(2025, 3, 19, 17, tzinfo=timezone.utc), tournament="Miami, USA",
           status="finished", round_name="Round of 128", best_of=3, tour="atp", surface="hard",
           winner_id="b", player1_id="a", player2_id="b",
           stats_json='{"p2_set1_tiebreak_points":3,"p1_set2_tiebreak_points":5}')


def test_date_labels_and_tiebreaks():
    assert exact_event(MATCH, ROW)
    assert exact_event(MATCH | {"surface": "IHard"}, ROW | {"surface": "indoor_hard", "best_of": None})
    assert exact_event(MATCH, ROW | {"stats_json": "{}", "winner_id": "a", "round_name": "r128"})
    assert exact_event(MATCH | {"round": "Q1"}, ROW | {"round_name": "q1"})


@pytest.mark.parametrize("changes", [
    {"tour": "wta"}, {"status": "retired"}, {"tournament": "Miami Challenger"},
    {"tournament": "Miami Masters, USA"}, {"tournament": "Miami, Spain"},
    {"scheduled_at": datetime(2025, 3, 20)}, {"surface": "clay"}, {"surface": "unknown"},
    {"round_name": "q1"}, {"round_name": ""}, {"best_of": 5}, {"winner_id": "c"},
    {"stats_json": '{"p2_set1_tiebreak_points":4}'},
    {"stats_json": '{"p1_set2_tiebreak_points":4}'},
    {"stats_json": "not json"},
])
def test_canonical_conflicts(changes):
    assert not exact_event(MATCH, ROW | changes)


@pytest.mark.parametrize("changes", [
    {"tournament": "Miami"}, {"date": "2025-03-18"}, {"round": "Q1"}, {"surface": ""},
    {"score": "6-4(4) 6-3"}, {"score": "6-4 RET"}, {"score": "6-4"}, {"best_of": None},
])
def test_source_conflicts(changes):
    assert not exact_event(MATCH | changes, ROW)
