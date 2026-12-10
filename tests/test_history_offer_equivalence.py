import json
from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace

import numpy as np
import pytest

from tbt.data.history_snapshot import load_snapshot, write_snapshot
from tbt.data.history_safety import sanitize_history_identities
from tbt.services.engine import predict, reconcile_ledger, serving_feed


@pytest.mark.parametrize("compact", [False, True])
def test_history_roundtrip_preserves_offer_bytes(tmp_path, match_factory, compact):
    now = datetime(2025, 1, 5, tzinfo=timezone.utc)
    first = replace(match_factory("one", "A", "B", "A"), player1_rank=12,
                    stats={"p1_aces": 4.0, "p1_df": None})
    second = match_factory("two", "B", "A", "B", day=2)
    path = tmp_path / "fixture.parquet"
    write_snapshot([second, first], path)
    fixture = match_factory("offer", "A", "B", None, day=6)
    def offer(history):
        history, _ = sanitize_history_identities(history)
        model = SimpleNamespace(version="test", predict_proba=lambda frame: np.full(len(frame), .7))
        rows = predict(model, history, [fixture], now)
        feed = serving_feed(reconcile_ledger([], rows, [], now), model, history, {}, [fixture], now)
        return json.dumps(feed, ensure_ascii=False, allow_nan=False).encode()
    assert offer([first, second]) == offer(load_snapshot(path, compact=compact))
