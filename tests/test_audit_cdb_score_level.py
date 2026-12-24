from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest
from audit_cdb_score_level import propose, audit, read_pinned


@pytest.fixture
def pair():
    start = datetime(2026, 1, 21, 12, tzinfo=timezone.utc)
    row = {"match_id": "synthetic", "tour": "wta", "player1_id": "11", "player2_id": "22", "winner_id": "11", "status": "finished", "best_of": 3,
           "scheduled_at": start.isoformat(), "tournament_id": "172865", "round_name": "R64", "tournament_level": "WTA", "provider_payload": {"_tbt_provider_event_id": "123"},
           "stats": {"p1_set1_games": 4, "p2_set1_games": 6, "p1_set2_games": 3, "p2_set2_games": 6, "p1_games_won": 7, "p2_games_won": 12,
                     "p1_sets_won": 2, "p2_sets_won": 0, "total_sets": 2, "total_games": 19, "p1_aces": 12, "p2_aces": 4, "p1_first_serve_win": .65}}
    event = {"id": 123, "homeTeam": {"id": 11, "type": 1}, "awayTeam": {"id": 22, "type": 1}, "startTimestamp": int(start.timestamp()),
             "winnerCode": 1, "status": {"type": "finished"}, "bestOf": 3, "roundInfo": {"name": "Round of 64"}, "_tbt_source_category_id": -100,
             "tournament": {"id": 172865, "uniqueTournament": {"id": 2571}}, "homeScore": {"period1": 6, "period2": 6, "current": 2}, "awayScore": {"period1": 4, "period2": 3, "current": 0}}
    return row, event


def test_exact_reversal_and_level_readonly(pair):
    row, event = pair
    old = deepcopy(row)
    result = propose(row, event)
    assert row == old
    changes = result["score"]["changes"]
    assert changes == {"p1_games_won": {"before": 7, "after": 12}, "p2_games_won": {"before": 12, "after": 7},
                       "p1_set1_games": {"before": 4, "after": 6}, "p2_set1_games": {"before": 6, "after": 4},
                       "p1_set2_games": {"before": 3, "after": 6}, "p2_set2_games": {"before": 6, "after": 3}}
    assert result["level"]["changes"] == {"tournament_level": {"before": "WTA", "after": "WTA Grand Slam"}}
    for key, change in changes.items():
        row["stats"][key] = change["after"]
    assert propose(row, event)["score"]["status"] == "unchanged"


def test_raw_side_swapped(pair):
    row, event = pair
    event["homeTeam"], event["awayTeam"] = event["awayTeam"], event["homeTeam"]
    event["homeScore"], event["awayScore"] = event["awayScore"], event["homeScore"]
    event["winnerCode"] = 2
    assert propose(row, event)["score"]["status"] == "proposal"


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
    assert propose(row, event)["score"]["status"] == "blocked"


@pytest.mark.parametrize("mutate", [lambda e:e["homeScore"].pop("period1"), lambda e:e.update(bestOf=5),
                                   lambda e:e["awayScore"].update(period1=6), lambda e:e["homeScore"].update(period6=6),
                                   lambda e:e["homeScore"].update(period2=10)])
def test_invalid_raw_score_blocked(pair, mutate):
    row,event=pair
    mutate(event)
    assert propose(row,event)["score"]["status"]=="blocked"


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
    assert result["private_details"][0]["score"]["reason"]=="missing_or_ambiguous_identity"
    result=audit([row,deepcopy(row)],[event])
    assert result["counts"]["score"]=={"blocked:missing_or_ambiguous_identity":2}


def test_cli_readonly_pinned_bytes(pair,tmp_path):
    row,event=pair
    files=[tmp_path/"candidates.json",tmp_path/"witnesses.json"]
    for path, obj in zip(files,(row,event)):
        path.write_text(json.dumps([obj]))
    original=[p.read_bytes() for p in files]
    sha=[hashlib.sha256(b).hexdigest() for b in original]
    assert read_pinned(files[0],sha[0])==[row]
    with pytest.raises(ValueError):
        read_pinned(files[0],"0"*64)
    script=Path(__file__).resolve().parents[1]/"scripts/audit_cdb_score_level.py"
    result=subprocess.check_output([sys.executable,str(script),"--candidates",str(files[0]),"--candidates-sha256",sha[0],"--witnesses",str(files[1]),"--witnesses-sha256",sha[1]],text=True)
    report=json.loads(result)
    assert report["dry_run"] and not report["production_mutated"] and "private_details" not in report
    assert [p.read_bytes() for p in files]==original



def test_quarantined_native_identity_and_conflicting_unique(pair):
    row,event=pair
    row["provider_payload"]["_tbt_event_identity"]={"event_id":"123","status":"mismatch"}
    assert propose(row,event)["score"]["reason"]=="quarantined_identity"
    del row["provider_payload"]["_tbt_event_identity"]
    row["provider_payload"]["tournament"]={"uniqueTournament":{"id":17}}
    assert propose(row,event)["score"]["reason"]=="unique_tournament_mismatch"


def test_bofive_full_third_set_orientation(pair):
    row,event=pair
    row.update(tour="atp",tournament_id="172867",tournament_level="ATP",best_of=5)
    row["stats"].update(p1_set3_games=2,p2_set3_games=6,p1_games_won=9,p2_games_won=18,p1_sets_won=3,total_games=27,total_sets=3)
    event.update(tournament={"id":172867,"uniqueTournament":{"id":2361}},bestOf=5)
    event["homeScore"].update(period3=6,current=3)
    event["awayScore"].update(period3=2)
    result=propose(row,event)
    assert result["score"]["changes"]["p1_set3_games"]=={"before":2,"after":6}
    assert result["level"]["status"]=="proposal"
