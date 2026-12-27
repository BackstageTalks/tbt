"""Offline synthetic API.SH extended staging, lock, backup and readback contracts."""
from copy import deepcopy
import gzip
from hashlib import sha256
import json
from pathlib import Path
import shutil

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

import apish_extended_guard as g
import apish_extended_review as review
from apish_archive_review import _git_sha
from cdb_matchstat_batch import digest
from test_apish_extended_review import example, _archive

REV="a"*40


def write_json(path,value):
    path.write_bytes(g.encoded(value))


def bundle(root):
    files={}
    for path in [root/g.HISTORY,*sorted(root.glob("history-*.parquet"))]:
        files[path.name]={"bytes":path.stat().st_size,"sha256":digest(path)}
    write_json(root/g.BUNDLE,{"files":files,"generated_at":"2026-12-27T00:00:00Z"})
    return {"schema":1,"status":"verified","manifest_sha256":digest(root/g.BUNDLE),"provider_api_requests":0}


def source_archive(root,match):
    root.mkdir()
    name="2026-12-27-1-ash-main-00.json.gz"
    page=_archive(match,match)[0] | {"account":"ash:main"}
    raw=gzip.compress(g.encoded(page),mtime=0)
    (root/name).write_bytes(raw)
    pin=_git_sha("blob",raw)
    entries=[]
    parts=["research","tennis-jobs","pages",name]
    while parts:
        mode,kind=("100644","blob") if not entries else ("040000","tree")
        entries.append(dict(path="/".join(parts),sha=pin,mode=mode,type=kind))
        record=f"{mode.lstrip('0')} {parts.pop()}\0".encode()+bytes.fromhex(pin)
        pin=_git_sha("tree",record)
    tree=root.parent/"tree.json"
    write_json(tree,dict(sha=pin,tree=entries,truncated=False))
    return root,tree,pin


@pytest.fixture
def prepared(tmp_path):
    row,stats,_,copies=example()
    row.update(match_id="fixture",player1_name="John Smith",player2_name="Adam Brown",
               tournament_level="ATP 500",stats_json=json.dumps(stats),
               provider_context_json="{}")
    history=tmp_path/"history"; history.mkdir()
    f=history/"history-2025.parquet"
    pq.write_table(pa.Table.from_pylist([row]),f)
    meta={"asset":f.name,"year":2025,"rows":1,"bytes":f.stat().st_size,"sha256":digest(f)}
    write_json(history/g.HISTORY,{"years":{"2025":meta}})
    receipt=bundle(history)
    pages,tree,tree_sha=source_archive(tmp_path/"pages",copies[0][0])
    report=review.review(history,pages,tree,tree_sha,digest(history/g.HISTORY))
    expected={"revision":REV,"source_tree":tree_sha,"bundle_sha256":digest(history/g.BUNDLE),
              "history_manifest_sha256":digest(history/g.HISTORY),"proposal_sha256":report["proposal_sha256"],
              "matches":report["totals"]["matches"],"fields":report["totals"]["fields"]}
    raw,again=g.build_stage(history,receipt,pages,tree,expected)
    assert again==report
    approved={**expected,"stage_sha256":sha256(raw).hexdigest(),
              "dry_run_tag":"blinq-apish-extended-dryrun-123-1"}
    return history,receipt,pages,tree,expected,raw,approved


def test_exact_stage_and_full_local_rehearsal(prepared,tmp_path):
    history,receipt,pages,tree,expected,raw,approval=prepared
    before={p.name:digest(p) for p in history.iterdir()}
    data=g.validate_stage(raw,approval)
    assert data["schema"]=="apish_extended_history_v1"
    assert data["rows"][0]["additions"]["p1_first_serve_in"]==40/60
    assert data["rows"][0]["additions"]["p2_return_points_won_n"]==20
    proof=g.rehearse(history,receipt,pages,tree,raw,approval,tmp_path/"copy")
    assert proof=={"matches":expected["matches"],"fields":expected["fields"],
                   "existing_values_overwritten":0,"repeat_new_values":0,"provider_requests":0}
    sealed=g.write_dry_run_evidence(proof,raw,approval,tmp_path/"sealed",protected=(history,))
    assert sealed["stage_sha256"]==approval["stage_sha256"]
    assert (tmp_path/"sealed"/"SHA256SUMS").read_bytes()==g.proof_checksums(raw,g.encoded(g.receipt_document(approval)))
    assert before=={p.name:digest(p) for p in history.iterdir()}


