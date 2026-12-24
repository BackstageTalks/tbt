import json

from types import SimpleNamespace

import pandas as pd
import pytest

import cdb_dedupe_hist_js as dd
import cdb_twin_context as ctx

T = pd.Timestamp("2024-07-02T10:00:00Z")
ODDS = {"schema": 1, "status": "linked", "player1_odds": 1.5, "player2_odds": 2.6}
MARKET = {"schema": 1, "status": "linked", "opening": {"player1_odds": 1.5, "player2_odds": 2.6}}
CLAIM = {"point_in_time": True, "source": "s", "as_of": "2024-07-01T00:00:00+00:00"}


def _frame(old=None, new=None, old_ranks=(5, 9), new_ranks=(None, None), old_stats=None, new_stats=None):
    """The kept row lists the players the other way round; player A won."""
    base = {"scheduled_at": T, "round_name": "r32", "tournament": "Wimbledon"}
    return pd.DataFrame([
        {**base, "match_id": "hist-js:1", "player1_id": "h1", "player2_id": "h2", "winner_id": "h1",
         "stats_json": json.dumps(old_stats or {}), "provider_context_json": json.dumps(old or {}),
         "player1_rank": old_ranks[0], "player2_rank": old_ranks[1]},
        {**base, "match_id": "n1", "player1_id": "8", "player2_id": "7", "winner_id": "7",
         "stats_json": json.dumps(new_stats or {}), "provider_context_json": json.dumps(new or {}),
         "player1_rank": new_ranks[0], "player2_rank": new_ranks[1]},
    ]).astype({"player1_rank": float, "player2_rank": float})


def _run(frame):
    rows = [{"remove_id": "hist-js:1", "keep_id": "n1"}]
    return rows[0], ctx.enrich(rows, frame, parse=dd._stats, swap=dd._swap), rows


def test_missing_context_and_proven_ranks_move_turned_to_the_kept_player_order():
    frame = _frame({"_tbt_market_history": MARKET, "_tbt_match_winner_odds": ODDS,
                    "_tbt_environment": {"source": "v"}, "_tbt_rank_provenance": CLAIM})
    row, counts, rows = _run(frame)
    after = frame.copy()
    ctx.apply(after, {"n1": 1}, rows)
    context = json.loads(after.at[1, "provider_context_json"])
    assert context["_tbt_market_history"]["opening"] == {"player1_odds": 2.6, "player2_odds": 1.5}
    assert (context["_tbt_match_winner_odds"]["player1_odds"], context["_tbt_environment"]) == (2.6, {"source": "v"})
    assert (after.at[1, "player1_rank"], after.at[1, "player2_rank"]) == (9, 5)
    assert counts["moved_context_values"] == 4 and counts["moved_rank_values"] == 2
    assert ctx.check(frame, after, rows) == {"moved_context_values": 4, "moved_rank_values": 2}
    with pytest.raises(ValueError):
        ctx.check(frame, after, [])
    with pytest.raises(SystemExit):
        ctx.apply(after, {"n1": 1}, rows)


def test_existing_values_stay_and_the_removed_ones_go_to_evidence():
    row, _, _ = _run(_frame({"_tbt_match_winner_odds": ODDS}, {"_tbt_match_winner_odds": {"player1_odds": 2.4}}))
    assert row["context_additions"] == {} and row["unmoved_context"]["_tbt_match_winner_odds"]["player1_odds"] == 2.6


@pytest.mark.parametrize("claim,new_ranks,reason", [
    ({**CLAIM, "as_of": "2024-07-03T00:00:00+00:00"}, (None, None), "later_than_start"),
    ({**CLAIM, "point_in_time": False}, (None, None), "unverified"), (CLAIM, (8, None), "conflict")])
