"""Offline route and private request transport contracts; no live GH calls."""
import base64
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

import pytest
import yaml

import apish_extended_guard as g
import apish_extended_route as r
import apish_extended_transport as t
from test_apish_extended_guard import prepared


DRY="blinq-apish-extended-request-"+"a"*32
WRITE="blinq-apish-extended-request-"+"b"*32


@pytest.fixture
def setup(prepared,tmp_path):
    history,receipt,pages,tree,expected,payload,approval=prepared
    pin=expected["source_tree"]; commit="c"*40
    req={"schema":"apish_extended_request_v1","mode":"dry-run","source_commit":commit,
         "expected":expected,"stage_sha256":approval["stage_sha256"]}
    wreq={**req,"mode":"write","dry_run_request":DRY,"dry_run_tag":approval["dry_run_tag"]}
    releases={}; calls=[]; mutations={}
    for tag,obj in ((DRY,req),(WRITE,wreq)):
        p=tmp_path/tag; p.mkdir(); raw=g.encoded(obj)
        (p/"request.json").write_bytes(raw)
        (p/"SHA256SUMS").write_bytes((hashlib.sha256(raw).hexdigest()+"  request.json\n").encode())
        releases[tag]=p
    def gh(*args):
        calls.append(args)
        if args[:2]==("repo","view"): return json.dumps({"visibility":"PRIVATE"})
        if args[0]=="api" and "/actions/runs/" in args[1]:
            mode="write" if "/99/" in args[1] else "dry-run"
            run="99" if mode=="write" else "123"
            return json.dumps({"id":int(run),"run_attempt":1,"path":t.WORKFLOW,
                               "event":"workflow_dispatch","head_branch":"main",
                               "head_sha":expected["revision"],"repository":{"full_name":t.CODE_REPO},
                               "head_repository":{"full_name":t.CODE_REPO},
                               "display_title":f"API.SH extended {mode}","status":"in_progress"})
        if args[0]=="api" and "/releases/tags/" in args[1]:
            tag=args[1].split("/")[-1]; root=releases[tag]
            return json.dumps({"id":1,"tag_name":tag,"immutable":not mutations.get("mutable"),
                               "draft":False,"assets":[{"name":p.name,"id":n+1,"state":"uploaded","size":p.stat().st_size}
                                                        for n,p in enumerate(sorted(root.iterdir()))]})
        if args[:2]==("release","download"):
            for p in releases[args[2]].iterdir(): shutil.copyfile(p,Path(args[-1])/p.name)
            return ""
        if args[:2]==("release","create"):
            root=tmp_path/args[2]; root.mkdir()
            for s in args[3:args.index("-R")]:
                p=Path(s); shutil.copyfile(p,root/p.name)
            releases[args[2]]=root; return ""
        if args[0]=="api" and "/git/commits/" in args[1]:
            return json.dumps({"sha":commit,"tree":{"sha":pin}})
        if args[0]=="api" and "/git/trees/" in args[1]: return tree.read_text()
        if args[0]=="api" and "/git/blobs/" in args[1]:
            raw=next(pages.iterdir()).read_bytes()
            return json.dumps({"sha":args[1].split("/")[-1],"encoding":"base64",
                               "size":len(raw),"content":base64.b64encode(raw).decode()})
        raise AssertionError(args)
    def stable(repo,tag,dest):
        assert (repo,tag)==(t.PRIVATE,t.TAG)
        shutil.copytree(history,dest); return receipt
    env={"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"workflow_dispatch","GITHUB_REPOSITORY":t.CODE_REPO,
         "GITHUB_REF":"refs/heads/main","GITHUB_WORKFLOW_REF":t.CODE_REPO+"/"+t.WORKFLOW+"@refs/heads/main",
         "TBT_DATA_REPOSITORY":t.PRIVATE,"GITHUB_SHA":expected["revision"],
         "GITHUB_RUN_ID":"123","GITHUB_RUN_ATTEMPT":"1"}
    return req,wreq,releases,calls,mutations,gh,stable,env,expected,history


def test_route_seals_successful_exact_dryrun(setup,tmp_path):
    req,_,releases,calls,_,gh,stable,env,expected,history=setup
    work=tmp_path/"work"; work.mkdir()
    original={p.name:g.digest(p) for p in history.iterdir()}
    r.run_route("dry-run",DRY,work,env=env,revision=lambda:expected["revision"],github=gh,stable=stable)
    proof=releases["blinq-apish-extended-dryrun-123-1"]
    assert g.digest(proof/"stage.json")==req["stage_sha256"]
    assert original=={p.name:g.digest(p) for p in history.iterdir()}
    assert len([c for c in calls if c[:2]==("release","create")])==1


def test_mutable_request_prevents_source_or_snapshot(setup,tmp_path):
    _,_,_,calls,mutations,gh,stable,env,expected,_=setup
    mutations["mutable"]=True; work=tmp_path/"work"; work.mkdir()
    with pytest.raises(RuntimeError,match="immutable"):
        r.run_route("dry-run",DRY,work,env=env,revision=lambda:expected["revision"],github=gh,stable=stable)
    assert not any("/git/" in " ".join(c) for c in calls)


