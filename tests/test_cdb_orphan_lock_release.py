"""Orphaned-lock release: own run only, and only with a consistent CDB bundle."""
import pytest
import cdb_orphan_lock_release as L

OWNER = "BackstageTalks/tbt/actions/runs/7/attempts/1"


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "x")
    monkeypatch.setenv("GITHUB_REPOSITORY", "BackstageTalks/tbt")
    monkeypatch.setenv("GITHUB_RUN_ID", "7")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")


def _setup(monkeypatch, owner, consistent=(True, "2 files consistent")):
    calls = []

    def api(repo, endpoint, method="GET", data=None, **options):
        calls.append((method, endpoint))
        if method == "DELETE":
            assert options["delete_state"] == {"owner": OWNER, "tag_sha": "abc", "repository": repo}
            assert options["retry_deadline"] > L.time.monotonic() + 3600
        if endpoint.startswith("git/tags/"):
            return {"message": "owner=" + owner}
        return {}
    monkeypatch.setattr(L, "_api", api)
    monkeypatch.setattr(L, "_remote_lock", lambda r, **kw: None if any(m == "DELETE" for m, _ in calls) else {"object": {"sha": "abc"}})
    monkeypatch.setattr(L, "_bundle_consistent", lambda r, **kw: consistent)
    return calls


def test_releases_own_lock_when_bundle_consistent(monkeypatch):
    calls = _setup(monkeypatch, OWNER)
    assert L.release_orphan(L.DEFAULT_REPOSITORY).startswith("released")
    assert ("DELETE", "git/refs/tags/blinq-cdb-global-writer") in calls


def test_never_touches_other_runs_lock(monkeypatch):
    calls = _setup(monkeypatch, "BackstageTalks/tbt/actions/runs/8/attempts/1")
    assert "untouched" in L.release_orphan(L.DEFAULT_REPOSITORY)
    assert not any(m == "DELETE" for m, _ in calls)


def test_keeps_lock_when_bundle_inconsistent(monkeypatch):
    calls = _setup(monkeypatch, OWNER, (False, "digest mismatch history-2026.parquet"))
    with pytest.raises(RuntimeError):
        L.release_orphan(L.DEFAULT_REPOSITORY)
    assert not any(m == "DELETE" for m, _ in calls)


def test_no_lock_is_noop(monkeypatch):
    monkeypatch.setattr(L, "_remote_lock", lambda r, **kw: None)
    assert L.release_orphan(L.DEFAULT_REPOSITORY) == "no lock"


@pytest.mark.parametrize("final", [None, {"object": {"sha": "other"}}])
def test_owner_change_before_delete(monkeypatch, final):
    calls = _setup(monkeypatch, OWNER)
    refs = iter([{"object": {"sha": "abc"}}, final])
    monkeypatch.setattr(L, "_remote_lock", lambda *a, **k: next(refs))
    with pytest.raises(RuntimeError, match="changed"):
        L.release_orphan(L.DEFAULT_REPOSITORY)
    assert not any(m == "DELETE" for m, _ in calls)


def test_no_false_success_or_second_delete(monkeypatch):
    calls = _setup(monkeypatch, OWNER)
    monkeypatch.setattr(L, "_remote_lock", lambda *a, **k: {"object": {"sha": "abc"}})
    with pytest.raises(RuntimeError, match="not confirmed"):
        L.release_orphan(L.DEFAULT_REPOSITORY)
    assert sum(m == "DELETE" for m, _ in calls) == 1


def test_manifest_and_all_asset_digests_required(monkeypatch):
    from types import SimpleNamespace
    data = b'{"files":{"data":{"sha256":"abc","bytes":2}}}'
    meta = dict(id=1, name="_tbt_bundle_manifest.json")
    asset = dict(name="data", size=2)
    monkeypatch.setattr(L, "_api", lambda *a, **k: {"assets": [meta, asset]})
    monkeypatch.setattr(L.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout=data))
    def check():
        return L._bundle_consistent(L.DEFAULT_REPOSITORY, retry_deadline=100)[0]
    assert not check()
    meta["digest"] = "sha256:" + L.hashlib.sha256(data).hexdigest()
    assert not check()
    asset["digest"] = "sha256:abc"
    assert check()


