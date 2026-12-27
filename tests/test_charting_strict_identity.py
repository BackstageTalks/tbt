from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from link_offline_serve_return import OfflineMatch, _candidate_score, _chart_score, _CHART_PAIRS
from tbt.schemas import MatchRecord


DAY = datetime(2026, 3, 21, tzinfo=timezone.utc)
MCP = OfflineMatch("charting:bundle:m", "id", "atp", DAY.date(), "Anna A", "Bea B",
                   "Anna A", "Miami Masters", "hard", "qf", 3, {}, {},
                   chart_score=((6, 4, None), (6, 3, None)))
CDB = MatchRecord("c", "atp", DAY, "b", "Bea B", "a", "Anna A", surface="hard",
                  round_name="Quarterfinals", tournament="Miami", winner_id="a",
                  status="finished", best_of=3, stats={"p2_set1_games": 6, "p1_set1_games": 4})


def accepted(source=MCP, match=CDB):
    return _candidate_score(source, match, charting_mode="strict")[2]


@pytest.mark.parametrize("event,label,tour,code,round_name", [
    ("Miami Masters", "Miami, USA", "atp", "QF", "Quarterfinals"),
    ("Roland Garros", "French Open, Paris, France", "wta", "R128", "Round of 128"),
    ("Roland Garros", "Roland Garros, Men", "atp", "SF", "Semifinals"),
    ("Wimbledon", "Wimbledon, Women", "wta", "SF", "Semifinals"),
    ("Madrid Masters", "Madrid, Spain", "atp", "R64", "Round of 64"),
    ("Miami Masters", "Miami", "atp", "QF", "Quarterfinals"),
    ("Wimbledon", "Wimbledon, London, Great Britain", "atp", "SF", "Semifinals"),
    ("Roland Garros", "French Open", "wta", "R128", "Round of 128"),
    ("Madrid", "WTA 1000 Madrid", "wta", "R64", "Round of 64"),
])
def test_explicit_aliases(event, label, tour, code, round_name):
    assert accepted(replace(MCP, tournament=event, tour=tour, round_name=code),
                    replace(CDB, tournament=label, tour=tour, round_name=round_name))


@pytest.mark.parametrize("event,label", [
    ("Miami Masters", "Miami Challenger"),
    ("Miami", "Miami Challenger"),
    ("Miami", "Miami, USA, Qualifying"),
    ("Wimbledon", "Wimbledon, Women"),
    ("Roland Garros", "French Open, Paris, France, Qualifying"),
    ("Wimbledon", "Wimbledon, Manchester, Great Britain"),
    ("Tour Finals", "WTA Finals"),
    ("ATP Finals", "WTA Finals"),
    ("Madrid", "WTA 1000 Madrid"),
    ("Miami Masters", "Miami Masters USA"),
])
def test_no_event_token_matching(event, label):
    assert not accepted(replace(MCP, tournament=event), replace(CDB, tournament=label))


@pytest.mark.parametrize("change", [
    {"round_name": "1st Round Qualifying"}, {"round_name": None}, {"tour": "wta"},
    {"scheduled_at": DAY.replace(day=22)}, {"player2_name": "Ana A"},
    {"surface": "unknown"}, {"surface": "grass"}, {"winner_id": "b"},
    {"stats": {"p1_set1_games": 6}}, {"stats": {"total_games": 20}},
])
def test_identity_conflicts(change):
    assert not accepted(match=replace(CDB, **change))


def test_score_from_server_relative_points():
    first = "m,30,0,0,4,5,0-40,10,True,1,,,,2".split(",")
    last = "m,90,0,1,6,6,4-6,23,True,1,,,,2".split(",")
    assert _chart_score([first, last]) == (1, ((6, 4, None), (7, 6, 4)))
    last[6] = "5-5"
    with pytest.raises(ValueError):
        _chart_score([first, last])


