import json
from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace

import numpy as np
import pytest

from tbt.data import history_snapshot
from tbt.data.history_snapshot import load_partitions, load_snapshot, write_snapshot, write_year_partition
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


def test_partition_release_preserves_records_and_offer_bytes(tmp_path, match_factory, monkeypatch):
    now = datetime(2025, 1, 5, tzinfo=timezone.utc)
    first = replace(match_factory("one", "A", "B", "A"), player1_rank=12,
                    scheduled_at=datetime(2024, 12, 31, tzinfo=timezone.utc),
                    stats={"p1_aces": 4.0, "p1_df": None},
                    provider_payload={"_tbt_provider_event_id": "one-event"})
    second = match_factory("two", "B", "A", "B", day=2)
    write_year_partition([first], tmp_path, 2024)
    write_year_partition([second], tmp_path, 2025)
    fixture = match_factory("offer", "A", "B", None, day=6)

    def offer(history):
        history, _ = sanitize_history_identities(history)
        model = SimpleNamespace(version="test", predict_proba=lambda frame: np.full(len(frame), .7))
        rows = predict(model, history, [fixture], now)
        feed = serving_feed(reconcile_ledger([], rows, [], now), model, history, {}, [fixture], now)
        return json.dumps(feed, ensure_ascii=False, allow_nan=False).encode()

    calls = []
    actual_release = history_snapshot._release_partition_memory

    def count_release():
        calls.append(True)
        actual_release()

    monkeypatch.setattr(history_snapshot, "_release_partition_memory", count_release)
    baseline = load_partitions(tmp_path, compact=True)
    assert calls == []
    candidate = load_partitions(tmp_path, compact=True, release_unused_memory=True)
    assert calls == [True, True]
    assert baseline == candidate
    assert offer(baseline) == offer(candidate)


def test_release_is_safe_without_glibc_or_arrow_pool(monkeypatch):
    import ctypes
    import sys
    import pyarrow as pa

    def unavailable():
        raise OSError("optional memory pool not available")

    monkeypatch.setattr(pa, "default_memory_pool", unavailable)
    def no_ctypes(*args):
        pytest.fail("must not try Linux allocator on other platforms")

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "CDLL", no_ctypes)
    history_snapshot._release_partition_memory()
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(ctypes, "CDLL", lambda *a: object())
    history_snapshot._release_partition_memory()



def test_allocator_only_applies_to_compact_refresh_workflow():
    import os
    import shutil
    import subprocess
    from pathlib import Path

    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("Bash not installed outside workflow runner")
    workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/data.yml").read_text()
    start = workflow.index('            if [[ "${MODE:-}" == current-refresh || ( "${MODE:-}" == refresh && "${MORNING_REFRESH:-}" == true ) ]]')
    end = workflow.index('scripts/pipeline.py "${args[@]}"', start) + len('scripts/pipeline.py "${args[@]}"')
    # Exercise the actual command block without a provider, model or workflow.
    script = 'python() { printf "%s" "${ARROW_DEFAULT_MEMORY_POOL-unset}"; }\nargs=("$MODE")\n' + workflow[start:end]
    env = {k: v for k, v in os.environ.items() if k != "ARROW_DEFAULT_MEMORY_POOL"}
    for mode in ("current-refresh", "refresh", "train", "backtest"):
        for morning in ("true", "false"):
            got = subprocess.check_output([bash, "-euo", "pipefail", "-c", script],
                                          env={**env, "MODE": mode, "MORNING_REFRESH": morning}, text=True)
            expected = "system" if mode == "current-refresh" or (mode == "refresh" and morning == "true") else "unset"
            assert got == expected
