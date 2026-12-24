import json

import pandas as pd
import pytest

import cdb_dedupe_hist_js as dd
import cdb_dedupe_score_twins as twins

T = pd.Timestamp("2024-03-05T10:00:00Z")


def _row(mid, p1="7", n1="Ann Alpha", p2="8", n2="Bea Beta", winner=None, g=(12, 5), days=0, rnd="Round of 32",
         event="ITF M25 Poznan Men", level="itf futures", sets=None, **stats):
    # Two sets that add up to the games won, unless given.
    sets = ((g[0] - g[0] // 2, g[1] - g[1] // 2), (g[0] // 2, g[1] // 2)) if sets is None else sets
    stats = {**{f"p{p}_set{n}_games": s[p - 1] for n, s in enumerate(sets, 1) for p in (1, 2)}, **stats}
    return {"match_id": mid, "scheduled_at": T + pd.Timedelta(days=days), "tour": "atp", "player1_id": p1,
            "player1_name": n1, "player2_id": p2, "player2_name": n2, "winner_id": winner or p1, "round_name": rnd,
            "tournament": event, "tournament_level": level,
            "stats_json": json.dumps({"p1_games_won": g[0], "p2_games_won": g[1], **stats})}


LEGACY = dict(p1="hist-js:atp:1", days=-1, rnd="r32", event="M25 Poznan")


def _plan(*rows):
    return twins.plan_year(pd.DataFrame(rows), 2024, parse=dd._stats, swap=dd._swap, valid=dd._valid)[0]


def test_split_id_twin_is_removed_and_its_player_link_and_stats_are_kept():
    # Native row lists the players the other way round.
    native = _row("n1", p1="8", n1="Beta, Bea".replace(",", ""), p2="7", n2="Ann Alpha", winner="7", g=(5, 12))
    rows = _plan(native, _row("hist-js:a", p1_aces=9, **LEGACY))
    assert [(r["remove_id"], r["keep_id"]) for r in rows] == [("hist-js:a", "n1")]
    assert rows[0]["player_links"] == [["hist-js:atp:1", "7"]]
    assert rows[0]["stat_additions"] == {"p2_aces": 9.0}


@pytest.mark.parametrize("change", [
    {"g": (12, 6)}, {"rnd": "r16"}, {"rnd": ""}, {"days": -20}, {"n1": "A Alpha"}, {"n1": "Eva Alpha"}, {"winner": "8"},
    {"event": "M25 Pirot"}, {"event": ""}, {"days": -8}])
def test_any_disagreement_keeps_both(change):
    assert _plan(_row("n1"), _row("hist-js:a", **{**LEGACY, **change})) == []


def test_ambiguous_twins_stay():
    assert _plan(_row("n1"), _row("n2", days=3), _row("hist-js:a", **LEGACY)) == []
    assert _plan(_row("n1"), _row("hist-js:a", **LEGACY), _row("hist-js:b", **LEGACY)) == []


@pytest.mark.parametrize("legacy,native,ok", [
    ("q1", "Qualification round 1", True), ("q2", "Qualification Final", True), ("q1", "Qualification Final", False),
    ("q1", "Qualifications", True), ("r32", "Qualifications", False), ("qf", "Quarterfinals", True), ("f", "Final", True)])
def test_rounds(legacy, native, ok):
    assert twins.rounds_agree(twins.round_key(legacy), twins.round_key(native)) is ok


def test_two_week_event_may_differ_by_more_than_a_week():
    old = {**LEGACY, "days": -9, "event": "US Open", "level": "grand slam"}
    assert len(_plan(_row("n1", event="US Open, New York, USA"), _row("hist-js:a", **old))) == 1


def test_score_facts_move_too_and_an_unmovable_value_keeps_both():
    rows = _plan(_row("n1"), _row("hist-js:a", total_sets=2, p1_first_set_won=1, **LEGACY))
    assert rows[0]["stat_additions"] == {"total_sets": 2.0, "p1_first_set_won": 1.0}
    assert _plan(_row("n1"), _row("hist-js:a", p1_aces="x", **LEGACY)) == []


def test_a_shared_country_is_not_the_same_event():
    def plan(event):
        return _plan(_row("n1", event=event), _row("hist-js:a", **{**LEGACY, "event": "M25 Antalya, Turkey"}))
    assert plan("ITF M25 Istanbul, Turkey") == [] and len(plan("ITF M25 Antalya, Turkey")) == 1


def test_equal_totals_with_other_sets_are_another_match():
    # 16:13 in both, but not the same match: found by an independent review on 24 December.
    a, b = ((6, 4), (4, 6), (6, 3)), ((4, 6), (6, 3), (6, 4))
    same = _plan(_row("n1", g=(16, 13), sets=a), _row("hist-js:a", g=(16, 13), sets=a, **LEGACY))
    assert len(same) == 1
    assert len(_plan(_row("n1", g=(16, 13), sets=a[:2]), _row("hist-js:a", g=(16, 13), sets=a[:2], **LEGACY))) == 1
    for other in (b, (), a[:1], a[:2]):
        assert _plan(_row("n1", g=(16, 13), sets=a), _row("hist-js:a", g=(16, 13), sets=other, **LEGACY)) == []
    # The set scores follow the players when the rows list them the other way round.
    turned = _row("n1", p1="8", n1="Bea Beta", p2="7", n2="Ann Alpha", winner="7", g=(13, 16), sets=[s[::-1] for s in a])
    assert len(_plan(turned, _row("hist-js:a", g=(16, 13), sets=a, **LEGACY))) == 1


@pytest.mark.parametrize("legacy,native,ok", [
    ("M25 Antalya 1", "ITF M25 Antalya 2 Men", False), ("M15 Antalya", "ITF M25 Antalya Men", False),
    ("M25 Antalya", "ITF M25 Antalya 2 Men", False), ("m15 Antalya 1", "ITF M25 Antalya 1 Men", False),
    ("M25 Antalya", "Antalya, Singles Main, M-ITF", True),
    ("M15 Antalya", "Antalya, M25, Singles Main, M-ITF", False),
    ("M25 Antalya, edition 1", "M25 Antalya, edition 2", False), ("M25 Antalya 2", "ITF M25 Antalya 2 Men", True)])
def test_another_edition_or_prize_level_is_another_event(legacy, native, ok):
    rows = _plan(_row("n1", event=native), _row("hist-js:a", **{**LEGACY, "event": legacy, "days": -5}))
    assert bool(rows) is ok


def test_the_first_rule_needs_the_same_proof():
    def left(*rows):
        frame = pd.DataFrame(rows)
        planned, _ = dd.plan_year(frame, 2024)
        assert len(planned) == 1
        return dd.proven(planned, frame)
    old = {**LEGACY, "p1": "7", "p2": "8", "winner": "7"}
    kept, counts = left(_row("n1"), _row("hist-js:a", **old))
    assert len(kept) == 1 and counts == {}
    for change, reason in (({"event": "M25 Antalya"}, "event_unproven"), ({"g": (14, 11)}, "sets_differ"),
                           ({"sets": ()}, "sets_unproven"), ({"p1_first_set_won": 1}, "stat_lost")):
        assert left(_row("n1"), _row("hist-js:a", **{**old, **change})) == ([], {"first_rule_" + reason: 1})
    assert left(_row("n1"), _row("hist-js:a", **old), _row("hist-js:b", **old)) == ([], {"first_rule_ambiguous": 1})
    odd = {"p1": "7", "p2": "8", "winner": "9"}
    assert left(_row("n1", **odd), _row("hist-js:a", **{**old, **odd})) == ([], {"first_rule_winner_unproven": 1})


def test_an_edition_needs_exclusive_ids_and_three_matches():
    def rows(n, native="161143", legacy="2025-560"):
        frame = []
        for i in range(n):
            players = dict(p1=f"{i}1", p2=f"{i}2")
            frame += [{**_row(f"n{i}", **players, days=i % 2), "tournament_id": native},
                      {**_row(f"hist-js:{i}", **players, days=-1), "tournament_id": legacy}]
        return [dict(remove_id=f"hist-js:{i}", keep_id=f"n{i}") for i in range(n)], frame
    def left(pairs, frame):
        kept, counts = twins.witnessed(pairs, pd.DataFrame(frame))
        assert len(kept) + counts.get("left_event_unproven", 0) == len(pairs)
        return len(kept)
    four, frame = rows(4)
    def change(row, **values):
        return [{**r, **values} if i == row else r for i, r in enumerate(frame)]
    assert left(four, frame) == 4 and left(four[:2], frame) == 0 and left([], frame) == 0
    # The third match of the round is six days later: another edition under a reused ID.
    assert left(four, change(4, scheduled_at=T + pd.Timedelta(days=6))) == 0
    # One match belongs to another native or legacy tournament.
    assert left(four, change(4, tournament_id="161144")) == 0 and left(four, change(5, tournament_id="2025-561")) == 0
    for missing in (None, float("nan"), " "):
        assert left(four, change(4, tournament_id=missing)) == 3
    # The ID is used again weeks later, by a match outside the plan.
    for mid in ("n9", "hist-js:9"):
        event = "161143" if mid == "n9" else "2025-560"
        assert left(four, frame + [{**_row(mid, days=40), "tournament_id": event}]) == 0
