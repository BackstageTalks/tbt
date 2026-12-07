from pathlib import Path
import pytest

from cdb_sackmann_csv_stage import (
    PILOT_PATHS, SEASON_SCOPES, previous_scope, season_parts, season_scope,
    selected_source_files, source_files,
)


def test_season_partition_covers_pinned_archive_without_overlap():
    root = Path("archive")
    selected = [p for scope in SEASON_SCOPES for p in selected_source_files(root, scope)]
    pilot = {root / p for p in PILOT_PATHS}
    assert len(SEASON_SCOPES) == 22
    assert len(selected) == len(set(selected)) == 53
    assert set(selected) | pilot == set(source_files(root))
    assert not set(selected) & pilot
    assert [p.name for p in selected_source_files(root, "season-atp-2026")] == [
        "atp_matches_2026.csv", "atp_matches_qual_chall_2026.csv", "atp_matches_futures_2026.csv"]
    assert [p.name for p in selected_source_files(root, "season-wta-2026")] == ["wta_matches_2026.csv"]
    assert [p.name for p in selected_source_files(root, "season-wta-2025")] == ["wta_matches_2025.csv"]
    assert [p.name for p in selected_source_files(root, "season-wta-2024")] == [
        "wta_matches_2024.csv", "wta_matches_qual_itf_2024.csv"]


def test_season_order_and_immediate_predecessor():
    assert SEASON_SCOPES[0] == "season-atp-2026"
    assert SEASON_SCOPES[-1] == "season-wta-2016"
    assert previous_scope(SEASON_SCOPES[0]) == "pilot-expanded"
    assert previous_scope("season-wta-2026") == "season-atp-2016"
    for i, scope in enumerate(SEASON_SCOPES[1:], 1):
        assert previous_scope(scope) == SEASON_SCOPES[i-1]
        assert season_scope(*season_parts(scope)) == scope


@pytest.mark.parametrize("tour,year", [("bad",2026), ("atp",2015), ("wta",2027), (None,2026), ("atp",None)])
def test_invalid_season(tour, year):
    with pytest.raises(ValueError):
        season_scope(tour, year)


@pytest.mark.parametrize("tour", ["atp", "wta"])
def test_match_history_excludes_target_and_holds_every_alias(tour):
    from cdb_sackmann_csv_stage import held_canonical_ids
    from cdb_sackmann_waves import MatchHistoryIdentity

    ns = "sackmann:" + tour
    database = {(ns, "e"): {"source": ns, "status": "confirmed", "cdb_player_id": "p",
                            "evidence": {"method": "Wikidata"}}}
    identity = MatchHistoryIdentity(ns, database, set())
    identity.observe("target", "t1", [("e", "p"), ("x", "q")])
    identity.observe("only-independent", "t2", [("e", "p"), ("y", "r")])
    assert identity.verified("e", "p", None)
    assert not identity.verified("e", "p", "target")
    identity.observe("same-tournament", "t2", [("e", "p"), ("z", "s")])
    identity.observe("same-opponent", "t3", [("e", "p"), ("y", "r")])
    assert identity.verified("e", "p", "target")
    identity.observe("conflicting-forward", "t4", [("e", "different"), ("v", "u")])
    assert not identity.verified("e", "p", "target")
    reverse = MatchHistoryIdentity(ns, database, set())
    reverse.observe("w1", "t1", [("e", "p"), ("x", "q")])
    reverse.observe("w2", "t2", [("e", "p"), ("y", "r")])
    reverse.observe("w3", "t3", [("alias", "p"), ("z", "s")])
    assert not reverse.verified("e", "p", "target")
    assert not reverse.verified("alias", "p", "target")

    database[ns, "held-alias"] = {"source": ns, "status": "quarantine", "cdb_player_id": "p",
                                   "evidence": {"large_conflict_matches": ["major-conflict"]}}
    held = MatchHistoryIdentity(ns, database, held_canonical_ids(database.values()))
    held.observe("w1", "a", [("new-alias", "p"), ("x", "q")])
    held.observe("w2", "b", [("new-alias", "p"), ("y", "r")])
    assert not held.verified("new-alias", "p", "target")
    assert not held.verified("e", "p", "target")


