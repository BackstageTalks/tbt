from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import pytest
from audit_cdb_score_level import propose_score_correction, audit as source_audit, _read as read_pinned, _blocked_scopes


@pytest.fixture
def pair():
    start = datetime(2026, 1, 21, 12, tzinfo=timezone.utc)
    row = {"match_id": "synthetic", "tour": "wta", "player1_id": "11", "player2_id": "22", "winner_id": "11", "status": "finished", "best_of": 3,
           "scheduled_at": start.isoformat(), "tournament_id": "172865", "round_name": "R64", "tournament_level": "WTA", "provider_payload": {"_tbt_provider_event_id": "123"},
           "stats": {"p1_set1_games": 4, "p2_set1_games": 6, "p1_set2_games": 3, "p2_set2_games": 6, "p1_games_won": 7, "p2_games_won": 12,
                     "p1_sets_won": 2, "p2_sets_won": 0, "total_sets": 2, "total_games": 19, "p1_aces": 12, "p2_aces": 4, "p1_first_serve_win": .65}}
    event = {"id": 123, "homeTeam": {"id": 11, "type": 1}, "awayTeam": {"id": 22, "type": 1}, "startTimestamp": int(start.timestamp()),
             "winnerCode": 1, "status": {"type": "finished"}, "bestOf": 3, "roundInfo": {"name": "Round of 64"}, 
             "tournament": {"id": 172865, "category":{"id":6}, "uniqueTournament": {"id": 2571}}, "homeScore": {"period1": 6, "period2": 6, "current": 2}, "awayScore": {"period1": 4, "period2": 3, "current": 0}}
    return row, event

def _write(path,obj):
    raw=json.dumps(obj,sort_keys=True).encode()
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def _manifest(directory, events, category=-100, **override):
    event=events[0]
    day=datetime.fromtimestamp(event["startTimestamp"],tz=timezone.utc).date()
    # Synthetic original native category-calendar fixture, not a provider call.
    archive=directory/"original.json"
    manifest=directory/"manifest.json"
    sha=_write(archive,{"events":events})
    entry={"path":archive.name,"sha256":sha,
           "retrieval_url":f"https://tennisapi1.p.rapidapi.com/api/tennis/category/{category}/events/{day.day}/{day.month}/{day.year}",
           "provider":"tennisapi1","source_kind":"original_calendar_response",
           "category_id":category,"utc_day":day.isoformat(),**override}
    return manifest,_write(manifest,[entry])


def propose(row,event):
    with TemporaryDirectory() as d:
        try:
            manifest,sha=_manifest(Path(d),[event])
            return propose_score_correction(row,manifest,sha)
        except (ValueError,TypeError):
            return _blocked_scopes("invalid_source_archive")


def audit(rows,events,*,details=False):
    with TemporaryDirectory() as d:
        path=Path(d)
        manifest,ms=_manifest(path,events)
        cp=path/"candidates.json"; cs=_write(cp,rows)
        return source_audit(cp,cs,manifest,ms,details=details)


def test_exact_reversal_and_level_readonly(pair):
    row, event = pair
    old = deepcopy(row)
    result = propose(row, event)
    assert row == old
    changes = result["score_only"]["changes"]
    assert changes == {"p1_games_won": {"before": 7, "after": 12}, "p2_games_won": {"before": 12, "after": 7},
                       "p1_set1_games": {"before": 4, "after": 6}, "p2_set1_games": {"before": 6, "after": 4},
                       "p1_set2_games": {"before": 3, "after": 6}, "p2_set2_games": {"before": 6, "after": 3}}
    assert result["level"]["changes"] == {"tournament_level": {"before": "WTA", "after": "WTA Grand Slam"}}
    for key, change in changes.items():
        row["stats"][key] = change["after"]
    assert propose(row, event)["score_only"]["status"] == "unchanged"


def test_raw_side_swapped(pair):
    row, event = pair
    event["homeTeam"], event["awayTeam"] = event["awayTeam"], event["homeTeam"]
    event["homeScore"], event["awayScore"] = event["awayScore"], event["homeScore"]
    event["winnerCode"] = 2
    assert propose(row, event)["score_only"]["status"] == "proposal"


@pytest.mark.parametrize("field,value", [("id",124),("startTimestamp",0),("winnerCode",2),("roundInfo",{"name":"Final"}),
                                          ("tournament",{"id":987}),("status",{"type":"finished","description":"Retired"}),
                                          ("homeTeam",{"id":99,"type":1}),("awayTeam",{"id":22,"type":2})])
