from base64 import b64decode, b64encode
import hashlib
from pathlib import Path
from subprocess import CompletedProcess
import gzip
import json

import pytest

from api_usage_report import PrivateArchive, Unavailable, aggregate, archive_name, persist_spool, public_summary


DAY = "2026-12-05"
EVENT = "987654321"
SHA = "a" * 40


def row(id="a", **changes):
    base = dict(id=id, provider_day=DAY, workflow="Private workflow name", provider="tennisapi1",
                endpoint="/api/tennis/event/{event}/statistics", event_id=EVENT, status=200,
                outcome="data", cache_hit=False, run_id=91, run_attempt=1, job="pipeline")
    return base | changes


def test_cross_workflow_dedup_empty_cache_and_zero_leaks():
    rows = [row(), row(), row("b", workflow="Second workflow", outcome="empty"),
            row("c", workflow="Second workflow", cache_hit=True),
            row("d", endpoint="/api/leak/837264746", status=503, outcome="http"),
            row("e", provider="different", outcome="unchanged")]
    m = aggregate(rows, DAY)
    assert (m["paid_attempts"], m["cache_hits"], m["cross_workflow_keys"],
            m["cross_workflow_extra"], m["http_5xx"]) == (4, 1, 1, 1, 1)
    assert (m["empty"], m["unchanged"], m["known"], m["unknown"]) == (1, 1, 3, 1)
    summary = public_summary(m, DAY, 2)
    assert "33.3%" in summary and "22:09 UTC" in summary
    assert all(v not in summary for v in (EVENT, "837264746", "Private workflow name", "Second workflow"))


def test_idempotence_and_missing_data():
    assert "unknown" in public_summary(aggregate([], DAY), DAY, 0)
    with pytest.raises(Unavailable, match="conflicting_request_id"):
        aggregate([row(), row(status=429)], DAY)
    with pytest.raises(Unavailable, match="inconsistent_provider_day"):
        aggregate([row()], "2026-12-06")


class API:
    def __init__(self):
        self.items = {}
        self.puts = 0
        self.private = True

    def __call__(self, argv, **kwargs):
        path = argv[2].removeprefix("repos/BackstageTalks/tbt-data")
        assert "tbt-data" in argv[2]
        if path == "":
            data = dict(full_name="BackstageTalks/tbt-data", private=self.private,
                        visibility="private" if self.private else "public", default_branch="main")
        elif path == "/git/ref/heads/main":
            data = {"object":{"sha":SHA}}
        elif "--input" in argv:
            assert path not in self.items
            body = Path(argv[-1])
            assert body.stat().st_mode & 0o777 == 0o600
            payload = json.loads(body.read_text())
            assert set(payload) == {"branch", "message", "content"}
            self.items[path] = b64decode(payload["content"])
            self.puts += 1
            return CompletedProcess(argv, 1, b"", b"transport disconnect")
        elif path.split("?")[0] in self.items:
            raw = self.items[path.split("?")[0]]
            if "Accept: application/vnd.github.raw+json" in argv:
                # Model a raw-media client that does not return the exact bytes.
                return CompletedProcess(argv, 0, raw + b"\n", b"")
            data = dict(type="file", path=path.split("?")[0].removeprefix("/contents/"),
                        size=len(raw), sha=hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest(),
                        encoding="base64", content=b64encode(raw).decode("ascii"))
            data.update(getattr(self, "file_override", {}))
        elif path.endswith(f"/{DAY}?ref={SHA}") and self.items:
            data = [{"name": p.split("/")[-1], "type":"file"} for p in self.items]
        else:
            return CompletedProcess(argv, 1, b"", b"gh: Not Found (HTTP 404)")
        return CompletedProcess(argv, 0, json.dumps(data).encode(), b"")


def test_archive_is_private_immutable_verified_and_pinned(monkeypatch):
    import api_usage_report
    backend = API()
    archive = PrivateArchive(backend)
    archive.initialize()
    monkeypatch.setattr(api_usage_report, "read_usage", lambda _: [row()])
    args = dict(run_id="91", attempt="1", job="pipeline")
    assert persist_spool(archive, "not read", **args) == 1
    assert persist_spool(archive, "not read", **args) == 1
    assert backend.puts == 1
    assert archive.load_day(DAY) == ([row()], 1)
    path = archive_name(DAY, 91, 1, "pipeline")
    with pytest.raises(Unavailable, match="immutable_shard"):
        archive.create(path, gzip.compress(b"another shard"))
    assert backend.puts == 1
    backend.private = False
    with pytest.raises(Unavailable, match="not_verified_private"):
        archive.initialize()


def test_never_escape_private_archive_root():
    with pytest.raises(Unavailable):
        archive_name(DAY, 91, 1, "../../other")


def test_all_rapidapi_secret_jobs_have_trusted_private_archive():
    import yaml

    workflows = Path(__file__).resolve().parents[1] / ".github/workflows"
    scoped = 0
    for workflow in workflows.glob("*.yml"):
        source = workflow.read_text(encoding="utf-8")
        if "secrets.RAPIDAPI_KEY" not in source:
            continue
        document = yaml.load(source, Loader=yaml.BaseLoader)
        for job in document["jobs"].values():
            if "secrets.RAPIDAPI_KEY" not in str(job.get("env", {})):
                continue
            scoped += 1
            steps = job["steps"]
            prepare = next(step for step in steps if "Configure private TennisAPI usage" in step.get("name", ""))
            assert "GITHUB_ENV" in prepare["run"] and "RUNNER_TEMP" in prepare["run"]
            archive = steps[-1]
            assert archive["run"] == "python scripts/api_usage_report.py"
            assert "always()" in archive["if"] and "refs/heads/main" in archive["if"]
            assert archive["continue-on-error"] == "true"
            for step in steps:
                if "upload-artifact" in step.get("uses", ""):
                    artifact = step["with"].get("path", "")
                    assert "RUNNER_TEMP" not in artifact and "api-usage.sqlite" not in artifact
    assert scoped >= 8  # one-off RapidAPI probes retired 2026-12-12 and 2026-12-22 (two batches)

@pytest.mark.parametrize("override", [
    {"sha": "0" * 40}, {"size": 1}, {"path": "different.json.gz"},
    {"type": "symlink"}, {"encoding": "none"}, {"content": "not-base64!"},
])
def test_bad_contents_envelope_cannot_be_used(override):
    backend = API()
    archive = PrivateArchive(backend)
    archive.initialize()
    path = archive_name(DAY, 91, 1, "pipeline")
    backend.items["/contents/" + path] = gzip.compress(json.dumps([row()]).encode())
    backend.file_override = override
    with pytest.raises(Unavailable, match="invalid_shard_contents"):
        archive.load_day(DAY)
    assert backend.puts == 0
