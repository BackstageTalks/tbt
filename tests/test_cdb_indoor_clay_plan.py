import hashlib
import json

import pandas as pd
import pytest

import cdb_indoor_clay_plan as fix
from tbt.data.history_snapshot import load_manifest, manifest_path, partition_path


def _record(match_id, ground="Red clay indoor", surface="indoor_hard", indoor=True, **context):
    return {"match_id": match_id, "tour": "atp", "scheduled_at": pd.Timestamp("2026-02-03T10:00Z"), "player1_id": "1", "player1_name": "Novák J.",
            "player2_id": "2", "player2_name": "Kovacs P.", "surface": surface, "tournament": "Open", "tournament_id": "9", "tournament_level": "ITF Men",
            "round_name": "r32", "player1_rank": None, "player2_rank": None, "winner_id": "1", "status": "finished", "best_of": 3, "indoor": indoor,
            "stats_json": "{}", "provider_context_json": json.dumps({"_tbt_match_facts": {"ground_type": ground}, **context})}


EDITIONS = [{"tour": "atp", "tournament_id": "9", "first_day": "2026-02-02", "last_day": "2026-02-08", "surface": "clay indoor",
             "evidence": "https://example.org/official"}]


def _store(directory, records, year=2026):
    path = partition_path(directory, year)
    pd.DataFrame(records).to_parquet(path, index=False)
    old = json.loads(manifest_path(directory).read_text())["years"] if manifest_path(directory).exists() else {}
    old[str(year)] = {"asset": path.name, "rows": len(records), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    manifest_path(directory).write_text(json.dumps({"schema": 1, "years": old}))


def _editions(tmp_path, rows=EDITIONS):
    path = tmp_path / "editions.txt"
    # Synthetic fixtures only: real receipts must be independently crosswalked.
    evidence = tmp_path / "synthetic-source.txt"
    evidence.write_text("synthetic independent match testimony")
    source_digest = hashlib.sha256(evidence.read_bytes()).hexdigest()
    enriched = []
    for edition in rows:
        recs = []
        first, last = (pd.Timestamp(edition[k], tz="UTC") for k in ("first_day", "last_day"))
        for part in sorted(tmp_path.glob("history-*.parquet")):
            for record in pd.read_parquet(part).to_dict("records"):
                if (record["tour"] == edition["tour"] and record["tournament_id"] == edition["tournament_id"]
                        and first <= record["scheduled_at"] < last + pd.Timedelta(days=1)):
                    rec = {k: str(record[k]) for k in fix.RECEIPT_KEYS}
                    rec.update(official_player1="Peter Kovács", official_player2="Jan NOVAK", official_winner="Jan NOVAK", official_surface="Clay - I",
                               official_match_url="https://example.org/synthetic-match", source_file=evidence.name, source_sha256=source_digest)
                    recs.append(rec)
        enriched.append({**edition, "match_receipts": recs})
    path.write_text(json.dumps(enriched))
    return fix.load_editions(path)


@pytest.mark.parametrize("context,reason", [
    ({"isIndoor": False}, "other_setting"), ({"isIndoor": "false"}, "other_setting"), ({"court": {"name": "Court 1 outdoor"}}, "other_setting"),
    ({"tournament": {"name": "Open", "groundType": "Hard - I"}}, "other_material"), ({"groundType": "Hard - I"}, "other_material"),
    ({"tournament": {"uniqueTournament": {"groundType": "Hardcourt indoor"}}}, "other_material"),
    ({"_tbt_environment": {"court": {"setting": "outdoor"}}}, "other_setting"), ({"_tbt_environment": {"indoor": False}}, "other_setting"),
    ({"tournament": {"name": "Open"}, "isIndoor": True}, None),
    ({"court": {"surface": "Hard - I"}}, "other_material"), ({"court": {"setting": "outdoor"}}, "other_setting"),
    ({"tournament": {"surface": "Hard - I"}}, "other_material"),
])
def test_every_court_witness_can_refuse_a_row(tmp_path, context, reason):
    _store(tmp_path, [_record("good", **context)])
    rows, counts = fix.plan(tmp_path, _editions(tmp_path))
    assert counts == {reason or "planned": 1} and len(rows) == (reason is None)


def test_a_label_without_a_confirmed_edition_is_held(tmp_path):
    late = {**_record("late"), "scheduled_at": pd.Timestamp("2026-02-09T00:00Z")}
    _store(tmp_path, [_record("good"), late, {**_record("wta"), "tour": "wta"}, {**_record("city"), "tournament_id": "10"}])
    _store(tmp_path, [{**_record("year"), "scheduled_at": pd.Timestamp("2025-02-03T10:00Z")}], year=2025)
    rows, counts = fix.plan(tmp_path, _editions(tmp_path))
    assert [row["match_id"] for row in rows] == ["good"] and counts == {"planned": 1, "edition_unconfirmed": 4}
    for change in ({"evidence": ""}, {"surface": "hard indoor"}, {"last_day": "2026-03-08"}, {"last_day": "2026-01-01"}):
        with pytest.raises(SystemExit):
            _editions(tmp_path, [{**EDITIONS[0], **change}])


def test_input_must_match_its_manifest_and_ids_must_be_unique_across_years(tmp_path):
    _store(tmp_path, [_record("good")])
    _store(tmp_path, [_record("old")], year=2025)
    assert len(fix.check_input(tmp_path)) == 64
    _store(tmp_path, [_record("good")], year=2025)
    with pytest.raises(SystemExit, match="more than once"):
        fix.check_input(tmp_path)
    pd.DataFrame([_record("else")]).to_parquet(partition_path(tmp_path, 2025), index=False)
    with pytest.raises(SystemExit, match="manifest"):
        fix.check_input(tmp_path)


def test_one_bad_row_leaves_every_year_untouched(tmp_path):
    _store(tmp_path, [{**_record("first"), "scheduled_at": pd.Timestamp("2025-12-31T10:00Z")}], year=2025)
    _store(tmp_path, [{**_record("second"), "scheduled_at": pd.Timestamp("2026-01-01T10:00Z")}])
    rows, _ = fix.plan(tmp_path, _editions(tmp_path, [{**EDITIONS[0], "first_day": "2025-12-29", "last_day": "2026-01-04"}]))
    assert len(rows) == 2
    files = [partition_path(tmp_path, year) for year in (2025, 2026)] + [manifest_path(tmp_path)]
    before = [path.read_bytes() for path in files]
    with pytest.raises(SystemExit):
        _apply(tmp_path, [rows[0], {**rows[1], "player1_id": "7"}])
    assert [path.read_bytes() for path in files] == before
    assert _apply(tmp_path, rows) == [2025, 2026] and len(fix.check_input(tmp_path)) == 64


def test_only_undisputed_indoor_clay_rows_are_planned(tmp_path):
    _store(tmp_path, [
        _record("good"), _record("hard", ground="Hardcourt indoor"), _record("clay", surface="clay"), _record("flag", indoor=False),
        _record("outside", _tbt_environment={"court": {"setting": "outdoor"}}), _record("material", groundType="Hard - I"),
        _record("mention", ground="Hardcourt indoor", note="Red clay indoor"),
    ])
    rows, counts = fix.plan(tmp_path, _editions(tmp_path))
    assert [row["match_id"] for row in rows] == ["good"]
    assert counts == {"planned": 1, "indoor_flag_differs": 1, "other_setting": 1, "other_material": 1, "raw_label_differs": 1}


def _apply(directory, rows):
    # Regenerate the prechecked synthetic edition receipt fixture for the specific dates.
    stamps = [pd.Timestamp(row["scheduled_at"]) for row in rows
              if row.get("scheduled_at") and row["scheduled_at"] != "2025-01-01"]
    if not stamps:
        stamps = [pd.Timestamp("2026-02-03T10:00Z")]
    # Use the known synthetic cross-year edition for corresponding test.
    edition = {**EDITIONS[0], "first_day": "2025-12-29", "last_day": "2026-01-04"} if any(s.month in (1, 12) for s in stamps) else EDITIONS[0]
    return fix.apply(directory, rows, _editions(directory, [edition]), expected_input_sha256=fix.check_input(directory))


@pytest.mark.parametrize("change,planned", [
    ({}, 1), ({"official_player1": "Someone Else"}, 0), ({"official_winner": "Peter Kovács"}, 0), ({"official_player1": "Jan NOVAK"}, 0),
    ({"official_surface": "Hard - I"}, None), ({"official_surface": "Clay - O"}, None), ({"official_surface": "Clay"}, None), ({"official_winner": ""}, None),
])
def test_the_official_names_winner_and_court_must_fit(tmp_path, change, planned):
    _store(tmp_path, [_record("good")])
    _editions(tmp_path)
    path = tmp_path / "editions.txt"
    rows = json.loads(path.read_text())
    rows[0]["match_receipts"][0].update(change)
    path.write_text(json.dumps(rows))
    if planned is None:
        with pytest.raises(SystemExit):
            fix.load_editions(path)
    else:
        assert len(fix.plan(tmp_path, fix.load_editions(path))[0]) == planned


def test_edition_without_match_receipt_is_not_authority(tmp_path):
    _store(tmp_path, [_record("good")])
    proof = tmp_path / "edition-only.json"
    proof.write_text(json.dumps(EDITIONS))
    rows, counts = fix.plan(tmp_path, fix.load_editions(proof))
    assert rows == [] and counts == {"edition_unconfirmed": 1}


def test_apply_changes_only_the_surface_and_refuses_a_changed_row(tmp_path):
    _store(tmp_path, [_record("good"), _record("other", ground="Hardcourt indoor")])
    rows, _ = fix.plan(tmp_path, _editions(tmp_path))
    before = pd.read_parquet(partition_path(tmp_path, 2026))
    for key, value in (("surface", "hard"), ("scheduled_at", "2025-01-01"), ("ground_type", "Clay"), ("new_surface", "grass"), ("match_id", "gone")):
        with pytest.raises(SystemExit):
            _apply(tmp_path, [{**rows[0], key: value}])
    pd.testing.assert_frame_equal(pd.read_parquet(partition_path(tmp_path, 2026)), before)
    assert _apply(tmp_path, rows) == [2026]
    after = pd.read_parquet(partition_path(tmp_path, 2026))
    assert dict(zip(after.match_id, after.surface)) == {"good": "clay", "other": "indoor_hard"}
    pd.testing.assert_frame_equal(after.drop(columns="surface"), before.drop(columns="surface"))
    assert load_manifest(tmp_path)["years"]["2026"]["rows"] == 2 and fix.plan(tmp_path, _editions(tmp_path))[0] == []
