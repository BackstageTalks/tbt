import json
from datetime import datetime, timezone
from types import SimpleNamespace

import confirm_prediction_publication as confirm
import prepare_prediction_publication as prepare
import prepare_feed as package
from tbt.services.engine import serving_feed
from tbt.services.feed import is_void_only_without_match_result, read_feed


def test_void_chain(tmp_path, monkeypatch):
    clock = datetime.now(timezone.utc)
    void = {"event_id": "void-aces", "scheduled_at": clock.isoformat(),
            "market_publications": [{"market": "aces", "section": "aces",
                                     "issued_at": clock.isoformat(),
                                     "result": {"reason": "stats_unavailable_7d"}}]}
    assert is_void_only_without_match_result(void)
    for other in [None, {"result": {"reason": "settled"}}]:
        assert not is_void_only_without_match_result(
            dict(void, market_publications=void["market_publications"] + [other]))
    feed = serving_feed([void], SimpleNamespace(version="test"), [], {}, [], clock)
    assert feed["results"] == []
    # Simulate an already frozen release from before the producer fix.
    feed["results"].append(void)
    assets = {"ledger.json": json.dumps([void]), "feed.json": json.dumps(feed)}

    class LocalRelease:
        def __init__(self, repo, tag, directory, **kwargs):
            self.repository = repo
            self.directory = directory
            directory.mkdir(parents=True, exist_ok=True)

        def _asset_names(self):
            return set(assets)

        def download(self, **kwargs):
            for name, data in assets.items():
                (self.directory / name).write_text(data)

        def upload_bundle(self, paths, before_upload=None, **kwargs):
            if before_upload:
                before_upload()
            assets.update({p.name: p.read_text() for p in paths if p.suffix == ".json"})

    monkeypatch.setenv("GH_TOKEN", "local-fixture")
    monkeypatch.setattr(package, "ROOT", tmp_path)
    monkeypatch.setattr(package, "ReleaseStore", LocalRelease)
    monkeypatch.setattr(package, "_read_confirmed_telegram_state", lambda repo: {"schema": 1, "attempts": {}})
    monkeypatch.setattr(package, "_attach_player_assets", lambda feed, repo, assets_dir: feed)
    path = tmp_path / "api/data/feed.json"
    package.main()
    assert read_feed(path)["results"] == []
    for module, probe in [(prepare, "_asset_state"), (confirm, "_prediction_asset_state")]:
        monkeypatch.setattr(module, "ROOT", tmp_path)
        monkeypatch.setattr(module, "ReleaseStore", LocalRelease)
        monkeypatch.setattr(module, probe, lambda store: "present")
    monkeypatch.setattr(confirm, "_read_confirmed_telegram_state", lambda *args: {"schema": 1, "attempts": {}})
    def readback(repo, snapshot):
        assert json.loads(assets["daily_offer_snapshot.json"]) == snapshot
    monkeypatch.setattr(confirm, "verify_uploaded_offer_snapshot", readback)
    prepare.main(["--prepared-feed", str(path)])
    confirm.main(["--deployed-feed", str(path), "--require-prepared-evidence"])
    assert json.loads(assets["ledger.json"])[0]["market_publications"] == void["market_publications"]
