from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from tbt.models.ensemble import TennisEnsemble
from tbt.schemas import MatchRecord
from tbt.services.comparator import build_serving_artifact, compare
from tbt.services.comparator_runtime import compare_from_artifact, search_players


NOW = datetime(2026, 10, 7, 12, 0, tzinfo=timezone.utc)
FEATURES = [
    "elo_diff", "surface_elo_diff", "elo_probability",
    "recent_form_diff", "rank_known_both", "data_depth",
]


def _train_frame(count, offset):
    rng = np.random.default_rng(9000 + offset)
    origin = datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(days=offset)
    rows = []
    for idx in range(count):
        elo = float(rng.normal(0, 0.55))
        surface = float(rng.normal(elo * .7, .35))
        recent = float(rng.normal(0, .15))
        elo_probability = 1.0 / (1.0 + np.exp(-(elo * 1.7)))
        latent = elo * 1.1 + surface * .8 + recent * 1.6
        p = 1.0 / (1.0 + np.exp(-latent))
        rows.append({
            "match_id": f"train-{offset}-{idx}",
            "scheduled_at": origin + timedelta(days=idx),
            "target": int(rng.random() < p),
            "elo_diff": elo,
            "surface_elo_diff": surface,
            "elo_probability": elo_probability,
            "recent_form_diff": recent,
            "rank_known_both": 0.0,
            "data_depth": float(rng.uniform(.2, 1.0)),
        })
    return pd.DataFrame(rows)


def _history():
    rows = []
    players = [
        ("a", "Alpha One"),
        ("b", "Beta Two"),
        ("x", "Other X"),
        ("y", "Other Y"),
    ]
    for day in range(1, 45):
        if day % 2:
            p1, p2, winner = players[0], players[2], "a"
        else:
            p1, p2, winner = players[1], players[3], "y"
        rows.append(MatchRecord(
            match_id=f"hist-{day}",
            tour="atp",
            scheduled_at=NOW - timedelta(days=day),
            player1_id=p1[0], player1_name=p1[1],
            player2_id=p2[0], player2_name=p2[1],
            surface="hard" if day % 3 else "clay",
            winner_id=winner, status="completed", best_of=3,
            stats={
                "p1_service_points_won": .64,
                "p2_service_points_won": .57,
                "p1_return_points_won": .42,
                "p2_return_points_won": .38,
                "p1_sets_won": 2.0 if winner == p1[0] else 0.0,
                "p2_sets_won": 2.0 if winner == p2[0] else 0.0,
            },
        ))
    rows.append(MatchRecord(
        match_id="hist-h2h",
        tour="atp",
        scheduled_at=NOW - timedelta(days=50),
        player1_id="a", player1_name="Alpha One",
        player2_id="b", player2_name="Beta Two",
        surface="hard", winner_id="a", status="completed", best_of=3,
        stats={"p1_sets_won": 2.0, "p2_sets_won": 0.0},
    ))
    return rows


def _model():
    model = TennisEnsemble(feature_names=FEATURES)
    model.fit(_train_frame(320, 0), _train_frame(140, 400))
    return model


def test_runtime_artifact_matches_offline_comparator_probability():
    model = _model()
    history = _history()
    offline = compare(
        model, history, player1="Alpha One", player2="Beta Two",
        tour="atp", surface="hard", now=NOW,
    )
    artifact = build_serving_artifact(model, history, now=NOW)
    runtime = compare_from_artifact(
        artifact, player1="a", player2="b",
        tour="atp", surface="hard", now=NOW,
    )
    assert runtime["api_requests"] == 0
    assert runtime["canonical_read_only"] is True
    assert runtime["model_version"] == model.version
    assert abs(runtime["player1"]["probability"] - offline["player1"]["probability"]) < 1e-6
    assert runtime["winner"]["player_id"] == offline["winner"]["player_id"]


def test_runtime_player_search_returns_canonical_id():
    artifact = build_serving_artifact(_model(), _history(), now=NOW)
    rows = search_players(artifact, "Alpha", tour="atp")
    assert rows
    assert rows[0]["player_id"] == "a"
    assert rows[0]["name"] == "Alpha One"


def test_public_runtime_modules_do_not_require_training_stack():
    for path in (
        "api/tbt/services/comparator_runtime.py",
        "api/tbt/models/portable_model.py",
    ):
        source = Path(path).read_text(encoding="utf-8").lower()
        assert "import pandas" not in source
        assert "import numpy" not in source
        assert "sklearn" not in source
        assert "joblib" not in source

