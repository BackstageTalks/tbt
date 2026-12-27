from datetime import datetime, timezone
import json
import sys

import pytest

import apish_cdb_batch as batch
import apish_extended_review as review
from test_apish_cdb_batch import SCORE, pages
from test_apish_cdb_pilot import A, B, cdb, src


def example():
    match = src(date="2025-03-05", tournament="Indian Wells Masters", surface="Hard",
                round="QF", score="6-4 6-4", best_of=3, match_id="source",
                stats=dict(A, service_games=10), opponent_stats=dict(B, service_games=10))
    row = dict(tour="atp", scheduled_at=datetime(2025, 3, 5, tzinfo=timezone.utc),
               status="finished", tournament="Indian Wells, USA", round_name="qf",
               player1_id="1", player2_id="2", winner_id="1", best_of=3, surface="hard")
    copies = []
    evidence, conflicts, _ = batch.pair(
        pages(match, match), [cdb("m", SCORE)],
        observe_copy=lambda mid, m, raw: copies.append((m, raw)))
    assert not conflicts and len(copies) == 2
    values = evidence["m"][0]
    stats = SCORE | {k: v for k, v in values.items() if k not in batch.COUNT_FIELDS}
    return row, stats, values, copies


def test_raw_counts_and_mirrors_are_distinct_and_idempotent():
    row, stats, values, copies = example()
    row["stats_json"] = json.dumps(stats)
    adds, reason = review.propose(row, values, copies)
    assert reason == "proposed" and not set(stats).intersection(adds)
    assert adds["p1_first_serve_in"] == 40 / 60
    assert adds["p2_return_points_won_n"] == 20
    assert adds["p2_first_return_win_won_n"] == 10
    assert adds["p1_break_point_return_win_won_n"] == 3
    assert adds["p1_service_points_total"] == adds["p2_return_points_total"] == 60
    assert adds["p2_service_games_played_n"] == 10
    assert review.propose(row | {"stats_json": json.dumps(stats | adds)}, values, copies) == ({}, "already_complete")
    assert json.loads(row["stats_json"]) == stats


def test_reversed_winner_preserves_player_order():
    raw = (dict(A, service_games=10), dict(B, service_games=10))
    flipped = review.normalize(raw[::-1], False)
    assert flipped["p2_aces"] == A["aces"]
    assert flipped["p1_first_serve_win_won_n"] == B["first_serve_points_won"]


@pytest.mark.parametrize("change", [
    {"p1_aces": 6}, {"p1_first_serve_win_won_n": 29},
    {"p1_service_games_played_n": 11}, {"p1_points_won_n": 1000},
    {"p2_set1_aces": 1, "p2_set2_aces": 1}, {"p2_service_games_won_n": 8},
])
def test_overlap_and_set_conflicts_reject_whole_match(change):
    row, stats, values, copies = example()
    assert not review.propose(row | {"stats_json": json.dumps(stats | change)}, values, copies)[0]


def test_raw_copies_veto_games_and_invalid_units():
    row, stats, values, copies = example()
    row["stats_json"] = json.dumps(stats)
    m, (a, b) = copies[0]
    for games in (True, 11, None):
        bad = (m, (dict(a, service_games=games), b))
        assert not review.propose(row, values, [bad])[0]
        assert not review.propose(row, values, [copies[0], bad])[0]


def test_non_unique_source_and_unmatched_archive_veto():
    m = src(match_id="one", round="QF")
    collisions = review.colliding_ids([{"responses": {
        "history/atp/1/0": {"player": {"name": "John Smith"},
                            "matches": [m, m | {"round": "SF", "stats": None}]}}}])
    assert collisions == {"one"}
    def copy(key):
        return ({"match_id": key}, ())
    assert review.ambiguous_sources({
        "a": [copy("one")], "b": [copy("two"), copy("three")],
        "c": [copy("four")], "d": [copy("four")], "e": [copy("")],
        "f": [copy("five"), copy("five")],
    }, collisions) == {"a", "b", "c", "d", "e"}


@pytest.mark.parametrize("option", [["--out", "batch.json"], ["--collection-run", "1"]])
def test_extended_cli_rejects_output_or_subset(monkeypatch, option):
    monkeypatch.setattr(sys, "argv", ["batch", "--extended-dry-run", "--history", "h",
                        "--pages", "p", "--tree", "t", "--tree-sha", "s", "--manifest-sha256", "m", *option])
    with pytest.raises(SystemExit) as exc:
        batch.main()
    assert exc.value.code == 2


def test_history_pin_mismatch_fails_before_pairing(tmp_path):
    (tmp_path / "history_manifest.json").write_text("{}")
    with pytest.raises(ValueError, match="manifest changed"):
        list(review.candidates(tmp_path, "0" * 64, None))


