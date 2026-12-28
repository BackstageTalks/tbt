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


@pytest.mark.parametrize("args", [("auto", 3001, True), ("itf", 1001, True), ("atp_wta", 5001, True),
                                ("other", 10, True), ("itf", True, True),
                                ("itf", 1, "false")])
def test_reject_invalid_dispatch(args):
    with pytest.raises(ValueError):
        fill.request_inputs(*args)


def test_auto_cap_and_pace():
    assert fill.request_inputs("auto", 1000, True) == ("auto", 1000, True)
    path = Path(__file__).resolve().parents[1] / ".github/workflows/cdb-fill.yml"
    offline, auto = path.read_text().split("\n  auto:", 1)
    assert '"auto": 3000, "itf": 1000, "atp_wta": 5000' in offline
    assert '"$MAX_REQUESTS" -le 3000' in auto
    assert "BLINQ_RAPIDAPI_MAX_RPS: '6'" in auto
    assert "BLINQ_RAPIDAPI_MAX_RPS" not in offline


def test_workflow_no_provider_credentials_or_public_artifacts():
    path = Path(__file__).resolve().parents[1] / ".github/workflows/cdb-fill.yml"
    text = path.read_text()
    assert "blinq-cdb-fill-tick" in text
    assert "repository_dispatch:" in text and "workflow_dispatch:" in text
    assert "schedule:" not in text and "upload-artifact" not in text
    assert "RAPIDAPI_KEY" not in text.split("\n  auto:", 1)[0]
    assert "refs/heads/main" in text

def test_auto_queue_recent_then_prediction_history_then_itf(monkeypatch):
    from datetime import timedelta
    from scripts.download_tennis_history import auto_statistics_order
    now = datetime(2026, 12, 7, tzinfo=timezone.utc)
    rows = []
    for mid, tour, age, player in [
        ("1", "atp", 8, "focus"), ("2", "wta", 1, "other"),
        ("3", "atp", 1, "other"), ("4", "wta", 11, "other"),
        ("5", "wta", 13, "other"), ("6", "itf", 1, "other"),
    ]:
        row = match(mid)
        row.tour = "wta" if tour == "itf" else tour
        row.tournament_level = "ITF" if tour == "itf" else tour.upper() + " 250"
        row.scheduled_at = now - timedelta(days=age)
        row.player1_id = player
        rows.append(row)
    assert [r.match_id for r in auto_statistics_order(rows, {"focus"}, now)] == [
        "3", "2", "1", "4", "5", "6"]


def test_early_empty_statistics_are_asked_once_more_after_a_week():
    from datetime import timedelta
    from tbt.services.statistics_gapfill import EMPTY_IS_FINAL_AFTER_DAYS, retry_due
    row = match()
    def asked(after):
        row.provider_payload["_tbt_statistics"] = {
            "event_id": "1", "schema": 3, "status": "unavailable",
            "reason": "empty_whole_match_statistics", "fetched_at": (row.scheduled_at + after).isoformat()}
    final = row.scheduled_at + timedelta(days=EMPTY_IS_FINAL_AFTER_DAYS)
    asked(timedelta(hours=2))
    assert not retry_due(row, 3, final - timedelta(seconds=1))
    assert retry_due(row, 3, final)
    asked(timedelta(days=EMPTY_IS_FINAL_AFTER_DAYS, seconds=-1))    # at least a day between two questions
    assert not retry_due(row, 3, final) and retry_due(row, 3, final + timedelta(days=1))
    asked(timedelta(days=EMPTY_IS_FINAL_AFTER_DAYS))                # the second answer is final
    assert not retry_due(row, 3, final + timedelta(days=30)) and retry_due(row, 3, final + timedelta(days=180))


def test_empty_answer_long_after_the_match_is_not_asked_every_month():
    from datetime import timedelta
    from tbt.services.statistics_gapfill import retry_due
    row = match()
    checked = row.scheduled_at + timedelta(days=8)
    marker = row.provider_payload["_tbt_statistics"] = {
        "event_id": "1", "schema": 3, "status": "unavailable",
        "reason": "empty_whole_match_statistics", "fetched_at": checked.isoformat()}
    assert not retry_due(row, 3, checked + timedelta(days=179))
    assert retry_due(row, 3, checked + timedelta(days=180))
    marker["reason"] = "transport"
    assert retry_due(row, 3, checked + timedelta(days=30))


