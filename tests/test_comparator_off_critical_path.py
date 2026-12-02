"""#1974 comparator read-back reuse and #1945 morning archive headroom gate."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import pipeline
from verify_comparator_artifact import evaluate

TODAY = datetime(2026, 12, 2, 5, 3, tzinfo=timezone.utc)
CHAMPION = "v7.2.1-v201-20261022T134742452543Z"


def artifact(**overrides):
    payload = {
        "schema": 1,
        "generated_at": "2026-12-02T03:42:13+00:00",
        "cutoff_utc": "2026-12-02T00:00:00+00:00",
        "model": {"schema": 1, "model_version": CHAMPION},
        "feature_state": {"players": {}},
        "players": [{"tour": "atp", "player_id": "1", "name": "A"}],
        "source": {"provider_requests_per_user_compare": 0},
        "atp_rank_history": {}, "wta_rank_history": {},
    }
    payload.update(overrides)
    return payload


def run(payload, *, sha=("a" * 64, "a" * 64), index=lambda _: {"ok": True}, **kw):
    kw.setdefault("rank_required", True)
    kw.setdefault("champion_version", CHAMPION)
    return evaluate(payload, today_utc=TODAY, manifest_sha256=sha[0],
                    local_sha256=sha[1], index_test=index, **kw)


def test_main_pipeline_comparator_is_reused_when_every_readback_check_passes():
    checks = run(artifact())
    assert all(checks.values()), checks
    assert set(checks) == {"checksum", "schema", "champion", "cutoff_today_utc",
                           "zero_provider_per_compare", "rank_sources", "index"}


@pytest.mark.parametrize("payload, kwargs, failed", [
    (artifact(), {"sha": ("a" * 64, "b" * 64)}, "checksum"),
    (artifact(), {"sha": ("", "")}, "checksum"),
    (artifact(schema=2), {}, "schema"),
    (artifact(players=[]), {}, "schema"),
    (artifact(model={"schema": 1, "model_version": "v-challenger"}), {}, "champion"),
    (artifact(), {"champion_version": ""}, "champion"),
    (artifact(cutoff_utc="2026-12-01T00:00:00+00:00"), {}, "cutoff_today_utc"),
    (artifact(source={"provider_requests_per_user_compare": 1}), {}, "zero_provider_per_compare"),
    (artifact(atp_rank_history=None), {}, "rank_sources"),
])
def test_any_failed_readback_check_forces_fallback(payload, kwargs, failed):
    checks = run(payload, **kwargs)
    assert checks[failed] is False
    # The index test never runs (and never passes) on a rejected artifact.
    assert checks["index"] is False


def test_index_failure_rejects_reuse():
    def broken(_):
        raise ValueError("invalid comparator snapshot for indexing")
    assert run(artifact(), index=broken)["index"] is False


def test_degradation_mode_accepts_only_older_cutoff_of_same_champion():
    stale = artifact(cutoff_utc="2026-12-01T00:00:00+00:00")
    assert all(run(stale, allow_stale_cutoff=True).values())
    wrong = artifact(cutoff_utc="2026-12-01T00:00:00+00:00",
                     model={"schema": 1, "model_version": "other"})
    assert run(wrong, allow_stale_cutoff=True)["champion"] is False


def test_workflow_rebuilds_only_as_fallback_and_never_blocks_offer():
    workflow = (ROOT / ".github/workflows/data.yml").read_text(encoding="utf-8")
    step = workflow.split("- name: Refresh comparator snapshot from latest canonical history", 1)[1]
    step = step.split("\n      - name:", 1)[0]
    assert "continue-on-error: true" in step
    assert "set -e" not in step.replace("set -uo pipefail", "")
    verify = step.index("if python scripts/verify_comparator_artifact.py")
    rebuild = step.index("elif python scripts/build_comparator_artifact.py")
    stale = step.index("--allow-stale-cutoff")
    assert verify < rebuild < stale
    assert step.count("COMPARATOR_DEGRADED") == 2


def test_invalid_comparator_degrades_instead_of_blocking_deploy():
    source = (ROOT / "scripts/prepare_feed.py").read_text(encoding="utf-8")
    guarded = source.split("comparator_status = (", 1)[0].rsplit("try:", 1)[1]
    assert guarded.strip() == ""
    assert '"reason": "invalid_artifact"' in source
    assert "COMPARATOR_DEGRADED" in source


@pytest.fixture
def morning(monkeypatch):
    monkeypatch.setenv("MORNING_REFRESH", "true")
    # Observed 2.12. (run 46801318871): VmHWM 13,994 MiB at selection_diagnostics.
    monkeypatch.setattr(pipeline, "_memory_checkpoint", lambda phase: 13994)
    return monkeypatch


@pytest.mark.parametrize("phase", ["selection_diagnostics", "paired_capture"])
def test_archive_phases_use_current_headroom_not_lifetime_peak(morning, phase):
    morning.setattr(pipeline, "_available_mib", lambda: 2400)
    assert pipeline._optional_allowed(phase) is True
    morning.setattr(pipeline, "_available_mib", lambda: 1200)
    assert pipeline._optional_allowed(phase) is False
    morning.setattr(pipeline, "_available_mib", lambda: None)
    assert pipeline._optional_allowed(phase) is False


@pytest.mark.parametrize("phase", ["challenger_load", "settlement_statistics",
                                   "frozen_shadow", "propline_capture", "offer_shadow"])
def test_heavy_phases_keep_the_peak_budget(morning, phase):
    morning.setattr(pipeline, "_available_mib", lambda: 8000)
    assert pipeline._optional_allowed(phase) is False


def test_non_morning_runs_are_unchanged(monkeypatch):
    monkeypatch.setenv("MORNING_REFRESH", "false")
    monkeypatch.setattr(pipeline, "_available_mib", lambda: 0)
    assert pipeline._optional_allowed("selection_diagnostics") is True


def test_available_mib_reads_meminfo():
    value = pipeline._available_mib()
    assert value is None or value > 0