def test_wrong_prior_scope_prevents_source_or_snapshot(setup,tmp_path):
    _,wreq,releases,calls,_,gh,stable,env,expected,_=setup
    wreq["stage_sha256"]="0"*64; raw=g.encoded(wreq)
    (releases[WRITE]/"request.json").write_bytes(raw)
    (releases[WRITE]/"SHA256SUMS").write_bytes((hashlib.sha256(raw).hexdigest()+"  request.json\n").encode())
    env["GITHUB_RUN_ID"]="99"; work=tmp_path/"work"; work.mkdir()
    with pytest.raises(RuntimeError,match="differs"):
        r.run_route("write",WRITE,work,env=env,revision=lambda:expected["revision"],github=gh,stable=stable)
    assert not any("/git/" in " ".join(c) for c in calls)


def test_write_route_requires_prior_and_seals_private_receipt(setup,tmp_path,monkeypatch):
    _,wreq,releases,_,_,gh,stable,env,expected,_=setup
    env['GITHUB_RUN_ID']='99'; work=tmp_path/'work'; work.mkdir()
    seen={}
    def fake_transport(approval,**kwargs):
        seen['approval']=approval; seen['kwargs']=kwargs; return object()
    def fake_execute(**kwargs):
        assert kwargs['enabled'] is True and kwargs['approval']==seen['approval']
        seen['execute']=True
        return {'fields':expected['fields'],'repeat_new_values':0,'provider_requests':0}
    monkeypatch.setattr(g,'execute_guarded',fake_execute)
    r.run_route('write',WRITE,work,env=env,revision=lambda:expected['revision'],github=gh,
                stable=stable,transport=fake_transport)
    assert seen['execute'] and seen['kwargs']['dry_run_request_tag']==DRY
    proof=releases['blinq-apish-extended-readback-99-1']
    raw=(proof/'receipt.json').read_bytes()
    assert (proof/'SHA256SUMS').read_bytes()==(hashlib.sha256(raw).hexdigest()+'  receipt.json\n').encode()
    assert json.loads(raw)['approved']['stage_sha256']==wreq['stage_sha256']


def test_wrong_context_before_any_gh(setup,tmp_path):
    _,_,_,calls,_,gh,stable,env,expected,_=setup
    env["GITHUB_EVENT_NAME"]="pull_request"; work=tmp_path/"work"; work.mkdir()
    with pytest.raises(RuntimeError,match="dispatch"):
        r.run_route("dry-run",DRY,work,env=env,revision=lambda:expected["revision"],github=gh,stable=stable)
    assert calls==[]


def test_route_binding_and_opaque_run_name():
    doc=yaml.safe_load(Path(t.WORKFLOW).read_text())
    inputs=doc[True]["workflow_dispatch"]["inputs"]
    assert inputs["apish_extended_mode"]["default"]=="off"
    assert inputs["apish_extended_request"]["type"]=="string"
    assert "inputs.apish_extended_request" not in doc["run-name"]
    assert "API.SH extended dry-run" in doc["run-name"] and "API.SH extended write" in doc["run-name"]
    job=doc["jobs"]["apish-extended"]
    assert job["permissions"]=={"contents":"read","actions":"read"}
    assert "workflow_dispatch" in job["if"] and "refs/heads/main" in job["if"]
    assert "apish_extended" not in doc["jobs"]["enrich"]["if"]
    assert job["env"]["GH_TOKEN"]==doc["jobs"]["enrich"]["env"]["GH_TOKEN"]
    assert job['env']['GH_ACTIONS_TOKEN']=='${{ github.token }}'
    assert "release --if-held" not in str(job)
    assert doc[True]["schedule"]==[{"cron":"0 8 * * *"}]


@pytest.mark.parametrize("changes,success",[
    ({},True),({"APISH_EXTENDED_MODE":"write"},True),
    ({"APISH_EXTENDED_MODE":"off"},False),({"APISH_EXTENDED_REQUEST":"not-opaque"},False),
    ({"GITHUB_EVENT_NAME":"pull_request"},False),({"GITHUB_REF":"refs/heads/side"},False),
    ({"ITF_MODE":"write"},False),({"PULSE_MODE":"dry-run"},False),
    ({"MATCHSTAT_TAG":"old"},False),({"MATCHSTAT_SHA":"old"},False),
    ({"MATCHSTAT_DRY_RUN":"old"},False),({"PRIMARY_REVALIDATION_SHA":"old"},False),
    ({"MATCHSTAT_MODE":"write"},False)])
def test_mutual_exclusion_shell(tmp_path,changes,success):
    doc=yaml.safe_load(Path(t.WORKFLOW).read_text())
    step=next(s for s in doc["jobs"]["route"]["steps"] if s.get("id")=="request")
    output=tmp_path/"route-output"
    env={"GITHUB_EVENT_NAME":"workflow_dispatch","GITHUB_REF":"refs/heads/main",
         "ITF_MODE":"legacy","PULSE_MODE":"off","MATCHSTAT_MODE":"dry-run",
         "MATCHSTAT_TAG":"","MATCHSTAT_SHA":"","MATCHSTAT_DRY_RUN":"","PRIMARY_REVALIDATION_SHA":"",
         "APISH_EXTENDED_MODE":"dry-run","APISH_EXTENDED_REQUEST":DRY,"GITHUB_OUTPUT":str(output)}
    env.update(changes)
    result=subprocess.run(["/bin/bash","-c",step["run"]],env=env,capture_output=True,text=True)
    assert (result.returncode==0)==success
    if success: assert output.read_text()==f"source=apish_extended\nmode={env['APISH_EXTENDED_MODE']}\n"
    else: assert not output.exists()
