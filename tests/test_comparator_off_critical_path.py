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


def test_workflow_reads_cached_comparator_and_never_rebuilds():
    workflow = (ROOT / ".github/workflows/data.yml").read_text(encoding="utf-8")
    step = workflow.split("- name: Refresh comparator snapshot from latest canonical history", 1)[1]
    step = step.split("\n      - name:", 1)[0]
    assert "continue-on-error: true" in step
    assert "set -e" not in step.replace("set -uo pipefail", "")
    default = step.index('echo "COMPARATOR_VERIFIED_SHA256=none" >> "$GITHUB_ENV"')
    verify = step.index("if verify; then")
    assert "build_comparator_artifact.py" not in step
    assert default < verify < step.index("elif verify --allow-stale-cutoff")
    assert '--emit-env "$GITHUB_ENV"' in step
    assert step.count("COMPARATOR_DEGRADED") == 2


@pytest.fixture
def morning(monkeypatch):
    monkeypatch.setenv("MORNING_REFRESH", "true")
    # Observed 2.12. (run 46801318871): VmHWM 13,994 MiB at selection_diagnostics.
    monkeypatch.setattr(pipeline, "_memory_checkpoint", lambda phase: 13994)
    return monkeypatch


@pytest.mark.parametrize("phase", ["selection_diagnostics", "paired_capture", "point_handoff",
                                   "settlement_backfill"])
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


# ---- prepare_feed: optional comparator isolated from the mandatory offer ----

import gzip
import hashlib
import json

import prepare_feed
from test_prediction_deploy_flow import _ledger_for_feed, _valid_feed

GOOD = gzip.compress(json.dumps(artifact()).encode())
FIXED_FEED = _valid_feed()


def _store(comparator, *, manifest_sha=None, download_error=None, listed=True,
           mandatory_error=None):
    class Store:
        BUNDLE_MANIFEST = "_tbt_bundle_manifest.json"
        _sha256 = staticmethod(lambda path: hashlib.sha256(Path(path).read_bytes()).hexdigest())
        calls = []

        def __init__(self, repository, tag, directory):
            self.directory = Path(directory)

        def _asset_names(self):
            names = {"feed.json", "ledger.json", self.BUNDLE_MANIFEST}
            return names | ({"comparator.json.gz"} if listed else set())

        def download(self, extra_names=(), required_names=()):
            Store.calls.append(("download", tuple(extra_names)))
            # The mandatory download never includes the optional comparator.
            assert "comparator.json.gz" not in extra_names
            assert set(required_names) == {"feed.json", "ledger.json"}
            if mandatory_error:
                raise mandatory_error
            self.directory.mkdir(parents=True, exist_ok=True)
            feed = json.loads(json.dumps(FIXED_FEED))
            (self.directory / "feed.json").write_text(json.dumps(feed))
            (self.directory / "ledger.json").write_text(json.dumps(_ledger_for_feed(feed)))
            sha = manifest_sha or hashlib.sha256(comparator or b"").hexdigest()
            (self.directory / self.BUNDLE_MANIFEST).write_text(json.dumps(
                {"files": {"comparator.json.gz": {"sha256": sha},
                "comparator-serving.sqlite3": {"sha256": hashlib.sha256(b"db").hexdigest()}}}))

        def _download_asset(self, name):
            Store.calls.append(("asset", name))
            if download_error:
                raise download_error
            (self.directory / name).write_bytes(comparator if name == "comparator.json.gz" else b"db")
    return Store


@pytest.fixture
def deploy(monkeypatch, tmp_path):
    monkeypatch.setattr(prepare_feed, "ROOT", tmp_path)
    monkeypatch.setattr(prepare_feed, "_read_confirmed_telegram_state",
                        lambda _repo: {"schema": 1, "attempts": {}})
    monkeypatch.setattr(prepare_feed, "_attach_player_assets", lambda payload, repository, assets_dir: payload)
    monkeypatch.setattr(prepare_feed, "verify_serving_index", lambda payload, path: {"rows": 1})
    monkeypatch.setenv("GH_TOKEN", "token")
    monkeypatch.delenv("COMPARATOR_VERIFIED_SHA256", raising=False)

    def run_with(store):
        monkeypatch.setattr(prepare_feed, "ReleaseStore", store)
        prepare_feed.main()
        return tmp_path / "api/data"
    return run_with


