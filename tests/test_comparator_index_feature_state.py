from tbt.models.feature_builder import FeatureBuilder
from tbt.schemas import MatchRecord
from tbt.services.comparator import build_serving_artifact
from tbt.services.comparator_index import build_comparator_index, load_pair_artifact
from test_comparator_runtime import _model, _history, NOW


def test_index_retains_global_point_weighting_inputs(tmp_path):
    artifact = build_serving_artifact(_model(), _history(), now=NOW)
    state = artifact["feature_state"]
    state.update(independent_direct_rates=True, independent_serve_return=True, point_weighted_quality=True,
                 quality_baselines=[{"tour":"atp", "surface":"all", "field":"serve_quality",
                                     "won":6200, "points":10000}])
    for key, rate in [("atp:a", .85), ("atp:b", .45)]:
        for observation in state["players"][key]["recent"]:
            observation.update(serve_quality=rate, serve_points_total=45)
    match = MatchRecord(match_id="fixture", tour="atp", scheduled_at=NOW, surface="hard",
                        player1_id="a", player2_id="b", player1_name="Alpha", player2_name="Beta")
    expected = FeatureBuilder.from_state(state).snapshot(match)
    fallback = FeatureBuilder.from_state({**state, "point_weighted_quality":False}).snapshot(match)
    assert expected["serve_quality_diff"] != fallback["serve_quality_diff"]

    path = tmp_path / "cache.sqlite3"
    build_comparator_index(artifact, path)
    directory = dict(players=artifact["players"], generated_at=artifact["generated_at"],
                     model_version=artifact["model"]["model_version"])
    pair = load_pair_artifact(path, directory, player1="a", player2="b", tour="atp")
    restored = pair["feature_state"]
    assert set(restored["players"]) == {"atp:a", "atp:b"}
    for key in ("independent_direct_rates","independent_serve_return","point_weighted_quality","quality_baselines"):
        assert restored[key] == state[key]
    assert FeatureBuilder.from_state(restored).snapshot(match) == expected
