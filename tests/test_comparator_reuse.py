"""An intraday refresh keeps today's comparator instead of replaying all history again."""
from datetime import datetime, timedelta
import json
from types import SimpleNamespace

import pytest

import frozen_721_shadow_capture as frozen
import pipeline
from tbt.services.comparator import build_serving_artifact
from tbt.services.comparator_index import INDEX_ASSET, cache_serving_index
from test_comparator_runtime import _history, _model, NOW


@pytest.fixture
def published(tmp_path, monkeypatch):
    source = tmp_path / "remote"
    source.mkdir()
    artifact = build_serving_artifact(_model(), _history(), now=NOW)
    cache_serving_index(artifact, source)
    state = {"error": None, "manifest": []}

    class Store:
        def __init__(self, repo, tag, directory):
            assert tag == "tbt-predictions-v1"
            self.directory = directory
            directory.mkdir(parents=True, exist_ok=True)

        def download(self, *, extra_names, required_names, require_bundle_manifest):
            state["manifest"].append(require_bundle_manifest)
            assert set(required_names) == {"comparator.json.gz", INDEX_ASSET}
            if state["error"]:
                raise state["error"]
            (self.directory / INDEX_ASSET).write_bytes((source / INDEX_ASSET).read_bytes())

    monkeypatch.setattr(pipeline, "ReleaseStore", Store)
    cutoff = datetime.fromisoformat(artifact["cutoff_utc"])
    return SimpleNamespace(state=state, cutoff=cutoff, version=artifact["model"]["model_version"], artifact=artifact)


def test_same_day_and_champion_is_reused(tmp_path, published):
    got = pipeline._published_comparator("r", tmp_path / "c", model_version=published.version, cutoff=published.cutoff)
    assert got == {"model": published.artifact["model"], "source": published.artifact["source"], "reused": True}
    assert published.state["manifest"] == [True]


def test_new_day_champion_or_unreadable_release_is_rebuilt(tmp_path, published):
    ask = lambda **k: pipeline._published_comparator("r", tmp_path / "c", **{
        "model_version": published.version, "cutoff": published.cutoff, **k})
    assert ask(cutoff=published.cutoff + timedelta(days=1)) is None
    assert ask(model_version="another") is None
    assert ask(model_version="") is None
    published.state["error"] = RuntimeError("checksum")
    assert ask() is None


def test_reused_comparator_is_neither_uploaded_nor_removed():
    import inspect
    source = inspect.getsource(pipeline._publish_predictions)
    assert 'isinstance(comparator_artifact, dict) and not comparator_artifact.get("reused")' in source
    assert 'remove_names=("comparator.json.gz", "comparator-serving.sqlite3") if not isinstance(comparator_artifact, dict)' in source


def test_foreign_frozen_evidence_stops_before_the_history_replay(tmp_path, monkeypatch):
    class Store:
        def __init__(self, repo, tag, directory):
            self.tag, self.directory = tag, directory
            directory.mkdir(parents=True, exist_ok=True)

        def _asset_names(self):
            return {frozen.LEDGER_ASSET, frozen.REPORT_ASSET}

        def download(self, **kwargs):
            (self.directory / "model.joblib").write_bytes(b"x")
            (self.directory / frozen.LEDGER_ASSET).write_text(json.dumps({"rows": [], "source": {
                "candidate_tag": frozen.FROZEN_721_TAG, "candidate_version": frozen.FROZEN_721_VERSION,
                "candidate_model_sha256": frozen.FROZEN_721_MODEL_SHA256, "production_version": "old"}}))

    monkeypatch.setattr(frozen, "ReleaseStore", Store)
    monkeypatch.setattr(frozen, "sha256", lambda data: SimpleNamespace(hexdigest=lambda: frozen.FROZEN_721_MODEL_SHA256))
    monkeypatch.setattr(frozen, "load_model", lambda path: SimpleNamespace(
        version=frozen.FROZEN_721_VERSION, fitted=True, feature_names=[]))
    monkeypatch.setattr(frozen, "predict", lambda *a, **k: pytest.fail("history was replayed"))
    with pytest.raises(ValueError, match="wrong_production_model_pair"):
        frozen.capture_frozen_721_shadow(
            data_repository="r", cache=tmp_path, champion_model=SimpleNamespace(version="new"),
            production_predictions=[], matches=[], upcoming=[], prediction_now=NOW)