def _served(api):
    return (api / "comparator-players.json").exists() or (api / "comparator-serving.sqlite3").exists()


def test_valid_comparator_is_served_with_the_offer(deploy):
    api = deploy(_store(GOOD))
    assert (api / "feed.json").is_file() and _served(api)


@pytest.mark.parametrize("kwargs", [
    {"comparator": b"not gzip"},                                   # unreadable artifact
    {"comparator": gzip.compress(b"{}")},                          # schema failure
    {"comparator": GOOD, "manifest_sha": "0" * 64},                # checksum mismatch
    {"comparator": GOOD, "download_error": RuntimeError("gh release download failed")},
    {"comparator": GOOD, "download_error": FileNotFoundError("asset vanished")},
    {"comparator": GOOD, "listed": False},
])
def test_broken_optional_comparator_never_stops_the_offer(deploy, capsys, kwargs):
    api = deploy(_store(**kwargs))
    assert (api / "feed.json").is_file()
    assert not _served(api)
    assert "COMPARATOR_DEGRADED" in capsys.readouterr().out


def test_index_sqlite_failure_degrades_instead_of_reraising(deploy, monkeypatch, capsys):
    import sqlite3

    def broken(payload, path):
        path.write_bytes(b"partial")
        raise sqlite3.OperationalError("disk I/O error")
    monkeypatch.setattr(prepare_feed, "verify_serving_index", broken)
    api = deploy(_store(GOOD))
    assert (api / "feed.json").is_file() and not _served(api)
    assert "COMPARATOR_DEGRADED: invalid_artifact: OperationalError" in capsys.readouterr().out


def test_broken_mandatory_feed_or_ledger_still_stops(deploy):
    with pytest.raises(RuntimeError, match="checksum mismatch for feed.json"):
        deploy(_store(GOOD, mandatory_error=RuntimeError("Release bundle checksum mismatch for feed.json")))


def test_workflow_none_publishes_without_comparator(deploy, monkeypatch, capsys):
    monkeypatch.setenv("COMPARATOR_VERIFIED_SHA256", "none")
    store = _store(GOOD)
    api = deploy(store)
    assert (api / "feed.json").is_file() and not _served(api)
    assert ("asset", "comparator.json.gz") not in store.calls
    assert "COMPARATOR_DEGRADED: no_verified_comparator" in capsys.readouterr().out


def test_comparator_served_only_if_bytes_equal_the_verified_digest(deploy, monkeypatch, capsys):
    monkeypatch.setenv("COMPARATOR_VERIFIED_SHA256", hashlib.sha256(GOOD).hexdigest())
    assert _served(deploy(_store(GOOD)))
    # Release asset replaced between the workflow read-back and packaging.
    swapped = gzip.compress(json.dumps(artifact(generated_at="2026-12-02T04:59:00+00:00")).encode())
    api = deploy(_store(swapped))
    assert (api / "feed.json").is_file() and not _served(api)
    assert "digest_changed_since_readback" in capsys.readouterr().out


def test_offer_feed_identical_with_or_without_comparator(deploy):
    with_cmp = json.loads((deploy(_store(GOOD)) / "feed.json").read_text())
    without = json.loads((deploy(_store(b"broken")) / "feed.json").read_text())
    for key in ("upcoming", "model", "performance", "results", "history"):
        assert with_cmp.get(key) == without.get(key)


# ---- --allow-stale-cutoff bounded policy ----

@pytest.mark.parametrize("cutoff, ok", [
    ("2026-12-01T00:00:00+00:00", True),
    ("2026-11-25T00:00:00Z", True),            # exactly 7 days
    ("2026-11-24T00:00:00+00:00", False),      # 8 days
    ("2026-12-03T00:00:00+00:00", False),      # future
    (None, False), ("", False), ("garbage", False),
    ("2026-12-01T00:00:00", False),            # naive
    ("2026-12-01T00:00:00+01:00", False),      # not UTC
    ("2026-12-01T05:00:00+00:00", False),      # not UTC midnight
])
def test_stale_cutoff_is_parsed_and_bounded(cutoff, ok):
    checks = run(artifact(cutoff_utc=cutoff), allow_stale_cutoff=True)
    assert checks["cutoff_today_utc"] is ok


