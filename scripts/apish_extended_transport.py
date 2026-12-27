"""An offline-tested adapter for the existing CDB staged-stats workflow.

No CLI or workflow route is enabled here. The future reviewed main-only job
must explicitly construct this adapter, and invoke the default-off guarded
executor with exact separately approved proof. Reuses the existing private
release, stable downloader and cross-repository writer lock.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import apish_extended_guard as guard
import cdb_global_writer_lock as lock_api
from cdb_matchstat_batch import digest
from download_stable_cdb import download_with_rate_limit_wait
from release_store import ReleaseStore, gh

CODE_REPO = "BackstageTalks/tbt"
WORKFLOW = ".github/workflows/cdb-staged-stats-import.yml"
TAG = "tbt-data-v1"
PRIVATE = guard.PRIVATE_REPO
REQUEST = re.compile(r"blinq-apish-extended-request-[a-f0-9]{32}")


def need(condition, message):
    if not condition:
        raise RuntimeError(message)


def checkout_revision():
    return subprocess.run(["git", "rev-parse", "HEAD"], check=True,
                          capture_output=True, text=True).stdout.strip()


class StagedStatsTransport:
    """Concrete shared transport; requires reviewed manual main Actions context.

    Dependency injection exists only for isolated tests. No token is read by this
    module, and no provider clients or automatic execution path are present.
    """
    def __init__(self, approval, *, request_tag, dry_run_request_tag, enabled=False, env=None, github=gh,
                 store=ReleaseStore, stable=download_with_rate_limit_wait,
                 locks=lock_api, revision=checkout_revision, actions_github=None):
        need(enabled is True, "API.SH extended private transport disabled")
        guard.reviewed(approval, approval=True)
        self.approval = dict(approval)
        need(REQUEST.fullmatch(request_tag) and REQUEST.fullmatch(dry_run_request_tag)
             and request_tag != dry_run_request_tag, "Invalid private request references")
        self.request_tag, self.dry_run_request_tag = request_tag, dry_run_request_tag
        self.env = os.environ if env is None else env
        self.github, self.store, self.stable, self.locks = github, store, stable, locks
        self.actions_github = github if actions_github is None else actions_github
        self.revision = revision
        self.state = Path(lock_api.DEFAULT_STATE)
        e = self.env
        need(e.get("GITHUB_ACTIONS") == "true"
             and e.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
             and e.get("GITHUB_REPOSITORY") == CODE_REPO
             and e.get("GITHUB_REF") == "refs/heads/main"
             and e.get("GITHUB_WORKFLOW_REF") == CODE_REPO+"/"+WORKFLOW+"@refs/heads/main"
             and e.get("TBT_DATA_REPOSITORY") == PRIVATE
             and e.get("GITHUB_SHA") == approval["revision"]
             and self.revision() == approval["revision"]
             and re.fullmatch(r"[1-9][0-9]{0,20}", e.get("GITHUB_RUN_ID", ""))
             and re.fullmatch(r"[1-9][0-9]{0,9}", e.get("GITHUB_RUN_ATTEMPT", "")),
             "Not the approved existing main dispatch context")
        self.run_id = e["GITHUB_RUN_ID"]
        self.attempt = e["GITHUB_RUN_ATTEMPT"]
        # Private visibility must be verified before touching any release/lock.
        need(self._json("repo", "view", PRIVATE, "--json", "visibility").get("visibility")
             == "PRIVATE", "Private data repository visibility not verified")
        active = self._run(self.run_id, self.attempt, "write")
        need(active.get("status") == "in_progress", "Write run is not active")

    def _json(self, *args):
        return json.loads(self.github(*args))

    def _run(self, run, attempt, mode):
        data = json.loads(self.actions_github("api", f"repos/{CODE_REPO}/actions/runs/{run}/attempts/{attempt}"))
        need(str(data.get("id")) == run and str(data.get("run_attempt")) == attempt
             and data.get("path") == WORKFLOW
             and data.get("event") == "workflow_dispatch"
             and data.get("head_branch") == "main"
             and data.get("head_sha") == self.approval["revision"]
             and data.get("repository", {}).get("full_name") == CODE_REPO
             and data.get("head_repository", {}).get("full_name") == CODE_REPO
             and data.get("display_title") == f"API.SH extended {mode}",
             "Action run identity or exact approved stage changed")
        return data

    def execution_revision(self):
        return self.revision()

    def _immutable(self, tag, names):
        data = self._json("api", f"repos/{PRIVATE}/releases/tags/{tag}")
        assets = data.get("assets", [])
        need(data.get("tag_name") == tag and data.get("immutable") is True
             and data.get("draft") is False
             and len(assets) == len(names)
             and {a.get("name") for a in assets} == set(names)
             and all(type(a.get("id")) is int and a.get("id") > 0
                     and a.get("state") == "uploaded" for a in assets),
             "Unverified immutable private release inventory")
        return (data.get("id"), data.get("tag_name"), tuple(sorted((a["name"], a["id"], a.get("size"), a.get("digest")) for a in assets)))

    def _download(self, tag, names, destination):
        before = self._immutable(tag, names)
        need(destination.is_dir() and not any(destination.iterdir()), "Nonempty release readback path")
        self.github("release", "download", tag, "-R", PRIVATE, "-D", str(destination))
        after = self._immutable(tag, names)
        need(before == after, "Immutable release metadata changed during readback")
        need({p.name for p in destination.iterdir()} == set(names)
             and all(p.is_file() and not p.is_symlink() for p in destination.iterdir()),
             "Unexpected release readback inventory")

    def read_immutable_dry_run(self, tag, destination):
        need(tag == self.approval["dry_run_tag"], "Unapproved dry-run release")
        run, attempt = guard.TAG.fullmatch(tag).groups()
        need(run != self.run_id, "Current write run cannot approve itself")
        data = self._run(run, attempt, "dry-run")
        need(data.get("status") == "completed" and data.get("conclusion") == "success",
             "Prior exact dry-run did not succeed")
        self._download(tag, ("stage.json", "receipt.json", "SHA256SUMS"), destination)
        return {"tag":tag, "repository":PRIVATE, "immutable":True, "draft":False,
                "run_id":run, "run_attempt":attempt, "revision":data["head_sha"],
                "mode":"dry-run", "conclusion":"success"}

    def acquire_lock(self):
        return self.locks.acquire(PRIVATE, self.state)

    def verify_lock(self, owned):
        return self.locks.verify(PRIVATE, self.state) == owned

    def release_lock(self, owned):
        need(self.verify_lock(owned), "Lock no longer owned")
        self.locks.release(PRIVATE, self.state)

    def download_snapshot(self, destination):
        return self.stable(PRIVATE, TAG, destination)

    def immutable_backup(self, before, assets, destination):
        names = tuple(assets)
        need(len(names) >= 3 and len(set(names)) == len(names)
             and {guard.HISTORY, guard.BUNDLE}.issubset(names)
             and all(n in (guard.HISTORY, guard.BUNDLE) or guard.PART.fullmatch(n) for n in names)
             and all((before/n).is_file() and not (before/n).is_symlink() for n in names),
             "Unexpected immutable backup assets")
        self.locks.verify(PRIVATE, self.state)
        tag = f"blinq-apish-extended-prewrite-{self.run_id}-{self.attempt}"
        # Never clobber or reuse another release. The exact immutable inventory
        # and physical bytes are checked separately by the executor.
        self.github("release", "create", tag, *(str(before/n) for n in names), "-R", PRIVATE,
                    "--title", "Immutable API.SH extended prewrite backup",
                    "--notes", "Exact original changed partitions and both manifests. No overwrite.")
        self._download(tag, names, destination)
        return {"tag":tag, "repository":PRIVATE, "immutable":True, "draft":False}

    def current_bundle_sha(self):
        with tempfile.TemporaryDirectory(prefix="ash-cdb-cas-") as work:
            dest = Path(work)
            s = self.store(PRIVATE, TAG, dest, require_existing=True)
            s._download_asset(guard.BUNDLE)
            return digest(dest/guard.BUNDLE)

    def publish_bundle(self, out, assets):
        names = tuple(assets)
        need(len(names) >= 2 and len(set(names)) == len(names) and names[-1] == guard.HISTORY
             and all(guard.PART.fullmatch(n) for n in names[:-1])
             and all((out/n).is_file() and not (out/n).is_symlink() for n in names),
             "Unexpected canonical publication assets")
        self.locks.verify(PRIVATE, self.state)
        # Second immediate CAS plus existing ReleaseStore global-lock checks.
        need(self.current_bundle_sha() == self.approval["bundle_sha256"],
             "Canonical bundle changed immediately before publication")
        s = self.store(PRIVATE, TAG, out, require_existing=True)
        s.upload_bundle([out/n for n in names])
