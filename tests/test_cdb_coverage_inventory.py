"""Small synthetic partitions only. No production credentials or network."""
from datetime import datetime, timezone
import gzip
import json

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

import cdb_coverage_inventory as c


def row(mid="a", year=2026, stats=None, **extra):
    return dict(match_id=mid, tour="atp", scheduled_at=datetime(year, 1, 2, tzinfo=timezone.utc),
                player1_id="left", player2_id="right", winner_id="left", status="finished",
                tournament_level="ATP 250", surface="indoor_hard", indoor=False, best_of=3,
                stats_json=json.dumps(stats or {}), provider_context_json=json.dumps({"id": mid})) | extra


def write(root, data):
    root.mkdir(exist_ok=True)
    metadata, files = {}, {}
    for year, rows in data.items():
        name = f"history-{year}.parquet"
        pq.write_table(pa.Table.from_pylist(rows), root / name)
        files[name] = dict(bytes=(root / name).stat().st_size, sha256=c.digest(root / name))
        metadata[str(year)] = dict(asset=name, year=year, rows=len(rows), **files[name])
    history = root / "history_manifest.json"
    history.write_text(json.dumps({"years": metadata}))
    files[history.name] = dict(bytes=history.stat().st_size, sha256=c.digest(history))
    (root / c.BUNDLE).write_text(json.dumps(dict(generated_at="2026-12-27T00:00:00Z", files=files)))
    source = root.parent / "source.json"
    source.write_text(json.dumps(dict(status="verified", manifest_sha256=c.digest(root / c.BUNDLE),
                                      provider_api_requests=0)))
    return root, source, root.parent / "private.gz"


def test_full_census_weighted_no_ids_and_no_optimistic_provenance(tmp_path):
    stats = {k: (20 if k.endswith("_total") else 0) for k in c.CORE}
    data = {2025: [row("private-match", 2025, stats, player1_name="private-person")],
            2026: [row("b", stats={"p1_aces": 0, "p2_aces": None, "unsafe-new-key": 89},
                       provider_context_json='{"_tbt_market_history":{"private-price": 42}}'),
                   row("c", stats={"p1_aces": -1, "p2_aces": True})]}
    args = write(tmp_path / "cdb", data)
    result = c.audit(*args)
    assert c.inventory(result) == result["summary"]
    assert result["summary"]["rows"] == 3 and result["summary"]["complete_10"] == 1
    fields = result["summary"]["fields"]
    assert fields["stats.p1_aces"]["valid_pct"] == 66.66667
    assert fields["stats.p2_aces"]["both_valid"] == 1
    assert fields["stats.p2_aces"]["invalid"] == fields["stats.p2_aces"]["null"] == 1
    assert fields["stats.p1_first_serve_in"]["absent"] == 3
    assert fields["stats.p1_first_serve_in"]["valid_pct"] == 0
    assert fields["player2_rank"]["absent"] == 3 and fields["indoor"]["valid"] == 3
    assert sum(result["years"]["2026"]["schema_drift"].values()) == 1
    assert result["years"]["2026"]["groups"][0]["context_present"]["_tbt_market_history"] == 1
    assert c.inventory(result, subset=lambda y, d: y == "2026" and d["surface"] == "hard"
                       and d["indoor"] == "outdoor")["rows"] == 2
    raw = gzip.decompress(args[2].read_bytes()).decode()
    for secret in ("private-match", "private-person", "unsafe-new-key", "private-price"):
        assert secret not in raw
    assert json.loads(raw) == result
    for part in result["years"].values():
        for group in part["groups"]:
            for eligible, valid, absent, null, invalid, na, unknown, quarantine, both in group["fields"].values():
                assert eligible == valid + absent + null + invalid
                assert eligible + na + unknown + quarantine == group["rows"]
                assert 0 <= both <= valid


@pytest.mark.parametrize("value", [True, -1, 1.1, float("nan"), float("inf"), "0.5"])
def test_invalid_ratio(tmp_path, value):
    rep = c.audit(*write(tmp_path / "cdb", {2026: [row(stats={"p1_first_serve_win": value})]}))
    assert rep["summary"]["fields"]["stats.p1_first_serve_win"]["invalid"] == 1


