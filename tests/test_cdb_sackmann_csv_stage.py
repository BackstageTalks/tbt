from datetime import datetime, timezone
from types import SimpleNamespace
import csv
import hashlib

import pytest

from cdb_sackmann_csv_stage import (
    read_sources, resolve_players, match_source, canonical_score, source_manifest,
)
from tbt.data.sackmann_stats import source_statistics, source_score, additions


def row():
    r = dict(tourney_id="2025-1", match_num="1", tourney_date="20250106",
             tourney_level="M25", round="F", best_of="3", score="6-2 6-1",
             winner_id="11", loser_id="22", winner_name="Alpha One", loser_name="Beta Two")
    for s, values in (("w",(1,2,53,27,21,14,7,5,5)),("l",(2,1,47,26,16,6,8,4,9))):
        for k,v in zip(("ace","df","svpt","1stIn","1stWon","2ndWon","SvGms","bpSaved","bpFaced"),values):
            r[s+"_"+k]=str(v)
    return r


def test_exact_counts_orientation_and_zero():
    a=source_statistics(row(),winner_is_p1=True)
    b=source_statistics(row(),winner_is_p1=False)
    assert a["p1_aces"]==1 and a["p1_return_points_won_n"]==25
    assert a["p1_return_points_total_n"]==47 and a["p2_service_points_won_n"]==22
    assert a["p1_return_break_points_converted_count"]==5
    assert a["p2_return_break_points_converted_count"]==0
    assert a["p2_break_point_return_win"]==0
    assert b["p2_return_points_won_n"]==25
    assert "p1_break_points_won" not in a
    r=row();r["w_bpSaved"]=r["w_bpFaced"]="0"
    a=source_statistics(r,winner_is_p1=True)
    assert a["p1_break_point_serve_win_total_n"]==0
    assert "p1_break_point_serve_win" not in a
    r["w_svpt"]="0"
    with pytest.raises(ValueError):source_statistics(r,winner_is_p1=True)


def test_counts_bounds_and_conflict_groups():
    r=row();r["w_1stWon"]="28"
    with pytest.raises(ValueError):source_statistics(r,winner_is_p1=True)
    a=source_statistics(row(),winner_is_p1=True)
    add,bad=additions({"p1_aces":2},a)
    assert "p1_aces" in bad and "p1_aces" not in add and "p2_aces" not in add
    assert "p1_service_points_won_n" in add
    assert additions(a,a)==({},set())


def test_identical_and_conflicting_duplicates(tmp_path):
    p=tmp_path/"wta"/"wta_matches_qual_itf_2025.csv";p.parent.mkdir()
    r=row()
    def scan(rows):
        with p.open("w",newline="",encoding="utf-8") as f:
            writer=csv.DictWriter(f,fieldnames=list(r));writer.writeheader();writer.writerows(rows)
        manifest={"sha256":{p.relative_to(tmp_path).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()}}
        return read_sources(tmp_path,[p],manifest)
    clean,rejects,c=scan([r,r])
    assert len(clean)==1 and not rejects and c["identical_duplicate_rows"]==1
    assert len(clean[0]["origins"])==2 and c["unique_source_matches"]==1
    clean,rejects,c=scan([r,dict(r,w_ace="3"),r])
    assert not clean and rejects[0]["reason"]=="conflicting_duplicate"
    assert len(rejects[0]["origins"])==3


def test_exact_dob_and_ambiguous_names():
    source={("wta","11"):{"name":"alpha one","dob":"2000-01-01","hand":"R","country":"SVK"}}
    known={("wta","a"):{"alpha one"},("wta","b"):{"alpha one"}}
    profile={"names":{"alpha one"},"dob":"2000-01-01","hand":"R","country":"SVK"}
    links,reasons,table=resolve_players({("wta","11")},source,known,{("wta","a"):profile},[])
    assert links=={("wta","11"):"a"} and table[0]["status"]=="confirmed"
    links,reasons,table=resolve_players({("wta","11")},source,known,{("wta","a"):profile,("wta","b"):profile},[])
    assert not links and reasons[("wta","11")]=="ambiguous_name_dob"
    source[("wta","11")]["dob"]=""
    links,_,_=resolve_players({("wta","11")},source,known,{("wta","a"):profile},[])
    assert not links