def test_rows_a_model_can_use_precede_archive_detail():
    from scripts.download_tennis_history import _completion_cost
    from tbt.services.statistics_gapfill import MODEL_INPUT_FIELDS
    row = match()
    row.stats = dict.fromkeys(MODEL_INPUT_FIELDS, 0.5)
    assert _completion_cost(row) == 6
    row.stats["p1_service_points_total"] = None
    assert _completion_cost(row) == 5
    row.stats["p1_service_points_won"] = None
    row.stats["p1_first_serve_win"] = row.stats["p1_second_serve_win"] = None
    assert _completion_cost(row) < 5


def test_auto_collector_replays_verified_null_only_fields(monkeypatch, tmp_path):
    from tbt.services.statistics_enrichment import StatisticsEnricher
    monkeypatch.setenv("BLINQ_CDB_FILL_AUTO", "1")
    row = match()
    row.stats = {"p1_aces": 6}
    row.provider_payload["_tbt_event_identity"] = {
        "event_id": "1", "status": "finished", "home": "1", "away": "2"}
    raw = real_fixture()
    raw["statistics"] = [raw["statistics"][0]]
    class Provider:
        def _get(self, path, **kwargs):
            assert path == "/api/tennis/event/1/statistics"
            return raw
    enricher = StatisticsEnricher(Provider(), tmp_path/"stats.sqlite", targeted=True)
    try:
        assert enricher.enrich(row) == "enriched"
        assert row.stats["p1_aces"] == 6
        assert row.stats["p1_service_points_won_n"] == 30
        assert row.stats["p1_service_points_won"] == pytest.approx(30 / 59)
        snapshot = row.stats.copy()
        assert enricher.enrich(row) == "cached"
        assert row.stats == snapshot
    finally:
        enricher.close()


def test_auto_same_day_reuses_only_verified_pair():
    from datetime import timedelta
    from scripts.download_tennis_history import auto_statistics_order
    rows = [match(str(i)) for i in range(1, 5)]
    now = rows[0].scheduled_at + timedelta(hours=12)
    for row, age in zip(rows, (1, 2, 3, 25)):
        row.scheduled_at = now - timedelta(hours=age)
    for row in rows[1:]:
        row.provider_payload["_tbt_event_identity"] = {
            "event_id": row.match_id, "status": "finished", "home": "2", "away": "1"}
    rows[1].provider_payload["_tbt_event_identity"]["home"] = "9"
    for level in ("ATP 250", "ITF"):
        for row in rows:
            row.tournament_level = level
        assert [r.match_id for r in auto_statistics_order(rows, set(), now)] == ["3", "1", "2", "4"]


def test_auto_quarantine_outlives_retry(monkeypatch):
    from scripts.download_tennis_history import _statistics_candidates, STATISTICS_SCHEMA_VERSION
    monkeypatch.delenv("BLINQ_HOURLY_COLLECTION_PHASE", raising=False)
    row = match("10")
    row.provider_payload["_tbt_statistics"] = {
        "event_id": "10", "schema": STATISTICS_SCHEMA_VERSION, "status": "conflict",
        "reason": "provider_identity_mismatch", "fetched_at": "2023-05-02T00:00:00Z"}
    day = row.scheduled_at.date()
    monkeypatch.setenv("BLINQ_CDB_FILL_AUTO", "1")
    rows, plan = _statistics_candidates([row], day, day, targeted=True)
    assert not rows and plan["skipped"]["recent_identity_conflict"] == 1
    monkeypatch.delenv("BLINQ_CDB_FILL_AUTO")
    assert _statistics_candidates([row], day, day, targeted=True)[0] == [row]


def test_auto_one_missing_rate_before_four():
    from scripts.download_tennis_history import auto_statistics_order, _quality_gaps
    empty, near = match("1"), match("2")
    empty.stats = {}
    near.stats = dict(p1_service_points_won=.6, p1_return_points_won=.3, p2_service_points_won=.7)
    assert _quality_gaps(near) == ("p2_return_points_won",)
    assert list(auto_statistics_order([empty, near], set(), near.scheduled_at))[0] is near
