from types import SimpleNamespace
import pytest
from tbt.data.tennis_score import normalize_score, same_sets, compare_evidence, complete
from cdb_sackmann_waves import independent
from cdb_sackmann_waves import large_conflict_sides


@pytest.mark.parametrize("field,old,new,severe", [
    ("aces", 2, 4, False), ("double_faults", 4, 1, True),
    ("service_points_won", .70, .65, False), ("service_points_won", .70, .649, True),
    ("service_points_total", 100, 105, False), ("service_points_total", 100, 94, True),
    ("return_points_won", .6, .3, False),
])
def test_large_conflict_is_attributed_to_server(field, old, new, severe):
    key = "p2_" + field
    assert large_conflict_sides({key: old}, {key: new}, {key}) == ({"p2"} if severe else set())


@pytest.mark.parametrize("spelling", ["7-6(5)", "7-6", "7:6", "76"])
def test_tiebreak_formats(spelling):
    assert same_sets(normalize_score(spelling),normalize_score("7-6"))


def test_tiebreak_points_and_orientation():
    assert not same_sets(normalize_score("7-6(5)"),normalize_score("7-6(4)"))
    assert same_sets(normalize_score("6:7(5)",winner_first=False),normalize_score("76(5)"))
    score=normalize_score("6-2 2-6 [10-8]")
    assert complete(score,3) and score.match_tiebreaks==(2,)
    assert not complete(normalize_score("6-4 3-2"),3)
    assert not complete(normalize_score("6-4 RET"),3)


def match(stats, termination=""):
    return SimpleNamespace(stats=stats,player1_id="w",player2_id="l",winner_id="w",best_of=3,
                           status="finished",provider_payload={"_tbt_termination":{"reason":termination}})


def test_partial_sets_never_override_contradictory_evidence():
    row={"score":"6-2 6-4","best_of":"3","w_SvGms":"9","l_SvGms":"9"}
    stats={"total_sets":2,"total_games":18}
    assert compare_evidence(row,match(stats))[0]=="B"
    assert compare_evidence(row,match(dict(stats,p1_set1_games=5)))[0] is None
    assert compare_evidence(dict(row,w_SvGms="8"),match(stats))[0] is None
    assert compare_evidence(row,match({"total_sets":2}))[0] is None
    assert compare_evidence(row,match(dict(stats,p1_set1_games=2,p2_set1_games=6,
                                           p1_set2_games=4,p2_set2_games=6)))[1]=="orientation_reversed"


def test_retirement_requires_both_sources_and_full_played_score():
    row={"score":"6-2 1-3 RET","best_of":"3"}
    stats={"total_sets":2,"p1_set1_games":6,"p2_set1_games":2,"p1_set2_games":1,"p2_set2_games":3}
    assert compare_evidence(row,match(stats,"retired"))[0]=="C"
    assert compare_evidence(row,match(stats))[0] is None
    for status in ("W/O","DEF"):
        assert compare_evidence(dict(row,score=status),match(stats))[0] is None


def test_match_tiebreak_needs_independent_points():
    row={"score":"6-2 2-6 [10-8]","best_of":"3"}
    stats={"total_sets":3,"total_games":17,"p1_set1_games":6,"p2_set1_games":2,
           "p1_set2_games":2,"p2_set2_games":6,"p1_set3_games":1,"p2_set3_games":0,
           "p1_set3_tiebreak_points":10,"p2_set3_tiebreak_points":8}
    assert compare_evidence(row,match(stats))[0]=="A"
    assert compare_evidence(row,match(dict(stats,p2_set3_tiebreak_points=7)))[0] is None


def test_target_cannot_attest_its_own_player_links():
    proof=[("target","t1","s1","c1"),("other","t2","s2","c2")]
    assert not independent(proof,"target")
    assert independent(proof+[("third","t3","s3","c3")],"target")
    assert not independent([("a","t1","s1","c1"),("b","t2","s1","c1")],"target")


def test_deciding_set_derived_only_from_canonical_side_totals():
    row={"score":"6-2 2-6 7-5","best_of":"3"}
    stats={"total_sets":3,"p1_games_won":15,"p2_games_won":13,"p1_set1_games":6,
           "p2_set1_games":2,"p1_set2_games":2,"p2_set2_games":6}
    assert compare_evidence(row,match(stats))==("A","exact_set_games_derived")
    assert compare_evidence(row,match(dict(stats,p2_games_won=14)))[0] is None
    assert compare_evidence(row,match(dict(stats,p2_games_won=None)))[0] is None

@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("known_games", [None, 6])
def test_partial_set_tiebreak_evidence_independent_of_game_counts(reverse, known_games):
    row={"score":"7-6(5) 6-2","best_of":"3","w_SvGms":"11","l_SvGms":"10"}
    m=match({"total_sets":2,"total_games":21})
    if reverse:
        m.player1_id,m.player2_id="l","w"
    loser=1 if reverse else 2
    m.stats[f"p{loser}_set1_games"]=known_games
    key=f"p{loser}_set1_tiebreak_points"
    m.stats[key]=3
    assert compare_evidence(row,m)==(None,"tiebreak_points_differ")
    m.stats[key]=5
    assert compare_evidence(row,m)[0]=="B"
    m.stats[key]=None
    assert compare_evidence(row,m)[0]=="B"
    m.stats[key]="5"
    assert compare_evidence(row,m)==(None,"invalid_canonical_score")