def test_score_window_orientation_and_missing(tmp_path):
    r=row()
    m=SimpleNamespace(match_id="fixture",tour="wta",player1_id="b",player2_id="a",winner_id="a",
        is_completed=True,status="completed",scheduled_at=datetime(2025,1,15,tzinfo=timezone.utc),
        round_name="Final",best_of=3,provider_payload={},
        stats={"total_sets":2,"p1_set1_games":2,"p2_set1_games":6,
               "p1_set2_games":1,"p2_set2_games":6})
    item={"row":r,"tour":"wta"}
    mapped={("wta","11"):"a",("wta","22"):"b"}
    players={("wta","11"):{"name":"alpha one"},("wta","22"):{"name":"beta two"}}
    key=("wta",("a","b"))
    assert canonical_score(m)==((2,6),(1,6))
    assert match_source(item,mapped,players,{key:[m]})==(m,"matched")
    assert match_source(item,mapped,players,{key:[m,m]})[1]=="multiple_cdb_candidates"
    m.scheduled_at=datetime(2025,1,21,tzinfo=timezone.utc)
    assert match_source(item,mapped,players,{key:[m]})[1]=="missing_in_cdb"
    m.scheduled_at=datetime(2025,1,15,tzinfo=timezone.utc)
    m.stats["p1_set2_games"]=3
    assert match_source(item,mapped,players,{key:[m]})[1]=="score_conflict"
    assert source_score(dict(r,score="6-2 4-1 RET")) is None
    assert source_score(dict(r,score="6-2 4-1")) is None
    assert source_score(dict(r,score="6-2 6-1 6-0")) is None


def test_source_commit_does_not_authorize_modified_bytes(tmp_path, monkeypatch):
    import cdb_sackmann_csv_stage as stage

    pins = {}
    files = stage.source_files(tmp_path) + [
        tmp_path / tour / name for tour in stage.FAMILIES
        for name in (f"{tour}_players.csv", "UPSTREAM_README.md")
    ] + [tmp_path / "LICENSE", tmp_path / "README.md"]
    for path in files:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("pinned", encoding="utf-8")
        pins[path.relative_to(tmp_path).as_posix()] = stage.digest(path)
    pin_file = tmp_path / "pins.json"
    stage.dump_json(pin_file, pins)
    monkeypatch.setattr(stage, "SOURCE_PINS", pin_file)
    monkeypatch.setattr(stage.subprocess, "check_output", lambda *a, **k: stage.SOURCE_COMMIT)
    assert source_manifest(tmp_path)["sha256"] == pins
    files[0].write_text("modified", encoding="utf-8")
    with pytest.raises(ValueError, match="source_asset_sha_mismatch"):
        source_manifest(tmp_path)


def test_failed_pilot_cannot_reach_publisher(tmp_path, monkeypatch):
    import cdb_sackmann_publish as publication
    from cdb_sackmann_csv_stage import dump_json, digest

    history = tmp_path / "history"
    history.mkdir()
    bundle = history / publication.BUNDLE
    dump_json(bundle, {"files": {}})
    staged = tmp_path / "stage"
    staged.mkdir()
    dump_json(staged / "report.json", {
        "canonical_manifest_sha256": digest(bundle), "scope": "pilot", "quality_gate": False,
    })
    monkeypatch.setattr(publication, "verify", lambda *args: None)
    with pytest.raises(RuntimeError, match="Pilot thresholds"):
        publication.publish(history, staged, tmp_path / "persisted")


def test_publication_compares_manifest_before_commit(tmp_path, monkeypatch):
    import cdb_sackmann_publish as publication
    from cdb_sackmann_csv_stage import dump_json, dump_rows, digest

    history = tmp_path / "history"
    history.mkdir()
    manifest = history / publication.BUNDLE
    dump_json(manifest, {"files": {}})
    dump_json(history / "history_manifest.json", {"years": {}})
    staged = tmp_path / "stage"
    staged.mkdir()
    (staged / "rehearsal").mkdir()
    dump_rows(staged / "external_ids.jsonl", [{"source": "sackmann:wta"}])
    dump_rows(staged / "stage.jsonl", [])
    dump_json(staged / "report.json", {
        "canonical_manifest_sha256": digest(manifest), "scope": "pilot", "quality_gate": True,
        "local_rehearsal_new_values": 0, "local_second_run_new_values": 0,
    })
    events = []

    class Store:
        def __init__(self, repository, tag, directory, *, require_existing):
            self.directory = directory

        def _download_asset(self, name):
            dump_json(self.directory / name, {"files": {"concurrent": {}}})

        def upload_bundle(self, paths, *, before_upload):
            before_upload()
            events.append("committed")

    monkeypatch.setattr(publication, "ReleaseStore", Store)
    monkeypatch.setattr(publication, "verify", lambda *args: None)
    monkeypatch.setattr(publication, "backup", lambda *args: events.append("verified backup"))
    monkeypatch.setenv("GITHUB_RUN_ID", "123")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    with pytest.raises(RuntimeError, match="changed before publication"):
        publication.publish(history, staged, tmp_path / "persisted")
    assert events == ["verified backup"]