def test_same_canonical_opponent_cannot_satisfy_two_witnesses():
    from cdb_sackmann_waves import MatchHistoryIdentity

    identity = MatchHistoryIdentity("sackmann:atp", {}, set())
    identity.observe("first", "t1", [("e", "p"), ("x", "same")])
    identity.observe("second", "t2", [("e", "p"), ("y", "same")])
    assert not identity.verified("e", "p", "target")


def test_exact_proof_requires_predecessor_and_original_success(monkeypatch):
    import json
    from cdb_sackmann_proof import (
        WORKFLOW_PATH, proof_tag, require_previous_attempt, verified_documents, verify_predecessor,
    )

    sha = "a" * 40
    run = {"id": 17, "run_attempt": 1, "head_sha": sha, "head_branch": "main",
           "event": "workflow_dispatch", "status": "completed", "conclusion": "success",
           "path": WORKFLOW_PATH}
    publication = {"scope": "season-atp-2026", "workflow_sha": sha,
                   "workflow_run_id": 17, "workflow_run_attempt": 1, "repeat_new_values": 0}
    repeat = {"scope": "season-atp-2026", "counts": {"new_stat_values": 0}}
    tag = proof_tag("season-atp-2026")
    assert verified_documents(tag, "season-atp-2026", publication, repeat) == (sha, 17, 1)
    with pytest.raises(ValueError, match="wrong_predecessor"):
        verified_documents(tag, "season-atp-2025", publication, repeat)
    with pytest.raises(ValueError, match="nonzero"):
        verified_documents(tag, "season-atp-2026", publication, {**repeat, "counts": {"new_stat_values": 1}})
    for status in ("identical", "ahead"):
        require_previous_attempt(run, sha, 17, 1, status)
    for status in ("behind", "diverged", None):
        with pytest.raises(ValueError, match="not_ancestor"):
            require_previous_attempt(run, sha, 17, 1, status)
    for fields in ({"conclusion": "failure"}, {"run_attempt": 2}, {"head_branch": "codex/branch"},
                   {"path": "another.yml"}, {"status": "in_progress"}):
        with pytest.raises(ValueError, match="not_successful"):
            require_previous_attempt({**run, **fields}, sha, 17, 1, "ahead")
    monkeypatch.setattr("cdb_sackmann_proof.load_proof",
                        lambda t, scope: verified_documents(t, scope, publication, repeat))
    monkeypatch.setattr("cdb_sackmann_proof.gh",
                        lambda action, url, **kw: json.dumps(run if "/attempts/" in url else {"status": "ahead"}))
    verify_predecessor("season-atp-2025", tag, "b" * 40)
    with pytest.raises(ValueError, match="wrong_predecessor"):
        verify_predecessor("season-atp-2024", tag, "b" * 40)


def test_completed_season_skip_requires_exact_immutable_verified_proof(monkeypatch):
    import json
    import cdb_sackmann_proof as proof

    scope = "season-wta-2026"
    tag = proof.proof_tag(scope)
    valid = {"ref": f"refs/tags/{tag}"}
    refs = [{"ref": f"refs/tags/{tag}-not-an-exact-tag"}]
    monkeypatch.setattr(proof, "gh", lambda *args: json.dumps(refs))
    verified = []

    def load(t, s):
        assert (t, s) == (tag, scope)
        verified.append(True)

    monkeypatch.setattr(proof, "load_proof", load)
    # Legacy combined 2026 readback is not a completion proof for either tour.
    refs.append({"ref": "refs/tags/blinq-sackmann-readback-47783853926-1-2026"})
    assert not proof.completion_exists(scope)
    assert not verified
    refs.append(valid)
    assert proof.completion_exists(scope)
    assert verified == [True]
    refs.append(valid)
    with pytest.raises(ValueError, match="ambiguous"):
        proof.completion_exists(scope)