def test_identity_fail_closed(pair, field, value):
    row, event = pair
    event[field] = value
    assert all(r["status"] == "blocked" for r in propose(row, event).values())


@pytest.mark.parametrize("changes", [{"p1_set2_games":None}, {"p1_set1_games":5}, {"p1_set3_games":6}, {"p2_games_won":99}, {"total_games":20}, {"p1_set1_tiebreak_points":5}])
def test_partial_or_mixed_score_blocked(pair, changes):
    row, event = pair
    row["stats"].update(changes)
    assert propose(row, event)["score_only"]["status"] == "blocked"


@pytest.mark.parametrize("mutate", [lambda e:e["homeScore"].pop("period1"), lambda e:e.update(bestOf=5),
                                   lambda e:e["awayScore"].update(period1=6), lambda e:e["homeScore"].update(period6=6),
                                   lambda e:e["homeScore"].update(period2=10)])
def test_invalid_raw_score_blocked(pair, mutate):
    row,event=pair
    mutate(event)
    assert propose(row,event)["score_only"]["status"]=="blocked"


def test_no_name_only_slam_qualification_or_conflicting_mapping(pair):
    row,event=pair
    event["tournament"]["name"]="Australian Open"
    event["tournament"]["uniqueTournament"]["id"]=999
    assert propose(row,event)["level"]["status"]=="blocked"
    event["tournament"]["uniqueTournament"]["id"]=2361
    assert propose(row,event)["level"]["status"]=="blocked"
    event["tournament"]["uniqueTournament"]["id"]=2571
    row["round_name"]=event["roundInfo"]["name"]="Qualifying round 1"
    assert propose(row,event)["level"]["status"]=="blocked"


def test_duplicate_witnesses_default_aggregate_only(pair):
    row,event=pair
    assert "private_details" not in audit([row],[event])
    result=audit([row],[event,deepcopy(event)],details=True)
    assert result["private_details"][0]["score_only"]["reason"]=="missing_or_ambiguous_identity"
    result=audit([row,deepcopy(row)],[event])
    assert result["counts"]["score_only"]=={"blocked:missing_or_ambiguous_identity":2}


def test_cli_readonly_pinned_bytes(pair,tmp_path):
    row,event=pair
    candidates=tmp_path/"candidates.json"
    cs=_write(candidates,[row])
    manifest,ms=_manifest(tmp_path,[event])
    files=[candidates,manifest,tmp_path/"original.json"]
    original=[p.read_bytes() for p in files]
    assert read_pinned(candidates,cs)==[row]
    with pytest.raises(ValueError):
        read_pinned(candidates,"0"*64)
    script=Path(__file__).resolve().parents[1]/"scripts/audit_cdb_score_level.py"
    result=subprocess.check_output([sys.executable,str(script),"--candidates",str(candidates),"--candidates-sha256",cs,"--manifest",str(manifest),"--manifest-sha256",ms],text=True)
    report=json.loads(result)
    assert report["dry_run"] and not report["production_mutated"] and "private_details" not in report
    assert [p.read_bytes() for p in files]==original



def test_quarantined_native_identity_and_conflicting_unique(pair):
    row,event=pair
    row["provider_payload"]["_tbt_event_identity"]={"event_id":"123","status":"mismatch"}
    assert propose(row,event)["score_only"]["reason"]=="quarantined_identity"
    del row["provider_payload"]["_tbt_event_identity"]
    row["provider_payload"]["tournament"]={"uniqueTournament":{"id":17}}
    assert propose(row,event)["score_only"]["reason"]=="unique_tournament_mismatch"


def test_bofive_full_third_set_orientation(pair):
    row,event=pair
    row.update(tour="atp",tournament_id="172867",tournament_level="ATP",best_of=5)
    row["stats"].update(p1_set3_games=2,p2_set3_games=6,p1_games_won=9,p2_games_won=18,p1_sets_won=3,total_games=27,total_sets=3)
    event.update(tournament={"id":172867,"category":{"id":3},"uniqueTournament":{"id":2361}},bestOf=5)
    event["homeScore"].update(period3=6,current=3)
    event["awayScore"].update(period3=2)
    result=propose(row,event)
    assert result["score_only"]["changes"]["p1_set3_games"]=={"before":2,"after":6}
    assert result["level"]["status"]=="proposal"


