"""Synthetic comparator diagnostics only; no provider, real history or model evaluation."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from tbt.models.feature_builder import FeatureBuilder
from tbt.schemas import MatchRecord
from tbt.services.comparator import build_serving_artifact, build_pre_match_builder
from tbt.services.comparator_index import build_comparator_index, load_pair_artifact
from tbt.services.comparator_runtime import compare_from_artifact
from tbt.services.engine import predict
from test_comparator_runtime import _model

NOW = datetime(2025, 5, 5, 12, tzinfo=timezone.utc)
KEY = "latest_canonical_completed_match_utc"


@pytest.fixture(scope="module")
def model():
    # Existing wholly synthetic estimator fixture; no real champion or data.
    return _model()


def row(mid, days, status, winner):
    return MatchRecord(
        match_id=mid, tour="atp", scheduled_at=NOW-timedelta(days=days),
        player1_id="a", player1_name="Alpha One", player2_id="b", player2_name="Beta Two",
        surface="hard", status=status, winner_id=winner, best_of=3,
    )


def records():
    return [
        row("older-completed", 4, "completed", "a"),
        row("newer-finished", 3, "finished", "b"),
        row("missing-winner", 2, "completed", None),
        row("invalid-winner", 1, "completed", "other"),
        row("same-utc-day", 0, "completed", "a"),
    ]


@pytest.mark.parametrize("shared", [False, True])
def test_watermark_matches_actual_replayed_history(model, shared, tmp_path):
    history=records()
    if shared:
        # Exact production pipeline handoff: a real engine replay with no upcoming
        # fixture, not a fake feature-builder or alternate winner filter.
        _,context=predict(model,history,[],now=NOW,return_context=True)
        assert [m.match_id for m in context["replay_history"]]==["older-completed","newer-finished"]
        artifact=build_serving_artifact(model,history,now=NOW,**context)
    else:
        builder,cutoff,replayed=build_pre_match_builder(history,now=NOW)
        assert [m.match_id for m in replayed]==["older-completed","newer-finished"]
        assert builder.players["atp:a"].last_played==history[1].scheduled_at
        assert cutoff==NOW.replace(hour=0,minute=0,second=0,microsecond=0)
        artifact=build_serving_artifact(model,history,now=NOW)
    expected=history[1].scheduled_at.isoformat()
    assert artifact["source"][KEY]==expected
    assert artifact["source"]["canonical_matches_replayed"]==2
    assert artifact["source"]["provider_requests_per_user_compare"]==0

    # Exercise the actual indexed serving artifact and public runtime response.
    path=tmp_path/"comparator-serving.sqlite3"
    build_comparator_index(artifact,path)
    directory={"players":artifact["players"],"generated_at":artifact["generated_at"],
               "model_version":artifact["model"]["model_version"]}
    loaded=load_pair_artifact(path,directory,player1="a",player2="b",tour="atp")
    actual=compare_from_artifact(loaded,player1="a",player2="b",tour="atp",surface="hard",now=NOW)
    assert actual["artifact"][KEY]==expected
    assert actual["player1"]["stats"]["last_completed_match_utc"]==expected
    assert actual["player2"]["stats"]["last_completed_match_utc"]==expected
    # The sole diagnostic field must not influence feature inputs, predictions,
    # winner, access shape, player state, market metrics or quality counters.
    legacy=deepcopy(loaded)
    legacy["source"][KEY]=history[0].scheduled_at.isoformat()
    before=compare_from_artifact(legacy,player1="a",player2="b",tour="atp",surface="hard",now=NOW)
    before["artifact"][KEY]=expected
    assert actual==before


def test_prebuilt_replay_ignores_nonconsumed_records_even_if_caller_supplies_them(model):
    history=records()
    cutoff=NOW.replace(hour=0,minute=0,second=0,microsecond=0)
    builder=FeatureBuilder()
    builder.replay(history,before=cutoff)
    artifact=build_serving_artifact(model,[],now=NOW,builder=builder,cutoff=cutoff,replay_history=history)
    assert artifact["source"][KEY]==history[1].scheduled_at.isoformat()
    assert builder.players["atp:a"].last_played==history[1].scheduled_at


def test_empty_replay_has_no_fabricated_watermark(model):
    empty=build_serving_artifact(model,[row("no-result",1,"completed",None)],now=NOW)
    assert empty["source"][KEY] is None
    assert empty["source"]["canonical_matches_replayed"]==0
