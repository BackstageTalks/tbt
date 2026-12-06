"""CDB-fill preparation tests; no secrets, storage or paid API required."""
from datetime import datetime, timezone
from pathlib import Path
import copy
import json

import pytest

from tbt.schemas import MatchRecord
from tbt.services.cdb_fill_fields import extract, null_additions, missing_fields, weighted_gap
from scripts import cdb_fill as fill


def payload(items, period="ALL"):
    return {"statistics": [{"period": period, "groups": [{"statisticsItems": items}]}]}


def item(key, a, b, at=None, bt=None):
    row = {"key": key, "homeValue": a, "awayValue": b}
    if at is not None:
        row["homeTotal"] = at
    if bt is not None:
        row["awayTotal"] = bt
    return row


def real_fixture():
    path = Path(__file__).parent / "fixtures" / "tennisapi_stats_14232981_minimal.json"
    return json.loads(path.read_text(encoding="utf-8"))


def match(mid="1"):
    return MatchRecord(
        match_id=mid, tour="atp", scheduled_at=datetime(2023, 5, 1, tzinfo=timezone.utc),
        player1_id="1", player1_name="A", player2_id="2", player2_name="B",
        tournament="Example ATP 250", tournament_level="ATP 250", status="finished",
        winner_id="1", best_of=3, stats={"p1_aces": 5},
        provider_payload={"id": mid},
    )


@pytest.mark.parametrize("home_is_player1", [True, False])
def test_existing_real_all_period_counts_and_rates(home_is_player1):
    raw = real_fixture()
    raw["statistics"] = [raw["statistics"][0]]
    result = extract(raw, home_is_player1=home_is_player1)
    h, a = ("p1", "p2") if home_is_player1 else ("p2", "p1")
    assert result.values[f"{h}_service_points_won_n"] == 30
    assert result.values[f"{a}_return_points_won_n"] == 29
    assert result.values[f"{h}_service_points_total_n"] == 59
    assert result.values[f"{h}_service_points_total"] == 59
    assert result.values[f"{h}_service_points_won"] == pytest.approx(30 / 59)
    assert result.values[f"{a}_service_points_total_n"] == 56
    assert result.values[f"{h}_return_points_total_n"] == 56
    assert result.values[f"{h}_aces"] == 6
    assert result.values[f"{a}_double_faults"] == 0
    assert result.values[f"{h}_break_point_serve_win_won_n"] == 3
    assert result.values[f"{a}_break_point_return_win_won_n"] == 0
    assert result.usable <= result.observed
    assert not result.conflicts


def test_set_counts_and_streaks_are_distinct_fields():
    raw = payload([item("aces", 5, 3), item("maxPointsInRow", 7, 5)])
    raw["statistics"] += payload([item("aces", 2, 1), item("maxPointsInRow", 4, 3)], "1ST")["statistics"]
    raw["statistics"] += payload([item("aces", 3, 2), item("maxPointsInRow", 5, 4)], "2ND")["statistics"]
    result = extract(raw, home_is_player1=True, expected_sets=2)
    assert result.values["p1_aces"] == 5
    assert result.values["p1_set1_aces"] == 2
    assert result.values["p2_set2_aces"] == 2
    assert result.values["p1_max_points_in_row_n"] == 7
    assert result.usable == result.observed
    assert not result.conflicts


def test_set_conflict_drops_only_affected_family():
    raw = payload([item("aces", 5, 3), item("doubleFaults", 1, 0)])
    raw["statistics"] += payload([item("aces", 6, 1)], "1ST")["statistics"]
    result = extract(raw, home_is_player1=True, expected_sets=2)
    assert "group:aces" in result.conflicts
    assert "p1_aces" not in result.values
    assert result.values["p1_double_faults"] == 1
    assert result.values["p2_double_faults"] == 0