def test_set_applicability_and_no_opportunity(tmp_path):
    stats = {"total_sets": 2, "p1_break_point_serve_win_total_n": 0, "p1_set1_service_points_total_n": 0}
    rep = c.audit(*write(tmp_path / "cdb", {2026: [
        row(stats=stats), row("b", best_of=5, stats={"total_sets": 5, "p1_set5_aces": 2}),
        row("c", best_of=None), row("d", stats={"total_sets": 3, "p1_set3_aces": 0}),
    ]}))
    f = rep["summary"]["fields"]
    assert f["stats.p1_set5_aces"]["valid"] == f["stats.p1_set5_aces"]["eligible"] == 1
    assert f["stats.p1_set5_aces"]["not_applicable"] == 2
    assert f["stats.p1_set3_aces"]["unknown"] == 1
    assert f["stats.p1_set3_aces"]["valid"] == f["stats.p1_set3_aces"]["absent"] == 1
    assert f["stats.p1_break_point_serve_win"]["not_applicable"] == 1
    assert f["stats.p1_set1_service_points_won"]["not_applicable"] == 1


def test_exclusions_not_missing_and_zero_denominator(tmp_path):
    data = [row("a", status="walkover"), row("b", status="retired"), row("c", status="upcoming"),
            row("d", tournament_level="doubles"), row("e", tournament_level="unrecognized"),
            row("f", stats_json="[]"), row("g", stats_json="{"),
            row("h", provider_context_json='{"_tbt_termination":{"reason":"retired"}}'),
            row("i", winner_id="other"), row("j", stats_json='{"p1_aces":1,"p1_aces":2}')]
    rep = c.audit(*write(tmp_path / "cdb", {2026: data}))
    f = rep["summary"]["fields"]["stats.p1_aces"]
    assert f["unknown"] == 1 and f["quarantine"] == 4 and f["not_applicable"] == 5
    assert f["eligible"] == f["missing"] == 0 and f["valid_pct"] is f["missing_pct"] is None


@pytest.mark.parametrize("rows", [
    [row(), row()], [row(year=2025)], [row("a"), row("b", provider_context_json='{"id":"a"}')],
])
def test_fail_closed_and_preserve_last_good(tmp_path, rows):
    args = write(tmp_path / "cdb", {2026: rows})
    args[2].write_bytes(b"last good")
    with pytest.raises(ValueError):
        c.audit(*args)
    assert args[2].read_bytes() == b"last good"


def test_pin_and_partial_reuse_still_checks_cross_year_ids(tmp_path, monkeypatch):
    data = {2026: [row()], 2025: [row("b", 2025)]}
    args = write(tmp_path / "cdb", data)
    original = c.audit(*args)
    pin = c.digest(args[2])
    with monkeypatch.context() as m:
        m.setattr(c, "scan", lambda *a: pytest.fail("No row scan on same manifest"))
        assert c.audit(*args, prior_sha=pin) == original
    with pytest.raises(ValueError):
        c.audit(*args, prior_sha="0" * 64)
    write(args[0], data | {2026: [row("b")]})
    with pytest.raises(ValueError, match="identity"):
        c.audit(*args, prior_sha=pin)
    assert c.digest(args[2]) == pin
    write(args[0], data | {2026: [row("c", stats={"p1_aces": 0})]})
    partial = c.audit(*args, prior_sha=pin)
    new_pin = c.digest(args[2])
    assert partial == c.audit(*args)
    assert c.digest(args[2]) == new_pin != pin
    with monkeypatch.context() as m:
        m.setattr(c, "VERSION", 2)
        assert c.audit(*args, prior_sha=new_pin)["schema_version"] == 2


def test_bad_partition_and_forbidden_output(tmp_path):
    args = write(tmp_path / "cdb", {2026: [row()]})
    with pytest.raises(ValueError):
        c.audit(*args[:2], args[0] / "history_manifest.json")
    (args[0] / "history-2026.parquet").write_bytes(b"tamper")
    with pytest.raises(ValueError, match="asset mismatch"):
        c.audit(*args)
    assert not args[2].exists()


def test_historical_named_levels_keep_partial_or_contradictory_evidence_unknown():
    assert c.dimensions(row(tour="wta", tournament_level="wta international",
                            provider_context_json={}))[1] == "WTA International"
    assert c.dimensions(row(tournament_level="atp tour", provider_context_json={}))[1] == "ATP Tour (historical)"
    assert c.dimensions(row(tournament_level="UTR Men", provider_context_json={}))[1] == "UTR-M"
    assert c.dimensions(row(tournament_level="UTR Men", provider_context_json={
        "_tbt_source_category_id": "6"}))[1] == "unclassified"
    assert c.dimensions(row(tournament_level="w", provider_context_json={}))[1] == "unclassified"


def test_quarantine_does_not_hide_raw_key_presence(tmp_path):
    payload = {"_tbt_provider_event_id": "103", "_tbt_statistics": {
        "event_id": "103", "status": "conflict", "reason": "provider_identity_mismatch"}}
    args = write(tmp_path / "cdb", {2026: [
        row(stats={"p1_aces": 1}, provider_context_json=json.dumps(payload))]})
    rep = c.audit(*args)
    assert rep["summary"]["fields"]["stats.p1_aces"]["quarantine"] == 1
    assert rep["years"]["2026"]["groups"][0]["observed"]["p1_aces"] == 1