def test_full_review_uses_local_inputs_only(tmp_path, monkeypatch, capsys):
    import pyarrow as pa
    import pyarrow.parquet as pq
    import apish_archive_review
    from cdb_matchstat_batch import digest

    row, stats, _, copies = example()
    row.update(match_id="private-id", player1_name="John Smith", player2_name="Adam Brown",
               tournament_level="ATP 500", stats_json=json.dumps(stats))
    parquet = tmp_path / "history-2025.parquet"
    pq.write_table(pa.Table.from_pylist([row]), parquet)
    manifest = tmp_path / "history_manifest.json"
    manifest.write_text(json.dumps({"years": {"2025": {
        "asset": parquet.name, "rows": 1, "sha256": digest(parquet)}}}))
    archive = pages(copies[0][0], copies[1][0])
    del archive[0]["responses"]["profile/atp/1"]
    monkeypatch.setattr(apish_archive_review, "read_pages", lambda *_: archive)
    monkeypatch.setattr(batch, "archived_pages", lambda: pytest.fail("unexpected GitHub access"))
    monkeypatch.setattr(sys, "argv", ["batch", "--extended-dry-run", "--history", str(tmp_path),
                        "--pages", "p", "--tree", "t", "--tree-sha", "s", "--manifest-sha256", digest(manifest)])
    before = {p.name: digest(p) for p in tmp_path.iterdir()}
    batch.main()
    output = capsys.readouterr().out
    assert "private-id" not in output and "John Smith" not in output
    report = json.loads(output)
    assert report["totals"]["matches"] == 1
    assert report["totals"]["fields"] == sum(report["by_field"].values())
    assert report["totals"]["direct"] == 14
    assert report["pairing"]["duplicate"] == 1
    assert report["overwrites"] == report["replay_delta"] == 0
    assert before == {p.name: digest(p) for p in tmp_path.iterdir()}
    parquet.write_bytes(b"bad")
    with pytest.raises((pa.ArrowInvalid, ValueError), match="Parquet|partition"):
        batch.main()


def _archive(*matches):
    archive = pages(*matches)
    del archive[0]["responses"]["profile/atp/1"]
    return archive


def test_unmatched_conflicting_score_copy_vetoes_matching_source():
    row, stats, values, observations = example()
    match, _ = observations[0]
    archive = _archive(match, match | {"score": "6-3 6-4"})
    by_match = {}
    evidence, conflicts, _ = batch.pair(
        archive, [cdb("m", SCORE)],
        observe_copy=lambda mid, m, raw: by_match.setdefault(mid, []).append((m, raw)))
    # The incompatible copy never makes it to the old observe_copy callback.
    assert not conflicts and set(evidence) == {"m"} and len(by_match["m"]) == 1
    assert review.propose(row | {"stats_json": json.dumps(stats)}, values, by_match["m"])[1] == "proposed"
    assert review.colliding_ids(archive) == {"source"}
    assert review.ambiguous_sources(by_match, review.colliding_ids(archive)) == {"m"}


def test_agreeing_reciprocal_copies_and_benign_score_surface_format():
    _, _, _, copies = example()
    match, _ = copies[0]
    other = match | {"opponent": {"name": "John Smith"}, "result": "loss",
                     "stats": match["opponent_stats"], "opponent_stats": match["stats"],
                     "score": "  6-4   6-4 ", "surface": "IHard"}
    archive = _archive(match)
    archive[0]["responses"]["history/atp/2/0"] = {
        "player": {"name": "Adam Brown"}, "matches": [other]}
    assert not review.colliding_ids(archive)


def test_tiebreak_missing_evidence_does_not_hide_explicit_conflict():
    _, _, _, copies = example()
    match, _ = copies[0]
    a = match | {"score": "7-6 6-4"}
    b = match | {"score": "7-6(5) 6-4"}
    c = match | {"score": "7-6(6) 6-4"}
    assert not review.colliding_ids(_archive(a, b))
    assert review.colliding_ids(_archive(a, b, c)) == {"source"}
    assert review.colliding_ids(_archive(b, a, c)) == {"source"}


@pytest.mark.parametrize("change", [
    {"score": "6-4 RET"}, {"result": "loss"}, {"best_of": 5},
    {"surface": "Clay"}, {"stats": None}, {"opponent_stats": dict(B, aces=99)},
])
def test_unpaired_invalid_or_incompatible_copy_vetoes_source(change):
    _, _, _, copies = example()
    match, _ = copies[0]
    assert review.colliding_ids(_archive(match, match | change)) == {"source"}


def test_source_id_collision_across_tours():
    _, _, _, copies = example()
    match, _ = copies[0]
    archive = _archive(match)
    archive[0]["responses"]["history/wta/1/0"] = {
        "player": {"name": "John Smith"}, "matches": [match]}
    assert review.colliding_ids(archive) == {"source"}