def test_a_rank_claim_that_would_be_false_is_not_moved(claim, new_ranks, reason):
    row, counts, _ = _run(_frame({"_tbt_rank_provenance": claim}, new_ranks=new_ranks))
    assert row["rank_additions"] == {} and "_tbt_rank_provenance" not in row["context_additions"]
    assert counts["rank_not_moved_" + reason] == 1 and row["removed_ranks"] == [9, 5]


def _serve(side, first, firsts, second, seconds):
    return {f"{side}_first_serve_win": first / firsts, f"{side}_second_serve_win": second / seconds,
            f"{side}_service_points_won": (first + second) / (firsts + seconds)}


def test_conflict_keeps_both_values_and_the_point_count_names_the_right_source():
    score = {"p1_games_won": 15, "p2_games_won": 13, "tiebreak_sets": 0}
    good = {**score, "p1_aces": 8, **_serve("p1", 35, 45, 18, 33), **_serve("p2", 29, 41, 25, 43)}
    bad = {"p2_games_won": 15, "p1_games_won": 13, "p2_aces": 1, **_serve("p2", 39, 57, 20, 45), **_serve("p1", 31, 45, 23, 40)}
    pbp = {"_tbt_tennisapi_pbp": {"games": 28, "points": 134, "status": "available", "schema": 1, "source": "tennisapi1"}}
    assert ctx.verdict(dd._swap(good), bad, pbp) == "removed"
    row, counts, _ = _run(_frame(new=pbp, old_stats=good, new_stats=bad))
    assert row["stat_conflicts"]["p2_aces"] == {"removed": 8, "kept": 1}
    assert row["conflict_supported"] == "removed" and row["removed_stats"]["p2_aces"] == 8
    assert counts["ace_or_double_fault_conflicts"] == 1
    assert ctx.verdict(good, bad, {}) == "unknown"


def test_a_block_that_would_lose_a_value_keeps_both_rows():
    # The rows list the players in the other order, so player1 of one is player2 of the other.
    def left(old, new):
        frame = _frame({"_tbt_market_history": old}, {"_tbt_market_history": new} if new else {})
        kept, counts = ctx.guard([{"remove_id": "hist-js:1", "keep_id": "n1"}], frame)
        assert len(kept) + counts["left_partial_market_history"] == 1
        return not kept
    full = {"opening": {"player1_odds": 1.5, "player2_odds": 2.6}, "moves": 0, "closed": False}
    turned = {"opening": {"player1_odds": 2.6, "player2_odds": 1.5}, "moves": 0, "closed": False}
    assert not left(full, None) and not left(full, turned) and not left({}, turned)
    assert not left({**full, "note": None}, turned)                            # nothing is lost with an empty value
    assert not left(full, {**turned, "opening": {"player1_odds": 2.4, "player2_odds": 1.6}})    # other values, none missing
    assert left(full, {**turned, "opening": {"player1_odds": 2.6}})
    for key in ("moves", "closed"):                                            # 0 and False are values
        assert left(full, {k: v for k, v in turned.items() if k != key})


def test_a_lost_best_of_five_keeps_both_rows():
    rows = [{"remove_id": "hist-js:1", "keep_id": "n1"}]
    for formats, kept in (((5, None), 0), ((3, None), 1), ((5, 5), 1)):
        assert len(ctx.guard(rows, _frame().assign(best_of=pd.Series(formats, dtype=float)))[0]) == kept


def test_ranks_formats_and_unknown_blocks_are_not_lost():
    rows = [{"remove_id": "hist-js:1", "keep_id": "n1"}]
    def reason(frame):
        return next(iter(ctx.guard(rows, frame)[1]), None)
    claim = {"_tbt_rank_provenance": CLAIM}
    assert reason(_frame(claim, claim)) == "left_rank"                          # the kept row claims ranks it lacks
    assert reason(_frame(claim)) is None                                        # these move
    assert reason(_frame(claim, new_ranks=(8, None))) == "left_rank"            # another rank is already there
    later = {"_tbt_rank_provenance": {**CLAIM, "as_of": "2024-07-03T00:00:00+00:00"}}
    assert reason(_frame(later)) is None and reason(_frame()) is None           # unusable for the model, kept as evidence
    assert reason(_frame({"_tbt_new": {"x": 0}})) == "left_other_context"
    assert reason(_frame({"_tbt_new": {"x": 0}}, {"_tbt_new": {"x": 1}})) is None
    for formats in ((5, 3), (3, 5)):
        assert reason(_frame().assign(best_of=pd.Series(formats, dtype=float))) == "left_best_of"


