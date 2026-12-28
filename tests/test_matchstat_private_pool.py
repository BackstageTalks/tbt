import hashlib
import json
import zipfile
from types import SimpleNamespace
import pytest
import matchstat_private_pool as pool

A = "past-atp-1-2026.json"
B = "draws-wta-2-2025.json"
TAG = "blinq-matchstat-raw-20261222-1"


def meta(name, data):
    return dict(name=name, digest="sha256:" + hashlib.sha256(data).hexdigest(),
                id=3, size=len(data))


def test_cache_pinned_by_raw_assets(tmp_path, monkeypatch):
    folder, raw = tmp_path / "pool", tmp_path / "raw"
    folder.mkdir()
    raw.mkdir()
    (folder / A).write_bytes(b"old")
    (raw / A).write_bytes(b"new")
    (raw / B).write_bytes(b"two")
    (raw / "state.json").write_bytes(b"state")
    path = tmp_path / pool.CACHE
    pool.pack(folder, raw, path)
    with zipfile.ZipFile(path) as archive:
        assert set(archive.namelist()) == {A, B}
        assert archive.read(A) == b"new"
    payload = path.read_bytes()
    def download(*args, stdout, **kwargs):
        stdout.write(payload)
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(pool.subprocess, "run", download)
    calls = []
    def gh(*args):
        calls.append(args)
        if args[0] == "api":
            return json.dumps({"resources": {"core": {"remaining": 5000}}})
        assert args[-2:] == ("-p", B)
        (tmp_path / "delta" / B).write_bytes(b"xyz")
    monkeypatch.setattr(pool, "gh", gh)
    files, cache = pool.inventory([dict(tag_name=TAG, assets=[
        meta(A, b"new"), meta(B, b"two"), meta(pool.CACHE, payload)])])
    pool.restore(files, cache, tmp_path / "full")
    assert not calls
    files[B] = (TAG, meta(B, b"xyz"))
    pool.restore(files, cache, tmp_path / "delta")
    assert len(calls) == 2
    assert (tmp_path / "delta" / B).read_bytes() == b"xyz"
    del files[B]
    pool.restore(files, cache, tmp_path / "single")
    assert not (tmp_path / "single" / B).exists()
    def cold(*args):
        if args[0] == "api":
            return '{"resources":{"core":{"remaining":5000}}}'
        assert args[-2:] == ("-p", A)
        (tmp_path / "tampered" / A).write_bytes(b"new")
    monkeypatch.setattr(pool, "gh", cold)
    pool.restore(files, dict(cache, digest="bad"), tmp_path / "tampered")
    assert (tmp_path / "tampered" / A).read_bytes() == b"new"


def test_low_budget_stops_before_file_requests(tmp_path, monkeypatch):
    def gh(*args):
        assert args == ("api", "rate_limit")
        return '{"resources":{"core":{"remaining":1}}}'
    monkeypatch.setattr(pool, "gh", gh)
    with pytest.raises(RuntimeError, match="headroom"):
        pool.restore({A: (TAG, meta(A, b"one"))}, None, tmp_path)


def test_partial_pool_is_not_accepted(tmp_path, monkeypatch):
    monkeypatch.setattr(pool, "gh", lambda *a: '{"resources":{"core":{"remaining":5000}}}')
    with pytest.raises(RuntimeError, match="Incomplete"):
        pool.restore({A: (TAG, meta(A, b"one"))}, None, tmp_path)


def test_untrusted_raw_path():
    with pytest.raises(ValueError):
        pool.inventory([dict(tag_name=TAG, assets=[meta("past-../../bad.json", b"x")])])


def test_full_incident_scale_cache_uses_one_asset_get(tmp_path, monkeypatch):
    folder = tmp_path / "pool"
    folder.mkdir()
    assets = []
    for i in range(1, 2005):
        name = f"past-atp-{i}-2026.json"
        data = json.dumps({"synthetic": i}).encode()
        (folder / name).write_bytes(data)
        assets.append(meta(name, data))
    path = tmp_path / pool.CACHE
    pool.pack(folder, tmp_path / "empty", path)
    payload = path.read_bytes()
    calls = []
    def fetch(args, stdout, **kwargs):
        calls.append(args)
        stdout.write(payload)
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(pool.subprocess, "run", fetch)
    assets.append(meta(pool.CACHE, payload))
    pool.restore(*pool.inventory([dict(tag_name=TAG, assets=assets)]), tmp_path / "out")
    assert len(calls) == 1
    assert len(list((tmp_path / "out").iterdir())) == 2004


def test_concurrent_budget_drain_blocks_next_batch(tmp_path, monkeypatch):
    remaining = iter([5000, 100])
    downloads = []
    def gh(*args):
        if args[0] == "api":
            return json.dumps({"resources": {"core": {"remaining": next(remaining)}}})
        downloads.append(args.count("-p"))
    monkeypatch.setattr(pool, "gh", gh)
    files = {f"past-wta-{i}-2026.json": (TAG, meta(A, b"x")) for i in range(101)}
    with pytest.raises(RuntimeError, match="headroom"):
        pool.restore(files, None, tmp_path)
    assert downloads == [100]


MOCKS = r"""
date(){ echo 20261223; }
jq(){ :; }
python(){ [[ "$PACK" == ok ]] || return 1; echo zip > work/matchstat-pool-v1.zip; }
gh(){ printf '%s\n' "$*" >> calls; [[ "$2" == create ]]; }
"""