def test_rehearsal_preserves_full_manifest_with_only_changed_partitions_copied(tmp_path):
    from cdb_sackmann_csv_stage import rehearse
    from recover_cdb_opponent_service_rates import _sha, _storage
    from tbt.data.history_snapshot import load_manifest, load_partitions, write_year_partition
    from tbt.schemas import MatchRecord

    history = tmp_path / "history"
    for year in (2024, 2025):
        original = MatchRecord(str(year), "wta", datetime(year, 1, 15, tzinfo=timezone.utc),
                               "a", "Alpha One", "b", "Beta Two", stats={"p1_aces": 0.0})
        write_year_partition([original], history, year)
    record = load_partitions(history, years=[2025])[0]
    stage = [{"match_id": record.match_id, "utc_year": 2025,
              "prewrite_hash": _sha(_storage(record)), "source_stats_hash": _sha(record.stats),
              "additions": {"p2_aces": 1}}]
    work = tmp_path / "rehearsal"
    proof = rehearse(history, work, stage)
    assert proof["local_rehearsal_new_values"] == 1
    assert proof["local_second_run_new_values"] == 0
    assert not (work / "history-2024.parquet").exists()
    assert load_manifest(work)["years"]["2024"] == load_manifest(history)["years"]["2024"]
    assert load_partitions(history, years=[2025])[0].stats == {"p1_aces": 0.0}


@pytest.mark.parametrize("old,new,field,expected", [
    (3, 5, "aces", set()), (3, 6, "aces", {"p1"}),
    (5, 3, "double_faults", set()), (5, 2, "double_faults", {"p1"}),
    (100, 105, "service_points_total", set()), (100, 106, "service_points_total", {"p1"}),
    (100, 95, "service_points_total_n", set()), (100, 94, "service_points_total_n", {"p1"}),
    (80, 84, "service_points_won_n", set()), (80, 85, "service_points_won_n", {"p1"}),
    (.60, .65, "service_points_won", set()), (.60, .66, "service_points_won", {"p1"}),
])
def test_major_conflict_strict_thresholds(old, new, field, expected):
    from cdb_sackmann_waves import large_conflict_sides
    key = "p1_" + field
    assert large_conflict_sides({key: old}, {key: new}, {key}) == expected


def test_wave_major_threshold_is_prequarantine_and_not_a_staged_row_ratio():
    from cdb_sackmann_waves import wave_quality_gate
    assert wave_quality_gate(5405, 77)
    assert wave_quality_gate(101, 3)
    assert not wave_quality_gate(100, 3)
    assert not wave_quality_gate(99, 3)
    assert wave_quality_gate(100, 0)
    assert not wave_quality_gate(0, 0)
    with pytest.raises(ValueError):
        wave_quality_gate(10, 11)


def test_pilot_quarantines_whole_match_and_all_matches_of_major_conflict_player(monkeypatch, tmp_path):
    import cdb_sackmann_csv_stage as stage
    import cdb_sackmann_waves as waves
    import tbt.data.history_snapshot as history
    import recover_cdb_opponent_service_rates as recovery

    base = datetime(2025, 1, 15, tzinfo=timezone.utc)
    items, records, mappings = [], [], {}
    def add(mid, e1, e2, aces):
        r = row()
        r.update(winner_id=e1, loser_id=e2, winner_name="Player " + e1,
                 loser_name="Player " + e2, match_num=str(mid))
        items.append({"row": r, "origins": [{"file": "wta/wta_matches_qual_itf_2025.csv"}]})
        records.append(SimpleNamespace(match_id=str(mid), tour="wta", player1_id="c"+e1,
                       player2_id="c"+e2, winner_id="c"+e1, player1_name=r["winner_name"],
                       player2_name=r["loser_name"], scheduled_at=base, round_name="F",
                       best_of=3, stats={} if aces is None else {"p1_aces": aces}))
        for eid in (e1,e2):
            mappings[eid] = {"source":"sackmann:wta", "external_player_id":eid,
                "cdb_player_id":"c"+eid, "status":"confirmed",
                "evidence":{"method":"exact_normalized_name_and_dob"}}
    # Major conflict: player 11. Minor conflict: player 44.
    add(1, "11", "22", 4)
    add(2, "11", "33", None)
    add(3, "44", "55", 2)
    add(4, "44", "66", None)
    add(5, "77", "88", None)
    monkeypatch.setattr(stage, "read_sources", lambda *a: (items, [], __import__("collections").Counter()))
    monkeypatch.setattr(stage, "read_players", lambda *a: {})
    monkeypatch.setattr(stage, "relevant_years", lambda *a: [2025])
    monkeypatch.setattr(history, "load_partitions", lambda *a, **k: records)
    monkeypatch.setattr(stage, "canonical_score", lambda m: ((6, 2), (6, 1)))
    monkeypatch.setattr(waves, "compare_evidence", lambda r, m: ("A", "exact_set_games"))
    monkeypatch.setattr(waves, "identity_quarantined", lambda m: False)
    monkeypatch.setattr(recovery, "_storage", lambda m: {"id": m.match_id})
    selected, table, rejects, report = waves.pilot_plan(
        tmp_path, tmp_path, [], {}, list(mappings.values()), "pilot-original")
    assert {r["match_id"] for r in selected} == {"4", "5"}
    assert report["counts"]["conflict_matches"] == 2
    assert report["counts"]["large_conflict_matches"] == 1
    assert report["counts"]["matched"] == 5
    assert report["counts"]["quarantined_matches"] == 3
    assert report["counts"]["quarantined_players"] == 1
    assert report["counts"]["quarantined_player_matches"] == 1
    assert report["large_conflict_match_ratio"] == .2
    assert not report["quality_gate"]
    assert {r["external_player_id"] for r in table if r["status"] == "quarantine"} == {"11"}
    assert {r["reason"] for r in rejects} == {"conflict(field)", "large_conflict_player"}
    # A persisted quarantine must survive subsequent waves and repeat staging.
    selected2, table2, _, report2 = waves.pilot_plan(
        tmp_path, tmp_path, [], {}, table, "pilot-original")
    assert {r["match_id"] for r in selected2} == {"4", "5"}
    assert {r["external_player_id"] for r in table2 if r["status"] == "quarantine"} == {"11"}
    assert report2["counts"]["quarantined_players"] == 1
    assert report2["counts"]["quarantined_player_matches"] == 2