def test_digest_scope_and_legacy_schema_cannot_be_bypassed(prepared):
    history,receipt,pages,tree,expected,raw,approval=prepared
    with pytest.raises(ValueError,match="proposal"):
        g.build_stage(history,receipt,pages,tree,{**expected,"proposal_sha256":"0"*64})
    with pytest.raises(ValueError,match="stage bytes"):
        g.validate_stage(raw+b" ",approval)
    data=json.loads(raw); data["schema"]="apish_history_v1"
    with pytest.raises(ValueError,match="schema"):
        g.validate_stage(g.encoded(data),expected)


@pytest.mark.parametrize("field,value",[
    ("p1_unsanctioned",1),("p1_return_points_won_n",True),
    ("p1_return_points_won_n",1.5),("p1_first_serve_in",1.2),
])
def test_bad_typed_extension_field_rejected(prepared,field,value):
    *_,expected,raw,approval=prepared
    data=json.loads(raw); data["rows"][0]["additions"][field]=value
    with pytest.raises(ValueError,match="Unsupported|Invalid typed"):
        g.validate_stage(g.encoded(data),expected)


def test_stage_duplicate_and_nonnull_are_rejected(prepared,tmp_path):
    history,receipt,pages,tree,expected,raw,approval=prepared
    data=json.loads(raw)
    data["rows"].append(deepcopy(data["rows"][0]))
    expected2={**expected,"matches":2,"fields":2*expected["fields"]}
    data["reviewed"]=expected2
    with pytest.raises(ValueError,match="identity"):
        g.validate_stage(g.encoded(data),expected2)
    data=json.loads(raw)
    data["rows"][0]["additions"]["p1_aces"]=123
    changed={**expected,"proposal_sha256":g.proposal_digest(data["rows"]),"fields":expected["fields"]+1}
    data["reviewed"]=changed
    with pytest.raises(ValueError,match="Original stats changed"):
        g.rehearse(history,receipt,pages,tree,g.encoded(data),changed,tmp_path/"bad")


def test_coherent_pin_and_existing_output_guard(prepared,tmp_path):
    history,receipt,pages,tree,expected,raw,approval=prepared
    with pytest.raises(ValueError,match="receipt"):
        g.build_stage(history,{**receipt,"manifest_sha256":"0"*64},pages,tree,expected)
    with pytest.raises(ValueError,match="separate"):
        g.rehearse(history,receipt,pages,tree,raw,approval,history)
    p=history/"history-2025.parquet"; p.write_bytes(b"changed")
    with pytest.raises(ValueError,match="checksum"):
        g.build_stage(history,receipt,pages,tree,expected)


class SyntheticTransport:
    """Fixture-only transport; never a GitHub/client/provider operation."""
    def __init__(self,tmp,prepared,*,bad_proof=False,bad_backup=False,cas=False,partial=False):
        self.live=tmp/"fixture-live"
        shutil.copytree(prepared[0],self.live)
        self.payload,self.approval=prepared[-2:]
        self.calls=[]; self.owned=False
        self.bad_proof,self.bad_backup,self.cas,self.partial=bad_proof,bad_backup,cas,partial
    def execution_revision(self): return REV
    def read_immutable_dry_run(self,tag,out):
        self.calls.append("proof")
        (out/"stage.json").write_bytes(self.payload)
        doc=g.encoded(g.receipt_document(self.approval))
        (out/"receipt.json").write_bytes(doc)
        (out/"SHA256SUMS").write_bytes(g.proof_checksums(self.payload,doc))
        return {"tag":tag,"repository":g.PRIVATE_REPO,"immutable":not self.bad_proof,"draft":False,
                "run_id":"123","run_attempt":"1","revision":REV,"mode":"dry-run","conclusion":"success"}
    def acquire_lock(self):
        self.calls.append("lock"); self.owned=True; return "fixture-lock"
    def verify_lock(self,lock):
        return self.owned and lock=="fixture-lock"
    def release_lock(self,lock):
        assert self.verify_lock(lock)
        self.calls.append("unlock"); self.owned=False
    def download_snapshot(self,out):
        self.calls.append("snapshot"); shutil.copytree(self.live,out)
        return {"schema":1,"status":"verified","provider_api_requests":0,"manifest_sha256":digest(out/g.BUNDLE)}
    def immutable_backup(self,source,assets,out):
        self.calls.append("backup")
        for a in assets: shutil.copyfile(source/a,out/a)
        if self.bad_backup: (out/assets[0]).write_bytes(b"damaged")
        return {"tag":"blinq-apish-extended-prewrite-456-1","repository":g.PRIVATE_REPO,
                "immutable":True,"draft":False}
    def current_bundle_sha(self):
        return "0"*64 if self.cas else digest(self.live/g.BUNDLE)
    def publish_bundle(self,source,assets):
        assert self.owned
        self.calls.append("publish")
        for a in assets:
            shutil.copyfile(source/a,self.live/a)
            if self.partial: raise RuntimeError("simulated partial fixture publication")
        bundle(self.live)


