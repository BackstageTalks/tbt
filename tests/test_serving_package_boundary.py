import hashlib
import json
from pathlib import Path

import pytest

import prepare_feed
from tbt.services.entitlements import filter_feed_for_access
from tbt.services.feed import MAX_FEED_BYTES, empty_feed, read_feed


@pytest.mark.parametrize("delta", [-1, 0, 1])
def test_enriched_package_boundary(tmp_path, monkeypatch, delta):
    assert MAX_FEED_BYTES == 48 * 1024 * 1024
    source = empty_feed()
    source["generated_at"] = "2026-12-16T08:00:00+00:00"
    source["presentation"] = "Ž"
    source["prime_picks"] = [
        {"event_id": f"fixture-{i}", "winner_id": "a",
         "player1": {"id": "a", "name": "A"}, "player2": {"id": "b", "name": "B"}}
        for i in range(4)
    ]
    def serialize(obj):
        return json.dumps(obj, ensure_ascii=False, allow_nan=False).encode()

    size = MAX_FEED_BYTES + delta
    expected = {**source, "presentation": "Ž" + "x" * (size - len(serialize(source)))}
    data = tmp_path / "api/data"
    data.mkdir(parents=True)
    (data / "feed.json").write_bytes(serialize(empty_feed()))
    for name in ("comparator.json.gz", "comparator-players.json", "comparator-serving.sqlite3",
                 "confirmed_aces_ou.json", "bracket-presentation.json", "point_model_shadow.json"):
        (data / name).write_bytes(name.encode())
    assets = tmp_path / "web/assets"
    for name in ("players", "tournaments"):
        (assets / name).mkdir(parents=True)
        (assets / name / "old.png").write_bytes(b"previous")

    def inventory():
        return {p.relative_to(tmp_path): hashlib.sha256(p.read_bytes()).digest()
                for root in (data, assets) for p in root.rglob("*") if p.is_file()}

    class LocalRelease:
        def __init__(self, repo, tag, directory):
            self.directory = directory

        def _asset_names(self):
            return {"feed.json", "ledger.json", "_tbt_bundle_manifest.json"}

        def download(self, **kwargs):
            self.directory.mkdir(parents=True)
            (self.directory / "feed.json").write_bytes(serialize(source))
            (self.directory / "ledger.json").write_text("[]")

    def enrich(payload, repo, destination=None):
        for name in ("players", "tournaments"):
            target = (destination or assets) / name
            target.mkdir(parents=True, exist_ok=True)
            (target / "new.png").write_bytes(b"candidate")
        return {**payload, "presentation": expected["presentation"]}

    monkeypatch.setenv("GH_TOKEN", "offline-fixture")
    monkeypatch.setattr(prepare_feed, "ROOT", tmp_path)
    monkeypatch.setattr(prepare_feed, "ReleaseStore", LocalRelease)
    monkeypatch.setattr(prepare_feed, "_attach_player_assets", enrich)
    monkeypatch.setattr(prepare_feed, "_read_confirmed_telegram_state", lambda _: {"schema": 1, "attempts": {}})
    monkeypatch.setattr("tbt.services.propline_movement.attach_propline_movement", lambda p, *_: p)
    before = inventory()
    if delta > 0:
        with pytest.raises(ValueError, match="48 MB cap"):
            prepare_feed.main()
        assert inventory() == before
    else:
        prepare_feed.main()
        path = data / "feed.json"
        assert path.stat().st_size == size
        actual = read_feed(path)
        assert actual == expected
        visible = {}
        for tier in ("rookie", "pro", "elite", "legend", "goat"):
            access = {"plan": tier, "status": "active"}
            view, manifest = filter_feed_for_access(actual, access)
            assert (view, manifest) == filter_feed_for_access(expected, access)
            visible[tier] = len(view["prime_picks"])
        assert 0 < visible["rookie"] < visible["goat"] == len(source["prime_picks"])
        assert (assets / "players/new.png").is_file()


def test_package_install_restores_previous_files_after_move_error(tmp_path, monkeypatch):
    stage = tmp_path / "staging"
    root = tmp_path / "package"
    for directory in (stage, root):
        data = directory / "api/data"
        data.mkdir(parents=True)
        for name in ("feed.json", "bracket-presentation.json"):
            (data / name).write_bytes(directory.name.encode())
    (root / "api/data/comparator.json.gz").write_bytes(b"obsolete")
    replace = Path.replace

    def fail_last_move(path, target):
        if path == stage / "api/data/feed.json":
            raise OSError("fixture install failure")
        return replace(path, target)

    monkeypatch.setattr(Path, "replace", fail_last_move)
    with pytest.raises(OSError, match="fixture install failure"):
        prepare_feed._install_package(stage, root)
    assert not (root / ".serving-package-recovery").exists()
    assert {p.name: p.read_bytes() for p in (root / "api/data").iterdir()} == {
        "feed.json": b"package", "bracket-presentation.json": b"package",
        "comparator.json.gz": b"obsolete",
    }


def test_prepare_retains_private_backups_and_blocks_retry_if_restore_fails(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(prepare_feed, "ROOT", tmp_path)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    data = tmp_path / "api/data"
    data.mkdir(parents=True)
    originals = {name: ("fixture-original-" + name).encode() for name in
                 ("feed.json", "bracket-presentation.json", "comparator.json.gz")}
    for name, content in originals.items():
        (data / name).write_bytes(content)
    recovery = tmp_path / ".serving-package-recovery"
    replace = Path.replace

    def fail_install_and_restore(path, target):
        if target == data / "feed.json":
            raise OSError("synthetic rename failure")
        return replace(path, target)

    monkeypatch.setattr(Path, "replace", fail_install_and_restore)
    with pytest.raises(RuntimeError, match="rollback incomplete"):
        prepare_feed.main()
    assert recovery.stat().st_mode & 0o777 == 0o700
    for name, content in originals.items():
        assert (recovery / "api/data" / name).read_bytes() == content
    monkeypatch.setattr(Path, "replace", replace)
    with pytest.raises(RuntimeError, match="installation blocked"):
        prepare_feed.main()
    assert not (data / "feed.json").exists()
    for name, content in originals.items():
        assert (recovery / "api/data" / name).read_bytes() == content
    captured = capsys.readouterr()
    assert "fixture-original-" not in captured.out + captured.err
