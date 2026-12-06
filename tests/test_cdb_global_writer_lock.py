"""No-network proofs for atomic cross-repository canonical CDB lock."""
import json

import pytest

from scripts import cdb_global_writer_lock as lock


def configure(monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "BackstageTalks/tbt")
    monkeypatch.setenv("GITHUB_RUN_ID", "123456789")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    state = {"ref": None, "tag": None, "creates": 0}

    def fake_api(repo, endpoint, *, method="GET", data=None, **kwargs):
        assert repo == lock.DEFAULT_REPOSITORY
        if endpoint == "git/ref/heads/main":
            return {"object": {"sha": "a" * 40}}
        if endpoint == "git/tags" and method == "POST":
            state["tag"] = {"sha": "b" * 40, "message": data["message"]}
            return state["tag"]
        if endpoint == "git/refs" and method == "POST":
            state["creates"] += 1
            if state["ref"] is not None:
                raise RuntimeError("HTTP 422 Reference already exists")
            state["ref"] = data["sha"]
            return {"object": {"sha": state["ref"]}}
        if endpoint == lock.LOCK_GET:
            return {"object": {"sha": state["ref"]}} if state["ref"] else None
        if endpoint == "git/tags/" + "b" * 40:
            return state["tag"]
        if endpoint == "git/refs/tags/blinq-cdb-global-writer" and method == "DELETE":
            state["ref"] = None
            return {}
        raise AssertionError((method, endpoint))

    monkeypatch.setattr(lock, "_api", fake_api)
    return state


def test_only_owner_can_publish_and_release(monkeypatch, tmp_path):
    state = configure(monkeypatch)
    path = tmp_path / "lock.json"
    lock.acquire(lock.DEFAULT_REPOSITORY, path, wait_seconds=0)
    assert state["creates"] == 1
    assert lock.verify(lock.DEFAULT_REPOSITORY, path)["tag_sha"] == "b" * 40
    assert json.loads(path.read_text())["owner"].endswith("/123456789/attempts/1")
    monkeypatch.setenv("GITHUB_RUN_ID", "987")
    with pytest.raises(RuntimeError, match="different repository/run"):
        lock.verify(lock.DEFAULT_REPOSITORY, path)
    with pytest.raises(RuntimeError, match="different repository/run"):
        lock.release(lock.DEFAULT_REPOSITORY, path)
    assert state["ref"] is not None
    monkeypatch.setenv("GITHUB_RUN_ID", "123456789")
    lock.release(lock.DEFAULT_REPOSITORY, path)
    assert state["ref"] is None and not path.exists()


def test_busy_global_writer_must_not_be_stolen(monkeypatch, tmp_path):
    state = configure(monkeypatch)
    state["ref"] = "c" * 40
    with pytest.raises(RuntimeError, match="global writer busy"):
        lock.acquire(lock.DEFAULT_REPOSITORY, tmp_path / "lock.json", wait_seconds=0)
    assert state["ref"] == "c" * 40
    assert not (tmp_path / "lock.json").exists()


def test_remote_owner_sha_swap_fails_closed(monkeypatch, tmp_path):
    state = configure(monkeypatch)
    path = tmp_path / "lock.json"
    lock.acquire(lock.DEFAULT_REPOSITORY, path, wait_seconds=0)
    state["ref"] = "c" * 40
    with pytest.raises(RuntimeError, match="different writer"):
        lock.verify(lock.DEFAULT_REPOSITORY, path)
    with pytest.raises(RuntimeError, match="different writer"):
        lock.release(lock.DEFAULT_REPOSITORY, path)
    assert state["ref"] == "c" * 40


def test_release_if_held_noop(monkeypatch, tmp_path):
    configure(monkeypatch)
    lock.release(lock.DEFAULT_REPOSITORY, tmp_path / "missing.json", if_held=True)
    with pytest.raises(RuntimeError, match="not acquired"):
        lock.verify(lock.DEFAULT_REPOSITORY, tmp_path / "missing.json")


def test_freshly_created_ref_can_become_visible_after_bounded_readback(monkeypatch, tmp_path):
    state = configure(monkeypatch)
    upstream_api = lock._api
    ref_reads = []
    sleeps = []

    def eventually_visible(repo, endpoint, *, method="GET", data=None, **kwargs):
        if endpoint == lock.LOCK_GET and method == "GET":
            ref_reads.append(1)
            if len(ref_reads) <= 2:
                return None  # temporary GitHub 404 just after atomic create
        return upstream_api(repo, endpoint, method=method, data=data, **kwargs)

    monkeypatch.setattr(lock, "_api", eventually_visible)
    monkeypatch.setattr(lock.time, "sleep", lambda seconds: sleeps.append(seconds))
    path = tmp_path / "lock.json"
    own = lock.acquire(lock.DEFAULT_REPOSITORY, path, wait_seconds=0)
    assert len(ref_reads) == 3
    assert sleeps == [1, 1]
    assert state["creates"] == 1  # no second writer/lock acquisition
    assert own["tag_sha"] == "b" * 40
    assert lock.verify(lock.DEFAULT_REPOSITORY, path) == own
    lock.release(lock.DEFAULT_REPOSITORY, path)
    assert state["ref"] is None


