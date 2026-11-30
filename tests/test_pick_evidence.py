"""Regression coverage for private pick evidence on the actual prediction publication path."""
from copy import deepcopy
from datetime import datetime, timedelta
from types import SimpleNamespace
import json

import numpy as np
import pytest

from tbt.schemas import MatchRecord
from tbt.services.engine import predict
from tbt.services.pick_evidence import (
    PENDING_FILE, capture_model_input, confirmed_records, pick_evidence_key,
)
from tbt.services.pick_diagnostics import confirmed_pick_diagnostics
from tbt.services.publication import (
    build_confirmed_daily_offer_snapshot, confirm_market_publications, prepare_market_publication_evidence,
)
from test_market_rank_shadow import NOW, src
from test_match_comparator import BASE, FakeModel, history
from test_remaining_regressions import fake_release


def test_exact_inference_frame_is_optional_and_keeps_missing_values(monkeypatch):
    from tbt.models.feature_builder import FeatureBuilder

    snapshot = FeatureBuilder.snapshot
    monkeypatch.setattr(FeatureBuilder, "snapshot", lambda builder, match: {
        **snapshot(builder, match), "rank_diff": np.nan,
    })
    class Model(FakeModel):
        feature_names = (*FakeModel.feature_names, "rank_diff")

        def predict_proba(self, frame):
            self.input_frame = frame.copy(deep=True)
            return np.array([0.76])

    model = Model()
    upcoming = MatchRecord(
        match_id="future-ab", tour="atp", scheduled_at=BASE + timedelta(hours=2),
        player1_id="a", player1_name="Alpha", player2_id="b", player2_name="Beta",
        surface="hard", status="scheduled",
    )
    capture = {}
    expected = predict(model, history(), [upcoming], now=BASE)
    actual = predict(model, history(), [upcoming], now=BASE, input_evidence=capture)
    assert actual == expected
    values, = capture.values()
    assert list(values) == list(model.input_frame.columns)
    assert values["surface_elo_diff"] == model.input_frame.iloc[0]["surface_elo_diff"]
    assert values["rank_diff"] is None
    assert "model_inputs" not in actual[0]


def test_morning_spools_only_selected_and_requires_exact_confirmation(monkeypatch, tmp_path):
    import pipeline
    import prepare_feed

    class FrozenClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz)

    monkeypatch.setattr(pipeline, "datetime", FrozenClock)
    monkeypatch.setattr(prepare_feed, "_read_confirmed_telegram_state",
                        lambda _: {"schema": 1, "attempts": {}})
    monkeypatch.setenv("TBT_OFFER_SHADOW_DISABLED", "true")
    monkeypatch.setenv("TBT_MARKET_RANK_SHADOW_ENABLED", "false")
    monkeypatch.setenv("TBT_PAIRED_MARKET_SHADOW_ENABLED", "false")
    rows = [src("top", p=.74, odds=1.6, opponent=2.4),
            src("value", p=.72, odds=1.96, opponent=1.95),
            src("excluded", p=.52, odds=1.96, opponent=1.95)]
    for row in rows:
        row["match_winner_market"]["captured_at"] = row["betting"]["captured_at"]
    upcoming = [MatchRecord(
        match_id=row["id"], tour="atp",
        scheduled_at=datetime.fromisoformat(row["scheduled_at"]),
        player1_id="p1", player1_name="Alpha", player2_id="p2", player2_name="Beta",
        status="scheduled", provider_payload={"id": row["event_id"]},
    ) for row in rows]
    captures = {}
    for row in rows:
        capture_model_input(captures, row, {"elo_diff": 30, "rank_diff": np.nan})
    store, assets = fake_release(monkeypatch, tmp_path)
    args = (store, [], rows, [], SimpleNamespace(version="champion"), {}, upcoming)
    control = pipeline._publish_predictions(*args, morning_refresh=True)
    official = {name: bytes(assets[name]) for name in ("feed.json", "ledger.json", "daily_offer_snapshot.json")}
    feed = pipeline._publish_predictions(*args, morning_refresh=True, pick_inputs=captures)
    assert feed == control and all(assets[name] == raw for name, raw in official.items())
    assert not any(name.startswith("selection_candidates_") for name in assets)
    assert PENDING_FILE not in assets
    pending = json.loads((store.directory / PENDING_FILE).read_bytes())
    assert {item["section"] for item in pending["records"].values()} == {"TOP", "VALUE"}
    assert all(item["missing_inputs"] == ["rank_diff"] for item in pending["records"].values())
    ledger = json.loads(assets["ledger.json"])
    prepared, _ = prepare_market_publication_evidence(ledger, feed, NOW + timedelta(minutes=5))
    confirmed, _ = confirm_market_publications(
        prepared, feed, NOW + timedelta(minutes=10), require_prepared=True,
    )
    snapshot = build_confirmed_daily_offer_snapshot(feed, confirmed, now=NOW + timedelta(minutes=10))
    snapshot["final_offer"]["issuer_run_id"] = 1234
    records = dict(confirmed_records(pending, feed, snapshot, confirmed, 1234))
    assert records == pending["records"]
    edited = deepcopy(confirmed)
    for row in edited:
        for publication in row.get("market_publications") or []:
            if "issued_snapshot" in publication:
                publication["issued_snapshot"]["feed_generated_at"] = "prior-generation"
    assert list(confirmed_records(pending, feed, snapshot, edited, 1234)) == []
    assert all(record["selector"]["rule"]["applied_min_probability"] == .6 for record in records.values())

    shown = dict(feed, publication_authority_status="confirmed")
    items = confirmed_pick_diagnostics(shown, read_evidence=records.get)["items"]
    assert len(items) == 2
    assert all(item["model_inputs"] == {"elo_diff": 30.0, "rank_diff": None} for item in items)
    with pytest.raises(ValueError, match="confirmed publication"):
        list(confirmed_records(pending, feed, snapshot, confirmed, 1235))
    switched = deepcopy(feed)
    card = switched["top_daily_picks"][0]
    card["betting"]["captured_at"] = (NOW + timedelta(minutes=5)).isoformat()
    assert pick_evidence_key(card, "top_daily_picks") not in records
    assert len(dict(confirmed_records(pending, switched, snapshot, confirmed, 1234))) == 1