def test_reject_incomplete_manifest_and_wrong_count(tmp_path):
    args = write(tmp_path / "cdb", {2026: [row()]})
    partition = args[0] / "history-2026.parquet"
    with pytest.raises(ValueError, match="Row count"):
        c.scan(partition, "2026", {"rows": 2}, (set(), set()))
    (args[0] / "history-2024.parquet").write_bytes(partition.read_bytes())
    with pytest.raises(ValueError, match="inventory"):
        c.audit(*args)


def test_native_utr_requires_consistent_category_and_event():
    ctx = {"_tbt_source_category_id": "901", "_tbt_source_category_name": "UTR Women",
           "tournament": {"id": 13}}
    match = row(tour="wta", tournament_level="UTR Women", provider_context_json=ctx, tournament_id="13")
    assert c.dimensions(match)[1] == "UTR-W"
    assert c.dimensions(match | {"tournament_id": "12"})[1] == "unclassified"
    assert c.dimensions(match | {"tour": "atp"})[1] == "unclassified"


def test_set_outcome_aliases_follow_actual_periods(tmp_path):
    rows = [row(best_of=1, stats={"total_sets": 1, "p1_first_set_won": 1}),
            row("b", stats={"total_sets": 2, "p1_second_set_won": 0}),
            row("c", stats={})]
    fields = c.audit(*write(tmp_path / "cdb", {2026: rows}))["summary"]["fields"]
    first, second = (fields["stats.p1_" + key + "_set_won"] for key in ("first", "second"))
    assert first["eligible"] == 2 and first["valid"] == 1
    assert second["not_applicable"] == second["valid"] == second["unknown"] == 1
    assert second["missing"] == 0


def test_regular_third_set_is_not_a_match_tiebreak(tmp_path):
    regular = {"total_sets": 3, "p1_set3_games": 6, "p2_set3_games": 3}
    decider = {"total_sets": 3, "p1_set3_games": 0, "p2_set3_games": 1,
               "p1_set3_tiebreak_points": 8, "p2_set3_tiebreak_points": 10}
    rows = [row(stats=regular), row("b", stats=decider),
            row("c", stats={"total_sets": 3}), row("d", stats={"total_sets": 2}),
            row("e", best_of=5, stats={"total_sets": 5})]
    fields = c.audit(*write(tmp_path / "cdb", {2026: rows}))["summary"]["fields"]
    both = fields["stats.p2_set3_tiebreak_points"]
    assert both["both_valid"] == both["eligible"] == both["valid"] == 1
    assert both["not_applicable"] == 3 and both["unknown"] == 1 and both["missing"] == 0
    assert fields["stats.p2_set3_aces"]["eligible"] == 4


def test_set_count_contradicting_format_is_populated_but_invalid(tmp_path):
    rows = [row(stats={"total_sets": 4}), row("b", best_of=None, stats={"total_sets": 2})]
    fields = c.audit(*write(tmp_path / "cdb", {2026: rows}))["summary"]["fields"]
    assert fields["stats.total_sets"]["populated"] == 2
    assert fields["stats.total_sets"]["invalid"] == fields["stats.total_sets"]["valid"] == 1
    assert fields["stats.p2_set3_aces"]["unknown"] == 1


def test_catalog_matches_physical_ranges_and_eligibility():
    catalog = c.registry()
    assert set(catalog) == c.STAT_KEYS
    assert {k for k, v in catalog.items() if v["consumer"]} == c.CORE
    assert catalog["p1_set3_tiebreak_points"]["eligibility"] == "deciding_match_tiebreak"
    assert catalog["p2_second_set_won"]["set"] == 2
    for key, info in catalog.items():
        assert info["recoverable"] is info["source_verified"] is None
        assert c.stat_valid(key, 0) == info["zero_valid_in_scope"]
        assert c.stat_valid(key, 0.5) == (info["type"] == "number")
        assert c.stat_valid(key, info["min"]) and not c.stat_valid(key, info["min"] - 1)
        if info["max"] is not None:
            assert c.stat_valid(key, info["max"]) and not c.stat_valid(key, info["max"] + 1)


def test_short_finished_result_and_too_many_won_sets(tmp_path):
    rows = [row(best_of=5, stats={"total_sets": 2}), row("b", stats={"total_sets": 3,
             "p1_sets_won": 3, "p2_sets_won": 0})]
    fields = c.audit(*write(tmp_path / "cdb", {2026: rows}))["summary"]["fields"]
    assert fields["stats.total_sets"]["invalid"] == 1
    assert fields["stats.p1_set3_aces"]["unknown"] == 1
    assert fields["stats.p1_sets_won"]["invalid"] == 1


