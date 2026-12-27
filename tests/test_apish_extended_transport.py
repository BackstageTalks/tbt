"""Offline-only transport contract tests; no API, credentials or releases."""
import json
from pathlib import Path
import shutil

import pytest

import apish_extended_guard as g
import apish_extended_transport as t
from test_apish_extended_guard import prepared


@pytest.fixture
def wiring(prepared, tmp_path):
    history, receipt, pages, tree, _, payload, approval = prepared
    env = {"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"workflow_dispatch",
           "GITHUB_REPOSITORY":t.CODE_REPO,"GITHUB_REF":"refs/heads/main",
           "GITHUB_WORKFLOW_REF":t.CODE_REPO+"/"+t.WORKFLOW+"@refs/heads/main",
           "TBT_DATA_REPOSITORY":t.PRIVATE,"GITHUB_SHA":approval["revision"],
           "GITHUB_RUN_ID":"99","GITHUB_RUN_ATTEMPT":"1"}
    run,attempt=g.TAG.fullmatch(approval["dry_run_tag"]).groups()
    def meta(r,a,mode):
        return {"id":int(r),"run_attempt":int(a),"path":t.WORKFLOW,
                "event":"workflow_dispatch","head_branch":"main","head_sha":approval["revision"],
                "repository":{"full_name":t.CODE_REPO},"head_repository":{"full_name":t.CODE_REPO},
                "display_title":f"API.SH extended {mode}",
                "status":"completed" if mode=="dry-run" else "in_progress",
                "conclusion":"success" if mode=="dry-run" else None}
    runs={(run,attempt):meta(run,attempt,"dry-run"),("99","1"):meta("99","1","write")}
    proofdir=tmp_path/"proof-release"; proofdir.mkdir()
    (proofdir/"stage.json").write_bytes(payload)
    doc=g.encoded(g.receipt_document(approval))
    (proofdir/"receipt.json").write_bytes(doc)
    (proofdir/"SHA256SUMS").write_bytes(g.proof_checksums(payload,doc))
    published={}
    releases={approval["dry_run_tag"]:proofdir}
    override={}
    calls=[]
    def gh(*args):
        calls.append(args)
        if args[:2]==("repo","view"):
            return json.dumps({"visibility":override.get("visibility","PRIVATE")})
        if args[0]=="api" and "/actions/runs/" in args[1]:
            bits=args[1].split("/")
            return json.dumps(runs[(bits[-3],bits[-1])])
        if args[0]=="api" and "/releases/tags/" in args[1]:
            tag=args[1].split("/")[-1]
            return json.dumps({"id":123,"tag_name":tag,"immutable":override.get("immutable",True),
                               "draft":False,"assets":[{"name":p.name,"id":i+1,"state":"uploaded",
                                               "size":p.stat().st_size,"download_count":len(calls)}
                                               for i,p in enumerate(sorted(releases[tag].iterdir()))]})
        if args[:2]==("release","download"):
            for p in releases[args[2]].iterdir():
                shutil.copyfile(p,Path(args[-1])/p.name)
            return ""
        if args[:2]==("release","create"):
            tag=args[2]
            assert tag not in releases
            root=tmp_path/tag; root.mkdir()
            for s in args[3:args.index("-R")]:
                p=Path(s); shutil.copyfile(p,root/p.name)
            releases[tag]=root
            return ""
        raise AssertionError(args)
    class Locks:
        def __init__(self): self.owned=None
        def acquire(self,repo,state):
            assert repo==t.PRIVATE and self.owned is None
            self.owned={"tag_sha":"a"*40}; return self.owned.copy()
        def verify(self,repo,state):
            assert repo==t.PRIVATE and self.owned is not None
            return self.owned.copy()
        def release(self,repo,state):
            self.verify(repo,state); self.owned=None
    locks=Locks()
    class Store:
        def __init__(self,repo,tag,dest,require_existing):
            assert (repo,tag,require_existing)==(t.PRIVATE,t.TAG,True)
            self.dest=dest
        def _download_asset(self,name):
            assert name==g.BUNDLE
            shutil.copyfile(history/name,self.dest/name)
        def upload_bundle(self,paths):
            published["assets"]=[p.name for p in paths]
            published["root"]=self.dest
    def stable(repo,tag,dest):
        assert (repo,tag)==(t.PRIVATE,t.TAG)
        if "root" in published:
            shutil.copytree(published["root"],dest)
            from test_apish_extended_guard import bundle
            return bundle(dest)
        shutil.copytree(history,dest)
        return receipt
    def make(enabled=True):
        return t.StagedStatsTransport(approval,request_tag="blinq-apish-extended-request-"+"b"*32,
                                      dry_run_request_tag="blinq-apish-extended-request-"+"a"*32,
                                      enabled=enabled,env=env,github=gh,store=Store,
                                      stable=stable,locks=locks,revision=lambda:approval["revision"])
    return make,env,runs,override,calls,locks,published,history,pages,tree,approval


def test_transport_exact_guarded_rehearsal(wiring,tmp_path):
    make,_,_,_,calls,locks,published,_,pages,tree,approval=wiring
    adapter=make()
    result=g.execute_guarded(approval=approval,transport=adapter,pages=pages,tree=tree,
                             work=tmp_path/"execute",enabled=True)
    assert result["fields"]==approval["fields"] and result["repeat_new_values"]==0
    assert locks.owned is None and published["assets"]==["history-2025.parquet",g.HISTORY]
    assert sum(c[:2]==("release","create") for c in calls)==1


def test_disabled_and_wrong_context(wiring):
    make,env,_,_,calls,*_=wiring
    with pytest.raises(RuntimeError,match="disabled"): make(False)
    env["GITHUB_REF"]="refs/heads/not-main"
    with pytest.raises(RuntimeError,match="context"): make()
    assert calls==[]


def test_private_visibility_before_any_release_or_lock(wiring):
    make,_,_,override,calls,locks,*_=wiring
    override["visibility"]="PUBLIC"
    with pytest.raises(RuntimeError,match="visibility"): make()
    assert len(calls)==1 and locks.owned is None


@pytest.mark.parametrize("change",["head_sha","path","display_title","run_attempt","conclusion"])
def test_prior_wrong_run_no_lock_or_publication(wiring,tmp_path,change):
    make,_,runs,_,_,locks,published,_,pages,tree,approval=wiring
    run,attempt=g.TAG.fullmatch(approval["dry_run_tag"]).groups()
    runs[(run,attempt)][change]="wrong"
    with pytest.raises(RuntimeError):
        g.execute_guarded(approval=approval,transport=make(),pages=pages,tree=tree,
                          work=tmp_path/"execute",enabled=True)
    assert locks.owned is None and published=={}


def test_mutable_dry_run_no_lock_or_publication(wiring,tmp_path):
    make,_,_,override,_,locks,published,_,pages,tree,approval=wiring
    override["immutable"]=False
    with pytest.raises(RuntimeError,match="immutable"):
        g.execute_guarded(approval=approval,transport=make(),pages=pages,tree=tree,
                          work=tmp_path/"execute",enabled=True)
    assert locks.owned is None and published=={}


def test_publish_second_cas_blocks_changed_manifest(wiring,tmp_path):
    make,_,_,_,_,locks,published,history,_,_,approval=wiring
    adapter=make()
    state=adapter.acquire_lock()
    (history/g.BUNDLE).write_bytes(b"changed")
    with pytest.raises(RuntimeError,match="changed immediately"):
        adapter.publish_bundle(history,("history-2025.parquet",g.HISTORY))
    assert published=={} and adapter.verify_lock(state)
