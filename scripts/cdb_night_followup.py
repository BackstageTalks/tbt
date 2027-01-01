"""Guarded, one-shot night follow-up planner. No provider requests here."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import subprocess
import tempfile
from time import sleep
import urllib.request
from datetime import date, datetime, time, timezone
from io import BytesIO
from pathlib import Path

from api_hourly_evening import BRATISLAVA, collection_window
from api_writer_wait import read_cdb_writer_lock
from api_usage_report import PrivateArchive, archive_name, LIMIT
from tbt.providers.api_usage_ledger import _verified_row
from tbt.providers.quota_clock import (
    DAYTIME_PROTECTED_REQUESTS, NIGHT_HISTORY_CAP, PROVIDER_BUDGET_WINDOW,
    provider_day_start, next_provider_reset,
)
from tbt.providers.shared_budget import GLOBAL_CEILING, PROVIDER_PLAN_LIMIT, PROVIDER_RESERVE

REPO = "BackstageTalks/tbt"
PRIVATE = "BackstageTalks/tbt-data"
WORKFLOW = "cdb-fill.yml"
PATH = ".github/workflows/" + WORKFLOW
MAX_CHAIN = 3000
MAX_CHILD = 600
SHA = re.compile(r"[0-9a-f]{40}")
MARKER = re.compile(r"([0-9]{8})-([1-9][0-9]{0,20})-([1-9][0-9]{0,20})")
PARENT_NAME = "CDB statistics fill"
CHILD_PREFIX = PARENT_NAME + " night follow-up "
CLAIM_PREFIX = "blinq-cdb-night-followup-"
ACTIVE = ("queued", "pending", "in_progress", "waiting", "requested")
WRITERS = {
    "matchstat-bulk-collect.yml", "matchstat-daily.yml",
    "data.yml", "training-data-enrichment.yml", "training-db-rebuild.yml",
    "environment-enrichment.yml", "valuebet-market-history.yml",
    "kaggle-wta-2016-2017-odds.yml", "atp-rank-history.yml",
    "wta-rank-gapfill.yml", "wta-rank-history-audit.yml",
    "tennis-data-historical-odds.yml", "rank-input-readback-closeout.yml",
    "cdb-fill.yml", "cdb-staged-stats-import.yml", "data-autofill.yml",
    "data-hourly-quota-gapfill.yml",
}


def require(ok, label):
    if not ok:
        raise ValueError(label)


def integer(value, label):
    require(type(value) is int and value >= 0, label)
    return value


def instant(value):
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    require(dt.utcoffset() is not None, "timestamp_without_zone")
    return dt.astimezone(timezone.utc)


def slot(now, parent=False):
    window = collection_window(now)
    local = now.astimezone(BRATISLAVA).time()
    if window and window.phase == "night" and (
        (time(3, 5) <= local < time(3, 16)) if parent else
        (time(3, 20) <= local < time(3, 35))
    ):
        return window
    return None


def should_continue(created, now, report):
    """Only chain the natural night calendar gain, before the launch deadline."""
    window = slot(created, parent=True)
    return bool(window and window == collection_window(now) and created <= now
                and now.astimezone(BRATISLAVA).time() < time(3, 35)
                and report.get("lane") == "auto"
                and integer(report.get("backfill_new_matches", 0), "matches") > 0
                and integer(report.get("backfill_days", 0), "days") > 0
                and not any(report.get(k) for k in (
                    "collection_error", "budget_stopped", "backfill_provider_error",
                    "itf_daily_limit_reached", "itf_enrichment_cap_reached")))


def day_key(now):
    return provider_day_start(now).date().isoformat()


def marker_name(now, parent_id, wrapper_id):
    return day_key(now).replace("-", "") + f"-{parent_id}-{wrapper_id}"


def claim_name(marker, execution=False):
    require(MARKER.fullmatch(marker), "invalid_marker")
    return CLAIM_PREFIX + marker.split("-")[0] + ("-executed" if execution else "")


def parent_info(run, now, head):
    require(run.get("path") == PATH and run.get("head_branch") == "main" and
            run.get("display_title") == PARENT_NAME and run.get("event") == "workflow_dispatch" and
            run.get("head_sha") == head and run.get("run_attempt") == 1 and
            run.get("status") == "completed" and run.get("conclusion") == "success", "parent_not_exact_success")
    first = slot(instant(run.get("created_at")), parent=True)
    require(first is not None and first == slot(now), "parent_wrong_provider_day_or_window")
    require(instant(run.get("created_at")) <= instant(run.get("updated_at")) <= now, "parent_timestamp_future")
    return integer(run.get("id"), "invalid_parent_id")


def records(response, key, scope="run"):
    rows = response.get(key) if isinstance(response, dict) else None
    require(isinstance(rows, list) and type(response.get("total_count")) is int and
            response["total_count"] == len(rows) <= 100, f"incomplete_{scope}_inventory")
    require(all(isinstance(row, dict) for row in rows), f"invalid_{scope}_inventory")
    return rows


def active_inventory(get, status):
    """Bounded complete inventory; never accept an incomplete or moving pagination."""
    require(status in ACTIVE, "invalid_active_status")
    path = f"actions/runs?status={status}&per_page=100"
    scope = f"active_{status}"

    def scan(first):
        total = first.get("total_count") if isinstance(first, dict) else None
        require(type(total) is int and 0 <= total <= 300,
                f"incomplete_{scope}_inventory")
        rows = []
        ids = set()
        for page in range(1, max(1, (total + 99) // 100) + 1):
            response = first if page == 1 else get(f"{path}&page={page}")
            chunk = response.get("workflow_runs") if isinstance(response, dict) else None
            require(isinstance(chunk, list) and type(response.get("total_count")) is int
                    and response["total_count"] == total
                    and len(chunk) == min(100, max(0, total - (page - 1) * 100)),
                    f"incomplete_{scope}_inventory")
            for row in chunk:
                require(isinstance(row, dict) and type(row.get("id")) is int
                        and row["id"] > 0 and row["id"] not in ids
                        and row.get("status") == status
                        and isinstance(row.get("path"), str) and bool(row["path"]),
                        f"invalid_{scope}_inventory")
                ids.add(row["id"])
                rows.append(row)
        return rows

    first = scan(get(path))
    if len(first) > 100:
        # Page-number pagination can shift under concurrent scheduling. A second
        # complete bounded scan must agree on identity and writer-relevant path.
        second = scan(get(path))
        signature = lambda rows: {(r["id"], r["path"], r["status"]) for r in rows}
        require(signature(first) == signature(second), f"moving_{scope}_inventory")
    return first


def parent_jobs(response, parent_run, now):
    jobs = records(response, "jobs", "parent_jobs")
    auto = [j for j in jobs if j.get("name") == "auto"]
    require(len(auto) == 1 and auto[0].get("conclusion") == "success", "parent_auto_not_success")
    j = auto[0]
    actual = instant(j.get("started_at"))
    require(collection_window(actual) == slot(now) and
            instant(parent_run["created_at"]) <= actual <= instant(j.get("completed_at")) <= now,
            "parent_actual_job_window")
    expected = {"Collect and verify under the canonical writer lock", "Release owned canonical writer lock",
                "Archive usage for the existing provider-day report"}
    steps = j.get("steps") or []
    require(all(sum(s.get("name") == n and s.get("conclusion") == "success" for s in steps) == 1
                for n in expected), "parent_readback_lock_or_shard_step_unverified")


def receipt_values(report, proof, summary, manifest, completed_days):
    require(isinstance(report, dict) and isinstance(proof, dict) and isinstance(summary, dict),
            "invalid_receipt_type")
    require(summary == {**report, "opening_budget": summary.get("opening_budget"),
                        "persisted_new_values_by_field": proof.get("persisted_new_values_by_field")},
            "receipt_summary_mismatch")
    require(report.get("lane") == "auto" and report.get("collection_error") is None and
            not any(report.get(k) for k in ("checkpoint_failed", "budget_stopped", "budget_denial",
                     "budget_stop_reason", "itf_daily_limit_reached", "itf_enrichment_cap_reached",
                     "backfill_provider_error")) and report.get("completed_days") == completed_days,
            "parent_had_failure_or_progress_drift")
    used = integer(report.get("used_calls"), "parent_used")
    reserved = integer(report.get("reserved_calls"), "parent_reserved")
    allocated = integer(report.get("allocated_requests"), "parent_cap")
    require(0 <= used <= reserved <= MAX_CHAIN and used <= allocated <= MAX_CHAIN and
            report.get("requests_including_retries") == used, "parent_call_accounting")
    count = integer(proof.get("persisted_new_statistic_values"), "verified_fields")
    sets = integer(proof.get("persisted_new_per_set_matches"), "verified_sets")
    matches = integer(proof.get("persisted_enriched_matches"), "verified_matches")
    fields = proof.get("persisted_new_values_by_field")
    require(isinstance(fields, dict) and sum(integer(v,"field_count") for v in fields.values()) == count
            and matches <= count and (matches > 0) == (count > 0) and
            type(proof.get("repeat_new_values")) is int and proof["repeat_new_values"] == 0 and
            proof.get("status") == ("VERIFIED" if count else "VERIFIED_NO_NEW_FIELDS") and
            report.get("statistics_data_value", {}).get("new_statistic_values", 0) == count,
            "statistic_readback_inconsistent")
    new_matches = integer(report.get("backfill_new_matches", 0), "backfill_matches")
    rescanned = integer(report.get("rescan_filled", 0), "rescanned_matches")
    require(not new_matches or integer(report.get("backfill_days", 0), "backfill_days") > 0, "backfill_days_missing")
    require(not rescanned or integer(report.get("rescan_days", 0), "rescan_days") > 0, "rescan_days_missing")
    partitions = proof.get("partition_sha256")
    require(isinstance(partitions, dict) and bool(partitions) and
            all(re.fullmatch(r"history-\d{4}\.parquet", name) and
                isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest) and
                manifest.get(name, {}).get("sha256") == digest
                for name, digest in partitions.items()), "parent_partition_readback_drift")
    require(count > 0 or sets > 0 or new_matches > 0 or rescanned > 0, "parent_no_verified_gain")
    return used, reserved


def checked_shard(rows, *, day, run_id, used):
    require(isinstance(rows, list) and bool(rows), "usage_shard_missing")
    ids = set()
    paid = 0
    for raw in rows:
        row = _verified_row(dict(raw))
        require(row["provider_day"] == day and row["run_id"] == run_id and row["run_attempt"] == 1 and
                row["provider"] == "tennisapi1" and row["job"] == "auto" and
                row["workflow"] == PARENT_NAME and row["id"] not in ids,
                "usage_shard_identity")
        ids.add(row["id"])
        paid += not row["cache_hit"]
    require(paid == used, "usage_shard_paid_count_mismatch")


def capacity(budget, now, reserved):
    require(budget.get("schema") == 2 and budget.get("window") == PROVIDER_BUDGET_WINDOW and
            budget.get("provider_plan_limit") == PROVIDER_PLAN_LIMIT and budget.get("global_limit") == GLOBAL_CEILING and
            budget.get("reserved_provider_headroom") == PROVIDER_RESERVE and
            instant(budget.get("next_reset_utc")) == next_provider_reset(now), "budget_contract_or_day")
    spent = integer(budget.get("global_spent"), "budget_spent")
    remaining = integer(budget.get("global_remaining"), "budget_remaining")
    hs = integer(budget.get("spent", {}).get("history"), "history_spent")
    hr = integer(budget.get("remaining", {}).get("history"), "history_remaining")
    require(reserved <= hs <= spent <= GLOBAL_CEILING and remaining == GLOBAL_CEILING - spent and
            hr <= remaining, "budget_inconsistent")
    return max(0, min(MAX_CHILD, MAX_CHAIN - reserved, remaining, hr,
                      NIGHT_HISTORY_CAP - hs, remaining - DAYTIME_PROTECTED_REQUESTS))


def child_claim(marker, claim, head, now, cap):
    m = MARKER.fullmatch(marker)
    require(m is not None and claim.get("schema") == 1 and claim.get("marker") == marker and
            m.group(1) == day_key(now).replace("-", "") and
            claim.get("provider_day") == day_key(now) and claim.get("head_sha") == head and
            str(claim.get("parent_run_id")) == m.group(2) and str(claim.get("wrapper_run_id")) == m.group(3) and
            type(claim.get("child_cap")) is int and claim["child_cap"] == cap and 1 <= cap <= MAX_CHILD and
            integer(claim.get("parent_reserved"), "claim_parent_reserved") + cap <= MAX_CHAIN and
            isinstance(claim.get("partition_sha256"), dict) and bool(claim["partition_sha256"]) and
            all(re.fullmatch(r"history-\d{4}\.parquet", name) and isinstance(digest, str)
                and re.fullmatch(r"[a-f0-9]{64}", digest)
                for name, digest in claim["partition_sha256"].items()) and
            isinstance(claim.get("progress_sha256"), str) and
            re.fullmatch(r"[a-f0-9]{64}", claim["progress_sha256"]),
            "child_claim_invalid")


class Gateway:
    def __init__(self, public, private, worker, budget_url):
        require(bool(public and private and worker) and budget_url.startswith("https://") and
                budget_url.endswith("/api/v1/internal/api-budget/reserve"), "missing_gateway_access")
        self.public, self.private, self.worker, self.budget_url = public, private, worker, budget_url

    @staticmethod
    def request(url, token, *, worker=False, data=None):
        headers = ({"X-Blinq-Worker-Token": token} if worker else
                   {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28"})
        headers.update({"Cache-Control":"no-cache", "Content-Type":"application/json"})
        req = urllib.request.Request(url, headers=headers,
              data=None if data is None else json.dumps(data).encode(), method="GET" if data is None else "POST")
        with urllib.request.urlopen(req, timeout=15) as response:
            raw = response.read(2*1024*1024+1)
            require(len(raw) <= 2*1024*1024, "gateway_response_oversize")
            return json.loads(raw) if raw else {"http_status":response.status}

    def public_get(self, path):
        return self.request(f"https://api.github.com/repos/{REPO}/{path}", self.public)

    def private_get(self, path):
        # GitHub's repository metadata endpoint is /repos/owner/repo (no trailing slash).
        suffix = f"/{path}" if path else ""
        return self.request(f"https://api.github.com/repos/{PRIVATE}{suffix}", self.private)

    def private_post(self, path, body):
        return self.request(f"https://api.github.com/repos/{PRIVATE}/{path}", self.private, data=body)

    def budget(self):
        r = self.request(self.budget_url, self.worker, worker=True)
        require(r.get("ok") is True and isinstance(r.get("budget"), dict), "budget_unavailable")
        return r["budget"]

    def private_runner(self, args, **kw):
        return subprocess.run(args, env={**os.environ,"GH_TOKEN":self.private}, **kw)

    def archive_bytes(self, tag, names, immutable):
        r = self.private_get(f"releases/tags/{tag}")
        require(r.get("tag_name") == tag and r.get("draft") is False and
                (not immutable or r.get("immutable") is True), "release_not_immutable")
        assets = r.get("assets") or []
        selected = {}
        for name in names:
            found = [a for a in assets if a.get("name") == name]
            require(len(found) == 1 and isinstance(found[0].get("digest"), str), "release_asset_missing")
            asset = found[0]
            require(type(asset.get("size")) is int and 0 < asset["size"] <= 2*1024*1024 and
                    re.fullmatch(r"sha256:[a-f0-9]{64}", asset["digest"]), "release_asset_metadata_invalid")
            selected[name] = asset
        result = {}
        with tempfile.TemporaryDirectory() as d:
            for name, asset in selected.items():
                p = self.private_runner(["gh","release","download",tag,"-R",PRIVATE,"-p",name,"-D",d],
                                        capture_output=True, timeout=60)
                require(p.returncode == 0, "release_download_failed")
                raw = (Path(d)/name).read_bytes()
                require(0 < len(raw) <= 2*1024*1024 and len(raw) == asset.get("size") and
                        "sha256:"+hashlib.sha256(raw).hexdigest() == asset["digest"], "release_digest_mismatch")
                result[name] = raw
        return result

    def shard(self, day, run_id):
        archive = PrivateArchive(runner=self.private_runner)
        archive.initialize()
        rev = self.private_get("git/ref/heads/main")["object"]["sha"]
        require(SHA.fullmatch(rev), "private_ref_invalid")
        raw = archive._read_shard(archive_name(day,run_id,1,"auto"), rev)
        with gzip.GzipFile(fileobj=BytesIO(raw)) as stream:
            doc=stream.read(LIMIT+1)
        require(len(doc)<=LIMIT,"shard_too_large")
        return json.loads(doc)

    def assert_head(self, head):
        require(SHA.fullmatch(head) and self.public_get("git/ref/heads/main")["object"]["sha"] == head,
                "main_changed")

    def cdb_runs(self, now):
        start = datetime.combine(now.astimezone(BRATISLAVA).date(),time(3),BRATISLAVA)
        from urllib.parse import urlencode
        # GitHub's created filter accepts an inclusive >= timestamp.
        query = urlencode({"branch":"main","created":">="+start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                           "event":"workflow_dispatch","per_page":100})
        return records(self.public_get(f"actions/workflows/{WORKFLOW}/runs?{query}"),"workflow_runs","night_parent")

    def check_runs(self, now, allowed):
        actual = self.cdb_runs(now)
        require({r.get("id") for r in actual} == set(allowed) and len(actual)==len(allowed),
                "other_night_cdb_run_or_inventory_missing")

    def check_writers(self, own=None, lock_owned=False):
        lock = read_cdb_writer_lock(lambda url,tok:self.request(url,tok),self.private)
        expected = [f"CDB global writer tag owner={REPO}/actions/runs/{own}/attempts/1"] if lock_owned else []
        require(lock == expected, "canonical_lock_not_expected")
        for status in ACTIVE:
            rows=active_inventory(self.public_get, status)
            for r in rows:
                path=str(r.get("path","")).split("@",1)[0].rsplit("/",1)[-1]
                require(bool(path), "active_workflow_path_missing")
                writer = path in WRITERS or (path.startswith(("cdb-","training-"))
                                    and path not in {"cdb-fill-night-followup.yml"})
                require(not writer or r.get("id") == own, "queued_or_active_writer")

    def atomic_claim(self, name, claim):
        # No retry or deletion: uncertainty forever spends this provider-day claim.
        meta = self.private_get("")
        require(meta.get("full_name") == PRIVATE and meta.get("private") is True and
                meta.get("visibility") == "private" and meta.get("default_branch") == "main",
                "claim_repository_not_private")
        head=self.private_get("git/ref/heads/main")["object"]["sha"]
        require(SHA.fullmatch(head), "private_ref_invalid")
        tag=self.private_post("git/tags",{"tag":name,"message":json.dumps(claim,sort_keys=True,separators=(",",":")),
                                      "object":head,"type":"commit"})
        require(SHA.fullmatch(tag.get("sha","")), "claim_object_invalid")
        ref=self.private_post("git/refs",{"ref":f"refs/tags/{name}","sha":tag["sha"]})
        require(ref.get("ref")==f"refs/tags/{name}" and ref.get("object",{}).get("sha")==tag["sha"], "claim_ref_invalid")
        require(self.read_claim(name)==claim, "claim_readback_failed")

    def read_claim(self,name):
        ref=self.private_get(f"git/ref/tags/{name}")
        require(ref.get("ref")==f"refs/tags/{name}" and ref.get("object",{}).get("type")=="tag" and
                SHA.fullmatch(ref["object"].get("sha","")), "claim_ref_invalid")
        tag=self.private_get(f"git/tags/{ref['object']['sha']}")
        require(tag.get("tag")==name and tag.get("sha")==ref["object"]["sha"] and
                tag.get("object",{}).get("type")=="commit", "claim_tag_invalid")
        return json.loads(tag["message"])

    def dispatch(self, marker, cap):
        r=self.request(f"https://api.github.com/repos/{REPO}/actions/workflows/{WORKFLOW}/dispatches",
                       self.public,data={"ref":"main","inputs":{"lane":"auto","max_requests":str(cap),
                            "dry_run":"false","backfill_now":"false","night_followup_claim":marker}})
        require(r.get("http_status")==204,"dispatch_not_confirmed")


def wait_parent(g, parent_id, head, clock, pause):
    """Wait only for the unique natural parent, never dispatch or retry it."""
    pinned = collection_window(clock())
    require(pinned is not None and pinned.phase == "night","outside_night_window")
    while True:
        now=clock()
        require(collection_window(now)==pinned and time(3) <= now.astimezone(BRATISLAVA).time() < time(3,35),
                "parent_wait_window_elapsed")
        rows=g.cdb_runs(now)
        require(len(rows)<=1,"multiple_night_parents")
        if rows:
            r=rows[0]
            actual_id=integer(r.get("id"),"parent_id_invalid")
            require(parent_id is None or actual_id==parent_id,"override_parent_mismatch")
            require(r.get("path")==PATH and r.get("head_branch")=="main" and r.get("head_sha")==head and
                    r.get("display_title")==PARENT_NAME and r.get("event")=="workflow_dispatch" and
                    r.get("run_attempt")==1 and slot(instant(r.get("created_at")),parent=True)==pinned,
                    "parent_candidate_invalid")
            if r.get("status")=="completed":
                require(r.get("conclusion")=="success","parent_failed")
                if slot(now)==pinned:
                    return actual_id
            else:
                require(r.get("status") in ACTIVE,"parent_status_unknown")
        pause(20)


def current_bundle(g):
    """Read exact current manifest and progress without changing the CDB."""
    current = g.archive_bytes("tbt-data-v1", ["_tbt_bundle_manifest.json", "download_progress.json"], False)
    manifest = json.loads(current["_tbt_bundle_manifest.json"])["files"]
    progress = current["download_progress.json"]
    digest = hashlib.sha256(progress).hexdigest()
    require(manifest.get("download_progress.json", {}).get("sha256") == digest, "progress_manifest_mismatch")
    days = json.loads(progress)["completed_days"]
    require(isinstance(days, list) and len(days) == len(set(days)) and
            all(isinstance(d, str) and date.fromisoformat(d).isoformat() == d for d in days), "progress_invalid")
    return manifest, digest, len(days)


def verify_claim_bundle(g, claim):
    manifest, digest, _ = current_bundle(g)
    require(digest == claim["progress_sha256"] and all(
        manifest.get(name, {}).get("sha256") == expected
        for name, expected in claim["partition_sha256"].items()), "claimed_parent_bundle_drift")


def wrapper(g, *, parent_id, wrapper_id, head, dry, clock, pause=sleep):
    g.assert_head(head)
    parent_id=wait_parent(g,parent_id,head,clock,pause)
    now=clock()
    require(slot(now) is not None,"outside_night_followup_window")
    parent=g.public_get(f"actions/runs/{parent_id}")
    require(parent_info(parent,now,head)==parent_id,"parent_id_mismatch")
    parent_jobs(g.public_get(f"actions/runs/{parent_id}/jobs?per_page=100"),parent,now)
    g.check_runs(now,[parent_id]);g.check_writers()
    files=g.archive_bytes(f"blinq-cdb-fill-auto-{parent_id}-1",
            ["statistics_readback.json","download_report.json","summary.json"],True)
    proof,report,summary=(json.loads(files[k]) for k in
            ("statistics_readback.json","download_report.json","summary.json"))
    manifest, progress_digest, completed_days = current_bundle(g)
    used,reserved=receipt_values(report,proof,summary,manifest,completed_days)
    checked_shard(g.shard(day_key(now),parent_id),day=day_key(now),run_id=parent_id,used=used)
    now=clock();require(slot(now) is not None,"followup_window_elapsed")
    g.check_runs(now,[parent_id]);g.check_writers();g.assert_head(head)
    cap=capacity(g.budget(),now,reserved)
    require(cap>0,"no_safe_followup_quota")
    marker=marker_name(now,parent_id,wrapper_id)
    claim={"schema":1,"marker":marker,"provider_day":day_key(now),"head_sha":head,
           "parent_run_id":parent_id,"parent_reserved":reserved,"wrapper_run_id":wrapper_id,"child_cap":cap,
           "partition_sha256":proof["partition_sha256"],"progress_sha256":progress_digest}
    if dry:
        return {"dry_run":True,"child_cap":cap,"parent_used":used,"parent_reserved":reserved}
    # Atomic private tag per provider-day, never removed. Fail closed even on
    # ambiguous POST. A duplicate wrapper cannot issue a second dispatch.
    g.atomic_claim(claim_name(marker),claim)
    now=clock();require(slot(now) is not None,"window_elapsed_after_claim")
    g.check_runs(now,[parent_id]);g.check_writers();g.assert_head(head)
    require(capacity(g.budget(),now,reserved)>=cap,"budget_changed_after_claim")
    require(slot(clock())==slot(now),"window_elapsed_before_dispatch")
    g.assert_head(head)
    require(slot(clock())==slot(now),"window_elapsed_after_head_check")
    g.dispatch(marker,cap)
    return {"dispatch_accepted":True,"child_cap":cap,"parent_reserved":reserved,"marker":marker}


def child(g, *, marker, run_id, head, cap, execute, clock, budget=None):
    now=clock()
    require(slot(now) is not None,"child_outside_launch_window")
    claim=g.read_claim(claim_name(marker));child_claim(marker,claim,head,now,cap)
    current=g.public_get(f"actions/runs/{run_id}")
    require(current.get("id")==run_id and current.get("head_sha")==head and current.get("path")==PATH and current.get("run_attempt")==1
            and current.get("event")=="workflow_dispatch" and current.get("head_branch")=="main" and
            current.get("display_title")==CHILD_PREFIX+marker and
            slot(instant(current.get("created_at")))==slot(now),"child_run_identity")
    g.assert_head(head);g.check_runs(now,[claim["parent_run_id"],run_id]);g.check_writers(run_id,lock_owned=execute)
    require(slot(clock())==slot(now),"child_window_elapsed")
    if execute:
        # Recheck the parent's actual persisted generation under the child's owned lock.
        # A writer which completed after the wrapper's first read must not silently
        # invalidate the evidence underlying this continuation.
        verify_claim_bundle(g, claim)
        require(slot(clock())==slot(now),"child_window_elapsed_after_bundle_check")
        require(capacity(budget,now,claim["parent_reserved"])>=cap and
                capacity(g.budget(),now,claim["parent_reserved"])>=cap,"child_fresh_budget_insufficient")
        g.atomic_claim(claim_name(marker,True),{**claim,"child_run_id":run_id})
        require(slot(clock())==slot(now),"child_window_elapsed_after_claim")
        require(capacity(g.budget(),clock(),claim["parent_reserved"])>=cap,"child_budget_changed_after_claim")
        g.assert_head(head)
        g.check_writers(run_id, lock_owned=True)
        require(slot(clock())==slot(now),"child_window_elapsed_before_collection")
    return {"child_verified":True,"execute":execute}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=("wrapper","child-preflight","child-execute"))
    parser.add_argument("--budget-file")
    args=parser.parse_args()
    require(os.getenv("GITHUB_REPOSITORY")==REPO and os.getenv("GITHUB_REF")=="refs/heads/main" and
            os.getenv("GITHUB_EVENT_NAME")=="workflow_dispatch" and os.getenv("GITHUB_RUN_ATTEMPT")=="1",
            "canonical_manual_main_attempt_required")
    head=os.environ["GITHUB_SHA"];run_id=int(os.environ["GITHUB_RUN_ID"])
    g=Gateway(os.environ["NIGHT_PUBLIC_GH_TOKEN"],os.environ["NIGHT_PRIVATE_GH_TOKEN"],
              os.environ["BLINQ_SHARED_API_BUDGET_TOKEN"],os.environ["BLINQ_SHARED_API_BUDGET_URL"])
    if args.mode=="wrapper":
        raw=os.environ["NIGHT_PARENT_RUN_ID"]
        require(not raw or re.fullmatch(r"[1-9][0-9]{0,20}",raw) is not None,"parent_id_invalid")
        result=wrapper(g,parent_id=int(raw) if raw else None,wrapper_id=run_id,head=head,
                       dry=os.environ["NIGHT_DRY_RUN"]!="false",clock=lambda:datetime.now(timezone.utc))
    else:
        budget=json.loads(Path(args.budget_file).read_text())["budget"] if args.mode=="child-execute" else None
        result=child(g,marker=os.environ["NIGHT_FOLLOWUP_CLAIM"],run_id=run_id,head=head,
                     cap=int(os.environ["MAX_REQUESTS"]),execute=args.mode=="child-execute",
                     clock=lambda:datetime.now(timezone.utc),budget=budget)
    print(json.dumps(result,sort_keys=True))


if __name__=="__main__":
    try:main()
    except Exception as exc:
        # Never publish private response text, secrets, or raw match/event IDs.
        # Fixed labels are authored here; no remote exception detail escapes.
        label = str(exc) if isinstance(exc, ValueError) and re.fullmatch(r"[a-z0-9_]{1,80}", str(exc)) else type(exc).__name__
        print("Night follow-up fail closed:",label)
        raise SystemExit(1) from None