def test_season_write_flow_is_guarded_before_any_publication():
    job = Path(".github/workflows/cdb-sackmann-csv-dry-run.yml").read_text(
        encoding="utf-8"
    ).split("  private-import:", 1)[1]
    chunks = job.split("      - name: ")[1:]
    names = [chunk.splitlines()[0] for chunk in chunks]
    steps = dict(zip(names, chunks))
    ordered = [
        "Acquire global canonical writer lock",
        "Skip a completed season under the global writer lock",
        "Verify the reviewed dry-run and exact predecessor under the lock",
        "Download coherent canonical snapshot",
        "Exact private stage and local NULL-only rehearsal (no network)",
        "Preserve immutable dry-run evidence and verify readback",
        "Publish reviewed NULL-only wave and independently read back live CDB",
        "Repeat staging on independently persisted canonical bytes",
        "Retain immutable live readback and repeat-zero evidence",
        "Release owned lock with a fresh token; fail closed on inconsistent publication",
    ]
    assert [names.index(k) for k in ordered] == sorted(names.index(k) for k in ordered)
    for name in ordered[2:-1]:
        assert "steps.completion.outputs.skip != 'true'" in steps[name]
    assert "if: always()" in steps[ordered[-1]]
    assert "refs/heads/main" in job.split("    steps:", 1)[0]
    assert "      actions: read" in job.split("    steps:", 1)[0]
    assert "if: inputs.mode == 'write'" in steps[ordered[6]]


def test_season_publisher_recalculates_strict_major_conflict_gate(tmp_path, monkeypatch):
    import json
    import cdb_sackmann_publish as publisher

    baseline = tmp_path / "_tbt_bundle_manifest.json"
    baseline.write_text("{}")
    report = {"scope": "season-atp-2025", "canonical_manifest_sha256": publisher.digest(baseline),
              "quality_gate": True, "counts": {"raw_rows": 100, "player_identity_unconfirmed_rows": 0,
                                                       "matched": 100, "large_conflict_matches": 3}}
    (tmp_path / "report.json").write_text(json.dumps(report))
    monkeypatch.setattr(publisher, "verify", lambda *args: None)
    with pytest.raises(RuntimeError, match="Season thresholds"):
        publisher.publish(tmp_path, tmp_path, tmp_path / "persisted")