@pytest.mark.parametrize("aliases", [
    {"eventId":124}, {"winnerId":22}, {"winnerTeamId":22},
    {"tournamentId":172867}, {"season":{"id":99},"seasonId":100},
    {"homeTeamId":22}, {"scheduledAt":"2026-01-21T13:00:00Z"},
    {"roundName":"Final"},
])
def test_conflicting_native_aliases_refused(pair, aliases):
    row,event=pair
    event.update(aliases)
    assert all(r["status"]=="blocked" for r in propose(row,event).values())


def test_matching_native_aliases_and_explicit_all_stat_hold(pair):
    row,event=pair
    event.update(eventId="123",event_id=123,winnerId=11,winnerTeamId="11", tournamentId=172865,
                 season={"id":99},seasonId=99,homeTeamId="11",awayTeamId=22,
                 scheduledAt=row["scheduled_at"],roundName="R64")
    result=propose(row,event)
    assert result["score_only"]["status"]=="proposal"
    assert result["level"]["status"]=="proposal"
    assert result["all_stat_swap"]["status"]=="blocked"
    assert all("aces" not in k and "serve" not in k for k in result["score_only"]["changes"])


def test_duplicate_conflicting_alias_not_silently_discarded(pair,tmp_path):
    row,event=pair
    bad={**event,"eventId":999,"homeScore":{"period1":4}}
    manifest,sha=_manifest(tmp_path,[event,bad])
    with pytest.raises(ValueError):
        propose_score_correction(row,manifest,sha)


@pytest.mark.parametrize("change", [
    {"provider":"foreign"}, {"source_kind":"merged_provider_payload"},
    {"retrieval_url":"https://example.org/source"},
    {"retrieval_url":"https://tennisapi1.p.rapidapi.com/api/tennis/category/6/events/21/1/2026"},
    {"sha256":"0"*64}, {"path":"../outside.json"}, {"utc_day":"2026-01-22"},
    {"category_id":44},
])
def test_independent_source_manifest_admission(pair,tmp_path,change):
    row,event=pair
    manifest,sha=_manifest(tmp_path,[event],**change)
    with pytest.raises(ValueError):
        propose_score_correction(row,manifest,sha)


def test_compact_marker_never_passes_as_independent_native_raw(pair,tmp_path):
    row,event=pair
    event["_tbt_source_category_id"]=-100
    manifest,sha=_manifest(tmp_path,[event])
    with pytest.raises(ValueError):
        propose_score_correction(row,manifest,sha)


def test_manifest_and_candidate_pin_duplicate_json_and_receipts(pair,tmp_path):
    row,event=pair
    manifest,sha=_manifest(tmp_path,[event])
    candidates=tmp_path/"candidate.json"
    cs=_write(candidates,[row])
    with pytest.raises(ValueError):
        source_audit(candidates,"0"*64,manifest,sha)
    with pytest.raises(ValueError):
        source_audit(candidates,cs,manifest,"0"*64)
    receipt=json.loads(manifest.read_text())[0]
    sha=_write(manifest,[receipt,receipt])
    with pytest.raises(ValueError):
        propose_score_correction(row,manifest,sha)
    duplicate=b'{"events":[],"events":[]}'
    (tmp_path/"original.json").write_bytes(duplicate)
    receipt["sha256"]=hashlib.sha256(duplicate).hexdigest()
    sha=_write(manifest,[receipt])
    with pytest.raises(ValueError):
        propose_score_correction(row,manifest,sha)


@pytest.mark.parametrize("change", [
    {"category":{"id":3}}, {"category":{}}, {"category":{"id":6},"categoryId":3},
])
def test_raw_tour_category_conflict_blocks(pair,change):
    row,event=pair
    event["tournament"].update(change)
    assert propose(row,event)["score_only"]["status"]=="blocked"


def test_unlisted_edition_and_explicit_level_hold(pair,tmp_path):
    row,event=pair
    row["tournament_id"]="999999"
    event["tournament"]["id"]=999999
    result=propose(row,event)
    assert result["score_only"]["status"]=="proposal" and result["level"]["status"]=="blocked"
    row,event=deepcopy(pair)
    # A recognized level may not be silently overwritten by category markers.
    row["tournament_level"]="WTA 250"
    assert propose(row,event)["level"]["status"]=="blocked"