def test_runtime_analytics_use_only_pre_cutoff_history_and_keep_winner_unchanged():
    history = _history()
    model = _model()
    baseline = build_serving_artifact(model, history, now=NOW)
    # Same-day match is not known before the UTC-day batch cutoff.
    future = MatchRecord(
        match_id="same-day-leakage-guard", tour="atp",
        scheduled_at=NOW - timedelta(hours=1),
        player1_id="a", player1_name="Alpha One",
        player2_id="b", player2_name="Beta Two",
        surface="hard", winner_id="b", status="completed", best_of=3,
    )
    guarded = build_serving_artifact(model, history + [future], now=NOW)
    original = compare_from_artifact(baseline, player1="a", player2="b",
        tour="atp", surface="hard", now=NOW)
    result = compare_from_artifact(guarded, player1="a", player2="b",
        tour="atp", surface="hard", now=NOW)
    assert result["player1"]["probability"] == original["player1"]["probability"]
    assert result["winner"] == original["winner"]
    assert result["api_requests"] == 0
    assert result["h2h"]["overall"] == {"player1_wins": 1, "player2_wins": 0, "matches": 1}
    assert result["h2h"]["surface"] == {"player1_wins": 1, "player2_wins": 0, "matches": 1}
    assert result["evidence"]["model_unchanged"] is True
    assert result["evidence"]["no_odds_or_external_live_data"] is True
    for side in ("player1", "player2"):
        stats = result[side]["stats"]
        assert stats["recent_5"]["matches"] <= 5
        assert stats["recent_10"]["matches"] <= 10
        assert stats["surface_recent_10"]["matches"] <= 10
        assert len(stats["recent_results"]) == stats["recent_10"]["matches"]
        assert all(x["result"] in ("W", "L") for x in stats["recent_results"])
        surface_trend = stats["surface_recent_results"]
        assert len(surface_trend) == stats["surface_recent_20"]["matches"]
        assert 0 < len(surface_trend) <= 20
        assert all(row["result"] in ("W", "L") for row in surface_trend)
        dates = [datetime.fromisoformat(row["played_at"]) for row in surface_trend]
        assert dates == sorted(dates)
        assert all(dt < NOW.replace(hour=0, minute=0, second=0, microsecond=0)
                   for dt in dates)
        assert all("played_at" in row for row in surface_trend)
        assert stats["days_since_last_match"] is not None
        assert stats["days_since_last_match"] >= 1
        assert set(stats["surface_quality_samples"]) == {"serve", "return"}
    assert result["quality"]["player1_matches"] == original["quality"]["player1_matches"]


def test_runtime_h2h_orientation_on_reverse_order():
    artifact = build_serving_artifact(_model(), _history(), now=NOW)
    reversed_match = compare_from_artifact(artifact, player1="b", player2="a",
        tour="atp", surface="hard", now=NOW)
    assert reversed_match["h2h"]["overall"] == {
        "player1_wins": 0, "player2_wins": 1, "matches": 1,
    }
    clay = compare_from_artifact(artifact, player1="a", player2="b",
        tour="atp", surface="clay", now=NOW)
    assert clay["h2h"]["surface"]["matches"] == 0
    assert clay["h2h"]["overall"]["matches"] == 1



def test_surface_special_rate_ignores_corrupt_historical_values():
    """Untrusted historical rich stats cannot pollute displayed percentages."""
    artifact = build_serving_artifact(_model(), _history(), now=NOW)
    history = artifact["feature_state"]["players"]["atp:a"]["recent"]
    hard = [row for row in history if row["surface"] == "hard"]
    assert len(hard) >= 4
    for row, value in zip(hard, [0.75, 1.3, -0.4, 0.65]):
        row["break_point_serve"] = value
    result = compare_from_artifact(
        artifact, player1="a", player2="b", tour="atp",
        surface="hard", now=NOW,
    )
    special = result["player1"]["stats"]["surface_special_rates"]["break_point_save"]
    assert special["mean"] == 0.7
    assert special["matches"] == 2
    assert result["winner"]["player_id"] in {"a", "b"}
    assert result["api_requests"] == 0



def test_runtime_rejects_same_name_with_two_distinct_canonical_ids():
    from tbt.services.comparator_runtime import RuntimeComparatorError

    artifact = build_serving_artifact(_model(), _history(), now=NOW)
    canonical = next(p for p in artifact["players"] if p["player_id"] == "a")
    artifact["players"].append({**canonical, "player_id": "second-id", "name": "Alpha Óne"})
    try:
        compare_from_artifact(
            artifact, player1="a", player2="second-id",
            tour="atp", surface="hard", now=NOW,
        )
    except RuntimeComparatorError as exc:
        assert "players must be different" in str(exc)
    else:
        raise AssertionError("same normalized name cannot be compared as two distinct players")


def test_card_workload_has_strict_cutoff_and_does_not_invent_missing_sets():
    artifact = build_serving_artifact(_model(), _history(), now=NOW)
    state = artifact["feature_state"]["players"]["atp:a"]
    for row in state["recent"]:
        row["sets_played"] = 2.0
    state["recent"][-1]["sets_played"] = None
    answer = compare_from_artifact(artifact, player1="a", player2="b", tour="atp", surface="hard", now=NOW)
    first = answer["player1"]["stats"]
    assert first["days_since_last_match"] == 1
    assert first["fatigue_7d"] == {"matches": 4, "sets": None}
    assert first["fatigue_14d"] == {"matches": 7, "sets": None}
    assert answer["match_context"]["setting"] is None


def test_proven_clay_hall_reaches_the_model_snapshot(monkeypatch):
    from tbt.services import comparator_runtime as runtime

    artifact, seen = build_serving_artifact(_model(), _history(), now=NOW), []
    original = runtime.FeatureBuilder.snapshot
    monkeypatch.setattr(runtime.FeatureBuilder, "snapshot", lambda self, match: seen.append(original(self, match)) or seen[-1])
    for surface, indoor, setting in (("clay", True, "indoor"), ("clay", None, None), ("hard", None, None), ("indoor_hard", None, "indoor")):
        result = compare_from_artifact(artifact, player1="a", player2="b", tour="atp", surface=surface, now=NOW, indoor=indoor)
        assert result["match_context"]["setting"] == setting and result["surface"] == surface
        assert seen[-1]["indoor"] == float(setting == "indoor")
