import hashlib
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

import pandas as pd
import pytest

import cdb_indoor_clay_plan as fix
from tbt.data.history_snapshot import MANIFEST_SCHEMA_VERSION, SNAPSHOT_SCHEMA_VERSION, load_manifest, manifest_path, partition_path


def _record(match_id, ground="Red clay indoor", surface="indoor_hard", indoor=True, **context):
    native = str(int(hashlib.sha256(match_id.encode()).hexdigest()[:10], 16))
    return {"match_id": match_id, "tour": "atp", "scheduled_at": pd.Timestamp("2026-02-03T10:00Z"), "player1_id": "1", "player1_name": "Novák J.",
            "player2_id": "2", "player2_name": "Kovacs P.", "surface": surface, "tournament": "Open", "tournament_id": "9", "tournament_level": "ITF Men",
            "round_name": "r32", "player1_rank": None, "player2_rank": None, "winner_id": "1", "status": "finished", "best_of": 3, "indoor": indoor,
            "stats_json": "{}", "provider_context_json": json.dumps({"_tbt_provider_event_id": native, "_tbt_match_facts": {"ground_type": ground}, **context})}


EDITIONS = [{"tour": "atp", "tournament_id": "9", "first_day": "2026-02-02", "last_day": "2026-02-08", "surface": "clay indoor",
             "evidence": "https://example.org/official"}]