@pytest.mark.parametrize("tour,year", [("atp",2025), ("wta",2024)])
def test_season_stage_requires_independent_history_for_both_sides(tour, year, tmp_path, monkeypatch):
    from collections import Counter
    from datetime import datetime, timezone
    from types import SimpleNamespace
    import cdb_sackmann_csv_stage as stage
    import cdb_sackmann_waves as waves
    import recover_cdb_opponent_service_rates as recovery

    targets = stage.selected_source_files(tmp_path, stage.season_scope(tour, year))
    def make(match_id, tournament, e1, e2, season_year):
        names = [f"Player {p}" for p in (e1, e2)]
        r = {"winner_name": names[0], "loser_name": names[1], "winner_id": e1, "loser_id": e2,
             "tourney_id": tournament, "tourney_date": f"{season_year}-01-01", "round": "F",
             "best_of": "3", "score": "6-2 6-1"}
        item = {"row": r, "key": (tour, tournament, match_id),
                "origins": [{"file": f"{tour}/{tour}_matches_{season_year}.csv"}]}
        m = SimpleNamespace(match_id=match_id, tour=tour, winner_id="c"+e1,
                            player1_id="c"+e1, player2_id="c"+e2, player1_name=names[0],
                            player2_name=names[1], scheduled_at=datetime(season_year, 1, 2, tzinfo=timezone.utc),
                            round_name="F", best_of=3, stats={})
        return item, m

    fixtures = [make("target","t0","11","22",year), make("w1","t1","11","33",2016),
                make("w2","t2","11","44",2017), make("w3","t3","22","55",2018),
                make("w4","t4","22","66",2019)]
    def read(root, paths, manifest):
        if paths == targets:
            return [fixtures[0][0]], [], Counter(raw_rows=1)
        assert paths == [p for p in stage.source_files(root) if p.parent.name == tour]
        return [f[0] for f in fixtures], [], Counter(raw_rows=len(fixtures))
    monkeypatch.setattr(stage, "read_sources", read)
    monkeypatch.setattr(stage, "read_players", lambda *args: {})
    monkeypatch.setattr(stage, "relevant_years", lambda *args: [2016,2017,2018,2019,year])
    monkeypatch.setattr("tbt.data.history_snapshot.load_partitions", lambda *args, **kw:
                        [f[1] for f in fixtures if f[1].scheduled_at.year in kw["years"]])
    monkeypatch.setattr(stage, "canonical_score", lambda *args: ((6, 2), (6, 1)))
    monkeypatch.setattr(waves, "compare_evidence", lambda *args: ("A", "exact_set_games"))
    monkeypatch.setattr(waves, "identity_quarantined", lambda m: False)
    monkeypatch.setattr(stage, "source_statistics", lambda *args, **kw: {"p1_aces": 1})
    monkeypatch.setattr(recovery, "_storage", lambda m: {"id":m.match_id})
    scope = stage.season_scope(tour, year)
    selected, _, _, report = waves.pilot_plan(tmp_path, tmp_path, targets, {}, [], scope)
    assert [r["match_id"] for r in selected] == ["target"]
    assert report["counts"]["player_identity_unconfirmed_rows"] == 0
    assert report["season_diagnostics"]["identity_evidence_scope"]["a_witness_matches"] == 5
    assert report["season_diagnostics"]["major_conflicts_by_winner"]["winner_p1"]["matched"] == 1
    fixtures.pop()  # Target + one match is not independent history for player 22.
    selected, _, rejects, report = waves.pilot_plan(tmp_path, tmp_path, targets, {}, [], scope)
    assert not selected
    assert rejects[0]["reason"] == "player_identity_unconfirmed"
    assert report["counts"]["player_identity_unconfirmed_rows"] == 1
    assert report["season_diagnostics"]["identity_unconfirmed_by_family_and_reason"]["main"]["insufficient_independent_witnesses"] == 1


@pytest.mark.parametrize("tour", ["atp", "wta"])
def test_profile_identity_is_strict_and_bidirectional(tour):
    from cdb_sackmann_waves import MatchHistoryIdentity, biographic_candidates, identity_method

    ns = "sackmann:" + tour
    source = {(tour, "e"): {"name":"same name", "dob":"2000-01-02", "country":"SVK", "hand":"R"}}
    profile = {(tour, "c"): {"names":{"same name"}, "dob":"2000-01-02", "country":"SVK", "hand":"R"}}
    known = {(tour, "c"): {"same name"}}

    def method(players=source, profiles=profile, table=None, held=None, history=None, observed=known):
        identity = MatchHistoryIdentity(ns, table or {}, held or set())
        if history:
            for fixture in history:
                identity.observe(*fixture)
        bio = biographic_candidates(tour, players, profiles)
        return identity_method(identity, tour, players, profiles, observed, bio, "e", "c", "target")

    # A perfect DOB/name/country match may come from the same Sackmann archive.
    # It nominates a candidate, but cannot independently confirm it.
    assert method() is None
    witnesses = [("w1","t1",[("e","c"),("x","cx")]),
                 ("w2","t2",[("e","c"),("y","cy")])]
    assert method(history=witnesses) == "independent_match_history"
    assert method(history=witnesses[:1]) is None
    assert method(observed={}) is None
    for key, wrong in (("dob", "2000-01-03"), ("country", "CZE"), ("hand", "L"), ("name", "")):
        assert method(players={(tour, "e"): {**source[tour, "e"], key:wrong}}) is None
    assert method(players={**source, (tour,"alias"):source[tour,"e"]}, history=witnesses) is None
    assert method(profiles={**profile, (tour,"other"):profile[tour,"c"]}, history=witnesses) is None
    assert method(held={"c"}, history=witnesses) is None
    assert method(players={(tour,"e"):{**source[tour,"e"],"dob":"2000-01-03"}},
                  history=witnesses) is None
    owner = {(ns,"other"): {"status":"confirmed", "cdb_player_id":"c", "evidence":{}}}
    assert method(table=owner, history=witnesses) is None
    assert method(history=witnesses+[("other-match","t",[("e","wrong"),("opponent","x")])]) is None
    assert method(history=witnesses+[("other-match","t",[("alias","c"),("opponent","x")])]) is None


