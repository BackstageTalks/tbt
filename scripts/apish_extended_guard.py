"""Separately opted-in API.SH extended NULL-only stage and guarded executor.

The CLI only stages and rehearses on a copy. Remote execution has no CLI,
credentials, workflow, provider or dispatch path in this module. An existing
reviewed guarded transport must explicitly enable the executor, supply an
immutable same-revision dry-run proof, a writer lock, physical backup/readback
and a coherent snapshot. No legacy APISH or Matchstat allowlist is widened.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil

import apish_extended_review as review
from cdb_matchstat_batch import digest, unique_object
from offline_exact_cdb_write import write_exact_stats_partition
from recover_cdb_opponent_service_rates import _sha, _storage, verify_readback
from tbt.data import sackmann_stats as box
from tbt.data.history_snapshot import load_snapshot

SCHEMA = "apish_extended_history_v1"
BUNDLE = "_tbt_bundle_manifest.json"
HISTORY = "history_manifest.json"
REVIEW = {"revision", "source_tree", "bundle_sha256", "history_manifest_sha256",
          "proposal_sha256", "matches", "fields"}
APPROVAL = REVIEW | {"stage_sha256", "dry_run_tag"}
ROW = {"match_id", "utc_year", "additions", "prewrite_hash", "source_stats_hash"}
PART = re.compile(r"history-(?:19|20)[0-9]{2}[.]parquet")
TAG = re.compile(r"blinq-apish-extended-dryrun-([1-9][0-9]{0,20})-([1-9][0-9]{0,9})")
BACKUP_TAG = re.compile(r"blinq-apish-extended-prewrite-[1-9][0-9]{0,20}-[1-9][0-9]{0,9}")
PRIVATE_REPO = "BackstageTalks/tbt-data"
MAX_STAGE_BYTES = 128 * 1024 * 1024


def require(ok, message):
    if not ok:
        raise ValueError(message)


def hexpin(value, length=64):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{"+str(length)+r"}", value) is not None


def count(value):
    return type(value) is int and value > 0


def read_json(path):
    return json.loads(Path(path).read_bytes(), object_pairs_hook=unique_object)


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)+"\n").encode()


def reviewed(expected, *, approval=False):
    require(isinstance(expected, dict) and set(expected)==(APPROVAL if approval else REVIEW), "Invalid exact approval shape")
    require(hexpin(expected["revision"], 40) and hexpin(expected["source_tree"], 40), "Missing exact code/source revision")
    require(all(hexpin(expected[k]) for k in ("bundle_sha256", "history_manifest_sha256", "proposal_sha256")),
            "Missing reviewed source/target/proposal pin")
    require(count(expected["matches"]) and count(expected["fields"])
            and expected["fields"]<=expected["matches"]*len(box.SACKMANN_FIELDS), "Invalid positive approved extension scope")
    if approval:
        require(hexpin(expected["stage_sha256"]) and isinstance(expected["dry_run_tag"], str)
                and TAG.fullmatch(expected["dry_run_tag"]), "Missing immutable stage approval")
    return expected


def verified_snapshot(root, receipt, bundle_sha, history_sha):
    """Check coherent read-only receipt and physical bytes of every history asset."""
    root=Path(root)
    if not isinstance(receipt, dict):
        receipt=read_json(receipt)
    require(hexpin(bundle_sha) and hexpin(history_sha) and receipt.get("schema")==1
            and receipt.get("status")=="verified" and receipt.get("provider_api_requests")==0
            and receipt.get("manifest_sha256")==bundle_sha, "Unverified coherent CDB receipt")
    def regular(name):
        p=root/name
        require(p.is_file() and not p.is_symlink(), "Missing or nonregular history asset")
        return p
    bundle, manifest=regular(BUNDLE), regular(HISTORY)
    require(digest(bundle)==bundle_sha and digest(manifest)==history_sha, "Canonical manifest pin changed")
    files=read_json(bundle)["files"]; years=read_json(manifest)["years"]
    require(isinstance(years, dict) and bool(years), "Missing history years")
    def check_file(name, meta):
        p=regular(name)
        require(type(meta["bytes"]) is int and meta["bytes"]==p.stat().st_size
                and hexpin(meta["sha256"]) and digest(p)==meta["sha256"], "Canonical asset checksum changed")
    check_file(HISTORY, files[HISTORY])
    expected_names=set()
    for year, meta in years.items():
        name="history-"+year+".parquet"
        require(PART.fullmatch(name) and meta["asset"]==name and meta["year"]==int(year)
                and count(meta["rows"]), "Invalid canonical year entry")
        require(all(meta[k]==files[name][k] for k in ("sha256","bytes")), "History/bundle manifest disagree")
        check_file(name, meta)
        expected_names.add(name)
    require(expected_names=={k for k in files if PART.fullmatch(k)}
            =={p.name for p in root.glob("history-*.parquet")}, "Incomplete history inventory")
    return {year: meta["sha256"] for year, meta in years.items()}


def proposal_digest(rows):
    h=sha256()
    for row in rows:
        h.update(json.dumps([row["match_id"], row["additions"]], sort_keys=True, allow_nan=False).encode()+b"\n")
    return h.hexdigest()


def validate_stage(raw, expected):
    reviewed(expected, approval="stage_sha256" in expected)
    require(isinstance(raw,bytes) and 0<len(raw)<=MAX_STAGE_BYTES,"Extended stage size invalid")
    if "stage_sha256" in expected:
        require(sha256(raw).hexdigest()==expected["stage_sha256"], "Unapproved stage bytes")
    data=json.loads(raw, object_pairs_hook=unique_object)
    require(isinstance(data, dict) and set(data)=={"schema","reviewed","year_digests","rows"}
            and data["schema"]==SCHEMA and data["reviewed"]=={k:expected[k] for k in REVIEW}, "Unapproved extension schema or proof")
    require(isinstance(data["year_digests"],dict) and bool(data["year_digests"])
            and all(isinstance(y,str) and PART.fullmatch("history-"+y+".parquet") and hexpin(v)
                    for y,v in data["year_digests"].items()), "Invalid changed-year pin")
    rows=data["rows"]
    require(isinstance(rows,list) and len(rows)==expected["matches"], "Reviewed match count changed")
    seen=set(); fields=0; years=set()
    for row in rows:
        require(isinstance(row,dict) and set(row)==ROW, "Invalid extended staging row")
        mid,y,adds=row["match_id"],row["utc_year"],row["additions"]
        require(isinstance(mid,str) and mid.strip() and mid not in seen and type(y) is int
                and str(y) in data["year_digests"] and hexpin(row["prewrite_hash"])
                and hexpin(row["source_stats_hash"]), "Invalid staged canonical identity or prior hash")
        require(isinstance(adds,dict) and bool(adds) and set(adds)<=box.SACKMANN_FIELDS, "Unsupported extension field")
        for key,value in adds.items():
            require(box.valid(key,value) and (type(value) is int if key in box.SACKMANN_COUNT_FIELDS
                                               else type(value) in (int,float)), "Invalid typed extension value")
        seen.add(mid); years.add(str(y)); fields+=len(adds)
    require([r["match_id"] for r in rows]==sorted(seen) and years==set(data["year_digests"])
            and fields==expected["fields"] and proposal_digest(rows)==expected["proposal_sha256"],
            "Reviewed proposal digest or exact scope changed")
    require(encoded(data)==raw, "Noncanonical stage serialization")
    return data


def build_stage(history, snapshot_receipt, pages, tree, expected):
    """Re-run the fixed all-archive review; stage exact approved NULL additions only."""
    reviewed(expected)
    history=Path(history)
    pins=verified_snapshot(history,snapshot_receipt,expected["bundle_sha256"],expected["history_manifest_sha256"])
    staged=[]
    report=review.review(history,Path(pages),Path(tree),expected["source_tree"],expected["history_manifest_sha256"],
                         observe_proposal=lambda mid,y,v: staged.append({"match_id":mid,"utc_year":y,"additions":v}))
    require(report["mode"]=="extended_dry_run" and report["overwrites"]==report["replay_delta"]==0
            and report["proposal_sha256"]==expected["proposal_sha256"]
            and report["totals"].get("matches")==expected["matches"] and report["totals"].get("fields")==expected["fields"],
            "Fixed review differs from exact approved proposal")
    groups=defaultdict(list)
    for row in staged:
        groups[row["utc_year"]].append(row)
    for y, items in groups.items():
        records=load_snapshot(history/f"history-{y}.parquet")
        index={str(m.match_id):m for m in records}
        require(len(index)==len(records), "Duplicate canonical stage identity")
        for row in items:
            m=index.get(row["match_id"])
            require(m is not None and m.scheduled_at.year==y
                    and all((m.stats or {}).get(k) is None for k in row["additions"]), "Stage target is missing or non-NULL")
            row["prewrite_hash"]=_sha(_storage(m)); row["source_stats_hash"]=_sha(dict(m.stats or {}))
    require(pins==verified_snapshot(history,snapshot_receipt,expected["bundle_sha256"],expected["history_manifest_sha256"]),
            "Canonical history changed during review")
    payload=encoded({"schema":SCHEMA,"reviewed":expected,
                     "year_digests":{str(y):pins[str(y)] for y in groups},
                     "rows":sorted(staged,key=lambda r:r["match_id"])})
    validate_stage(payload,expected)
    return payload,report


def groups(data):
    out=defaultdict(list)
    for row in data["rows"]:
        out[row["utc_year"]].append(row)
    return out


def _new_dir(path, protected=()):
    path=Path(path)
    require(not path.exists() and all(not path.resolve().is_relative_to(Path(p).resolve())
                                     and not Path(p).resolve().is_relative_to(path.resolve()) for p in protected),
            "Output must be a new separate private directory")
    path.mkdir(parents=True)
    return path


def verify_changes(before, after, data):
    """Full before/after comparison, exact staged cells and untouched years."""
    before,after=Path(before),Path(after)
    by_year=groups(data)
    original=read_json(before/HISTORY)["years"]; final=read_json(after/HISTORY)["years"]
    require(set(original)==set(final), "Persisted partition inventory changed")
    matches=fields=0
    for y,meta in original.items():
        name=meta["asset"]
        if int(y) not in by_year:
            require(digest(before/name)==digest(after/name)==meta["sha256"] and final[y]==meta,
                    "Unstaged year changed")
            continue
        rows=by_year[int(y)]
        require(digest(before/name)==data["year_digests"][y], "Reviewed prewrite year changed")
        left,right=load_snapshot(before/name),load_snapshot(after/name)
        idx={str(m.match_id):m for m in left}
        require(len(idx)==len(left) and all(r["match_id"] in idx and
                all((idx[r["match_id"]].stats or {}).get(k) is None for k in r["additions"]) for r in rows),
                "Existing value overwrite or missing stage identity")
        proof=verify_readback(left,right,rows)
        require(proof["status"]=="verified" and proof["existing_values_overwritten"]==0
                and proof["enriched_matches"]==len(rows)
                and proof["new_stat_values"]==sum(len(r["additions"]) for r in rows), "Exact stats readback failed")
        require(final[y]["rows"]==meta["rows"] and digest(after/name)==final[y]["sha256"], "Changed year manifest invalid")
        matches+=proof["enriched_matches"]; fields+=proof["new_stat_values"]
    require(matches==data["reviewed"]["matches"] and fields==data["reviewed"]["fields"], "Full readback counts differ")
    return {"matches":matches,"fields":fields,"existing_values_overwritten":0}


def replay_zero(history,pages,tree,data):
    r=review.review(Path(history),Path(pages),Path(tree),data["reviewed"]["source_tree"],digest(Path(history)/HISTORY))
    require(r["totals"].get("fields",0)==r["totals"].get("matches",0)==0
            and r["proposal_sha256"]==sha256(b"").hexdigest()
            and r["overwrites"]==r["replay_delta"]==0, "Full source repeat is not zero")


def rehearse(history, snapshot_receipt, pages, tree, payload, expected, output):
    """Copy exact canonical files and mutate ONLY the new local rehearsal."""
    history=Path(history); data=validate_stage(payload,expected)
    pins=verified_snapshot(history,snapshot_receipt,expected["bundle_sha256"],expected["history_manifest_sha256"])
    require(all(pins[y]==v for y,v in data["year_digests"].items()), "Stage year pin mismatch")
    output=_new_dir(output,(history,Path(pages),Path(tree)))
    for name in (BUNDLE,HISTORY,*["history-"+y+".parquet" for y in sorted(pins)]):
        shutil.copyfile(history/name,output/name)
    for y, rows in groups(data).items():
        records=load_snapshot(output/f"history-{y}.parquet"); idx={str(m.match_id):m for m in records}
        require(len(idx)==len(records), "Local identity collision")
        for row in rows:
            m=idx.get(row["match_id"])
            require(m is not None and _sha(_storage(m))==row["prewrite_hash"]
                    and _sha(dict(m.stats or {}))==row["source_stats_hash"]
                    and all((m.stats or {}).get(k) is None for k in row["additions"]), "Original stats changed")
            m.stats={**(m.stats or {}),**row["additions"]}
        proof=write_exact_stats_partition(output,y,records,{r["match_id"] for r in rows},
                    approved_count_fields=box.SACKMANN_COUNT_FIELDS,
                    approved_rate_fields=box.SACKMANN_RATE_FIELDS)
        require(proof["added_values"]==sum(len(r["additions"]) for r in rows), "Local exact delta differs")
    proof=verify_changes(history,output,data)
    replay_zero(output,pages,tree,data)
    require(pins==verified_snapshot(history,snapshot_receipt,expected["bundle_sha256"],expected["history_manifest_sha256"]),
            "Original history changed during rehearsal")
    return {**proof,"repeat_new_values":0,"provider_requests":0}


def receipt_document(approval):
    """Exact immutable prior dry-run receipt contract for a future existing transport."""
    reviewed(approval,approval=True)
    run,attempt=TAG.fullmatch(approval["dry_run_tag"]).groups()
    return {"schema":SCHEMA,"mode":"dry-run","reviewed":{k:approval[k] for k in REVIEW},
            "stage_sha256":approval["stage_sha256"],"run_id":run,"run_attempt":attempt,
            "repeat_new_values":0,"existing_values_overwritten":0,"provider_requests":0}


def proof_checksums(payload,doc):
    return (sha256(payload).hexdigest()+"  stage.json\n"+sha256(doc).hexdigest()+"  receipt.json\n").encode()


def write_dry_run_evidence(proof,payload,approval,output,*,protected=()):
    """Local only: seal the exact actual rehearsal results for later review."""
    validate_stage(payload,approval)
    require(proof=={"matches":approval["matches"],"fields":approval["fields"],
                    "existing_values_overwritten":0,"repeat_new_values":0,"provider_requests":0},
            "Cannot seal unverified local rehearsal")
    out=_new_dir(output,protected)
    doc=encoded(receipt_document(approval))
    (out/"stage.json").write_bytes(payload)
    (out/"receipt.json").write_bytes(doc)
    (out/"SHA256SUMS").write_bytes(proof_checksums(payload,doc))
    return {"stage_sha256":sha256(payload).hexdigest(),"receipt_sha256":sha256(doc).hexdigest()}


def _exact_readback(directory, expected):
    directory=Path(directory)
    require({p.name for p in directory.iterdir()}==set(expected), "Readback inventory changed")
    for name,pin in expected.items():
        p=directory/name
        require(p.is_file() and not p.is_symlink() and digest(p)==pin, "Readback checksum changed")


def execute_guarded(*, approval, transport, pages, tree, work, enabled=False):
    """Default-off guarded executor; only an existing reviewed transport may call.

    Contract (no implementation/credentials here): transport independently
    downloads immutable prior receipt files, acquires/verifies owned global
    lock, downloads checksum-verified canonical snapshot, verifies physical
    immutable backup readback, CAS checks current manifest, publishes exact
    requested assets through shared release writer, independently downloads
    persisted bundle. Any failure after publication starts retains the lock.
    """
    require(enabled is True, "API.SH extended canonical route disabled")
    reviewed(approval,approval=True)
    require(transport.execution_revision()==approval["revision"], "Running revision is not approved")
    expected={k:approval[k] for k in REVIEW}
    work=_new_dir(work,(Path(pages),Path(tree)))
    proofdir=work/"proof"; proofdir.mkdir()
    identity=transport.read_immutable_dry_run(approval["dry_run_tag"],proofdir)
    run,attempt=TAG.fullmatch(approval["dry_run_tag"]).groups()
    require(identity=={"tag":approval["dry_run_tag"],"repository":PRIVATE_REPO,
                       "immutable":True,"draft":False,"run_id":run,"run_attempt":attempt,
                       "revision":approval["revision"],"mode":"dry-run","conclusion":"success"},
            "Prior dry-run release is not immutable or same-revision successful proof")
    payload=(proofdir/"stage.json").read_bytes()
    data=validate_stage(payload,approval)
    doc=encoded(receipt_document(approval))
    require((proofdir/"receipt.json").read_bytes()==doc,"Prior exact dry-run proof mismatch")
    sums=proof_checksums(payload,doc)
    require((proofdir/"SHA256SUMS").read_bytes()==sums,"Prior immutable proof checksums differ")
    _exact_readback(proofdir,{"stage.json":approval["stage_sha256"],"receipt.json":sha256(doc).hexdigest(),
                             "SHA256SUMS":sha256(sums).hexdigest()})
    lock=transport.acquire_lock()
    started=False
    try:
        require(transport.verify_lock(lock) is True,"Unowned canonical writer lock")
        before=work/"before"
        snapshot=transport.download_snapshot(before)
        rebuilt,_=build_stage(before,snapshot,pages,tree,expected)
        require(rebuilt==payload,"Revalidated source proposal differs from immutable proof")
        out=work/"local"
        local_proof=rehearse(before,snapshot,pages,tree,payload,approval,out)
        assets=tuple(f"history-{y}.parquet" for y in sorted(data["year_digests"]))+(HISTORY,)
        backup_assets=assets+(BUNDLE,)
        backup_hashes={name:digest(before/name) for name in backup_assets}
        backup_readback=work/"backup-readback"; backup_readback.mkdir()
        backup=transport.immutable_backup(before,backup_assets,backup_readback)
        require(backup.get("immutable") is True and backup.get("draft") is False
                and backup.get("repository")==PRIVATE_REPO and isinstance(backup.get("tag"),str)
                and BACKUP_TAG.fullmatch(backup["tag"]),"Immutable private backup unavailable")
        _exact_readback(backup_readback,backup_hashes)
        require(transport.verify_lock(lock) is True
                and transport.current_bundle_sha()==approval["bundle_sha256"],"Canonical CAS or writer lock changed")
        started=True
        transport.publish_bundle(out,assets)
        persisted=work/"persisted"
        persisted_receipt=transport.download_snapshot(persisted)
        new_bundle=digest(persisted/BUNDLE); new_history=digest(persisted/HISTORY)
        verified_snapshot(persisted,persisted_receipt,new_bundle,new_history)
        require(all(digest(out/name)==digest(persisted/name) for name in assets),"Persisted candidate asset bytes differ")
        proof=verify_changes(before,persisted,data)
        replay_zero(persisted,pages,tree,data)
        require(transport.verify_lock(lock) is True,"Writer lock lost after publication")
        transport.release_lock(lock)
        return {**proof,"repeat_new_values":0,"provider_requests":0,"backup_tag":backup["tag"],
                "manifest_sha256":new_bundle,"local_rehearsal":local_proof}
    except Exception:
        # Never release after an attempted (possibly partial) publication.
        # A prewrite failure can release only a still-owned unchanged bundle.
        if not started:
            try:
                if transport.verify_lock(lock) is True and transport.current_bundle_sha()==approval["bundle_sha256"]:
                    transport.release_lock(lock)
            except Exception:
                pass
        raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode",required=True,choices=("stage","rehearse"))
    p.add_argument("--history",required=True,type=Path)
    p.add_argument("--snapshot-receipt",required=True,type=Path)
    p.add_argument("--pages",required=True,type=Path)
    p.add_argument("--tree",required=True,type=Path)
    p.add_argument("--reviewed",required=True,type=Path)
    p.add_argument("--stage",type=Path)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--receipt-dir",type=Path,help="Local actual rehearsal evidence only; requires full exact approval shape")
    args=p.parse_args()
    expected=read_json(args.reviewed)
    if args.mode=="stage":
        if args.stage or args.receipt_dir:
            p.error("Stage mode refuses an existing stage or rehearsal receipt")
        payload,report=build_stage(args.history,args.snapshot_receipt,args.pages,args.tree,expected)
        out=_new_dir(args.out,(args.history,args.pages,args.tree))
        (out/"stage.json").write_bytes(payload)
        print(json.dumps({"mode":"private_stage_only","stage_sha256":sha256(payload).hexdigest(),
                          "proposal_sha256":expected["proposal_sha256"],"matches":expected["matches"],
                          "fields":expected["fields"],"provider_requests":0},sort_keys=True))
    else:
        if not args.stage:
            p.error("Rehearse mode requires the exact reviewed stage")
        proof=rehearse(args.history,args.snapshot_receipt,args.pages,args.tree,
                       args.stage.read_bytes(),expected,args.out)
        if args.receipt_dir:
            sealed=write_dry_run_evidence(proof,args.stage.read_bytes(),expected,args.receipt_dir,
                                          protected=(args.history,args.pages,args.tree,args.out))
        else:
            sealed={}
        print(json.dumps({"mode":"private_rehearsal_only",**proof,**sealed},sort_keys=True))


if __name__=="__main__":
    try:
        main()
    except (OSError,ValueError,TypeError,KeyError,OverflowError):
        raise SystemExit("Guarded API.SH extension failed closed; no remote publication from this CLI.") from None