def _store(directory, records, year=2026):
    path = partition_path(directory, year)
    pd.DataFrame(records).to_parquet(path, index=False)
    old = json.loads(manifest_path(directory).read_text())["years"] if manifest_path(directory).exists() else {}
    old[str(year)] = {"year": year, "asset": path.name, "rows": len(records), "bytes": path.stat().st_size, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    manifest_path(directory).write_text(json.dumps({"manifest_schema_version": MANIFEST_SCHEMA_VERSION, "partition_schema_version": SNAPSHOT_SCHEMA_VERSION, "years": old}))


def _load(path):
    return fix.load_editions(path, hashlib.sha256(path.read_bytes()).hexdigest())


def _editions(tmp_path, rows=EDITIONS):
    path = tmp_path / "editions.txt"
    # Synthetic native provider calendar response, no real external access.
    enriched = []
    for edition in rows:
        recs = []
        first, last = (pd.Timestamp(edition[k], tz="UTC") for k in ("first_day", "last_day"))
        for part in sorted(tmp_path.glob("history-*.parquet")):
            for record in pd.read_parquet(part).to_dict("records"):
                if (record["tour"] == edition["tour"] and record["tournament_id"] == edition["tournament_id"]
                        and first <= record["scheduled_at"] < last + pd.Timedelta(days=1)):
                    rec = {k: str(record[k]) for k in fix.RECEIPT_KEYS}
                    native = json.loads(record["provider_context_json"])["_tbt_provider_event_id"]
                    stamp = pd.Timestamp(record["scheduled_at"]).tz_convert("UTC")
                    event = {"id": int(native), "startTimestamp": int(stamp.timestamp()),
                             "homeTeam": {"id": 2, "name": "Peter Kovács", "type": 1},
                             "awayTeam": {"id": 1, "name": "Jan NOVAK", "type": 1},
                             "tournament": {"id": 9, "category": {"id": 3}},
                             "season": {"id": 99}, "roundInfo": {"name": "Round of 32"},
                             "winnerCode": 2, "status": {"type": "finished"}, "groundType": "Clay - I"}
                    evidence = tmp_path / ("synthetic-" + native + ".json")
                    evidence.write_text(json.dumps({"events": [event]}))
                    rec.update(official_player1="Peter Kovács", official_player2="Jan NOVAK", official_winner="Jan NOVAK", official_surface="Clay - I",
                               official_match_url="https://example.org/synthetic-match", source_file=evidence.name,
                               source_sha256=hashlib.sha256(evidence.read_bytes()).hexdigest(),
                               source_kind="tennisapi1_original_category_calendar", native_event_id=native,
                               source_url=f"https://tennisapi1.p.rapidapi.com/api/tennis/category/3/events/{stamp.day}/{stamp.month}/{stamp.year}")
                    recs.append(rec)
        enriched.append({**edition, "match_receipts": recs})
    path.write_text(json.dumps(enriched))
    return _load(path)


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
    _store(tmp_path, [{**_record("old"), "scheduled_at": pd.Timestamp("2025-02-03T10:00Z")}], year=2025)
    assert len(fix.check_input(tmp_path)) == 64
    _store(tmp_path, [{**_record("good"), "scheduled_at": pd.Timestamp("2025-02-03T10:00Z")}], year=2025)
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
    editions = _editions(tmp_path, [{**EDITIONS[0], "first_day": "2025-12-29", "last_day": "2026-01-04"}])
    with tempfile.TemporaryDirectory(dir=tmp_path.parent) as dest:
        output = Path(dest) / "copy"
        with pytest.raises(SystemExit):
            _rehearse(tmp_path, output, [rows[0], {**rows[1], "player1_id": "7"}], editions)
        assert not output.exists() and [path.read_bytes() for path in files] == before
        # Simulate disk failure after the first staged partition is replaced.
        real = fix.update_year_manifest
        def fail_second(directory, year, meta):
            if year == 2026:
                raise OSError("synthetic disk failure")
            return real(directory, year, meta)
        with patch.object(fix, "update_year_manifest", side_effect=fail_second):
            with pytest.raises(OSError):
                _rehearse(tmp_path, output, rows, editions)
        assert not output.exists() and not list(Path(dest).glob(".indoor-clay-*"))
        assert [path.read_bytes() for path in files] == before
        assert _rehearse(tmp_path, output, rows, editions) == [2025, 2026]
        assert len(fix.check_input(output)) == 64 and [path.read_bytes() for path in files] == before


def test_only_undisputed_indoor_clay_rows_are_planned(tmp_path):
    _store(tmp_path, [
        _record("good"), _record("hard", ground="Hardcourt indoor"), _record("clay", surface="clay"), _record("flag", indoor=False),
        _record("outside", _tbt_environment={"court": {"setting": "outdoor"}}), _record("material", groundType="Hard - I"),
        _record("mention", ground="Hardcourt indoor", note="Red clay indoor"),
    ])
    rows, counts = fix.plan(tmp_path, _editions(tmp_path))
    assert [row["match_id"] for row in rows] == ["good"]
    assert counts == {"planned": 1, "indoor_flag_differs": 1, "other_setting": 1, "other_material": 1, "raw_label_differs": 1}


def _rehearse(directory, output, rows, editions):
    return fix.rehearse(directory, output, rows, editions, proof=directory,
                         expected_input_sha256=fix.check_input(directory))


@pytest.mark.parametrize("change,planned", [
    ({}, 1), ({"official_player1": "Someone Else"}, None), ({"official_winner": "Peter Kovács"}, None), ({"official_player1": "Jan NOVAK"}, None),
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
            _load(path)
    else:
        assert len(fix.plan(tmp_path, _load(path))[0]) == planned


def test_edition_without_match_receipt_is_not_authority(tmp_path):
    _store(tmp_path, [_record("good")])
    proof = tmp_path / "edition-only.json"
    proof.write_text(json.dumps(EDITIONS))
    rows, counts = fix.plan(tmp_path, _load(proof))
    assert rows == [] and counts == {"edition_unconfirmed": 1}


def test_apply_changes_only_the_surface_and_refuses_a_changed_row(tmp_path):
    _store(tmp_path, [_record("good"), _record("other", ground="Hardcourt indoor")])
    editions = _editions(tmp_path)
    rows, _ = fix.plan(tmp_path, editions)
    before = pd.read_parquet(partition_path(tmp_path, 2026))
    with tempfile.TemporaryDirectory(dir=tmp_path.parent) as dest:
        output = Path(dest) / "copy"
        for key, value in (("surface", "hard"), ("scheduled_at", "2025-01-01"), ("ground_type", "Clay"), ("new_surface", "grass"), ("match_id", "gone")):
            with pytest.raises(SystemExit):
                _rehearse(tmp_path, output, [{**rows[0], key: value}], editions)
        assert not output.exists()
        pd.testing.assert_frame_equal(pd.read_parquet(partition_path(tmp_path, 2026)), before)
        assert _rehearse(tmp_path, output, rows, editions) == [2026]
        after = pd.read_parquet(partition_path(output, 2026))
        assert dict(zip(after.match_id, after.surface)) == {"good": "clay", "other": "indoor_hard"}
        pd.testing.assert_frame_equal(after.drop(columns="surface"), before.drop(columns="surface"))
        assert load_manifest(output)["years"]["2026"]["rows"] == 2 and fix.plan(output, editions)[0] == []
        pd.testing.assert_frame_equal(pd.read_parquet(partition_path(tmp_path, 2026)), before)


@pytest.mark.parametrize("change", [
    {"groundType": "Hard - I"}, {"groundType": None}, {"winnerCode": 1},
    {"startTimestamp": 0}, {"roundInfo": {"name": "Final"}},
    {"tournament": {"id": 10, "category": {"id": 3}}}, {"court": {"surface": "Hard - I"}},
    {"_tbt_source_category_id": 3},
])
def test_digest_matching_raw_source_must_semantically_prove_match(tmp_path, change):
    _store(tmp_path, [_record("good")])
    _editions(tmp_path)
    proof = tmp_path / "editions.txt"
    edition = json.loads(proof.read_text())
    receipt = edition[0]["match_receipts"][0]
    source = tmp_path / receipt["source_file"]
    raw = json.loads(source.read_text())
    raw["events"][0].update(change)
    source.write_text(json.dumps(raw))
    receipt["source_sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()
    proof.write_text(json.dumps(edition))
    with pytest.raises(SystemExit):
        _load(proof)


@pytest.mark.parametrize("aliases", [
    {"winnerId": 2}, {"winner_id": 2}, {"winnerTeamId": 2},
    {"seasonId": 100}, {"season_id": 100}, {"tournamentId": 10}, {"tournament_id": 10},
    {"eventId": 999}, {"homeTeamId": 1}, {"awayTeamId": 2},
])
def test_native_aliases_cannot_contradict_own_source(tmp_path, aliases):
    _store(tmp_path, [_record("good")])
    _editions(tmp_path)
    proof = tmp_path / "editions.txt"
    edition = json.loads(proof.read_text())
    receipt = edition[0]["match_receipts"][0]
    source = tmp_path / receipt["source_file"]
    raw = json.loads(source.read_text())
    raw["events"][0].update(aliases)
    source.write_text(json.dumps(raw))
    receipt["source_sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()
    proof.write_text(json.dumps(edition))
    with pytest.raises(SystemExit):
        _load(proof)


@pytest.mark.parametrize("second", [
    {"eventId": 999, "groundType": "Hard - I"},
    {"id": 999, "event_id": "TARGET", "groundType": "Hard - I"},
    {},
])
def test_duplicate_target_occurrence_cannot_be_filtered_before_validation(tmp_path, second):
    _store(tmp_path, [_record("good")])
    _editions(tmp_path)
    proof = tmp_path / "editions.txt"
    edition = json.loads(proof.read_text())
    receipt = edition[0]["match_receipts"][0]
    source = tmp_path / receipt["source_file"]
    raw = json.loads(source.read_text())
    event = raw["events"][0]
    raw["events"].append({**event, **{k: event["id"] if v == "TARGET" else v for k, v in second.items()}})
    source.write_text(json.dumps(raw))
    receipt["source_sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()
    proof.write_text(json.dumps(edition))
    with pytest.raises(SystemExit):
        _load(proof)


@pytest.mark.parametrize("consistent", [False, True])
def test_missing_or_agreeing_optional_native_aliases_are_allowed(tmp_path, consistent):
    _store(tmp_path, [_record("good")])
    _editions(tmp_path)
    proof = tmp_path / "editions.txt"
    edition = json.loads(proof.read_text())
    receipt = edition[0]["match_receipts"][0]
    source = tmp_path / receipt["source_file"]
    raw = json.loads(source.read_text())
    event = raw["events"][0]
    if consistent:
        event.update(eventId=str(event["id"]), event_id=event["id"], winnerId=1, winner_id="1",
                     winnerTeamId=1, seasonId=99, season_id="99", tournamentId=9, tournament_id="9",
                     homeTeamId=2, awayTeamId=1, categoryId=3, roundName="R32")
    source.write_text(json.dumps(raw))
    receipt["source_sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()
    proof.write_text(json.dumps(edition))
    assert len(fix.plan(tmp_path, _load(proof))[0]) == 1


@pytest.mark.parametrize("context", [
    {"seasonId": 100}, {"season_id": 100}, {"season": {"id": 99}, "seasonId": 100},
    {"tournamentId": 10}, {"winnerId": 2},
])
def test_canonical_context_conflicting_optional_aliases_are_held(tmp_path, context):
    _store(tmp_path, [_record("good", **context)])
    assert fix.plan(tmp_path, _editions(tmp_path))[0] == []


def test_arbitrary_contrary_bytes_and_wrong_route_are_not_evidence(tmp_path):
    _store(tmp_path, [_record("good")])
    _editions(tmp_path)
    proof = tmp_path / "editions.txt"
    edition = json.loads(proof.read_text())
    receipt = edition[0]["match_receipts"][0]
    source = tmp_path / receipt["source_file"]
    source.write_text("official source: HARD OUTDOOR, different players")
    receipt["source_sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()
    proof.write_text(json.dumps(edition))
    with pytest.raises(SystemExit):
        _load(proof)
    _editions(tmp_path)
    edition = json.loads(proof.read_text())
    edition[0]["match_receipts"][0]["source_url"] = "https://example.org/pretend"
    proof.write_text(json.dumps(edition))
    with pytest.raises(SystemExit):
        _load(proof)
    with pytest.raises(SystemExit):
        fix.load_editions(proof, "0"*64)


@pytest.mark.parametrize("field,value", [
    ("asset", "other.parquet"), ("rows", 2), ("bytes", 1), ("year", 2025),
    ("manifest_schema_version", 5), ("partition_schema_version", 0),
])
def test_metadata_tampering_is_rejected_even_when_partition_bytes_match(tmp_path, field, value):
    _store(tmp_path, [_record("good")])
    mp = manifest_path(tmp_path)
    manifest = json.loads(mp.read_text())
    target = manifest if field.endswith("schema_version") else manifest["years"]["2026"]
    target[field] = value
    mp.write_text(json.dumps(manifest))
    with pytest.raises(SystemExit):
        fix.check_input(tmp_path)


def test_output_aliases_cannot_overwrite_input_or_proof(tmp_path):
    _store(tmp_path, [_record("good")])
    editions = _editions(tmp_path)
    rows, _ = fix.plan(tmp_path, editions)
    mp = manifest_path(tmp_path)
    before = mp.read_bytes()
    for path in (mp, tmp_path / "new.json", tmp_path, tmp_path.parent):
        with pytest.raises(SystemExit):
            fix._separate_output(tmp_path, tmp_path, path)
    assert mp.read_bytes() == before
    with tempfile.TemporaryDirectory(dir=tmp_path.parent) as dest:
        output = Path(dest) / "hardlink"
        output.hardlink_to(mp)
        with pytest.raises(SystemExit):
            fix._separate_output(tmp_path, tmp_path, output)
        output.unlink()
        output.symlink_to(tmp_path / "new.json")
        with pytest.raises(SystemExit):
            fix._separate_output(tmp_path, tmp_path, output)
        output.unlink()
        # The CLI must stop before any private output write to the manifest.
        import sys
        proof = tmp_path / "editions.txt"
        with patch.object(sys, "argv", ["plan", str(tmp_path), "--editions", str(proof),
                                        "--editions-sha256", hashlib.sha256(proof.read_bytes()).hexdigest(),
                                        "--private-out", str(mp)]):
            with pytest.raises(SystemExit):
                fix.main()
        assert mp.read_bytes() == before and len(rows) == 1