def test_season_gate_keeps_both_limits_strict():
    from cdb_sackmann_waves import season_quality_gate
    good = {"raw_rows":1000, "player_identity_unconfirmed_rows":299,
            "matched":500, "large_conflict_matches":14}
    assert season_quality_gate(good)
    assert not season_quality_gate({**good, "player_identity_unconfirmed_rows":300})
    assert not season_quality_gate({**good, "large_conflict_matches":15})
    assert not season_quality_gate({**good, "raw_rows":0})
    assert not season_quality_gate({k:v for k,v in good.items() if k != "player_identity_unconfirmed_rows"})
    assert not season_quality_gate({**good, "matched":True})


def test_major_diagnostics_are_counterfactual_and_keep_original_orientation():
    from cdb_sackmann_waves import large_conflict_fields, large_conflict_sides, major_conflict_diagnostics
    old = {"p1_aces":1, "p2_aces":9, "p1_double_faults":1, "p2_double_faults":6}
    incoming = {"p1_aces":9, "p2_aces":1, "p1_double_faults":6, "p2_double_faults":1}
    major = large_conflict_fields(old, incoming, set(incoming))
    assert major == set(incoming)
    assert large_conflict_sides(old, incoming, set(incoming)) == {"p1","p2"}
    direction, swap = major_conflict_diagnostics(old, incoming, major)
    assert direction == {"aces:incoming_higher":1, "aces:incoming_lower":1,
                         "double_faults:incoming_higher":1,"double_faults:incoming_lower":1}
    assert swap == "swapped_clears_major_on_same_fields"
    assert incoming["p1_aces"] == 9
    assert major_conflict_diagnostics(old, {"p1_aces":9}, {"p1_aces"})[1] == "insufficient_comparable_evidence"


def test_season_publisher_rejects_identity_gate_independently(tmp_path, monkeypatch):
    import json
    import cdb_sackmann_publish as publisher
    baseline = tmp_path / "_tbt_bundle_manifest.json"
    baseline.write_text("{}")
    report = {"scope":"season-atp-2025", "canonical_manifest_sha256":publisher.digest(baseline),
              "quality_gate":True, "counts":{"raw_rows":100, "player_identity_unconfirmed_rows":30,
                                              "matched":60,"large_conflict_matches":0}}
    (tmp_path / "report.json").write_text(json.dumps(report))
    monkeypatch.setattr(publisher, "verify", lambda *args: None)
    with pytest.raises(RuntimeError, match="Season thresholds"):
        publisher.publish(tmp_path, tmp_path, tmp_path / "persisted")