@pytest.mark.parametrize("cutoff", [None, "garbage", "2026-12-03T00:00:00+00:00"])
def test_reuse_mode_rejects_missing_invalid_future_cutoff(cutoff):
    assert run(artifact(cutoff_utc=cutoff))["cutoff_today_utc"] is False


# ---- #1945 headroom: effective min(host, cgroup) ----

MIB = 1024 * 1024


def _fake(tmp_path, meminfo_mib, cgroup=None):
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("" if meminfo_mib is None else f"MemAvailable: {meminfo_mib * 1024} kB\n")
    root = tmp_path / "cg"
    root.mkdir()
    for name, value in (cgroup or {}).items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(value)
    return pipeline._available_mib(meminfo, root)


def test_cgroup_limit_caps_host_memavailable(tmp_path):
    # Host reports 12 GiB free but the container has only 1 GiB left.
    assert _fake(tmp_path, 12288, {"memory.max": str(16384 * MIB),
                                   "memory.current": str(15360 * MIB)}) == 1024


def test_cgroup_unlimited_or_absent_uses_host(tmp_path):
    assert _fake(tmp_path, 3000, {"memory.max": "max", "memory.current": "1"}) == 3000
    other = tmp_path / "none"
    other.mkdir()
    assert _fake(other, 3000) == 3000


def test_cgroup_v1_limit(tmp_path):
    assert _fake(tmp_path, 9000, {"memory/memory.limit_in_bytes": str(4096 * MIB),
                                  "memory/memory.usage_in_bytes": str(3000 * MIB)}) == 1096


@pytest.mark.parametrize("cgroup", [{"memory.max": "garbage", "memory.current": "1"},
                                    {"memory.max": str(4096 * MIB)}])
def test_unknown_cgroup_limit_or_usage_fails_closed(tmp_path, cgroup):
    assert _fake(tmp_path, 9000, cgroup) is None


def test_unknown_host_memavailable_fails_closed(tmp_path):
    assert _fake(tmp_path, None, {"memory.max": "max"}) is None


@pytest.mark.parametrize("left, allowed", [(1535, False), (1536, True)])
def test_headroom_reserve_boundary_against_container(tmp_path, morning, left, allowed):
    value = _fake(tmp_path, 12000, {"memory.max": str(8000 * MIB),
                                    "memory.current": str((8000 - left) * MIB)})
    morning.setattr(pipeline, "_available_mib", lambda: value)
    assert pipeline._optional_allowed("paired_capture") is allowed


def test_deploy_receives_pipeline_digest_and_fails_closed_for_recovery():
    workflow = (ROOT / ".github/workflows/data.yml").read_text(encoding="utf-8")
    producer, deploy = workflow.split("name: Deploy current prediction generation", 1)
    assert "comparator_digest: ${{ steps.comparator_result.outputs.digest }}" in producer
    assert 'echo "digest=${COMPARATOR_VERIFIED_SHA256:-none}" >> "$GITHUB_OUTPUT"' in producer
    assert "VERIFIED_COMPARATOR: ${{ needs.pipeline.outputs.comparator_digest }}" in deploy
    rule = next(line for line in deploy.splitlines() if "REQUIRE_COMPARATOR_EVIDENCE:" in line)
    assert "inputs.mode == 'deploy-current'" in rule and "'[deploy-current]'" in rule
    assert deploy.index('export COMPARATOR_VERIFIED_SHA256="$VERIFIED_COMPARATOR"') < deploy.index("python scripts/prepare_feed.py")
    assert deploy.index("export COMPARATOR_VERIFIED_SHA256=none") < deploy.index("python scripts/prepare_feed.py")

def test_deploy_current_performs_same_persisted_comparator_readback():
    workflow = (ROOT / ".github/workflows/data.yml").read_text(encoding="utf-8")
    verify = workflow.split("name: Refresh comparator snapshot", 1)[1].split("name: Daily 30-day", 1)[0]
    assert verify.count("env.MODE == 'deploy-current'") == 2
    assert "verify_comparator_artifact.py" in verify