def test_initial_foreign_lock_sha_fails_without_retry_or_release(monkeypatch, tmp_path):
    state = configure(monkeypatch)
    upstream_api = lock._api
    sleeps = []

    def foreign_ref(repo, endpoint, *, method="GET", data=None, **kwargs):
        if endpoint == lock.LOCK_GET and method == "GET":
            return {"object": {"sha": "c" * 40}}
        return upstream_api(repo, endpoint, method=method, data=data, **kwargs)

    monkeypatch.setattr(lock, "_api", foreign_ref)
    monkeypatch.setattr(lock.time, "sleep", lambda seconds: sleeps.append(seconds))
    path = tmp_path / "lock.json"
    with pytest.raises(RuntimeError, match="different writer"):
        lock.acquire(lock.DEFAULT_REPOSITORY, path, wait_seconds=0)
    assert sleeps == []
    assert state["creates"] == 1
    assert state["ref"] == "b" * 40  # cleanup requires proof of ownership
    assert path.is_file()  # never discard evidence after uncertain ownership


def test_missing_new_lock_ref_fails_closed_after_bounded_reads(monkeypatch, tmp_path):
    state = configure(monkeypatch)
    upstream_api = lock._api
    sleeps = []
    reads = []

    def invisible_ref(repo, endpoint, *, method="GET", data=None, **kwargs):
        if endpoint == lock.LOCK_GET and method == "GET":
            reads.append(1)
            return None
        return upstream_api(repo, endpoint, method=method, data=data, **kwargs)

    monkeypatch.setattr(lock, "_api", invisible_ref)
    monkeypatch.setattr(lock.time, "sleep", lambda seconds: sleeps.append(seconds))
    path = tmp_path / "lock.json"
    with pytest.raises(lock.LockRefNotVisible, match="not visible"):
        lock.acquire(lock.DEFAULT_REPOSITORY, path, wait_seconds=0)
    assert len(reads) == 4
    assert sleeps == [1, 1, 1]
    assert state["creates"] == 1
    assert path.is_file()  # retain local evidence; do not unlock blindly


# Exercise real _api/_run_gh (fake CLI, fake clock; no network).
import subprocess
from scripts import release_store