@pytest.mark.parametrize("family_index", [0, 1], ids=["ATP-main", "ATP-qual-chall"])
def test_season_history_verified_id_pair_recovers_name_mismatch(family_index, tmp_path, monkeypatch):
    from collections import Counter
    from datetime import datetime, timezone
    import json
    from tbt.schemas import MatchRecord
    import cdb_sackmann_csv_stage as stage
    import cdb_sackmann_waves as waves
    import recover_cdb_opponent_service_rates as recovery

    targets = stage.selected_source_files(tmp_path, "season-atp-2025")
    row = {"winner_name":"Alpha Player", "loser_name":"Beta Player", "winner_id":"e1", "loser_id":"e2",
           "tourney_id":"t1", "tourney_date":"2025-01-01", "round":"F", "best_of":"3", "score":"6-2 6-1",
           "w_ace":"5", "l_ace":"1"}
    item = {"row":row, "key":("atp","t1","1"), "origins":[{"file":targets[family_index].relative_to(tmp_path).as_posix()}]}
    match = MatchRecord(match_id="fixture", tour="atp", scheduled_at=datetime(2025,1,2,tzinfo=timezone.utc),
                        player1_id="c2", player1_name="B. Player", player2_id="c1", player2_name="A. Player",
                        winner_id="c1", round_name="F", status="finished", best_of=3,
                        stats={"p2_set1_games":6,"p1_set1_games":2,"p2_set2_games":6,"p1_set2_games":1})
    source = {("atp","e1"):{"name":"alpha player","dob":"2000-01-01","country":"SK","hand":"R"},
              ("atp","e2"):{"name":"beta player","dob":"2001-02-02","country":"CZ","hand":"R"}}
    profiles = tmp_path/"profiles.json"
    payload = {"players":{"c1":{"tour":"ATP", "name":"A. Player","aliases":["Alpha Player"],
                                "birth_date":"2000-01-01","country_code":"SK","country_code3":"SVK","hand":"R"},
                          "c2":{"tour":"ATP", "name":"Beta Player","birth_date":"2001-02-02","country_code":"CZ","hand":"R"}}}
    profiles.write_text(json.dumps(payload))
    canonical = [match]
    history_rows = []
    def read(root, paths, manifest):
        rows = [item] if paths == targets else [item,*history_rows]
        return rows, [], Counter(raw_rows=len(rows))
    monkeypatch.setattr(stage, "read_sources", read)
    monkeypatch.setattr(stage, "read_players", lambda *args: source)
    monkeypatch.setattr(stage, "relevant_years", lambda *args: [2017,2018,2025])
    monkeypatch.setattr("tbt.data.history_snapshot.load_partitions", lambda *args, **kw:
                        [m for m in canonical if m.scheduled_at.year in kw["years"]])
    monkeypatch.setattr(recovery, "_storage", lambda m: {"id":m.match_id})
    def run(existing=()):
        return waves.pilot_plan(tmp_path,tmp_path,targets,{},existing,"season-atp-2025",profiles_path=profiles)

    # Profile/DOB matches alone must not recover a fixture.
    selected, table, rejects, report = run()
    assert not selected and not table
    assert report["counts"]["player_identity_unconfirmed_rows"] == 1
    # Independent old exact-name matches, two tournaments/opponents each.
    for eid,cid,name in (("e1","c1","Alpha Player"),("e2","c2","Beta Player")):
        for i,yr in enumerate((2017,2018),1):
            mid = f"witness-{eid}-{i}"
            opponent = f"opponent-{eid}-{i}"
            opponent_name = f"Historical {eid} Player {i}"
            witness_row = {**row,"winner_name":name,"loser_name":opponent_name,
                           "winner_id":eid,"loser_id":opponent,
                           "tourney_id":mid,"tourney_date":f"{yr}-01-01"}
            history_rows.append({"row":witness_row,"key":("atp",mid,"1"),
                                 "origins":[{"file":f"atp/atp_matches_{yr}.csv"}]})
            canonical.append(MatchRecord(match_id=mid,tour="atp",
                             scheduled_at=datetime(yr,1,2,tzinfo=timezone.utc),
                             player1_id=cid,player1_name=name,
                             player2_id="c-"+opponent,player2_name=opponent_name,
                             winner_id=cid,round_name="F",status="finished",best_of=3,
                             stats={"p1_set1_games":6,"p2_set1_games":2,
                                    "p1_set2_games":6,"p2_set2_games":1}))
    selected, table, rejects, report = run()
    assert [r["match_id"] for r in selected] == ["fixture"]
    assert selected[0]["additions"] == {"p1_aces":1,"p2_aces":5}
    assert report["season_diagnostics"]["id_pair_recovery"]["id_pair_matched"] == 1
    assert report["season_diagnostics"]["id_pair_recovery"]["id_pair_new_stat_values"] == 2
    assert report["counts"]["player_identity_unconfirmed_rows"] == 0
    assert {e["evidence"]["method"] for e in table} == {"independent_match_history"}
    assert all(len(e["evidence"]["matches"]) == 2 for e in table)
    assert all("fixture" not in {v[0] for v in e["evidence"]["matches"]} for e in table)
    # A held canonical ID cannot be rescued through a different alias.
    hold = {"source":"sackmann:atp","external_player_id":"old","cdb_player_id":"c1",
            "status":"quarantine","evidence":{"large_conflict_matches":["prior"]}}
    assert not run([hold])[0]
    # Even a proven pair does not disambiguate duplicate fixtures.
    from dataclasses import replace
    canonical.append(replace(match,match_id="duplicate"))
    assert not run()[0]
    canonical.pop()
    canonical.append(replace(match,match_id="incomplete-duplicate",winner_id=None))
    assert not run()[0]
    canonical.pop()
    # Winner and score must independently agree.
    canonical[0] = replace(match,winner_id="c2")
    assert not run()[0]
    canonical[0] = replace(match,stats={**match.stats,"p2_set1_games":4})
    assert not run()[0]
    canonical[0] = match
    payload["players"]["other"] = {**payload["players"]["c1"],"id":"other"}
    profiles.write_text(json.dumps(payload))
    assert not run()[0]