def test_chart_score_reads_ordered_unique_points(tmp_path):
    import zipfile
    from link_offline_serve_return import _chart_results

    with zipfile.ZipFile(tmp_path / "example.zip", "w") as archive:
        archive.writestr("charting-m-points-2020s.csv", (
            "match_id,Pt,Set1,Set2,Gm1,Gm2,Pts,Gm#,TbSet,Svr,1st,2nd,Notes,PtWinner\n"
            "m,2,1,0,5,4,0-40,19,True,2,,,,1\n"
            "m,1,0,0,5,4,AD-40,10,True,1,,,,1\n"
            "bad,1,0,0,5,4,AD-40,10,True,1,,,,1\n"
            "bad,1,1,0,5,4,AD-40,20,True,1,,,,1\n"
        ))
    with zipfile.ZipFile(tmp_path / "example.zip") as archive:
        assert _chart_results(archive, "m") == {"m": (0, ((6, 4, None), (6, 4, None))), "bad": None}


def test_incomplete_score_rejected_and_complete_score_confirmed():
    assert not accepted(replace(MCP, chart_score=((6, 4, None),)))
    assert not accepted(replace(MCP, chart_conflict=True))
    stats = {**CDB.stats, "p1_set2_games": 3, "p2_set2_games": 6}
    _, evidence, ok = _candidate_score(MCP, replace(CDB, stats=stats), charting_mode="strict")
    assert ok and "exact_set_games" in evidence and "winner" in evidence
    assert not accepted(replace(MCP, round_name=""))


def test_reviewed_pair_count():
    assert {tour: len(pairs) for tour, pairs in _CHART_PAIRS.items()} == {"atp": 59, "wta": 24}


@pytest.mark.parametrize("tour,event,label", [
    (tour, event, label) for tour, pairs in _CHART_PAIRS.items() for event, label in sorted(pairs)
])
def test_reviewed_pairs_are_directional_and_tour_scoped(tour, event, label):
    source = replace(MCP, tournament=event, tour=tour)
    match = replace(CDB, tournament=label, tour=tour,
                    stats={**CDB.stats, "p1_set2_games": 3, "p2_set2_games": 6})
    assert accepted(source, match)
    assert not accepted(replace(source, tournament=label), replace(match, tournament=event))
    other = "wta" if tour == "atp" else "atp"
    if (event, label) not in _CHART_PAIRS[other]:
        assert not accepted(replace(source, tour=other), replace(match, tour=other))
    if {event, label} & {"Paris", "London", "Toronto", "Montreal"}:
        assert not accepted(source, replace(match, stats=CDB.stats))
        assert not accepted(replace(source, chart_score=()), match)
        derived = {**CDB.stats, "total_sets": 2, "p1_games_won": 7, "p2_games_won": 12}
        _, evidence, ok = _candidate_score(source, replace(match, stats=derived), charting_mode="strict")
        assert "exact_set_games_derived" in evidence and not ok


@pytest.mark.parametrize("tour,event,label", [
    ("atp", "Paris Masters", "Paris Challenger"), ("atp", "Queens Club", "London ITF"),
    ("atp", "Canada Masters", "Toronto, Canada"), ("wta", "Toronto", "Montreal, Canada"),
    ("wta", "Adelaide 2", "Adelaide"), ("wta", "Chicago 2", "Chicago"),
    ("wta", "Yarra Valley", "Melbourne"), ("wta", "WTA Finals", "Fort Worth"),
    ("wta", "WTA Finals", "Indian Wells Finals"), ("atp", "Tour Finals", "WTA Finals"),
])
def test_unlisted_events_stay_in_review(tour, event, label):
    match = replace(CDB, tournament=label, tour=tour,
                    stats={**CDB.stats, "p1_set2_games": 3, "p2_set2_games": 6})
    assert not accepted(replace(MCP, tournament=event, tour=tour), match)


def test_same_bare_city_also_requires_direct_set_scores():
    source = replace(MCP, tournament="Montreal", tour="wta")
    match = replace(CDB, tournament="Montreal", tour="wta")
    assert not accepted(source, match)
    assert accepted(source, replace(match, stats={**CDB.stats, "p1_set2_games": 3, "p2_set2_games": 6}))