@pytest.mark.parametrize("placeholder", ["unknown", " N/A ", "-1"])
def test_placeholder_player_cannot_confirm_winner(tmp_path, placeholder):
    sample = row(player1_id=placeholder, winner_id=placeholder, stats={"p2_aces": 1})
    summary = c.audit(*write(tmp_path / "cdb", {2026: [sample]}))["summary"]
    assert summary["states"] == {"quarantine": 1}
    assert summary["fields"]["winner_id"]["invalid"] == 1
    assert summary["fields"]["stats.p2_aces"]["quarantine"] == 1


def test_only_consistent_zero_counts_prove_an_undefined_rate(tmp_path):
    stats = {"p1_service_points_total": 42, "p1_service_points_total_n": 0,
             "p1_break_point_serve_win_won_n": 1, "p1_break_point_serve_win_total_n": 0,
             "p2_break_point_return_win_won_n": 0, "p2_break_point_return_win_total_n": 0,
             "p2_return_points_won_n": 3, "p2_return_points_total": 2}
    fields = c.audit(*write(tmp_path / "cdb", {2026: [row(stats=stats)]}))["summary"]["fields"]
    for key in ("p1_service_points_total", "p1_service_points_total_n",
                "p1_break_point_serve_win_won_n", "p1_break_point_serve_win_total_n",
                "p2_return_points_won_n", "p2_return_points_total"):
        assert fields["stats." + key]["invalid"] == 1
    for key in ("p1_service_points_won", "p1_break_point_serve_win"):
        assert fields["stats." + key]["not_applicable"] == 0
        assert fields["stats." + key]["unknown"] == 1
    assert fields["stats.p2_break_point_return_win"]["not_applicable"] == 1



def test_conflicting_explicit_provider_aliases_not_eligible(tmp_path):
    from types import SimpleNamespace
    from tbt.services.statistics_gapfill import event_id
    aliases = {"_tbt_provider_event_id": "100", "provider_event_id": "200"}
    assert event_id(SimpleNamespace(provider_payload=aliases)) is None
    data = {2026: [row("conflicted", stats={"p1_aces": 1},
                       provider_context_json=json.dumps(aliases))]}
    rep = c.audit(*write(tmp_path / "cdb", data))
    fields = rep["summary"]["fields"]
    assert fields["stats.p1_aces"]["quarantine"] == 1
    assert fields["stats.p1_aces"]["eligible"] == 0
    assert rep["years"]["2026"]["groups"][0]["reasons"] == {"provider_event_alias_conflict": 1}


def test_agreeing_provider_aliases_confirm_one_event(tmp_path):
    from types import SimpleNamespace
    from tbt.services.statistics_gapfill import event_id
    aliases = {"_tbt_provider_event_id": "100", "provider_event_id": 100,
               "_tbt_event_identity": {"event_id": "100"}}
    assert event_id(SimpleNamespace(provider_payload=aliases)) == "100"
    rep = c.audit(*write(tmp_path / "cdb", {2026: [row("agreed",
        stats={"p1_aces": 1}, provider_context_json=json.dumps(aliases))]}))
    fields = rep["summary"]["fields"]
    assert fields["stats.p1_aces"]["eligible"] == 1
    assert fields["stats.p1_aces"]["valid"] == 1


@pytest.mark.parametrize("reverse", [False, True])
def test_conflicting_provider_alias_overlap_with_other_row_fails_closed(tmp_path, reverse):
    aliases = {"_tbt_provider_event_id": "100", "provider_event_id": "200"}
    rows = [row("conflicted", provider_context_json=json.dumps(aliases)),
            row("other", provider_context_json='{"eventId":200}')]
    if reverse:
        rows.reverse()
    args = write(tmp_path / "cdb", {2026: rows})
    args[2].write_bytes(b"last good")
    with pytest.raises(ValueError, match="duplicate match identity"):
        c.audit(*args)
    assert args[2].read_bytes() == b"last good"


def test_conflicting_provider_alias_cross_year_overlap_fails_closed(tmp_path):
    args = write(tmp_path / "cdb", {
        2025: [row("old", 2025, provider_context_json='{"event_id":"200"}')],
        2026: [row("conflicted", 2026, provider_context_json=
                  '{"_tbt_provider_event_id":"100","provider_event_id":"200"}')],
    })
    with pytest.raises(ValueError, match="duplicate match identity"):
        c.audit(*args)