@pytest.mark.parametrize("winner_p1", [True, False])
def test_service_ratio_and_counts_follow_canonical_player_ids(winner_p1):
    from tbt.data.sackmann_stats import source_statistics, additions
    from cdb_sackmann_waves import large_conflict_fields
    row = {"w_svpt":"100","w_1stIn":"60","w_1stWon":"50","w_2ndWon":"20",
           "l_svpt":"80","l_1stIn":"40","l_1stWon":"24","l_2ndWon":"16"}
    values = source_statistics(row, winner_is_p1=winner_p1)
    w,l = ("p1","p2") if winner_p1 else ("p2","p1")
    assert values[w+"_service_points_won"] == .7
    assert values[l+"_service_points_won"] == .5
    assert values[w+"_service_points_won_n"] == 70
    assert values[l+"_service_points_won_n"] == 40
    assert values[w+"_service_points_total_n"] == 100
    assert values[l+"_service_points_total_n"] == 80
    existing = {w+"_service_points_won":.5,l+"_service_points_won":.7}
    added, bad = additions(existing,values)
    assert large_conflict_fields(existing,values,bad) == set(existing)
    assert not set(existing) & set(added)
    assert existing[w+"_service_points_won"] == .5


def test_provider_set_evidence_can_corroborate_reverse_but_never_write():
    from types import SimpleNamespace
    from cdb_sackmann_waves import service_orientation_evidence
    incoming = {"p1_service_points_won":.5,"p1_service_points_won_n":40,"p1_service_points_total_n":80,
                "p2_service_points_won":.7,"p2_service_points_won_n":70,"p2_service_points_total_n":100}
    existing = {"p1_service_points_won":.7,"p2_service_points_won":.5,"total_sets":2}
    period = {"home_service_points_won_n":35,"home_service_points_total_n":50,
              "away_service_points_won_n":20,"away_service_points_total_n":40}
    raw = {"_tbt_event_identity":{"event_id":"123","status":"finished","home":"winner","away":"loser"},
           "_tbt_statistics_by_set":{"schema":1,"source":"tennisapi1","event_id":"123",
                                     "scope":"post_match_only","orientation":"provider_home_away",
                                     "sets":{"1":period,"2":period}}}
    match = SimpleNamespace(player1_id="loser",player2_id="winner",stats=existing,provider_payload=raw)
    assert service_orientation_evidence(match,incoming) == "canonical_rates_reverse_corroborated"
    assert existing["p1_service_points_won"] == .7
    assert incoming["p1_service_points_won"] == .5
    # This is the actual compact provider schema emitted by parse_statistics:
    # fractional rates and typed service_points_total, with no won_n keys.
    legacy = {"home_service_points_won":.7,"home_service_points_total":50,
              "away_service_points_won":.5,"away_service_points_total":40}
    raw["_tbt_statistics_by_set"]["sets"] = {"1":legacy,"2":legacy}
    assert service_orientation_evidence(match,incoming) == "canonical_rates_reverse_corroborated"
    raw["_tbt_statistics_by_set"]["sets"]["1"] = {**legacy,"home_service_points_won":.705}
    assert service_orientation_evidence(match,incoming) == "incomplete_provider_counts"
    raw["_tbt_statistics_by_set"]["sets"]["1"] = legacy
    raw["_tbt_statistics_by_set"]["sets"].pop("2")
    assert service_orientation_evidence(match,incoming) == "incomplete_provider_sets"
    raw["_tbt_statistics_by_set"]["sets"]["2"] = period
    raw["_tbt_event_identity"]["home"] = "different"
    assert service_orientation_evidence(match,incoming) == "provider_identity_mismatch"