def test_old_year_with_current_edition_id_cannot_be_promoted(pair):
    row,event=pair
    start=datetime(2025,1,21,12,tzinfo=timezone.utc)
    row["scheduled_at"]=start.isoformat()
    event["startTimestamp"]=int(start.timestamp())
    assert propose(row,event)["level"]["status"]=="blocked"


def test_tour_calendar_without_native_slam_category_not_level_evidence(pair,tmp_path):
    row,event=pair
    manifest,sha=_manifest(tmp_path,[event],category=6)
    result=propose_score_correction(row,manifest,sha)
    assert result["score_only"]["status"]=="proposal"
    assert result["level"]["status"]=="blocked"


def test_full_event_identity_receipt_not_generic_event_id(pair):
    row,event=pair
    row["provider_payload"]={"event_id":"123"}
    assert propose(row,event)["score_only"]["reason"]=="unbound_native_identity"


def test_duplicate_canonical_match_ids_hold(pair):
    row,event=pair
    other=deepcopy(row);other["provider_payload"]["_tbt_provider_event_id"]="124"
    another=deepcopy(event);another["id"]=124
    result=audit([row,other],[event,another])
    assert result["counts"]["score_only"]=={"blocked:missing_or_ambiguous_identity":2}


@pytest.mark.parametrize("bad_claims", [
    {"_tbt_provider_event_id":"123","event_id":"999"},
    {"_tbt_provider_event_id":"123","event_id":"BAD"},
    {"_tbt_provider_event_id":"999","event":{"id":"123"}},
    {"_tbt_provider_event_id":"00123","event_id":"999"},
    {"_tbt_provider_event_id":"123","_tbt_event_identity":"malformed"},
])
def test_conflicting_candidate_aliases_quarantine_clean_rows(pair,bad_claims):
    row,event=pair
    other=deepcopy(row);other["match_id"]="different-synthetic-match"
    other["provider_payload"]=bad_claims
    result=audit([row,other],[event])
    assert result["counts"]["score_only"]=={"blocked:missing_or_ambiguous_identity":2}
    assert result["counts"]["level"]=={"blocked:missing_or_ambiguous_identity":2}


def test_union_of_conflicting_native_claims_quarantines_all_touched_ids(pair):
    row,event=pair
    second=deepcopy(row);second["match_id"]="second-synthetic-match"
    second["provider_payload"]={"_tbt_provider_event_id":"999"}
    another=deepcopy(event);another["id"]=999
    third=deepcopy(row);third["match_id"]="third-synthetic-match"
    third["provider_payload"]={"_tbt_provider_event_id":"123","_tbt_event_identity":{"event_id":"999"}}
    result=audit([row,second,third],[event,another])
    assert result["counts"]["score_only"]=={"blocked:missing_or_ambiguous_identity":3}


@pytest.mark.parametrize("witness", [
    {"_tbt_event_identity":{"event_id":"123","status":"finished","home":"999","away":"22"}},
    {"_tbt_event_identity":{"event_id":"123","status":"finished","home":"22","away":"11"}},
    {"_tbt_event_identity":{"event_id":"123","status":"finished","home":"BAD","away":"22"}},
    {"tournament":{"uniqueTournament":{"id":"BAD"}}},
    {"tournament":{"category":{"id":3}}},
    {"event":{"id":"999"}},
    {"homeTeam":{"id":"11","type":2}},
    {"homeTeam":{"id":"999","type":1}},
])
def test_explicit_canonical_identity_witnesses_cannot_be_ignored(pair,witness):
    row,event=pair
    row["provider_payload"].update(witness)
    result=propose(row,event)
    assert result["score_only"]["status"]=="blocked" and result["level"]["status"]=="blocked"


@pytest.mark.parametrize("witness", [
    {},
    {"_tbt_event_identity":{"event_id":"123","status":"finished","home":"11","away":"22"}},
    {"tournament":{"uniqueTournament":{"id":"2571"},"category":{"id":6}},"homeTeam":{"id":"11","type":1}},
])
def test_absent_or_consistent_canonical_optional_witnesses_are_allowed(pair,witness):
    row,event=pair
    row["provider_payload"].update(witness)
    assert propose(row,event)["score_only"]["status"]=="proposal"