def _fake_clock(monkeypatch):
    clock = {"t": 1000, "sleeps": []}
    def sleep(delay):
        clock["sleeps"].append(delay)
        clock["t"] += delay
    monkeypatch.setattr(lock.time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(lock.time, "time", lambda: clock["t"])
    monkeypatch.setattr(lock.time, "sleep", sleep)
    return clock


def _response(command, status, value=None, headers=None, error=""):
    output = f"HTTP/2 {status}\r\n" + "".join(
        f"{k}: {v}\r\n" for k, v in (headers or {}).items()
    ) + "Content-Type: application/json\r\n\r\n"
    if value is not None:
        output += json.dumps(value)
    return subprocess.CompletedProcess(command, int(status >= 400), output, error)


def _fake_cli(monkeypatch, *, relocate=False):
    monkeypatch.setenv("GH_TOKEN", "offline")
    monkeypatch.setenv("GITHUB_REPOSITORY", "BackstageTalks/tbt")
    monkeypatch.setenv("GITHUB_RUN_ID", "777")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    clock = _fake_clock(monkeypatch)
    db = {"ref": None, "tag": None, "calls": [], "failures": {},
          "deleted": 0}
    def run(command, **kwargs):
        method = command[command.index("--method") + 1]
        endpoint = command[command.index("--method") + 2].split("/repos/", 1)[-1]
        endpoint = endpoint.removeprefix("repos/BackstageTalks/tbt-data/")
        key = (method, endpoint)
        db["calls"].append(key)
        if db["failures"].get(key, 0):
            db["failures"][key] -= 1
            if relocate and method == "DELETE":
                db["ref"] = "c" * 40
            return _response(command, 403, {"message": "API rate limit exceeded"},
                             {"Retry-After": "7"}, "gh: API rate limit exceeded (HTTP 403)")
        if key == ("GET", "git/ref/heads/main"):
            return _response(command, 200, {"object": {"sha": "a" * 40}})
        if key == ("POST", "git/tags"):
            db["tag"] = json.loads(kwargs["input"])["message"]
            return _response(command, 201, {"sha": "b" * 40})
        if key == ("POST", "git/refs"):
            db["ref"] = json.loads(kwargs["input"])["sha"]
            return _response(command, 201, {})
        if key == ("GET", lock.LOCK_GET):
            if db["ref"] is None:
                return _response(command, 404, {}, error="gh: Not Found (HTTP 404)")
            return _response(command, 200, {"object": {"sha": db["ref"]}})
        if key == ("GET", "git/tags/" + "b" * 40):
            return _response(command, 200, {"message": db["tag"]})
        if key == ("DELETE", "git/refs/tags/blinq-cdb-global-writer"):
            db["deleted"] += 1
            db["ref"] = None
            return _response(command, 204)
        raise AssertionError(key)
    monkeypatch.setattr(lock.subprocess, "run", run)
    return clock, db


def test_rate_limit_acquire_verify_release_and_repeat_noop(monkeypatch, tmp_path):
    clock, db = _fake_cli(monkeypatch)
    path = tmp_path / "lock.json"
    db["failures"][("POST", "git/refs")] = 1
    lock.acquire(lock.DEFAULT_REPOSITORY, path, wait_seconds=0)
    db["failures"][("GET", lock.LOCK_GET)] = 1
    lock.verify(lock.DEFAULT_REPOSITORY, path)
    delete = ("DELETE", "git/refs/tags/blinq-cdb-global-writer")
    db["failures"][delete] = 1
    lock.release(lock.DEFAULT_REPOSITORY, path)
    first, second = [i for i, call in enumerate(db["calls"]) if call == delete]
    between = db["calls"][first + 1:second]
    assert ("GET", lock.LOCK_GET) in between
    assert ("GET", "git/tags/" + "b" * 40) in between
    assert clock["sleeps"] == [7, 7, 7]
    assert db["deleted"] == 1 and not path.exists()
    calls = len(db["calls"])
    lock.release(lock.DEFAULT_REPOSITORY, path, if_held=True)
    assert len(db["calls"]) == calls


def test_rate_limit_delete_rechecks_owner_after_wait(monkeypatch, tmp_path):
    clock, db = _fake_cli(monkeypatch, relocate=True)
    path = tmp_path / "lock.json"
    lock.acquire(lock.DEFAULT_REPOSITORY, path, wait_seconds=0)
    db["failures"][("DELETE", "git/refs/tags/blinq-cdb-global-writer")] = 1
    with pytest.raises(RuntimeError, match="different writer"):
        lock.release(lock.DEFAULT_REPOSITORY, path)
    assert db["deleted"] == 0 and db["ref"] == "c" * 40 and path.exists()
    assert clock["sleeps"] == [7]


@pytest.mark.parametrize("status,error", [(404, "Not Found"), (403, "Resource not accessible"),
                                           (401, "Bad credentials"), (429, "Too Many Requests")])
def test_non_rate_errors_are_not_retried(monkeypatch, status, error):
    monkeypatch.setenv("GH_TOKEN", "offline")
    clock = _fake_clock(monkeypatch)
    def run(command, **kwargs):
        return _response(command, status, {}, error=f"gh: {error} (HTTP {status})")
    monkeypatch.setattr(lock.subprocess, "run", run)
    with pytest.raises(RuntimeError):
        lock._api(lock.DEFAULT_REPOSITORY, lock.LOCK_GET)
    assert release_store._run_gh(["api", "rate_limit"]).returncode
    assert clock["sleeps"] == []


def test_rate_limit_reset_fallback_and_bound(monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "offline")
    clock = _fake_clock(monkeypatch)
    assert lock._rate_limit_delay(403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1010"}, "") == 11
    assert lock._rate_limit_delay(403, {}, "API rate limit exceeded") == 60
    def run(command, **kwargs):
        return _response(command, 429, {}, {"Retry-After": "601"}, "gh: rate limit (HTTP 429)")
    monkeypatch.setattr(lock.subprocess, "run", run)
    with pytest.raises(lock.GitHubRateLimitError, match="budget exhausted"):
        lock._api(lock.DEFAULT_REPOSITORY, lock.LOCK_GET)
    assert release_store._run_gh(["api", "rate_limit"]).returncode
    assert clock["sleeps"] == []


def test_release_store_rate_retry_preserves_json(monkeypatch):
    clock = _fake_clock(monkeypatch)
    calls = []
    def run(command, **kwargs):
        calls.append(command)
        if len(calls) == 1:
            return _response(command, 403, {}, {"Retry-After": "9"}, "gh: API rate limit exceeded (HTTP 403)")
        return _response(command, 200, {"ok": True})
    monkeypatch.setattr(release_store.subprocess, "run", run)
    assert json.loads(release_store.gh("api", "repos/example/data")) == {"ok": True}
    assert clock["sleeps"] == [9]
    assert "--include" in calls[0]