def test_identity_failure_reasons_and_precedence():
    from collections import defaultdict
    from cdb_sackmann_waves import MatchHistoryIdentity, identity_name_index, row_identity_failure
    known = {("atp","a"):{"alpha player"}, ("atp","b"):{"same player"},
             ("atp","c"):{"same player"}, ("wta","x"):{"other tour"}}
    bio = defaultdict(set), defaultdict(set)
    identity = MatchHistoryIdentity("sackmann:atp",{},set())
    names = identity_name_index("atp",known,{})
    def explain(*endpoints):
        return row_identity_failure(identity,"atp",{},{},known,bio,names,endpoints,"target")
    assert explain(("e","Unseen Player",None)) == "missing_in_cdb_evidence"
    assert explain(("e","Other Tour",None)) == "missing_in_cdb_evidence"
    assert explain(("e","Same Player",None)) == "ambiguous_name"
    assert explain(("e","Alpha Player","a")) == "insufficient_independent_witnesses"
    assert explain(("","",None)) == "unresolved"
    identity.observe("w1","t1",[("e","a"),("x","cx")])
    identity.observe("w2","t2",[("e","different"),("y","cy")])
    assert explain(("e","Alpha Player","a"),("f","Unseen Player",None)) == "conflict"


def test_samples_distinct_stratified_and_public_projection_hides_real_ids():
    import json
    from cdb_sackmann_csv_stage import public_summary
    from cdb_sackmann_waves import select_major_conflict_samples
    records = []
    for i in range(32):
        records.append({"match_id":f"private-match-{i}","provider_event_id":f"private-event-{i}",
                        "source_family":("main","qual_chall","futures")[i%3],
                        "winner_side":("winner_p1","winner_p2")[i%2],"rule":"A",
                        "origins":[{"file":"private-file","row":i}],
                        "canonical_statistics_provenance":{"event_id":"private-origin"},
                        "fields":[{"field":"p1_"+("aces" if i<16 else "double_faults"),
                                   "cdb_value":9,"sackmann_value":1}],"verdict":"unresolved"})
    public, private = select_major_conflict_samples(records)
    assert len(public) == len(private) == 20
    assert len({v["match_id"] for v in private}) == 20
    assert sum(v["field"]=="p1_aces" for v in public) == 10
    assert sum(v["field"]=="p1_double_faults" for v in public) == 10
    assert {v["winner_side"] for v in public} == {"winner_p1","winner_p2"}
    assert {v["source_family"] for v in public} == {"main","qual_chall","futures"}
    assert public[0]["event_id"] == private[0]["sample_id"] == "sample-001"
    assert select_major_conflict_samples(list(reversed(records))) == (public,private)
    summary = public_summary({"private_major_conflict_samples":private,
                              "season_diagnostics":{"major_conflict_samples":public}})
    assert "private-" not in json.dumps(summary)
    assert len(select_major_conflict_samples(records[:2])[0]) == 2


def test_major_sample_redacts_invalid_non_numeric_values():
    from types import SimpleNamespace
    from cdb_sackmann_waves import major_sample, select_major_conflict_samples
    m = SimpleNamespace(match_id="private-match",stats={"p1_aces":"private-raw"},
                        provider_payload={"event_id":"123"})
    record = major_sample(m,{"p1_aces":5},{"p1_aces"},"main","winner_p1","A",[])
    public,private = select_major_conflict_samples([record])
    assert public[0]["cdb_value"] is None
    assert public[0]["sackmann_value"] == 5
    assert private[0]["provider_event_id"] == "123"
