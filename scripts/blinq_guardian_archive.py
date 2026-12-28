"""Create-only private diagnostic report using the existing daily GH_TOKEN."""
import base64
from datetime import datetime
import hashlib
import json
import re
import subprocess

REPO="BackstageTalks/tbt-data"
PREFIX="research/guardian/v1"
LIMIT=512*1024
HEX64=re.compile(r"[0-9a-f]{64}")
HEX40=re.compile(r"[0-9a-f]{40}")


def request(suffix="", *, body=None, missing=False, runner=subprocess.run):
    args=["gh","api","repos/"+REPO+suffix]
    if body is not None:
        args += ["--method","PUT","--input","-"]
    try:
        proc=runner(args,input=body,capture_output=True,timeout=40)
        if proc.returncode:
            if missing and re.search(rb"\bHTTP 404\b",proc.stderr):
                return None
            raise ValueError("private archive unavailable")
        if len(proc.stdout)>2*LIMIT:
            raise ValueError("private archive response too large")
        return json.loads(proc.stdout)
    except (OSError,ValueError,TypeError,subprocess.SubprocessError):
        raise ValueError("private archive unavailable") from None


def check_private(call):
    meta=call()
    if not (isinstance(meta,dict) and meta.get("full_name")==REPO and
            meta.get("private") is True and meta.get("visibility")=="private" and
            meta.get("default_branch")=="main"):
        raise ValueError("private archive destination not verified")


def path_for(report, run_id, attempt, source_sha):
    if (not re.fullmatch(r"[1-9][0-9]{0,20}",run_id) or
        not re.fullmatch(r"[1-9][0-9]{0,9}",attempt) or not HEX40.fullmatch(source_sha)):
        raise ValueError("invalid run identity")
    t=datetime.fromisoformat(report["as_of"])
    if t.utcoffset() is None:
        raise ValueError("invalid report time")
    if (report.get("schema")!=1 or report.get("promotion_allowed") is not False or
        report.get("degradation_alert_allowed") is not False or
        report["strict"].get("status")!="NOT_MEASURED" or
        report["strict_clv"].get("status")!="NOT_MEASURED"):
        raise ValueError("invalid diagnostic report")
    source=report.get("input_digests",{})
    if set(source)!={"ledger_sha256","manifest_sha256"} or any(not HEX64.fullmatch(str(v)) for v in source.values()):
        raise ValueError("unverified local input digest")
    return f"{PREFIX}/{t.date().isoformat()}/{run_id}-{attempt}.json"


def decode(entry,path):
    if not (isinstance(entry,dict) and entry.get("type")=="file" and
            entry.get("path")==path and entry.get("encoding")=="base64" and
            type(entry.get("size")) is int and 0<entry["size"]<=LIMIT and
            isinstance(entry.get("content"),str)):
        raise ValueError("invalid archive readback")
    try:
        raw=base64.b64decode(entry["content"].replace("\n","").replace("\r",""),validate=True)
    except (ValueError,TypeError):
        raise ValueError("invalid archive readback") from None
    sha=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
    if len(raw)!=entry["size"] or sha!=entry.get("sha"):
        raise ValueError("invalid archive readback")
    return raw


def persist(report, *, run_id, attempt, source_sha, call=request):
    path=path_for(report,run_id,attempt,source_sha)
    payload={**report,"run":{"id":run_id,"attempt":attempt,"source_sha":source_sha}}
    raw=(json.dumps(payload,allow_nan=False,sort_keys=True,separators=(",",":"))+"\n").encode()
    if not 0<len(raw)<=LIMIT:
        raise ValueError("private report too large")
    check_private(call)
    endpoint="/contents/"+path
    current=call(endpoint+"?ref=main",missing=True)
    if current is None:
        check_private(call)
        body=json.dumps({"branch":"main","message":"Archive daily private quality diagnostic [skip ci]",
                         "content":base64.b64encode(raw).decode()}).encode()
        # No sha: GitHub refuses replacement. No blind retry on uncertainty.
        try:
            call(endpoint,body=body)
        except ValueError:
            pass
        current=call(endpoint+"?ref=main",missing=True)
    if decode(current,path)!=raw:
        raise ValueError("private archive immutable readback mismatch")
    return True