def test_rate_reset_after_twenty_minutes_rechecks_owner(monkeypatch):
    from types import SimpleNamespace
    import cdb_global_writer_lock as lock
    now = [1000]
    monkeypatch.setattr(lock.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(lock.time, "time", lambda: now[0])
    monkeypatch.setattr(lock.time, "sleep", lambda delay: now.__setitem__(0, now[0] + delay))
    replies = iter([
        (200, '{"object":{"sha":"abc"}}'),
        (403, "rate limit exceeded"),
        (200, L.json.dumps({"message": "owner=" + OWNER})),
        (200, '{"object":{"sha":"other"}}'),
    ])
    def fake_run(cmd, **kwargs):
        assert "DELETE" not in cmd
        status, body = next(replies)
        headers = "X-RateLimit-Remaining: 0\nX-RateLimit-Reset: 2200\n" if status == 403 else ""
        return SimpleNamespace(returncode=int(status != 200), stderr="",
                               stdout=f"HTTP/2.0 {status} Status\n{headers}\n{body}")
    monkeypatch.setattr(lock.subprocess, "run", fake_run)
    monkeypatch.setattr(L, "_bundle_consistent", lambda *a, **k: (True, "valid"))
    with pytest.raises(RuntimeError, match="changed"):
        L.release_orphan(L.DEFAULT_REPOSITORY)
    assert now[0] == 2201


def test_manifest_rate_wait_refreshes_release(monkeypatch):
    from types import SimpleNamespace
    data = b'{"files":{"data":{"sha256":"abc","bytes":2}}}'
    downloads = []
    deleted = []
    waits = []
    def api(repo, endpoint, method="GET", **kw):
        if method == "DELETE":
            deleted.append(kw["delete_state"]["tag_sha"])
        if endpoint.startswith("git/tags/"):
            return {"message": "owner=" + OWNER}
        return {"assets": [dict(id=1+len(downloads), name="_tbt_bundle_manifest.json",
                                digest="sha256:" + L.hashlib.sha256(data).hexdigest()),
                           dict(name="data", size=2, digest="sha256:abc")]}
    def run(cmd, **kw):
        downloads.append(cmd[-1].split("/")[-1])
        if len(downloads) == 1:
            return SimpleNamespace(returncode=1, stderr=b"", stdout=(
                b"HTTP/2 403 Forbidden\r\nRetry-After: 80\r\nX-RateLimit-Remaining: 0\r\n\r\n"))
        return SimpleNamespace(returncode=0, stdout=b"HTTP/2 200 OK\r\n\r\n" + data)
    monkeypatch.setattr(L, "_api", api)
    monkeypatch.setattr(L, "_remote_lock", lambda *a, **k: None if deleted else {"object": {"sha": "abc"}})
    monkeypatch.setattr(L.time, "sleep", waits.append)
    monkeypatch.setattr(L.subprocess, "run", run)
    L.release_orphan(L.DEFAULT_REPOSITORY)
    assert (downloads, waits, deleted) == (["1", "2"], [80], ["abc"])


@pytest.mark.parametrize("error", [b"HTTP/2 403 Forbidden\n\npermission denied",
                                   b"HTTP/2 429\nRetry-After: 5000\n\nrate limit exceeded"])
def test_manifest_no_retry_for_permissions_or_excessive_wait(monkeypatch, error):
    from types import SimpleNamespace
    meta = dict(id=1, name="_tbt_bundle_manifest.json")
    monkeypatch.setattr(L, "_api", lambda *a, **k: {"assets": [meta]})
    monkeypatch.setattr(L.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=1, stdout=error, stderr=b""))
    assert not L._bundle_consistent(L.DEFAULT_REPOSITORY, retry_deadline=L.time.monotonic()+3900)[0]
