"""Explicit private-request route for existing guarded staged-stats workflow.

Only a manual main workflow dispatch with an opaque request tag can enter.
Private hashes, counts, source paths and exceptions never reach public logs.
No provider client. Separate immutable requests for dry-run and write.
"""
from __future__ import annotations

import argparse
import base64
from contextlib import redirect_stdout, redirect_stderr
import hashlib
import json
import os
from pathlib import Path
import tempfile
import re

import apish_archive_review as archive
import apish_extended_guard as g
import apish_extended_transport as t
from cdb_matchstat_batch import unique_object
from download_stable_cdb import download_with_rate_limit_wait
from release_store import gh

NAMES = ("request.json", "SHA256SUMS")
CAP = 128 * 1024 * 1024


def json_bytes(raw):
    return json.loads(raw, object_pairs_hook=unique_object)


def private_release(tag, names, destination, github):
    def metadata():
        data = json.loads(github("api",f"repos/{t.PRIVATE}/releases/tags/{tag}"))
        assets = data.get("assets",[])
        t.need(data.get("tag_name")==tag and data.get("immutable") is True
               and data.get("draft") is False and len(assets)==len(names)
               and {a.get("name") for a in assets}==set(names)
               and all(type(a.get("id")) is int and a["id"]>0 and a.get("state")=="uploaded" for a in assets),
               "Private immutable release mismatch")
        return (data.get("id"),tuple(sorted((a["name"],a["id"],a.get("size"),a.get("digest")) for a in assets)))
    before=metadata()
    t.need(destination.is_dir() and not any(destination.iterdir()),"Release readback must be empty")
    github("release","download",tag,"-R",t.PRIVATE,"-D",str(destination))
    t.need(before==metadata() and {p.name for p in destination.iterdir()}==set(names)
           and all(p.is_file() and not p.is_symlink() for p in destination.iterdir()),"Private release changed")


def read_request(tag, mode, destination, github=gh):
    t.need(t.REQUEST.fullmatch(tag) and mode in ("dry-run","write"),"Invalid request selector")
    destination.mkdir()
    private_release(tag,NAMES,destination,github)
    p=destination/"request.json"; sums=destination/"SHA256SUMS"
    t.need(p.stat().st_size<=16384 and sums.stat().st_size==79,"Invalid request size")
    raw=p.read_bytes()
    t.need(sums.read_bytes()==(hashlib.sha256(raw).hexdigest()+"  request.json\n").encode(),
           "Private request checksum mismatch")
    request=json_bytes(raw)
    common={"schema","mode","source_commit","expected","stage_sha256"}
    t.need(set(request)==common|({"dry_run_tag","dry_run_request"} if mode=="write" else set())
           and request["schema"]=="apish_extended_request_v1" and request["mode"]==mode
           and g.hexpin(request["source_commit"],40) and g.hexpin(request["stage_sha256"]),"Invalid exact request")
    g.reviewed(request["expected"])
    if mode=="write":
        t.need(t.REQUEST.fullmatch(request["dry_run_request"]) and request["dry_run_request"]!=tag
               and g.TAG.fullmatch(request["dry_run_tag"]),"Invalid prior proof reference")
    return request


def actions_gh(*args):
    """Reuse the existing workflow's read-only github.token for Actions only."""
    t.need(len(args)==2 and args[0]=="api"
           and re.fullmatch(r"repos/BackstageTalks/tbt/actions/runs/[1-9][0-9]{0,20}/attempts/[1-9][0-9]{0,9}",args[1]),
           "Non-Actions endpoint refused")
    original=os.environ.get("GH_TOKEN")
    token=os.environ.get("GH_ACTIONS_TOKEN")
    t.need(bool(token),"Missing existing Actions read credential")
    try:
        os.environ["GH_TOKEN"]=token
        return gh(*args)
    finally:
        if original is None:
            os.environ.pop("GH_TOKEN",None)
        else:
            os.environ["GH_TOKEN"]=original


