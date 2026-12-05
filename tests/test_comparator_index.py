"""Comparator indexed serving regression: never allocate all player histories."""
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tbt.services.comparator import build_serving_artifact
from tbt.services.comparator_index import ComparatorIndexError, build_comparator_index, load_pair_artifact
from tbt.services.comparator_runtime import compare_from_artifact
from test_comparator_runtime import _history, _model, NOW


def test_index_preserves_champion_and_pairwise_probabilities(tmp_path):
    history = _history()
    for match in history:
        match.stats.update({"p1_aces": 8, "p2_aces": 5, "p1_double_faults": 2, "p2_double_faults": 1})
    source = build_serving_artifact(_model(), history, now=NOW)
    db = tmp_path / "comparator-serving.sqlite3"
    report = build_comparator_index(source, db)
    assert report["players"] == len(source["players"])
    assert report["bytes"] == db.stat().st_size
    directory = {
        "players": source["players"],
        "generated_at": source["generated_at"],
        "model_version": source["model"]["model_version"],
    }
    actual = load_pair_artifact(db, directory, player1="a", player2="b", tour="atp")
    assert set(actual["feature_state"]["players"]) == {"atp:a", "atp:b"}
    assert actual["model"] == source["model"]
    assert actual["feature_state"]["h2h"]
    for surface in ("hard", "clay"):
        original = compare_from_artifact(source, player1="a", player2="b", tour="atp", surface=surface, now=NOW)
        indexed = compare_from_artifact(actual, player1="a", player2="b", tour="atp", surface=surface, now=NOW)
        assert indexed["player1"]["probability"] == pytest.approx(original["player1"]["probability"], abs=1e-10)
        assert indexed["winner"] == original["winner"]
        assert indexed["api_requests"] == 0
        assert indexed["markets"] == original["markets"]
        assert indexed["markets"]["aces"]["player1"]["samples"] >= 6
    with pytest.raises(ComparatorIndexError, match="player_not_found"):
        load_pair_artifact(db, directory, player1="unknown-id", player2="b", tour="atp")
    with pytest.raises(ComparatorIndexError, match="same_player"):
        load_pair_artifact(db, directory, player1="a", player2="a", tour="atp")
    bad = dict(directory, model_version="different-model")
    with pytest.raises(ComparatorIndexError, match="mismatch"):
        load_pair_artifact(db, bad, player1="a", player2="b", tour="atp")


def test_public_endpoint_does_not_load_full_snapshot():
    app = Path("api/function_app.py").read_text(encoding="utf-8")
    route = app.split("def comparator_compare(req):", 1)[1].split("@app.route(", 1)[0]
    assert "load_pair_artifact(" in route
    assert "_load_comparator_artifact()" not in route
    # The obsolete full-gzip serving path and cache must not return.
    assert "def _load_comparator_artifact(" not in app
    assert "_COMPARATOR_ARTIFACT_CACHE" not in app
    assert 'COMPARATOR = Path(__file__).parent / "data/comparator.json.gz"' not in app
    assert 'COMPARATOR_INDEX = Path(__file__).parent / "data/comparator-serving.sqlite3"' in app



def test_index_rejects_different_ids_with_same_verified_display_name(tmp_path):
    directory = {"players": [
        {"player_id": "id-1", "name": "Cameron Norrie", "tour": "atp"},
        {"player_id": "id-2", "name": "Camerón Norrie", "tour": "atp"},
    ]}
    with pytest.raises(ComparatorIndexError, match="same_player"):
        load_pair_artifact(
            tmp_path / "nonexistent.sqlite3", directory,
            player1="id-1", player2="id-2", tour="atp",
        )

def test_cached_index_is_bound_to_the_source_snapshot(tmp_path):
    from tbt.services.comparator_index import cache_serving_index, verify_serving_index
    source = build_serving_artifact(_model(), _history(), now=NOW)
    path = cache_serving_index(source, tmp_path)
    assert verify_serving_index(source, path)["players"] == len(source["players"])
    path.write_bytes(path.read_bytes() + b"changed")
    with pytest.raises(ComparatorIndexError, match="digest mismatch"):
        verify_serving_index(source, path)


def test_index_round_trips_feature_state_header_and_rejects_old_schema(tmp_path):
    """#2061: flags and quality baselines must survive the index (ATP + WTA)."""
    import sqlite3
    from tbt.services.comparator_index import INDEX_SCHEMA, _encode
    source = build_serving_artifact(_model(), _history(), now=NOW)
    state = source["feature_state"]
    state["independent_serve_return"] = True
    state["independent_direct_rates"] = True
    state["point_weighted_quality"] = True
    state["quality_baselines"] = [
        {"tour": tour, "surface": "hard", "field": field, "won": 610.0, "points": 1000.0}
        for tour in ("atp", "wta") for field in ("serve_quality", "return_quality")
    ]
    db = tmp_path / "idx.sqlite3"
    build_comparator_index(source, db)
    directory = {"players": source["players"], "generated_at": source["generated_at"],
                 "model_version": source["model"]["model_version"]}
    actual = load_pair_artifact(db, directory, player1="a", player2="b", tour="atp")["feature_state"]
    for key, value in state.items():
        if key not in {"players", "h2h", "surface_h2h"}:
            assert actual[key] == value, key
    assert INDEX_SCHEMA == 4
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE metadata SET value=? WHERE key='schema'", (_encode(3),))
    with pytest.raises(ComparatorIndexError, match="unsupported_index_schema"):
        load_pair_artifact(db, directory, player1="a", player2="b", tour="atp")

def test_incompatible_cached_index_is_rejected_before_serving(tmp_path):
    import sqlite3
    from tbt.services.comparator_index import cache_serving_index, file_digest, verify_serving_index
    source = build_serving_artifact(_model(), _history(), now=NOW)
    path = cache_serving_index(source, tmp_path)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE metadata SET key='feature_state_metadata' WHERE key='feature_state_header'")
    source["serving_index"]["sha256"] = file_digest(path)
    with pytest.raises(ComparatorIndexError, match="metadata mismatch"):
        verify_serving_index(source, path)
    with pytest.raises(ComparatorIndexError, match="index_metadata_missing"):
        load_pair_artifact(path, {**source, "model_version": source["model"]["model_version"]}, player1="a", player2="b", tour="atp")
