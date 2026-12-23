"""CDB reads cost one request per file, and side jobs do not spend the predictions' limit."""
import json
import subprocess
from pathlib import Path

import pytest
import yaml

import download_stable_cdb
import release_store

ROOT = Path(__file__).parents[1]
FLOWS = ROOT / ".github/workflows"
SPLIT = {"closing-receipts": ["GH_TOKEN"], "odds-snapshot": ["GH_TOKEN"], "frozen-721-settlement": ["GH_TOKEN"],
         "model-calibration-monitor": ["GH_TOKEN"], "propline-clv-pilot": ["GH_TOKEN", "TBT_DATA_GH_TOKEN"]}


def _store(tmp_path, years):
    files = {f"history-{y}.parquet": b"p%d" % y for y in range(2000, 2000 + years)}
    files["history_manifest.json"] = json.dumps(
        {"years": {str(y): {"asset": f"history-{y}.parquet"} for y in range(2000, 2000 + years)}}).encode()
    sha = lambda data: release_store.hashlib.sha256(data).hexdigest()
    files["_tbt_bundle_manifest.json"] = json.dumps(
        {"schema": 1, "files": {n: {"sha256": sha(d), "bytes": len(d)} for n, d in files.items()}}).encode()
    return files


@pytest.fixture
def github(monkeypatch, tmp_path):
    files = _store(tmp_path, 40)
    names = sorted(files)
    calls, errors = [], []

    def run(command, stdout=None, **kwargs):
        args = [str(a) for a in command[1:]]
        calls.append(args)
        done = lambda out="": subprocess.CompletedProcess(command, 0, out, "")
        if args[:2] == ["repo", "view"]:
            return done('{"visibility": "PRIVATE"}')
        if args[:2] == ["release", "view"]:
            return done(json.dumps({"assets": [{"name": n} for n in names]}))
        if args[:2] == ["release", "download"]:
            name = args[args.index("--pattern") + 1]
            (Path(args[args.index("--dir") + 1]) / name).write_bytes(files[name])
            return done()
        path = next(a for a in args if a.startswith("repos/"))
        if "/releases/assets/" in path:
            assert kwargs["timeout"] == release_store._GH_TIMEOUT_SECONDS
            if errors and errors[0] is None:
                errors.pop(0)
                stdout.write(b"partial")
                raise subprocess.TimeoutExpired(command, kwargs["timeout"])
            if errors:
                return subprocess.CompletedProcess(command, 1, None, errors.pop(0))
            stdout.write(files[names[int(path.rsplit("/", 1)[1]) - 1]])
            return done()
        if path.endswith("per_page=100"):
            return done(json.dumps([[{"id": i + 1, "name": n, "size": len(files[n]), "state": "uploaded"}
                                     for i, n in enumerate(names)]]))
        return done("HTTP/2.0 200 OK\r\n\r\n7" if "--include" in args else "7")

    monkeypatch.setattr(release_store.subprocess, "run", run)
    monkeypatch.setattr(release_store.time, "sleep", lambda s: None)
    return files, calls, errors


def test_full_read_needs_one_request_per_file(github, tmp_path):
    files, calls, _ = github
    report = download_stable_cdb.download_stable("o/r", "tbt-data-v1", tmp_path / "history")
    assert report["status"] == "verified"
    assert all((tmp_path / "history" / n).read_bytes() == d for n, d in files.items())
    by_name = [c for c in calls if c[:2] == ["release", "download"]]
    assert len(by_name) == 2  # only the manifest, before and after
    assert len(calls) <= len(files) + 8


@pytest.mark.parametrize("message, survives", [(None, True), (b"gh: HTTP 502", True), (b"gh: API rate limit exceeded (HTTP 403)", True),
                                               (b"gh: Not Found (HTTP 404)", False)])
def test_read_by_id_keeps_the_same_patience(github, tmp_path, message, survives):
    files, _, errors = github
    errors.append(message)
    store = release_store.ReleaseStore("o/r", "tbt-data-v1", tmp_path / "h", require_existing=True)
    if survives:
        store.download(require_bundle_manifest=True, pin_asset_ids=True)
    else:
        with pytest.raises(RuntimeError, match="could not be downloaded"):
            store.download(require_bundle_manifest=True, pin_asset_ids=True)
    assert not list((tmp_path / "h").glob("*.part"))


@pytest.mark.parametrize("name", SPLIT)
def test_side_jobs_prefer_the_app_and_can_fall_back(name):
    jobs = yaml.safe_load((FLOWS / f"{name}.yml").read_text(encoding="utf-8"))["jobs"]
    job = next(iter(jobs.values()))
    steps = job["steps"]
    mint = next(i for i, s in enumerate(steps) if s.get("id") == "data_app")
    assert steps[mint]["continue-on-error"] is True and steps[mint]["with"]["repositories"] == "tbt-data"
    bind = steps[mint + 1]
    assert bind["if"] == "steps.data_app.outputs.token != ''"
    for variable in SPLIT[name]:
        assert f"'{variable}=%s" in bind["run"]
        assert "TBT_DATA_GH_TOKEN" in job["env"][variable]
        # A step-level value would silently win over the App token.
        assert not any(variable in s.get("env", {}) for s in steps[mint + 1:])
    assert job["timeout-minutes"] <= 60  # App tokens live one hour