def test_nested_native_event_never_supplies_different_aggregates(pair):
    row,event=pair
    event["event"]={"homeScore":{"period1":6,"period2":6,"current":2},
                    "awayScore":{"period1":0,"period2":0,"current":0}}
    row["stats"].update(p1_games_won=0,p2_games_won=12,total_games=12)
    result=propose(row,event)
    assert result["score_only"]["status"]=="blocked"
    assert result["level"]["status"]=="blocked"


def test_parser_aggregate_must_agree_with_oriented_root_periods(pair):
    from unittest.mock import patch
    import audit_cdb_score_level as oracle
    row,event=pair
    real=oracle.parse_event_score
    def incompatible(*args,**kwargs):
        result=real(*args,**kwargs)
        return {**result,"p1_games_won":12,"p2_games_won":0,"total_games":12}
    with patch.object(oracle,"parse_event_score",side_effect=incompatible):
        result=propose(row,event)
    assert result["score_only"]["reason"]=="native_period_aggregate_conflict"


@pytest.mark.parametrize("aliases", [
    {"best_of":5}, {"setsToPlay":5}, {"sets_to_play":5},
    {"best_of":"BAD"}, {"setsToPlay":True}, {"sets_to_play":3.5},
    {"best_of":"3e0"}, {"bestOf":None}, {"bestOf":""},
])
def test_native_format_aliases_must_be_explicit_valid_and_unanimous(pair,aliases):
    row,event=pair
    event.update(aliases)
    result=propose(row,event)
    assert result["score_only"]["status"]=="blocked"
    assert result["level"]["status"]=="blocked"


@pytest.mark.parametrize("aliases", [
    {"best_of":"3","setsToPlay":3.0,"sets_to_play":"3.0"},
    {"bestOf":None,"sets_to_play":3},
    {"bestOf":None,"best_of":3,"setsToPlay":None},
])
def test_missing_or_unanimous_native_format_aliases_are_allowed(pair,aliases):
    row,event=pair
    event.update(aliases)
    result=propose(row,event)
    assert result["score_only"]["status"]=="proposal"
    assert result["level"]["status"]=="proposal"


@pytest.mark.parametrize("side,key,value", [
    ("homeScore","display",0), ("homeScore","norm",1),
    ("awayScore","display",2), ("awayScore","norm",1),
    ("homeScore","display","BAD"), ("awayScore","norm",False),
    ("homeScore","current",True), ("homeScore","norm",2.5),
    ("awayScore","display","0e0"),
])
def test_all_native_summary_aliases_must_match_root_set_wins(pair,side,key,value):
    row,event=pair
    event[side][key]=value
    result=propose(row,event)
    assert result["score_only"]["status"]=="blocked"
    assert result["level"]["status"]=="blocked"


def test_consistent_score_summary_aliases_and_away_orientation(pair):
    row,event=pair
    event["homeScore"].update(display="2",norm=2.0)
    event["awayScore"].update(display="0",norm=0)
    assert propose(row,event)["score_only"]["status"]=="proposal"
    event["homeTeam"],event["awayTeam"]=event["awayTeam"],event["homeTeam"]
    event["homeScore"],event["awayScore"]=event["awayScore"],event["homeScore"]
    event["winnerCode"]=2
    assert propose(row,event)["score_only"]["status"]=="proposal"
    event["awayScore"]["norm"]=0
    assert propose(row,event)["score_only"]["status"]=="blocked"


def test_absent_native_summary_is_not_a_contradictory_witness(pair):
    row,event=pair
    event["homeScore"].pop("current")
    event["awayScore"].pop("current")
    assert propose(row,event)["score_only"]["status"]=="proposal"


@pytest.mark.parametrize("marker", [
    {"best_of":5}, {"sets_to_play":"BAD"},
    {"_tbt_match_format":{"status":"conflict","provider_best_of":3,"score_best_of":5}},
    {"_tbt_match_format":{"source":"provider_payload","best_of":5}},
    {"_tbt_score":{"best_of_source":"provider_payload","best_of":"BAD"}},
    {"_tbt_match_format":[]}, {"_tbt_score":False},
])
def test_explicit_canonical_format_witness_conflict_remains_on_hold(pair,marker):
    row,event=pair
    row["provider_payload"].update(marker)
    result=propose(row,event)
    assert result["score_only"]["status"]=="blocked"
    assert result["level"]["status"]=="blocked"