def test_a_list_must_hold_every_removed_element():
    first, second = {"odds": 1.5}, {"odds": 1.6}
    assert ctx.leaves_missing([first, second], [first]) and ctx.leaves_missing([first, first], [first])
    assert ctx.leaves_missing([first], [second]) and ctx.leaves_missing([first], None)
    assert not ctx.leaves_missing([first], [second, first]) and not ctx.leaves_missing([], None)
    rows = [{"remove_id": "hist-js:1", "keep_id": "n1"}]
    block = lambda *quotes: {"_tbt_tennisapi_markets": {"quotes": list(quotes)}}
    assert ctx.guard(rows, _frame(block(first, second), block(first)))[1] == {"left_other_context": 1}
    assert ctx.guard(rows, _frame(block(first), block(first, second)))[0] == rows


def test_surface_and_status_must_be_held_by_the_kept_row():
    rows = [{"remove_id": "hist-js:1", "keep_id": "n1"}]
    left = lambda **columns: next(iter(ctx.guard(rows, _frame().assign(**columns))[1]), None)
    for surfaces, reason in ((("hard", "indoor_hard"), "left_indoor_unproven"), (("Clay", "clay"), None), ((None, "clay"), None),
                             (("hard", "unknown"), "left_surface"), (("hard", None), "left_surface"),
                             (("hard", "clay"), "left_surface"), (("carpet", "indoor_hard"), "left_surface")):
        assert left(surface=list(surfaces)) == reason
    for surfaces, indoor, reason in ((("indoor_hard", "hard"), (True, None), "left_indoor"), (("clay", "clay"), (True, False), "left_indoor"),
                                     (("clay", "clay"), (False, None), "left_indoor"), (("clay", "clay"), (None, True), "left_indoor_unproven"), (("clay", "clay"), (None, False), None),
                                     (("hard", "hard"), (None, None), None), (("indoor_hard", "indoor_hard"), (False, True), "left_court_contradictory")):
        assert left(surface=list(surfaces), indoor=list(indoor)) == reason
    assert left(status=["completed", "finished"]) is None
    assert left(status=["retired", "finished"]) == left(status=["completed", "cancelled"]) == "left_status"


def test_nested_court_witnesses_count_and_missing_is_not_outdoor():
    row = SimpleNamespace(surface="clay", indoor=None)
    inside, outside = ({"_tbt_environment": {"court": {"setting": v}}} for v in ("indoor", "outdoor"))
    assert ctx.court_loss(row, row, inside, inside) is ctx.court_loss(row, row, {}, outside) is None
    assert ctx.court_loss(row, row, {}, inside) == "indoor_unproven"
    assert ctx.court_loss(row, row, inside, outside) == ctx.court_loss(row, row, outside, {}) == "indoor"
    assert ctx.court_loss(row, row, {"_tbt_environment": {"indoor": True}}, {"_tbt_environment": {"indoor": False}}) == "indoor"
    assert ctx.court_loss(row, row, {}, {"_tbt_match_facts": {"ground_type": "Hardcourt outdoor"}}) == "court_contradictory"
    assert ctx.court(SimpleNamespace(surface="Clay - I", indoor=None), {}) == ({"clay"}, {True})
    assert ctx.court(SimpleNamespace(surface="unknown", indoor=None), {}) == (set(), set())