def test_full_review_rejects_source_id_copy_filtered_by_score(tmp_path, monkeypatch):
    import pyarrow as pa
    import pyarrow.parquet as pq
    import apish_archive_review
    from cdb_matchstat_batch import digest

    row, stats, _, copies = example()
    row.update(match_id="m", player1_name="John Smith", player2_name="Adam Brown",
               tournament_level="ATP 500", stats_json=json.dumps(stats))
    parquet = tmp_path / "history-2025.parquet"
    pq.write_table(pa.Table.from_pylist([row]), parquet)
    manifest = tmp_path / "history_manifest.json"
    manifest.write_text(json.dumps({"years": {"2025": {
        "asset": parquet.name, "rows": 1, "sha256": digest(parquet)}}}))
    match = copies[0][0]
    archive = _archive(match, match | {"score": "6-3 6-4"})
    monkeypatch.setattr(apish_archive_review, "read_pages", lambda *_: archive)
    before = {p.name: digest(p) for p in tmp_path.iterdir()}
    data = review.review(tmp_path, None, None, "tree", digest(manifest))
    assert data["unique_matches"] == 1
    assert data["decisions"]["ambiguous_source_id"] == 1
    assert not data["totals"]
    assert data["ambiguous_fields"] > 0
    assert data["overwrites"] == data["replay_delta"] == 0
    assert before == {p.name: digest(p) for p in tmp_path.iterdir()}


def test_propose_accepts_equivalent_score_whitespace():
    row, stats, values, observations = example()
    match, raw = observations[0]
    row["stats_json"] = json.dumps(stats)
    adds, reason = review.propose(row, values, [
        (match, raw), (match | {"score": " 6-4   6-4 "}, raw)])
    assert reason == "proposed" and adds


def _reciprocal_archive(match):
    other = match | {"opponent": {"name": "John Smith"}, "result": "loss",
                     "stats": match["opponent_stats"], "opponent_stats": match["stats"]}
    archive = _archive(match)
    archive[0]["responses"]["history/atp/2/0"] = {
        "player": {"name": "Adam Brown"}, "matches": [other]}
    return archive


def test_reciprocal_copy_cannot_hide_ambiguous_canonical_pair(tmp_path, monkeypatch):
    import pyarrow as pa
    import pyarrow.parquet as pq
    import apish_archive_review
    from cdb_matchstat_batch import digest

    row, stats, _, copies = example()
    row.update(match_id="fixture-a", player1_name="John Smith", player2_name="Adam Brown",
               tournament_level="ATP 500", stats_json=json.dumps(stats))
    other = row | {"match_id": "fixture-b", "player2_id": "3"}
    parquet = tmp_path / "history-2025.parquet"
    pq.write_table(pa.Table.from_pylist([row, other]), parquet)
    manifest = tmp_path / "history_manifest.json"
    manifest.write_text(json.dumps({"years": {"2025": {
        "asset": parquet.name, "rows": 2, "sha256": digest(parquet)}}}))
    archive = _reciprocal_archive(copies[0][0])
    assert not review.colliding_ids(archive)
    monkeypatch.setattr(apish_archive_review, "read_pages", lambda *_: archive)
    report = review.review(tmp_path, None, None, "tree", digest(manifest))
    assert report["pairing"]["ambiguous"] == 1
    assert report["unique_matches"] == 1
    assert report["decisions"]["ambiguous_source_id"] == 1
    assert not report["totals"] and report["ambiguous_fields"] > 0


def test_pair_observes_all_compatible_candidates_but_legacy_evidence_unchanged():
    _, _, _, copies = example()
    archive = _reciprocal_archive(copies[0][0])
    rows = [cdb("a", SCORE), cdb("b", SCORE, p2=("3", "Adam Brown"))]
    observed = {}
    evidence, conflicts, counts = batch.pair(archive, rows, observe_candidates=(
        lambda m, ids: observed.setdefault(m["match_id"], set()).update(ids)))
    baseline = batch.pair(archive, rows)
    assert (evidence, conflicts, counts) == baseline
    assert observed == {"source": {"a", "b"}}
    assert set(evidence) == {"a"} and not conflicts and counts["ambiguous"] == 1


@pytest.mark.parametrize("changes", [
    {"p1_set1_service_games_won_n": 4, "p1_set2_service_games_won_n": 4},
    {"p1_set1_return_games_won_n": 2, "p1_set2_return_games_won_n": 2},
    {"p1_set1_points_won_n": 30, "p1_set2_points_won_n": 39},
    {"p1_set1_service_games_won_n": 10},
    {"p2_set1_return_games_won_n": 2},
    {"p2_set1_points_won_n": True},
    {"p1_set1_service_games_won_n": -1},
    {"p1_set1_return_games_won_n": 1.5},
])
def test_derived_whole_counts_conserve_canonical_per_set_counts(changes):
    row, stats, values, copies = example()
    row["stats_json"] = json.dumps(stats | changes)
    assert review.propose(row, values, copies) == ({}, "inconsistent_totals")


def test_complete_agreeing_and_partial_per_set_derived_counts_remain_eligible():
    row, stats, values, copies = example()
    row["stats_json"] = json.dumps(stats | {
        "p1_set1_service_games_won_n": 4, "p1_set2_service_games_won_n": 5,
        "p1_set1_return_games_won_n": 2, "p1_set2_return_games_won_n": 1,
        "p1_set1_points_won_n": 35, "p1_set2_points_won_n": 35,
        "p2_set1_service_games_won_n": 3,  # partial is a lower bound
    })
    adds, reason = review.propose(row, values, copies)
    assert reason == "proposed" and adds
