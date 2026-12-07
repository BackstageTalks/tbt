import json
from pathlib import Path
from copy import deepcopy

import pytest

import cdb_sackmann_profile_dob as dob


def player(name, country="SK", tour="ATP", **extra):
    return {"name":name,"country_code":country,"tour":tour,**extra}


def payload(**players):
    return {"schema":1,"generated_at":"unchanged","presentation_only":True,"players":players}


def source(pid,name,country="SK",tour="atp",birth="2000-02-29",row=2):
    return {"id":pid,"tour":tour,"row":row,"names":{dob.name_key(name)},
            "countries":{country},"country_ok":True,"dob":birth}


def plan(data, rows):
    return dob.build_plan(data, rows)


def test_atp_and_wta_exact_alias_country_null_only_and_repeat_zero():
    data = payload(a=player("Novak Test",aliases=["Test, Novák"],birth_date=None,rank=10),
                   b=player("Sofia Example",country="CZ",tour="WTA",other=[1,2]))
    rows = [source("1","Novák Test"),source("2","Sofia Example","CZ","wta","2001-01-02")]
    changes, rejected, counts, tours = plan(data,rows)
    assert len(changes)==2 and not rejected and counts["new_dobs"]==2
    assert tours["atp"]["new_dobs"]==tours["wta"]["new_dobs"]==1
    after=dob.apply_plan(data,changes)
    assert after["players"]["a"]["birth_date"]=="2000-02-29"
    assert after["players"]["b"]["birth_date"]=="2001-01-02"
    assert dob.verify_diff(data,after,changes)["existing_values_overwritten"]==0
    assert not plan(after,rows)[0]
    assert data["players"]["a"]["birth_date"] is None
    tampered=deepcopy(after)
    tampered["players"]["a"]["rank"]=11
    with pytest.raises(RuntimeError,match="unexpected"):
        dob.verify_diff(data,tampered,changes)


@pytest.mark.parametrize("old",["1999-01-01","",0,False,"invalid"])
def test_populated_dob_never_overwritten(old):
    data=payload(a=player("Alpha Player",birth_date=old))
    changes, quarantine, _, _=plan(data,[source("1","Alpha Player")])
    assert not changes and quarantine[0]["reason"]=="existing_dob_conflict"
    with pytest.raises(RuntimeError,match="non_null"):
        dob.apply_plan(data,[{"profile_id":"a","birth_date":"2000-02-29"}])


def test_existing_equivalent_date_and_alternate_timestamp_are_protected():
    data=payload(a=player("Alpha Player",date_of_birth="2000-02-29"),
                 b=player("Beta Player",birth_timestamp=951782400))
    rows=[source("1","Alpha Player"),source("2","Beta Player")]
    assert not plan(data,rows)[0]
    assert dob.existing_dob(data["players"]["b"])==("populated","2000-02-29")


def test_alias_collision_reverse_and_unknown_tour_block_even_existing_profile():
    rows=[source("1","Alpha Player")]
    data=payload(a=player("Alpha Player"),b=player("Another Player",aliases=["Alpha Player"],birth_date="2000-02-29"))
    changes, quarantine, _, _=plan(data,rows)
    assert not changes and {q["reason"] for q in quarantine}=={"ambiguous_reverse_profile_name_country"}
    data["players"]["b"]["tour"]=""
    assert not plan(data,rows)[0]


def test_source_duplicates_even_with_missing_dob_and_duplicate_id_other_name():
    data=payload(a=player("Alpha Player"))
    rows=[source("1","Alpha Player"),source("2","Alpha Player",birth="",row=3)]
    assert plan(data,rows)[1][0]["reason"]=="ambiguous_source_name_country"
    rows=[source("1","Alpha Player"),source("1","Another Player",row=3)]
    assert plan(data,rows)[1][0]["reason"]=="duplicate_or_invalid_source_id"


def test_invalid_profile_ids_country_conflict_no_fuzzy_or_cross_tour():
    data=payload(a=player("Alpha Player",id="b"),b=player("Other Player",id="b"))
    rows=[source("1","Alpha Player"),source("2","Other Player")]
    assert not plan(data,rows)[0]
    data=payload(a=player("Alpha Player",country_code3="CZE"))
    assert not plan(data,rows)[0]
    assert not plan(payload(a=player("A Player")),rows)[0]
    assert not plan(payload(a=player("Alpha Player",tour="WTA")),rows)[0]
    assert not plan(payload(a=player("Alpha Player",country="CZ")),rows)[0]


