import json
from datetime import datetime, timezone
from types import SimpleNamespace

import confirm_prediction_publication as confirm
import prepare_prediction_publication as prepare
import prepare_feed as package
from tbt.services.engine import serving_feed
from tbt.services.feed import read_feed
from tbt.services.engine import predict
from pipeline import _publish_predictions
from dataclasses import replace
from datetime import timedelta
import numpy as np
import pytest


def test_dry_morning(tmp_path, monkeypatch, match_factory):
    clock = datetime.now(timezone.utc)
    void = {"event_id": "void-aces", "scheduled_at": clock.isoformat(),
            "market_publications": [{"market": "aces", "section": "aces",
                                     "issued_at": clock.isoformat(),
                                     "result": {"reason": "stats_unavailable_7d"}}]}
    model = SimpleNamespace(version="smoke", predict_proba=lambda frame: np.full(len(frame), .7))
    fixture = replace(match_factory("offer", "A", "B", None), scheduled_at=clock + timedelta(days=1))
    predictions = predict(model, [], [fixture], clock)
    assets = {}

    class LocalRelease:
        def __init__(self, repo, tag, directory):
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
    monkeypatch.setattr(package, "_attach_player_assets", lambda feed, repo: feed)
    path = tmp_path / "api/data/feed.json"
    store = LocalRelease("local", "fixture", tmp_path / "morning")
    _publish_predictions(store, [void], predictions, [], model, {}, [fixture], morning_refresh=True)
    feed = json.loads(assets["feed.json"])
    assert feed["results"] == [] and len(feed["upcoming"]) == 1
    feed["results"].append(void)
    assets["feed.json"] = json.dumps(feed)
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
    original = path.read_bytes()
    changed = json.loads(original)
    changed["upcoming"][0]["confidence"] = .99
    path.write_text(json.dumps(changed))
    with pytest.raises(RuntimeError, match="differs from private candidate"):
        prepare.main(["--prepared-feed", str(path)])
    path.write_bytes(original)
    prepare.main(["--prepared-feed", str(path)])
    confirm.main(["--deployed-feed", str(path), "--require-prepared-evidence"])
    assert any(row.get("issued_at") for row in json.loads(assets["ledger.json"]))