def execute(prepared,tmp_path,transport,enabled=True):
    return g.execute_guarded(approval=prepared[-1],transport=transport,pages=prepared[2],
                             tree=prepared[3],work=tmp_path/"exec",enabled=enabled)


def test_explicit_default_off_and_immutable_proof_gate(prepared,tmp_path):
    t=SyntheticTransport(tmp_path,prepared,bad_proof=True)
    with pytest.raises(ValueError,match="disabled"):
        execute(prepared,tmp_path,t,enabled=False)
    assert not t.calls
    with pytest.raises(ValueError,match="immutable"):
        execute(prepared,tmp_path,t)
    assert t.calls==["proof"] and not t.owned


def test_guarded_fixture_publish_full_readback_repeat_zero(prepared,tmp_path):
    t=SyntheticTransport(tmp_path,prepared)
    result=execute(prepared,tmp_path,t)
    assert result["fields"]==prepared[-1]["fields"] and result["repeat_new_values"]==0
    assert t.calls==["proof","lock","snapshot","backup","publish","snapshot","unlock"]
    assert not t.owned


def test_bad_backup_no_publish_unlocks_unchanged_bundle(prepared,tmp_path):
    t=SyntheticTransport(tmp_path,prepared,bad_backup=True)
    original=digest(t.live/g.BUNDLE)
    with pytest.raises(ValueError,match="Readback checksum"):
        execute(prepared,tmp_path,t)
    assert "publish" not in t.calls and not t.owned
    assert digest(t.live/g.BUNDLE)==original


def test_canonical_cas_stop_preserves_lock_for_review(prepared,tmp_path):
    t=SyntheticTransport(tmp_path,prepared,cas=True)
    with pytest.raises(ValueError,match="CAS"):
        execute(prepared,tmp_path,t)
    assert "publish" not in t.calls and t.owned


def test_partial_fixture_publish_retains_lock(prepared,tmp_path):
    t=SyntheticTransport(tmp_path,prepared,partial=True)
    with pytest.raises(RuntimeError,match="partial"):
        execute(prepared,tmp_path,t)
    assert "publish" in t.calls and "unlock" not in t.calls and t.owned


def test_prior_wrong_revision_or_run_cannot_reach_lock(prepared,tmp_path,monkeypatch):
    t=SyntheticTransport(tmp_path,prepared)
    original=t.read_immutable_dry_run
    monkeypatch.setattr(t,"read_immutable_dry_run",lambda tag,out: original(tag,out)|{"revision":"b"*40})
    with pytest.raises(ValueError,match="same-revision"):
        execute(prepared,tmp_path,t)
    assert t.calls==["proof"] and not t.owned


def test_forged_receipt_cannot_seal_unverified_rehearsal(prepared,tmp_path):
    *_,raw,approval=prepared
    bad={"matches":approval["matches"],"fields":approval["fields"],"existing_values_overwritten":0,
         "repeat_new_values":1,"provider_requests":0}
    with pytest.raises(ValueError,match="unverified"):
        g.write_dry_run_evidence(bad,raw,approval,tmp_path/"bad-proof")
    assert not (tmp_path/"bad-proof").exists()


def test_cli_has_no_remote_write_mode(monkeypatch):
    import sys
    monkeypatch.setattr(sys,"argv",["guard","--mode","write"])
    with pytest.raises(SystemExit) as exc:
        g.main()
    assert exc.value.code==2


def test_proof_readback_checksum_failure_before_lock(prepared,tmp_path,monkeypatch):
    t=SyntheticTransport(tmp_path,prepared)
    original=t.read_immutable_dry_run
    def corrupt(tag,out):
        r=original(tag,out)
        (out/"SHA256SUMS").write_bytes(b"wrong")
        return r
    monkeypatch.setattr(t,"read_immutable_dry_run",corrupt)
    with pytest.raises(ValueError,match="checksums"):
        execute(prepared,tmp_path,t)
    assert t.calls==["proof"] and not t.owned
