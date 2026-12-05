"""C-048: archive immutable private per-job usage shards and render aggregates."""
from __future__ import annotations

import argparse
from base64 import b64encode
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
import gzip
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from tbt.providers.api_usage_ledger import API_USAGE_ENDPOINTS, read_usage
from tbt.providers.quota_clock import PROVIDER_RESET_UTC, provider_day_start

REPO = "BackstageTalks/tbt-data"
PREFIX = "research/api-usage/v1"
LIMIT = 16 * 1024 * 1024
ZIP_LIMIT = 700_000
SLUG = re.compile(r"[a-zA-Z0-9_-]{1,100}")
SHARD = re.compile(r"[1-9][0-9]{0,20}-[1-9][0-9]{0,9}-[a-zA-Z0-9_-]{1,100}\.json\.gz")


class Unavailable(Exception):
    """Report only fixed error labels, never tool stdout or stderr."""


def archive_name(day, run_id, attempt, job):
    if (str(date.fromisoformat(day)) != day or not SLUG.fullmatch(job)
            or not SHARD.fullmatch(f"{run_id}-{attempt}-{job}.json.gz")):
        raise Unavailable("invalid_shard_identity")
    return f"{PREFIX}/{day}/{run_id}-{attempt}-{job}.json.gz"


def aggregate(rows, day):
    unique = {}
    for row in rows:
        if row["provider_day"] != day:
            raise Unavailable("inconsistent_provider_day")
        prior = unique.setdefault(row["id"], row)
        if prior != row:
            raise Unavailable("conflicting_request_id")
    endpoints = Counter()
    groups = defaultdict(Counter)
    statuses = Counter()
    workflows = set()
    empty = unchanged = known = hits = billable = missing_headers = 0
    for row in unique.values():
        workflow, endpoint = row["workflow"], row["endpoint"]
        workflows.add(workflow)
        if row["cache_hit"]:
            hits += 1
            continue
        billable += 1
        if endpoint in API_USAGE_ENDPOINTS:
            endpoints[endpoint] += 1
        else:
            endpoints["unclassified"] += 1
        if row["event_id"] is not None:
            # IDs are not globally interchangeable between providers.
            groups[row["provider"], endpoint, row["event_id"]][workflow] += 1
        statuses[row["status"]] += 1
        missing_headers += row.get("missing_rate_limit_header") is True
        empty += row["outcome"] == "empty"
        unchanged += row["outcome"] == "unchanged"
        known += row["outcome"] in {"empty", "data", "unchanged"}
    repeated = [v for v in groups.values() if len(v) > 1]
    return dict(paid_attempts=billable, cache_hits=hits, workflows=len(workflows),
                top_endpoints=sorted(endpoints.items(), key=lambda p: (-p[1], p[0]))[:10],
                cross_workflow_keys=len(repeated),
                cross_workflow_extra=sum(sum(v.values()) - 1 for v in repeated),
                empty=empty, unchanged=unchanged, known=known, unknown=billable-known,
                missing_headers=missing_headers, http_429=statuses[429],
                http_5xx=sum(n for s, n in statuses.items() if isinstance(s, int) and 500 <= s < 600))


def public_summary(metrics, day, shards):
    if not shards:
        return f"### TennisAPI usage · {day}\nNo verified usage telemetry. Consumption is unknown.\n"
    m = metrics
    percent = f"{100 * m['empty'] / m['known']:.1f}%" if m["known"] else "not measured"
    lines = [
        f"### TennisAPI usage · {day} from {PROVIDER_RESET_UTC:%H:%M} UTC",
        "",
        f"Coverage: {shards} verified job/day shards from {m['workflows']} workflows. Partial coverage is possible.",
        f"- Observed HTTP attempts: {m['paid_attempts']}; cache hits (no HTTP charge): {m['cache_hits']}.",
        f"- Cross-workflow repeat keys: {m['cross_workflow_keys']}; extra attempts in those groups: {m['cross_workflow_extra']}.",
        f"- Empty responses: {m['empty']}/{m['known']} classifiable payloads ({percent}); unclassified or unsuccessful: {m['unknown']}.",
        f"- Exact repeats within process: {m['unchanged']}; cross-run response equality is not measured.",
        f"- HTTP 429: {m['http_429']}; 5xx: {m['http_5xx']}; missing rate-limit headers: {m['missing_headers']}.",
        "",
        "| Endpoint template | HTTP attempts |",
        "| --- | ---: |",
    ]
    lines.extend(f"| `{endpoint}` | {count} |" for endpoint, count in m["top_endpoints"])
    return "\n".join(lines) + "\n"