@pytest.mark.parametrize("confirmed_alias", [False, True])
def test_canonical_major_conflict_hold_cannot_be_bypassed_by_external_alias(confirmed_alias):
    profile={"names":{"alpha one"},"dob":"2000-01-01","hand":"R","country":"SVK"}
    player={"name":"alpha one","dob":"2000-01-01","hand":"R","country":"SVK"}
    sources={("wta",eid):dict(player) for eid in ("11","22","33")}
    hold={"source":"sackmann:wta","external_player_id":"11","cdb_player_id":"a",
          "status":"quarantine","evidence":{"large_conflict_matches":["fixture"]}}
    existing=[hold]
    if confirmed_alias:
        existing.append({"source":"sackmann:wta","external_player_id":"22",
                         "cdb_player_id":"a","status":"confirmed",
                         "evidence":{"method":"exact_normalized_name_and_dob"}})
    mapped,reasons,table=resolve_players(set(sources),sources,
        {("wta","a"):{"alpha one"}},{("wta","a"):profile},existing)
    assert not mapped
    assert set(reasons.values())=={"large_conflict_player"}
    assert hold in table
    # New aliases remain blocked on the next import too.
    mapped,reasons,_=resolve_players({("wta","33")},sources,
        {("wta","a"):{"alpha one"}},{("wta","a"):profile},table)
    assert not mapped and reasons[("wta","33")]=="large_conflict_player"


@pytest.mark.parametrize("reverse", [False, True])
def test_standard_exact_import_rejects_observed_tiebreak_contradiction(reverse):
    r=dict(row(),score="7-6(5) 6-2")
    m=SimpleNamespace(match_id="fixture",tour="wta",player1_id="a",player2_id="b",winner_id="a",
        is_completed=True,status="completed",scheduled_at=datetime(2025,1,15,tzinfo=timezone.utc),
        round_name="Final",best_of=3,provider_payload={})
    if reverse:
        m.player1_id,m.player2_id="b","a"
    winner,loser=(2,1) if reverse else (1,2)
    m.stats={"total_sets":2,f"p{winner}_set1_games":7,f"p{loser}_set1_games":6,
             f"p{winner}_set2_games":6,f"p{loser}_set2_games":2,
             f"p{loser}_set1_tiebreak_points":3}
    item={"row":r,"tour":"wta"}
    mapped={("wta","11"):"a",("wta","22"):"b"}
    players={("wta","11"):{"name":"alpha one"},("wta","22"):{"name":"beta two"}}
    index={("wta",("a","b")):[m]}
    assert match_source(item,mapped,players,index)==(None,"tiebreak_points_differ")
    m.stats[f"p{loser}_set1_tiebreak_points"]=5
    assert match_source(item,mapped,players,index)==(m,"matched")
    m.stats[f"p{loser}_set1_tiebreak_points"]=None
    assert match_source(item,mapped,players,index)==(m,"matched")