def test_pinned_csv_checksum_and_competing_missing_date(tmp_path):
    hashes={}
    for tour in dob.TOURS:
        f=tmp_path/tour/f"{tour}_players.csv"
        f.parent.mkdir()
        f.write_text("player_id,name_first,name_last,dob,ioc\n1,Alpha,Player,20000229,SVK\n2,Alpha,Player,,SVK\n")
        hashes[f"{tour}/{tour}_players.csv"]=dob.sha(f)
    rows,pins=dob.read_source(tmp_path,hashes)
    assert pins==hashes and len(rows)==4
    assert not plan(payload(a=player("Alpha Player")),rows)[0]
    hashes["atp/atp_players.csv"]="0"*64
    with pytest.raises(RuntimeError,match="checksum"):
        dob.read_source(tmp_path,hashes)


def test_duplicate_json_keys_fail_closed(tmp_path):
    f=tmp_path/"p.json"
    f.write_text('{"players":{"a":{},"a":{}}}')
    with pytest.raises(RuntimeError,match="duplicate_json"):
        dob.strict_json(f)


def test_exact_dry_run_receipt_and_drift(tmp_path):
    dob.write_json(tmp_path/"plan.json",[])
    dob.write_json(tmp_path/"quarantine.json",[])
    rev="a"*40
    report={"baseline_profile_sha256":"b"*64,"plan_sha256":dob.sha(tmp_path/"plan.json"),
            "quarantine_sha256":dob.sha(tmp_path/"quarantine.json")}
    dob.write_json(tmp_path/"report.json",{**report,"execution":{"mode":"dry-run","workflow_sha":rev,"run_id":42,"run_attempt":1}})
    run={"id":42,"run_attempt":1,"head_sha":rev,"head_branch":"main","event":"workflow_dispatch",
         "status":"completed","conclusion":"success","path":dob.WORKFLOW}
    tag="blinq-sackmann-dob-dryrun-42-1"
    dob.verify_dry_run(tag,tmp_path,report,rev,run)
    with pytest.raises(RuntimeError,match="drift"):
        dob.verify_dry_run(tag,tmp_path,{**report,"baseline_profile_sha256":"c"*64},rev,run)
    with pytest.raises(RuntimeError,match="not_successful"):
        dob.verify_dry_run(tag,tmp_path,report,rev,{**run,"conclusion":"failure"})
    with pytest.raises(RuntimeError,match="not_successful"):
        dob.verify_dry_run(tag,tmp_path,report,rev,{**run,"run_attempt":2})


def test_player_asset_transaction_blocks_ordinary_writer(monkeypatch,tmp_path):
    from release_store import ReleaseStore
    store=object.__new__(ReleaseStore)
    store.repository=dob.REPO
    store.tag=dob.TAG
    monkeypatch.setattr(store,"_release_asset_inventory",lambda:{dob.MARKER_PREFIX+"1-1.json":{}})
    with pytest.raises(RuntimeError,match="awaiting recovery"):
        store.upload_bundle([tmp_path/dob.PROFILE])
    with pytest.raises(RuntimeError,match="pending_transaction"):
        dob.assert_idle({dob.MARKER_PREFIX+"1-1.json":{}})
    monkeypatch.setattr(store,"_release_asset_inventory",lambda:{"blinq-txn-a.json":{}})
    with pytest.raises(RuntimeError,match="manual review"):
        store.upload_bundle([tmp_path/dob.PROFILE])


def test_workflow_private_main_approval_lock_and_readback_guards():
    workflow=Path(dob.WORKFLOW).read_text()
    assert "github.event_name == 'workflow_dispatch'" in workflow
    assert "github.ref == 'refs/heads/main'" in workflow
    assert "group: tbt-player-assets-writer" in workflow
    assert workflow.index("Acquire global canonical writer lock") < workflow.index("Checksum stage")
    assert "test \"$APPROVED\" = true" in workflow
    assert "CDB_LOCK_RETAINED_PROFILE_PUBLICATION_UNVERIFIED" in workflow
    assert "actions/upload-artifact" not in workflow
    assert "RAPIDAPI" not in workflow