@pytest.mark.parametrize("with_pool, pack, code, zipped", [
    (True, "ok", 0, True), (True, "fail", 1, False), (False, "ok", 0, False)])
def test_release_is_created_once_with_every_asset(tmp_path, with_pool, pack, code, zipped):
    # A published release is immutable: a later upload is refused (HTTP 422, 23 Dec 2026).
    import os
    from pathlib import Path
    import subprocess
    import yaml
    text = (Path(__file__).parents[1] / ".github/workflows/matchstat-bulk-collect.yml").read_text()
    steps = [s for job in yaml.safe_load(text)["jobs"].values() for s in job["steps"]]
    script = next(s["run"] for s in steps if s.get("name") == "Store raw + state privately")
    (tmp_path / "work/raw").mkdir(parents=True)
    for name in ("report.json", "state.json", "raw/" + A):
        (tmp_path / "work" / name).write_text("{}")
    if with_pool:
        (tmp_path / "work/pool").mkdir()
    done = subprocess.run(["bash", "-c", MOCKS + script], cwd=tmp_path, capture_output=True, text=True, env=dict(
        os.environ, IN_MODE="collect", PACK=pack, GITHUB_RUN_ID="7", CDB_REPO="private",
        GITHUB_STEP_SUMMARY=str(tmp_path / "summary")))
    calls = (tmp_path / "calls").read_text()
    assert done.returncode == code, done.stderr
    assert calls.count("release create") == 1 and "release upload" not in calls
    assert "work/raw/" + A in calls and ("matchstat-pool-v1.zip" in calls) is zipped


def test_paginated_restore_uses_older_cache_without_replacing_new(tmp_path, monkeypatch):
    payloads = {}
    releases = [dict(id=i, tag_name="other") for i in range(101)]
    for i, data in [(0, {A: b"new"}), (100, {A: b"old", B: b"two"})]:
        path = tmp_path / str(i)
        with zipfile.ZipFile(path, "w") as archive:
            for name, value in data.items():
                archive.writestr(name, value)
        payloads[str(i)] = path.read_bytes()
        cache = dict(meta(pool.CACHE, payloads[str(i)]), id=i)
        releases[i] = dict(id=i, tag_name=TAG + str(i), assets=[
            cache, *(meta(k, v) for k, v in data.items())])

    def api(command, url):
        assert command == "api"
        return json.dumps(releases[:100] if url.endswith("page=1") else releases[100:])

    def download(*args, stdout, **kwargs):
        stdout.write(payloads[args[0][-1].split("/")[-1]])
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(pool, "gh", api)
    monkeypatch.setattr(pool.subprocess, "run", download)
    pool.restore_all(tmp_path / "out")
    assert (tmp_path / "out" / A).read_bytes() == b"new"
    assert (tmp_path / "out" / B).read_bytes() == b"two"


@pytest.mark.parametrize("duplicate", [True, False])
def test_unstable_inventory_stops_before_restore(monkeypatch, tmp_path, duplicate):
    first = [dict(id=i, tag_name="other") for i in range(100)]
    pages = iter([first, first[:1] if duplicate else [], first[1:]])
    monkeypatch.setattr(pool, "gh", lambda *args: json.dumps(next(pages)))
    with pytest.raises(RuntimeError, match="inventory moved"):
        pool.restore_all(tmp_path / "out")
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("reason", ["headroom", "duplicate", "changed_head"])
@pytest.mark.parametrize("collect", [False, True])
def test_cache_only_is_collect_specific(tmp_path, monkeypatch, capsys, reason, collect):
    archive = tmp_path / "cache.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr(A, b"one")
        z.writestr(B, b"old")
    data = archive.read_bytes()
    release = dict(id=1, tag_name=TAG, assets=[
        meta(pool.CACHE, data), meta(A, b"one"), meta(B, b"two")])
    pages = iter([[release, release]] * 2 if reason == "duplicate" else
                 [[release], [] if reason == "changed_head" else [release]])

    def api(command, url):
        assert command == "api"
        if url == "rate_limit":
            assert reason == "headroom"
            return json.dumps({"resources": {"core": {"remaining": 500}}})
        return json.dumps(next(pages))

    def download(args, stdout, **kwargs):
        assert args[:2] == ["gh", "api"]
        stdout.write(data)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(pool, "gh", api)
    monkeypatch.setattr(pool.subprocess, "run", download)
    dest = tmp_path / "out"
    if not collect:
        message = "headroom" if reason == "headroom" else "inventory moved"
        with pytest.raises(RuntimeError, match=message):
            pool.restore_all(dest)
        return
    pool.restore_all(dest, collect=True)
    assert list(dest.iterdir()) == [dest / A]
    assert (dest / A).read_bytes() == b"one"
    assert "missing=1" in capsys.readouterr().out


def test_collect_stops_when_no_file_can_be_verified(tmp_path, monkeypatch):
    release = dict(id=1, tag_name=TAG, assets=[meta(A, b"one")])
    monkeypatch.setattr(pool, "gh", lambda command, url: json.dumps(
        {"resources": {"core": {"remaining": 500}}} if url == "rate_limit" else [release]))
    with pytest.raises(RuntimeError, match="No verified Matchstat pool"):
        pool.restore_all(tmp_path / "out", collect=True)
