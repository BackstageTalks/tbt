from copy import deepcopy
from datetime import datetime, timedelta, timezone
import gzip
import json
from pathlib import Path

import pytest

import pulse_breakpoints as pb
from import_offline_linked_serve_return import ALLOWED

AT = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)


def stats(**extra):
    return {"p1_set1_games": 6, "p2_set1_games": 4, "p1_set2_games": 7, "p2_set2_games": 5, "total_sets": 2,
            "total_games": 22, "p1_games_won": 13, "p2_games_won": 9, "p1_return_break_points_converted_count": 3,
            "p2_return_break_points_converted_count": 1, **extra}


def match(i="m", one="José Núñez", two="Ben Hill", at=AT, **extra):
    return {"match_id": i, "scheduled_at": at, "player1_name": one, "player2_name": two, "stats": stats(**extra)}


def event(home="Jose Nunez", away="Ben Hill", pct=(43, 25), sets=((6, 7), (4, 5))):
    return {"home": home, "away": away, "createdAt": AT.isoformat().replace("+00:00", "Z"),
            "metrics": {"breakPointConversionPct": {"home": pct[0], "away": pct[1]}},
            "statistics": {"sets": {"home": list(sets[0]), "away": list(sets[1])}}}


@pytest.fixture(autouse=True)
def no_minimum(monkeypatch):
    monkeypatch.setattr(pb, "MIN_CHECKED", 0)


def staged(row, *matches):
    return pb.select({"e": row}, list(matches))[0]


FULL = {"p1_break_point_return_win": .43, "p2_break_point_serve_win": .57,
        "p2_break_point_return_win": .25, "p1_break_point_serve_win": .75}


def test_fills_both_sides_and_follows_the_player_order():
    assert staged(event(), match()) == [{"match_id": "m", "stats": FULL}]
    swapped = event("Hill Ben", "Nunez Jose", (25, 43), ((4, 5), (6, 7)))
    assert staged(swapped, match())[0]["stats"] == FULL
    assert set(FULL) <= ALLOWED


def test_zero_and_unconfirmed_breaks_stay_empty():
    assert set(staged(event(pct=(43, 0)), match())[0]["stats"]) == {"p1_break_point_return_win", "p2_break_point_serve_win"}
    assert staged(event(pct=(43, 0)), match(p1_return_break_points_converted_count=0)) == []
    assert staged(event(pct=(43, 0)), match(p1_return_break_points_converted_count=None)) == []


def test_existing_values_stay_and_a_contradiction_adds_nothing():
    both = dict(p2_break_point_return_win=.25, p1_break_point_serve_win=.75)
    assert set(staged(event(), match(p1_break_point_return_win=.4286, **both))[0]["stats"]) == {"p2_break_point_serve_win"}
    assert staged(event(), match(p2_break_point_serve_win=.8, **both)) == []


def test_opposite_deciding_set_is_refused():
    three = match(total_sets=3, total_games=31, p1_games_won=19, p2_games_won=12)
    assert staged(event(sets=((6, 7, 6), (4, 5, 3))), three)[0]["stats"] == FULL
    assert staged(event(sets=((6, 7, 3), (4, 5, 6))), three) == []


@pytest.mark.parametrize("extra", [
    {"p1_break_points_won": .3}, {"p1_break_point_return_win_total_n": 10},
    {"p2_break_point_serve_win_total_n": 10, "p2_break_point_serve_win_won_n": 7},
    {"p1_return_break_points_converted_count": 5}])  # 5 breaks can not give 43 %
def test_other_stored_break_point_evidence_must_agree(extra):
    assert set(staged(event(), match(**extra))[0]["stats"]) == {"p2_break_point_return_win", "p1_break_point_serve_win"}


@pytest.mark.parametrize("row", [
    event(home="Other Man"), event(home="A/B"), event(pct=(None, 25)), event(pct=(101, 25)),
    event(sets=((6, 7), (3, 5))), event(sets=((6,), (4,))), event(sets=((6, 7, 1), (4, 5, 0)))])
def test_wrong_player_doubles_value_or_score_is_refused(row):
    assert staged(row, match()) == []


def test_time_and_ambiguous_identity_are_refused():
    assert staged(event(), match(at=AT + timedelta(hours=37))) == []
    assert staged(event(), match("a"), match("b", at=AT + timedelta(hours=5))) == []
    assert pb.select({"1": event(), "2": event()}, [match()])[0] == []


def test_poor_agreement_stops_and_little_proof_adds_nothing(monkeypatch):
    known = dict(p1_break_point_return_win=.9, p2_break_point_return_win=.9)
    with pytest.raises(ValueError):
        pb.select({"e": event()}, [match(**known)])
    monkeypatch.setattr(pb, "MIN_CHECKED", 100)
    rows, counts = pb.select({"e": event()}, [match()])
    assert rows == [] and counts["held_back"] == 1


def test_archive_reads_recent_bet365_results_of_one_commit():
    calls = []

    def call(*args):
        calls.append(args[-1])
        if args[-1].endswith("commits/main"):
            return b'{"sha":"c1"}'
        if "git/trees" in args[-1]:
            names = ["2026-12-20-101010-bet365-000", "2026-10-01-101010-bet365-000", "2026-12-20-101010-ps3838-000"]
            return json.dumps({"tree": [{"path": pb.FOLDER + n + ".json.gz"} for n in names]}).encode()
        return gzip.compress(json.dumps({"book": "bet365", "feed": "results",
                                         "pages": [{"rows": [{"eventId": 1}]}]}).encode())
    assert pb.archive(AT, call) == ("c1", 1, {"1": {"eventId": 1}})
    assert calls[-1].endswith("?ref=c1") and len(calls) == 3


def test_workflow_route_is_manual_main_only_and_carries_provenance():
    text = (Path(__file__).resolve().parents[1] / ".github/workflows/cdb-staged-stats-import.yml").read_text(encoding="utf-8")
    route = text.split('if [[ "${PULSE_MODE:-off}" != off ]]; then', 1)[1].split("exit 0", 1)[0]
    assert "workflow_dispatch" in route and "refs/heads/main" in route and "itf_staging_auto.py window" in route
    assert text.count("scripts/pulse_breakpoints.py --history-dir") == 1 and "pulse-provenance.json" in text
