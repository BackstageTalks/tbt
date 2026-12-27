from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from charting_review import reconcile, save
from charting_bundle import SHA

DETAIL = "p2_return_deep_rate"


@pytest.mark.parametrize("key,old,new", [
    ("p1_aces", 2, 3), ("p2_double_faults", 1, 0),
    ("p1_service_points_won", .56, .58), ("p2_return_points_won", .31, .29),
])
def test_limits_are_inclusive_without_overwrite(key, old, new):
    baseline = {key: old, DETAIL: None}
    adds, diff, held, conflicts = reconcile(baseline, {key: new, DETAIL: .3, "p1_aces": 3})
    assert adds == {DETAIL: .3} and not conflicts and not held
    assert diff[key] == pytest.approx(abs(old - new))
    assert baseline == {key: old, DETAIL: None}
    assert not reconcile(baseline | adds, {key: new, DETAIL: .3})[0]


@pytest.mark.parametrize("key,old,new", [
    ("p1_aces", 2, 4), ("p2_double_faults", 3, 1),
    ("p1_first_serve_win", .5, .52000001), ("p2_second_serve_win", .5, .479),
    ("p1_net_points_win", .51, .5), ("p1_aces", 1, True),
    ("p2_return_points_won", .5, float("nan")),
])
def test_conflict_blocks_whole_row(key, old, new):
    adds, _, _, conflicts = reconcile({key: old}, {key: new, DETAIL: .7})
    assert not adds and conflicts == [key]


def test_unconfirmed_rates_never_proposed():
    rates = {"p1_attacking_points_rate": .4, "p2_unforced_error_rate": .1}
    adds, _, held, _ = reconcile({"p1_attacking_points_rate": .8}, rates | {DETAIL: .3})
    assert adds == {DETAIL: .3} and held == rates


def test_stage_is_exclusive(tmp_path):
    path = tmp_path / "stage"
    save(path, b"first")
    with pytest.raises(FileExistsError):
        save(path, b"second")
    assert path.read_bytes() == b"first"


def test_manual_only_contract():
    assert SHA == "4d704ceefc1348940b5daaab15d8c424ee21d984"
    workflow = Path(".github/workflows/charting-review.yml").read_text()
    assert "workflow_dispatch:" in workflow and "--exact-stats-only" in workflow
    assert "review/*.json" in workflow
    for prohibited in ("push:", "schedule:", "training-data-enrichment", "release upload",
                       "writer_lock", "RAPIDAPI", "--write", ".jsonl"):
        assert prohibited not in workflow


def test_yearly_pair_selection_keeps_competing_fixtures(tmp_path):
    from dataclasses import replace
    from datetime import datetime, timezone
    import json
    from charting_review import process_year, inventory
    from link_offline_serve_return import OfflineMatch
    from tbt.data.history_snapshot import update_year_manifest, write_snapshot
    from tbt.schemas import MatchRecord

    day = datetime(2026, 3, 21, tzinfo=timezone.utc)
    source = OfflineMatch("charting:bundle:m", "chart", "atp", day.date(), "Alpha", "Beta",
                          "Alpha", "Miami Masters", "hard", "qf", 3,
                          {"return_deep_rate": .4, "aces": 1}, {},
                          chart_score=((6, 4, None), (6, 3, None)))
    match = MatchRecord("m", "atp", day, "b", "Beta", "a", "Alpha", surface="hard",
                        round_name="Quarterfinals", tournament="Miami", winner_id="a",
                        status="finished", best_of=3, stats={"p2_aces": 2})
    path = tmp_path / "history-2026.parquet"
    for duplicate in (False, True):
        matches = [match, replace(match, match_id="other", player1_name="Other", player1_id="o")]
        if duplicate:
            matches.append(replace(match, match_id="duplicate"))
        update_year_manifest(tmp_path, 2026, write_snapshot(matches, path))
        assert inventory(tmp_path) == ([2026], set())
        out = tmp_path / str(duplicate)
        out.mkdir()
        result = process_year(tmp_path, 2026, set(), {
            "new_strict": (SHA, "strict", {2026: [source]})}, out)
        assert result["pair_candidates"] == 1 + duplicate
        assert result["new_strict"]["rejected"] == int(duplicate)
        assert result["guard"]["added_values"] == int(not duplicate)
        if not duplicate:
            row = json.loads((out / "2026.jsonl").read_text())
            assert row["incoming_stats"] == {DETAIL: .4}
            assert row["provenance"][0]["absolute_overlap_deltas"] == {"p2_aces": 1}
            assert row["provenance"][0]["commit"] == SHA


@pytest.mark.parametrize("stored,incoming,allowed", [
    (0.80487805, 0.8048780487804879, True),
    (0.51, 0.50, False),
    (0.50, 0.500001, True),
    (0.50, 0.500001001, False),
])
def test_detail_rounding_never_replaces_stored_value(stored, incoming, allowed):
    key = "p1_net_points_win"
    old = {key: stored}
    adds, delta, _, conflicts = reconcile(old, {key: incoming, DETAIL: .3})
    assert adds == ({DETAIL: .3} if allowed else {})
    assert conflicts == ([] if allowed else [key])
    assert old == {key: stored}
    assert delta[key] == pytest.approx(abs(stored - incoming))


def test_whole_percentage_breakpoint_difference_blocks():
    key = "p1_break_point_return_win"
    adds, _, _, conflicts = reconcile({key: .33}, {key: 1 / 3, DETAIL: .3})
    assert not adds and conflicts == [key]
