import json

import pandas as pd
import pytest

import cdb_indoor_clay_plan as fix
from tbt.data.history_snapshot import load_manifest, manifest_path, partition_path


def _record(match_id, ground="Red clay indoor", surface="indoor_hard", indoor=True, **context):
    return {"match_id": match_id, "tour": "atp", "scheduled_at": pd.Timestamp("2026-02-03T10:00Z"), "player1_id": "1", "player1_name": "A",
            "player2_id": "2", "player2_name": "B", "surface": surface, "tournament": "Open", "tournament_id": "9", "tournament_level": "ITF Men",
            "round_name": "r32", "player1_rank": None, "player2_rank": None, "winner_id": "1", "status": "finished", "best_of": 3, "indoor": indoor,
            "stats_json": "{}", "provider_context_json": json.dumps({"_tbt_match_facts": {"ground_type": ground}, **context})}


def _store(directory, records):
    pd.DataFrame(records).to_parquet(partition_path(directory, 2026), index=False)
    manifest_path(directory).write_text(json.dumps({"schema": 1, "years": {"2026": {"asset": "history-2026.parquet", "rows": len(records)}}}))


def test_only_undisputed_indoor_clay_rows_are_planned(tmp_path):
    _store(tmp_path, [
        _record("good"), _record("hard", ground="Hardcourt indoor"), _record("clay", surface="clay"), _record("flag", indoor=False),
        _record("outside", _tbt_environment={"court": {"setting": "outdoor"}}), _record("material", groundType="Hard - I"),
        _record("mention", ground="Hardcourt indoor", note="Red clay indoor"),
    ])
    rows, counts = fix.plan(tmp_path)
    assert [row["match_id"] for row in rows] == ["good"]
    assert counts == {"planned": 1, "indoor_flag_differs": 1, "other_setting": 1, "other_material": 1, "raw_label_differs": 1}


def test_apply_changes_only_the_surface_and_refuses_a_changed_row(tmp_path):
    _store(tmp_path, [_record("good"), _record("other", ground="Hardcourt indoor")])
    rows, _ = fix.plan(tmp_path)
    before = pd.read_parquet(partition_path(tmp_path, 2026))
    for key, value in (("surface", "hard"), ("scheduled_at", "2025-01-01"), ("ground_type", "Clay"), ("new_surface", "grass"), ("match_id", "gone")):
        with pytest.raises(SystemExit):
            fix.apply(tmp_path, [{**rows[0], key: value}])
    pd.testing.assert_frame_equal(pd.read_parquet(partition_path(tmp_path, 2026)), before)
    assert fix.apply(tmp_path, rows) == [2026]
    after = pd.read_parquet(partition_path(tmp_path, 2026))
    assert dict(zip(after.match_id, after.surface)) == {"good": "clay", "other": "indoor_hard"}
    pd.testing.assert_frame_equal(after.drop(columns="surface"), before.drop(columns="surface"))
    assert load_manifest(tmp_path)["years"]["2026"]["rows"] == 2 and fix.plan(tmp_path)[0] == []
