import hashlib
import json

from scripts.release_store import ReleaseStore


def test_pinned_download_uses_original_asset_ids(tmp_path, monkeypatch):
    store = object.__new__(ReleaseStore)
    store.directory = tmp_path
    original = b"original"
    manifest = json.dumps({"files": {"feed.json": {"sha256": hashlib.sha256(original).hexdigest()}}}).encode()
    inventory = {store.BUNDLE_MANIFEST: {"id": 1}, "feed.json": {"id": 2}}
    monkeypatch.setattr(store, "_release_asset_inventory", lambda: dict(inventory))

    def download(name, asset):
        inventory["feed.json"] = {"id": 3}
        data = {1: manifest, 2: original, 3: b"replacement"}[asset["id"]]
        (tmp_path / name).write_bytes(data)

    monkeypatch.setattr(store, "_download_asset_id", download)
    store.download(required_names=("feed.json",), require_bundle_manifest=True, pin_asset_ids=True)
    assert (tmp_path / "feed.json").read_bytes() == original


def test_manifest_can_pin_renamed_rollback_bytes(tmp_path, monkeypatch):
    store = object.__new__(ReleaseStore)
    store.directory = tmp_path
    digest = hashlib.sha256(b"old").hexdigest()
    manifest = json.dumps({"files": {"feed.json": {"sha256": digest}}}).encode()
    assets = {store.BUNDLE_MANIFEST: {"id": 1}, "feed.json": {"id": 3},
              "blinq-rollback-txn-feed.json": {"id": 2, "digest": "sha256:" + digest}}
    monkeypatch.setattr(store, "_release_asset_inventory", lambda: assets)
    monkeypatch.setattr(store, "_download_asset_id", lambda name, asset:
                        (tmp_path / name).write_bytes({1: manifest, 2: b"old", 3: b"new"}[asset["id"]]))
    store.download(required_names=("feed.json",), require_bundle_manifest=True, pin_asset_ids=True)
    assert (tmp_path / "feed.json").read_bytes() == b"old"