def action_context(mode, tag, env, revision, github, actions_github):
    t.need(t.REQUEST.fullmatch(tag) and mode in ("dry-run","write"),"Invalid route")
    e=env
    t.need(e.get("GITHUB_ACTIONS")=="true" and e.get("GITHUB_EVENT_NAME")=="workflow_dispatch"
           and e.get("GITHUB_REPOSITORY")==t.CODE_REPO and e.get("GITHUB_REF")=="refs/heads/main"
           and e.get("GITHUB_WORKFLOW_REF")==t.CODE_REPO+"/"+t.WORKFLOW+"@refs/heads/main"
           and e.get("TBT_DATA_REPOSITORY")==t.PRIVATE and g.hexpin(e.get("GITHUB_SHA"),40)
           and revision()==e["GITHUB_SHA"] and re_run(e.get("GITHUB_RUN_ID"),20)
           and re_run(e.get("GITHUB_RUN_ATTEMPT"),9),"Not existing approved main dispatch")
    t.need(json.loads(github("repo","view",t.PRIVATE,"--json","visibility")).get("visibility")=="PRIVATE",
           "Request repository not private")
    run=json.loads(actions_github("api",f"repos/{t.CODE_REPO}/actions/runs/{e['GITHUB_RUN_ID']}/attempts/{e['GITHUB_RUN_ATTEMPT']}"))
    t.need(str(run.get("id"))==e["GITHUB_RUN_ID"] and str(run.get("run_attempt"))==e["GITHUB_RUN_ATTEMPT"]
           and run.get("path")==t.WORKFLOW and run.get("event")=="workflow_dispatch"
           and run.get("head_branch")=="main" and run.get("head_sha")==e["GITHUB_SHA"]
           and run.get("repository",{}).get("full_name")==t.CODE_REPO
           and run.get("head_repository",{}).get("full_name")==t.CODE_REPO
           and run.get("display_title")==f"API.SH extended {mode}"
           and run.get("status")=="in_progress","Exact action dispatch mismatch")


def re_run(value, digits):
    return isinstance(value,str) and value.isascii() and value.isdecimal() and 0<len(value)<=digits and value[0]!="0"


def source_archive(request, work, github):
    pin=request["expected"]["source_tree"]; commit=request["source_commit"]
    meta=json.loads(github("api", f"repos/{t.PRIVATE}/git/commits/{commit}"))
    t.need(meta.get("sha")==commit and meta.get("tree",{}).get("sha")==pin,"Source commit/tree mismatch")
    tree=work/"tree.json"
    raw=github("api",f"repos/{t.PRIVATE}/git/trees/{pin}?recursive=1").encode()
    t.need(len(raw)<=CAP,"Source archive tree too large")
    tree.write_bytes(raw)
    entries=archive._entries(tree,pin)
    pages=work/"pages"; pages.mkdir(); total=0
    selected={n:v for n,v in entries.items() if archive.HISTORY.search(n)}
    t.need(0<len(selected)<=2000,"Invalid history archive inventory")
    for n,v in sorted(selected.items()):
        t.need(v["type"]=="blob" and v["mode"]=="100644" and Path(n).name==n
               and g.hexpin(v["sha"],40),"Invalid source archive path")
        data=json.loads(github("api",f"repos/{t.PRIVATE}/git/blobs/{v['sha']}"))
        t.need(data.get("sha")==v["sha"] and data.get("encoding")=="base64"
               and type(data.get("size")) is int and 0<data["size"]<=16*1024*1024,
               "Source archive blob metadata invalid")
        blob=base64.b64decode("".join(data["content"].split()),validate=True)
        total+=len(blob)
        t.need(len(blob)==data["size"] and total<=CAP and archive._git_sha("blob",blob)==v["sha"],
               "Source archive blob integrity invalid")
        (pages/n).write_bytes(blob)
    archive.read_pages(tree,pages,pin)
    return pages,tree


