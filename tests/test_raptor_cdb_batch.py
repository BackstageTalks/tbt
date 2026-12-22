import copy
import datetime as dt
import json

import pytest

import raptor_cdb_batch as batch


@pytest.fixture
def draw():
    rows, listed = [], []
    names = {p: f"Anna Player{p}" for p in "abcdefghij"}

    def match(mid, winner, loser, rnd="q_sf", canonical="Qualification Round 1"):
        st = dict(p1_games_won=5, p2_games_won=12, total_sets=2,
                  p1_set1_games=2, p2_set1_games=6, p1_set2_games=3, p2_set2_games=6)
        if mid != 1:
            st.update(p1_aces=1, p1_double_faults=1, p2_aces=1, p2_double_faults=1)
        rows.append(dict(id=str(mid), p=((loser, names[loser]), (winner, names[winner])),
                         winner=winner, tour="wta", group="Challenger/WTA125", status="finished",
                         tournament_id="tid", tournament="Sample, Country, Qualifying", surface="hard",
                         day=dt.date(2026, 9, 26), round_name=canonical, st=st))
        listed.append(dict(id=mid, date="2026-09-26", has_stats=True, round=rnd, score="6-2 6-3",
                           score_status="completed",
                           tournament=dict(name="Challenger Sample (Hard)", circuit="wta",
                                           level="challenger", surface="hard", edition_id=None),
                           winner=dict(name=names[winner], player_id="ref"+winner),
                           loser=dict(name=names[loser], player_id="ref"+loser)))

    match(1, "a", "b")
    match(2, "c", "d")
    match(3, "e", "f")
    match(4, "a", "c", "q_final", "Qualification Final")
    match(5, "b", "h", "r16", "Round of 16")
    rows[-1].update(tournament_id="other", tournament="Other, Country")
    listed[-1]["tournament"]["name"] = "Challenger Other (Hard)"
    stats = dict(match_id=1, source="wta_api", source_derived=False,
                 winner=dict(aces=0, double_faults=2, serve_points=60, first_serves_in=40, service_games=8),
                 loser=dict(aces=2, double_faults=1, serve_points=50, first_serves_in=30, service_games=9))
    return rows, listed, stats


def apply(draw, extra=None):
    rows, listed, stats = draw
    page = {"account": "raptor:B", "responses": {"matches/2026-09/x": {"data": listed},
                                                  "stats/1": {"data": stats}}}
    return batch.proposals([page] + (extra or []), rows, "B")[0]


def test_two_sided_nulls_and_idempotence(draw):
    st = draw[0][0]["st"]
    st.update(p1_aces=2, p2_double_faults=None)
    rows = apply(draw)
    assert rows == [{"match_id": "1", "stats": {"p2_aces": 0, "p1_double_faults": 1, "p2_double_faults": 2}}]
    st.update(rows[0]["stats"])
    assert apply(draw) == []


@pytest.mark.parametrize("error", ["winner", "player", "homonym", "no_peer", "different_edition", "few_peers",
                                   "wrong_round", "set_conflict", "missing_set", "duplicate", "derived",
                                   "conflict", "service_games", "surface", "unknown_score", "date", "id"])
def test_quarantine(draw, error):
    rows, listed, detail = draw
    if error == "winner":
        rows[0]["winner"] = "b"
    elif error == "player":
        listed[0]["winner"]["player_id"] = "refb"
    elif error == "homonym":
        rows[2]["p"] = (("z", rows[0]["p"][0][1]), rows[2]["p"][1])
    elif error == "no_peer":
        listed.pop()
    elif error == "different_edition":
        rows[2]["tournament_id"] = "other"
    elif error == "few_peers":
        listed.pop(1)
    elif error == "wrong_round":
        listed[0]["round"] = "q_final"
    elif error == "set_conflict":
        listed[0]["score"] = "6-3 6-2"
    elif error == "missing_set":
        rows[0]["st"].pop("p2_set2_games")
    elif error == "duplicate":
        listed.append(dict(listed[0], id=999))
    elif error == "derived":
        detail["source_derived"] = True
    elif error == "conflict":
        rows[0]["st"]["p2_aces"] = 1
    elif error == "service_games":
        detail["winner"]["service_games"] = 4
    elif error == "surface":
        rows[0]["surface"] = "clay"
    elif error == "unknown_score":
        listed[0]["score_status"] = "retired"
    elif error == "date":
        listed[0]["date"] = "2026-09-15"
    else:
        listed[0]["tournament"]["edition_id"] = "a"
        listed[1]["tournament"]["edition_id"] = "b"
    assert apply(draw) == []


def test_conflicting_detail_across_pages(draw):
    other = copy.deepcopy(draw[-1])
    other["winner"]["aces"] = 1
    assert not apply(draw, [{"account": "raptor:B", "responses": {"stats/1": {"data": other}}}])


def test_writer_scope(tmp_path):
    history = tmp_path / "history-2026.parquet"
    history.write_bytes(b"fixture")
    source = tmp_path / "batch"
    data = {"source": batch.RAPTOR_SCHEMA, "rows": [{"match_id": "m", "stats": {"p1_aces": 0}}],
            "year_digests": {"2026": batch.digest(history)}}

    def check(tag="blinq-matchstat-raptor-1-1"):
        source.write_text(json.dumps(data))
        return batch.preflight(source, batch.digest(source), tmp_path, tag=tag)

    assert check()[1]["new_stat_values"] == 1
    with pytest.raises(ValueError):
        check("blinq-matchstat-apish-1")
    for bad in ({"p1_first_serve_win": 0.6}, {"p1_aces": True}, {"p1_aces": 0.5}):
        data["rows"][0]["stats"] = bad
        with pytest.raises(ValueError):
            check()


def test_wrong_detail_orientation_and_conflicting_player_reference(draw):
    rows, listings, stats = draw
    stats["winner"]["player_id"] = "refb"
    assert not apply(draw)
    stats["winner"]["player_id"] = "refa"
    assert apply(draw)
    listings.append(dict(listings[0], id=999, winner=dict(name="Other Player", player_id="refa")))
    assert not apply(draw)


def test_date_and_draw_support_cannot_come_from_another_year(draw):
    draw[0][1]["day"] = dt.date(2025, 9, 26)
    assert not apply(draw)