def test_conflicting_existing_ratio_never_overwrites_or_blocks_aces():
    raw = payload([item("servicePointsScored", 30, 37),
                   item("receiverPointsScored", 19, 29), item("aces", 6, 4)])
    old = {"p1_service_points_won": 0.75, "p1_aces": 6}
    result = extract(raw, home_is_player1=True, existing=old)
    assert "p1_service_points_won" in result.conflicts
    assert "p1_service_points_won_n" not in result.values
    adds, conflicts = null_additions(old, result.values)
    assert adds == {"p2_aces": 4}
    assert not conflicts
    assert old == {"p1_service_points_won": 0.75, "p1_aces": 6}


def test_key_not_label_and_zero_denominator():
    raw = payload([{"key": "firstServe", "name": "First serve", "homeValue": 9, "awayValue": 9},
                   item("firstServeAccuracy", 30, 21, 50, 40),
                   item("breakPointsSaved", 0, 0, 0, 0)])
    result = extract(raw, home_is_player1=True)
    assert result.values["p1_first_serve_in"] == 0.6
    assert result.values["p1_first_serve_in_won_n"] == 30
    assert result.values["p1_first_serve_in_total_n"] == 50
    assert result.values["p1_break_point_serve_win_total_n"] == 0
    assert "p1_break_point_serve_win" not in result.values
    assert result.unknown_keys["firstserve"] == 2
    assert result.usable < result.observed


def test_weighted_gap_and_zero_is_complete():
    coverage = {"p1_aces", "p1_double_faults", "p1_break_point_serve_win",
                "p1_max_games_in_row_n"}
    stats = {"p1_aces": 0}
    assert missing_fields(stats, coverage) == coverage - {"p1_aces"}
    assert weighted_gap(stats, coverage) == pytest.approx(2.3)


def test_match_fingerprint_skips_changed_target_not_changed_year():
    a, b = match("1"), match("2")
    row, conflicts = fill.stage_row(a, {"p2_aces": 3})
    assert not conflicts and row
    changed = copy.deepcopy(b)
    changed.stats["p2_aces"] = 8
    accepted, skipped = fill.revalidate_rows([a, changed], [row])
    assert accepted == [row]
    assert not skipped
    a.stats["p2_aces"] = 4
    accepted, skipped = fill.revalidate_rows([a, changed], [row])
    assert accepted == []
    assert skipped["changed_or_missing_match"] == 1
    assert a.stats["p2_aces"] == 4


def test_offline_score_preserves_existing_values_and_requires_exact_winner():
    m = match()
    m.stats.update(total_sets=2, p1_set1_games=6, p2_set1_games=4,
                   p1_set2_games=7, p2_set2_games=6)
    score = fill.offline_score(m)
    assert score["p1_games_won"] == 13 and score["total_games"] == 23
    assert score["tiebreak_sets"] == 1
    assert score["p1_sets_won"] == 2
    m.winner_id = "2"
    assert fill.offline_score(m) == {}


def test_acceptance_needs_twenty_and_each_family():
    samples = [{"family": family, "observed": 10, "usable": 9}
               for family in fill.REQUIRED_FAMILIES for _ in range(5)]
    assert fill.acceptance(samples)["passed"] is True
    assert fill.acceptance(samples[:-1])["passed"] is False
    samples[0]["usable"] = 8
    assert fill.acceptance(samples)["passed"] is False


@pytest.mark.parametrize("args", [("itf", 1001, True), ("atp_wta", 5001, True),
                                ("other", 10, True), ("itf", True, True),
                                ("itf", 1, "false")])
def test_reject_invalid_dispatch(args):
    with pytest.raises(ValueError):
        fill.request_inputs(*args)


def test_workflow_no_provider_credentials_or_public_artifacts():
    path = Path(__file__).resolve().parents[1] / ".github/workflows/cdb-fill.yml"
    text = path.read_text()
    assert "blinq-cdb-fill-tick" in text
    assert "repository_dispatch:" in text and "workflow_dispatch:" in text
    assert "schedule:" not in text and "upload-artifact" not in text
    assert "RAPIDAPI_KEY" not in text
    assert "refs/heads/main" in text