def run_route(mode,tag,work,*,env=None,revision=t.checkout_revision,github=gh,
              stable=download_with_rate_limit_wait,transport=t.StagedStatsTransport,actions_github=None):
    env=os.environ if env is None else env
    actions_github=github if actions_github is None else actions_github
    action_context(mode,tag,env,revision,github,actions_github)
    req=read_request(tag,mode,work/"request",github)
    t.need(req["expected"]["revision"]==env["GITHUB_SHA"],"Private request revision changed")
    if mode=="write":
        prior=read_request(req["dry_run_request"],"dry-run",work/"prior-request",github)
        t.need(all(req[k]==prior[k] for k in ("source_commit","expected","stage_sha256")),
               "Prior private dry-run request differs")
    pages,tree=source_archive(req,work,github)
    run,attempt=env["GITHUB_RUN_ID"],env["GITHUB_RUN_ATTEMPT"]
    approval={**req["expected"],"stage_sha256":req["stage_sha256"],
              "dry_run_tag":req.get("dry_run_tag",f"blinq-apish-extended-dryrun-{run}-{attempt}")}
    g.reviewed(approval,approval=True)
    if mode=="dry-run":
        before=work/"before"
        receipt=stable(t.PRIVATE,t.TAG,before)
        payload,_=g.build_stage(before,receipt,pages,tree,req["expected"])
        g.validate_stage(payload,approval)
        proof=g.rehearse(before,receipt,pages,tree,payload,approval,work/"local")
        output=work/"sealed"
        g.write_dry_run_evidence(proof,payload,approval,output,protected=(before,pages,tree))
        names=("stage.json","receipt.json","SHA256SUMS")
        tag=approval["dry_run_tag"]
        github("release","create",tag,*(str(output/n) for n in names),"-R",t.PRIVATE,
               "--title","Immutable API.SH extended dry-run proof","--notes","Exact private proof; never overwrite.")
        readback=work/"readback"; readback.mkdir()
        private_release(tag,names,readback,github)
        g._exact_readback(readback,{n:g.digest(output/n) for n in names})
        return
    adapter=transport(approval,request_tag=tag,dry_run_request_tag=req["dry_run_request"],
                      enabled=True,env=env,github=github,revision=revision,actions_github=actions_github)
    result=g.execute_guarded(approval=approval,transport=adapter,pages=pages,tree=tree,
                             work=work/"execute",enabled=True)
    # Durable exact private aggregate readback; stage and row data stay private.
    output=work/"readback-receipt"; output.mkdir()
    raw=g.encoded({"schema":"apish_extended_readback_v1","approved":approval,"result":result})
    (output/"receipt.json").write_bytes(raw)
    (output/"SHA256SUMS").write_bytes((hashlib.sha256(raw).hexdigest()+"  receipt.json\n").encode())
    readback_tag=f"blinq-apish-extended-readback-{run}-{attempt}"
    names=("receipt.json","SHA256SUMS")
    github("release","create",readback_tag,*(str(output/n) for n in names),"-R",t.PRIVATE,
           "--title","Immutable API.SH extended independent readback","--notes","Exact private proof; never overwrite.")
    dest=work/"receipt-readback"; dest.mkdir()
    private_release(readback_tag,names,dest,github)
    g._exact_readback(dest,{n:g.digest(output/n) for n in names})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode",choices=("dry-run","write"),required=True)
    parser.add_argument("--request",required=True)
    args=parser.parse_args()
    # Do not publish private exceptions or statistics in public Actions logs.
    # An attempted partial write retains the global lock for private inspection.
    try:
        with tempfile.TemporaryDirectory(prefix="ash-extended-private-") as work:
            with open(os.devnull,"w") as private_output, redirect_stdout(private_output), redirect_stderr(private_output):
                run_route(args.mode,args.request,Path(work),actions_github=actions_gh)
    except Exception:
        raise SystemExit("API.SH extended guarded route stopped; inspect privately. Never clear a possibly partial writer lock.")
    print("API.SH extended guarded route verified; private proof/readback retained.")


if __name__=="__main__":
    main()