class PrivateArchive:
    def __init__(self, runner=subprocess.run):
        self.runner = runner
        self.verified_private = False

    def request(self, suffix="", *, missing=False, raw=False, body=None):
        args = ["gh", "api", f"repos/{REPO}{suffix}"]
        if raw:
            args += ["-H", "Accept: application/vnd.github.raw+json"]
        if body:
            args += ["--method", "PUT", "--input", str(body)]
        try:
            proc = self.runner(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        except (OSError, subprocess.SubprocessError):
            raise Unavailable("private_archive_unavailable") from None
        if proc.returncode:
            if missing and re.search(rb"\bHTTP 404\b", proc.stderr):
                return None
            if body and re.search(rb"\bHTTP 409\b", proc.stderr):
                raise Unavailable("archive_concurrent_update")
            raise Unavailable("private_archive_unavailable")
        if len(proc.stdout) > LIMIT:
            raise Unavailable("private_archive_response_too_large")
        if raw:
            return proc.stdout
        try:
            return json.loads(proc.stdout)
        except (ValueError, UnicodeError):
            raise Unavailable("invalid_archive_response") from None

    def initialize(self):
        self.verified_private = False
        meta = self.request()
        if (not isinstance(meta, dict) or meta.get("full_name") != REPO
                or meta.get("private") is not True or meta.get("visibility") != "private"
                or meta.get("default_branch") != "main"):
            raise Unavailable("archive_repository_not_verified_private")
        self.verified_private = True

    def create(self, path, raw):
        if not self.verified_private:
            raise Unavailable("archive_repository_not_verified_private")
        if not raw or len(raw) > ZIP_LIMIT:
            raise Unavailable("oversize_shard")
        endpoint = f"/contents/{path}"
        current = self.request(endpoint+"?ref=main", raw=True, missing=True)
        if current is None:
            with TemporaryDirectory(prefix="blinq-api-archive-") as dirname:
                body = Path(dirname) / "request.json"
                body.touch(mode=0o600)
                body.write_text(json.dumps({"branch": "main", "message": "Archive API usage shard [skip ci]",
                                            "content": b64encode(raw).decode("ascii")}), encoding="ascii")
                for retry in range(3):
                    try:
                        self.request(endpoint, body=body)
                    except Unavailable as exc:
                        current = self.request(endpoint+"?ref=main", raw=True, missing=True)
                        # Retry only an explicit branch conflict and only if a
                        # read confirms no target exists. Ambiguous writes never retry.
                        if (current is None and str(exc) == "archive_concurrent_update"
                                and retry < 2):
                            continue
                        break
                    current = self.request(endpoint+"?ref=main", raw=True)
                    break
        if current != raw:
            raise Unavailable("immutable_shard_readback_mismatch")

    def load_day(self, day):
        if not self.verified_private:
            raise Unavailable("archive_repository_not_verified_private")
        ref = self.request("/git/ref/heads/main")
        sha = ref.get("object", {}).get("sha") if isinstance(ref, dict) else None
        if not isinstance(sha, str) or not re.fullmatch(r"[a-f0-9]{40}", sha):
            raise Unavailable("invalid_archive_revision")
        directory = f"{PREFIX}/{day}"
        items = self.request(f"/contents/{directory}?ref={sha}", missing=True)
        if items is None:
            return [], 0
        if not isinstance(items, list) or len(items) >= 1000:
            raise Unavailable("archive_list_incomplete")
        rows = []
        for item in items:
            if not isinstance(item, dict):
                raise Unavailable("invalid_shard_listing")
            name = item.get("name", "")
            if not isinstance(name, str) or not SHARD.fullmatch(name) or item.get("type") != "file":
                raise Unavailable("invalid_shard_listing")
            raw = self.request(f"/contents/{directory}/{name}?ref={sha}", raw=True)
            if not 0 < len(raw) <= ZIP_LIMIT:
                raise Unavailable("invalid_shard_size")
            with gzip.GzipFile(fileobj=BytesIO(raw)) as stream:
                doc = stream.read(LIMIT+1)
            if len(doc) > LIMIT:
                raise Unavailable("invalid_shard_size")
            shard = json.loads(doc)
            if not isinstance(shard, list) or not shard:
                raise Unavailable("invalid_shard_document")
            for row in shard:
                if (archive_name(day, row["run_id"], row["run_attempt"], row["job"])
                        != f"{directory}/{name}"):
                    raise Unavailable("invalid_shard_row_identity")
            rows += shard
            if len(rows) > 100_000:
                raise Unavailable("archive_day_exceeds_bound")
        return rows, len(items)


def persist_spool(archive, spool, *, run_id, attempt, job):
    by_day = defaultdict(list)
    for row in read_usage(spool):
        if (str(row["run_id"]), str(row["run_attempt"]), row["job"]) != (run_id, attempt, job):
            raise Unavailable("spool_job_identity_mismatch")
        by_day[row["provider_day"]].append(row)
    for day, rows in sorted(by_day.items()):
        doc = json.dumps(sorted(rows, key=lambda row: row["id"]), sort_keys=True, separators=(",", ":"), allow_nan=False)
        archive.create(archive_name(day, run_id, attempt, job),
                       gzip.compress(doc.encode("utf-8"), mtime=0))
    return len(by_day)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous-day", action="store_true")
    args = parser.parse_args()
    if (os.getenv("GITHUB_REPOSITORY") != "BackstageTalks/tbt"
            or os.getenv("GITHUB_REF") != "refs/heads/main"
            or os.getenv("GITHUB_EVENT_NAME") not in {"push", "workflow_dispatch", "workflow_run", "schedule"}):
        raise SystemExit("API usage: trusted main runs only")
    try:
        archive = PrivateArchive()
        spool = os.getenv("BLINQ_API_USAGE_SPOOL")
        if args.previous_day or (spool and Path(spool).is_file()):
            archive.initialize()
        if spool and Path(spool).is_file() and not args.previous_day:
            count = persist_spool(archive, spool, run_id=os.environ["GITHUB_RUN_ID"],
                                  attempt=os.environ["GITHUB_RUN_ATTEMPT"], job=os.environ["GITHUB_JOB"])
            print(f"API usage: verified private shard readbacks: {count}")
        elif not args.previous_day:
            print("API usage: no spool; absence is not zero usage")
        if args.previous_day:
            day = (provider_day_start(datetime.now(timezone.utc)).date()-timedelta(days=1)).isoformat()
            rows, shards = archive.load_day(day)
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
                summary.write(public_summary(aggregate(rows, day), day, shards))
    except Exception:
        # Never echo third-party responses, file paths, request IDs, or data.
        raise SystemExit("API usage telemetry unavailable; no usage figures inferred") from None


if __name__ == "__main__":
    main()
