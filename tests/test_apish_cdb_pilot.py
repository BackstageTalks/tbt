import json

import apish_cdb_pilot as pilot

A = dict(aces=5, double_faults=2, serve_points=60, first_serves_in=40, first_serve_points_won=30,
         second_serve_points_won=10, break_points_saved=2, break_points_faced=3)
B = dict(A, aces=1, first_serve_points_won=20, break_points_saved=3, break_points_faced=6)


def cdb(i, stats, winner="1", level="ATP 500", p1=("1", "John Smith"), p2=("2", "Adam Brown")):
    return pilot.slim({"match_id": i, "tour": "atp", "scheduled_at": "2025-03-05T10:00:00Z", "winner_id": winner,
                       "player1_id": p1[0], "player2_id": p2[0], "player1_name": p1[1], "player2_name": p2[1],
                       "tournament_level": level, "stats_json": json.dumps(stats)})


def src(**kw):
    return {"date": "2025-03-03", "result": "win", "score": "6-4 6-4", "level_name": "itf",
            "opponent": {"name": "Adam Brown"}, "stats": A, "opponent_stats": B, **kw}


def go(rows, matches, limit=1):
    return pilot.run(rows, "k", limit, lambda key, name, tour: (
        {"player": {"name": name}, "matches": matches, "credits_used": 1}, "ok"))


def test_fills_only_nulls_in_right_orientation():
    full = pilot.derive(A, B)
    assert full["service_points_won"] == 40 / 60 and full["return_points_won"] == 0.5
    assert full["break_point_return_win"] == 0.5
    r = go([cdb("m", {"p1_aces": 5, "p2_aces": 1})], [src(), src()])
    assert r["counts"]["new_values"] == 14 and r["counts"]["matches_filled"] == 1 and r["counts"]["duplicate"] == 1
    assert r["filled_by_group"] == {"main tour": 1} and r["credits"] == 1


def test_rejects_conflicts():
    assert go([cdb("m", {"p1_aces": 15})], [src()])["counts"]["value_conflict"] == 1
    assert go([cdb("m", {}, winner="2")], [src()])["counts"]["winner_or_score_conflict"] == 1
    assert go([cdb("m", {"p1_games_won": 12, "p2_games_won": 9})], [src()])["counts"]["winner_or_score_conflict"] == 1
    assert go([cdb("m", {}), cdb("n", {})], [src()])["counts"]["ambiguous"] == 1
    assert go([cdb("m", {})], [src(date="2025-01-03")])["counts"]["not_in_cdb"] == 1
    assert go([cdb("m", {})], [src(stats=None)])["counts"]["no_stats"] == 1


def test_call_cap_and_stop():
    rows = [cdb(str(i), {}, p1=(f"a{i}", f"Player {chr(97 + i % 26) * 3} {chr(97 + i // 26) * 3}")) for i in range(60)]
    seen = []

    def get(key, name, tour):
        seen.append(name)
        return None, "HTTP_404"
    assert pilot.run(rows, "k", 500, get)["credits"] == len(seen) == pilot.MAX_CALLS

    def refuse(*_):
        raise pilot.Stop("HTTP_402")
    assert pilot.run(rows, "k", 5, refuse)["stopped"] == "HTTP_402"


def test_invalid_reasons():
    nulls = {k: None for k in A}
    cases = {"all_null": nulls, "some_null": dict(A, aces=None), "not_integer": dict(A, aces="5"),
             "all_zero": {k: 0 for k in A}, "serve_split": dict(A, first_serves_in=70),
             "aces_or_double_faults": dict(A, double_faults=30), "break_points": dict(A, break_points_saved=9)}
    for reason, stats in cases.items():
        r = go([cdb("m", {})], [src(stats=stats)])
        assert r["invalid_by_reason"] == {reason: 1} and r["invalid_by_level_reason"] == {"itf:" + reason: 1}


def test_main_tour_only_selection_and_gap_table():
    rows = [cdb("i", {}, level="ITF Men", p1=("9", "Itf Player")), cdb("c", {}, level="Challenger", p1=("8", "Chall Player")),
            cdb("m", {"p1_aces": 1, "p2_aces": 0})]
    assert {p for p, _, _ in pilot.choose(rows, 30)} == {"1", "2"}
    g = pilot.main_tour_gaps(rows)["atp 2025"]
    assert g["n"] == g["incomplete"] == 1 and g["aces"] == 0 and g["double_faults"] == 1


def test_strict_history_requires_score_and_retracts_disputed_duplicates():
    from collections import Counter
    from tennis_collect import strict_history
    r = cdb("m", dict(total_sets=2, p1_set1_games=6, p1_set2_games=6,
                      p2_set1_games=4, p2_set2_games=4))
    evidence, conflicts, counts = {}, set(), Counter()
    def replay(*matches):
        strict_history({"player": {"name": "John Smith"}, "matches": matches},
                       "1", {"1": [r]}, evidence, conflicts, counts)
    replay(src(score="6-3 6-5"), src(result="loss"), src(opponent={"name": "A. Brown"}))
    assert not evidence
    replay(src(), src())
    assert evidence["m"][1] > 0 and not conflicts and counts["duplicate"] == 1
    replay(src(stats=dict(A, aces=4)))
    assert conflicts == {"m"}
