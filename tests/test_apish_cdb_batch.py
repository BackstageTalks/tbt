import json

import apish_cdb_batch as batch
from cdb_matchstat_batch import APISH_SCHEMA, digest, preflight
from test_apish_cdb_pilot import A, B, cdb, src


def pages(*matches):
    data = {"player": {"name": "John Smith"}, "matches": list(matches)}
    return [{"responses": {"history/atp/1/0": data, "profile/atp/1": {"player": {}}}}]


SCORE = dict(total_sets=2, p1_set1_games=6, p1_set2_games=6, p2_set1_games=4, p2_set2_games=4)


def test_totals_come_from_the_source_and_need_confirmed_rates():
    evidence, conflicts, _ = batch.pair(pages(src()), [cdb("m", SCORE)])
    values = evidence["m"][0]
    assert not conflicts and values["p1_service_points_total"] == values["p2_return_points_total"] == A["serve_points"]
    assert values["p2_service_points_total"] == B["serve_points"]
    rates = {key: value for key, value in values.items() if not key.endswith("_total")}
    assert set(batch.additions(values, rates)) == {f"p{i}_{side}_points_total" for i in (1, 2) for side in ("service", "return")}
    assert batch.additions(values, {}) is None  # nothing in the CDB confirms this match
    assert batch.additions(values, dict(rates, p1_aces=rates["p1_aces"] + 1)) is None
    assert batch.additions(values, dict(rates, p1_service_points_total=values["p1_service_points_total"] + 1)) is None
    assert batch.additions(values, values) == {}


def test_two_different_archived_copies_veto_the_match():
    _, conflicts, _ = batch.pair(pages(src()) + pages(src(stats=dict(A, aces=A["aces"] + 1))), [cdb("m", SCORE)])
    assert conflicts == {"m"}


def test_the_guarded_import_accepts_the_named_source(tmp_path):
    (tmp_path / "history-2025.parquet").write_bytes(b"year")
    out = tmp_path / "b.json"
    out.write_text(json.dumps({"source": APISH_SCHEMA, "year_digests": {"2025": digest(tmp_path / "history-2025.parquet")},
                               "rows": [{"match_id": "m", "stats": {"p1_service_points_total": 70}}]}))
    assert preflight(out, digest(out), tmp_path)[1]["new_stat_values"] == 1


def test_a_malformed_archived_answer_does_not_block_valid_matches():
    broken = [{"responses": {f"history/atp/1/{n}": data}} for n, data in enumerate((
        {"player": {"name": "John Smith"}}, {"player": {"name": "John Smith"}, "matches": None}, [], {"matches": []}))]
    evidence, _, counts = batch.pair(broken + pages(None, src(opponent="text"), src()), [cdb("m", SCORE)])
    assert set(evidence) == {"m"} and (counts["rejected_pages"], counts["rejected_matches"]) == (4, 1)


def test_selected_history_still_vetoed_by_other_runs():
    import pytest
    fresh = dict(pages(src())[0], _archive_run="22")
    other = dict(pages(src(stats=dict(A, aces=1)))[0], _archive_run="21")
    rows = [cdb("m", SCORE)]
    assert batch.pair([fresh], rows, collection_run="22")[0].keys() == {"m"}
    assert batch.pair([fresh, other], rows, collection_run="22")[1] == {"m"}
    empty = dict(pages()[0], _archive_run="22")
    assert not batch.pair([other, empty], rows, collection_run="22")[0]
    with pytest.raises(ValueError):
        batch.pair([other], rows, collection_run="22")


def test_malformed_existing_values_do_not_confirm_a_match():
    values = batch.pair(pages(src()), [cdb("m", SCORE)])[0]["m"][0]
    for bad in (float("nan"), True, "5"):
        assert batch.additions(values, dict(values, p1_aces=bad)) is None
