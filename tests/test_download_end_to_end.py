import json
from dataclasses import replace
from types import SimpleNamespace

import pytest
import download_tennis_history as downloader
from tbt.data.history_snapshot import load_partitions


def test_manual_per_run_cap_has_no_rolling_reservation_and_parquet_is_saved(monkeypatch, match_factory, tmp_path):
    events = []

    class Store:
        def __init__(self, *args):
            pass

        def download(self):
            pass

        def upload_bundle(self, paths):
            self.upload(paths)

        def upload(self, paths):
            for path in paths:
                assert path.is_file()
            events.extend(path.name for path in paths)

    class Provider:
        def __init__(self, request_budget):
            assert request_budget is None
            self.request_count = 0
            self.request_limit = None
            self.client = SimpleNamespace(close=lambda: None)

        def matches_for_day(self, tour, day, historical):
            assert self.request_limit == 100
            self.request_count += 1
            events.append("api-call")
            return [match_factory(tour, "A", "B", "A", tour=tour)]

    monkeypatch.setattr(downloader, "ReleaseStore", Store)
    monkeypatch.setattr(downloader, "RapidTennisClient", Provider)
    monkeypatch.setattr(downloader, "settings", replace(downloader.settings, rapidapi_key="test"))
    monkeypatch.setattr("sys.argv", ["download", "--start", "2025-01-01", "--end", "2025-01-01",
        "--history-dir", str(tmp_path), "--max-requests", "100", "--publish", "--data-repository", "test/private"])
    downloader.main()

    assert not (tmp_path / "request_budget.json").exists()
    assert len(load_partitions(tmp_path)) == 2
    report = json.loads((tmp_path / "download_report.json").read_text())
    assert report["requests_including_retries"] == 2
    assert report["completed_days"] == 1
    assert events.index("history-2025.parquet") > events.index("api-call")


def test_public_data_repository_is_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr("release_store.gh", lambda *args: json.dumps({"visibility": "PUBLIC"}))
    with pytest.raises(ValueError, match="PRIVATE"):
        downloader.ReleaseStore("test/public", "tbt-data-v1", tmp_path)



def test_primary_provider_error_survives_final_checkpoint_failure(monkeypatch, tmp_path):
    class Store:
        def __init__(self, *args):
            pass
        def download(self):
            pass
        def upload_bundle(self, paths):
            raise RuntimeError("checkpoint-upload-failed")

    class Provider:
        def __init__(self, request_budget):
            self.request_count = 1
            self.request_limit = None
            self.client = SimpleNamespace(close=lambda: None)

    def fail_download(*args, **kwargs):
        raise RuntimeError("provider-primary-error")

    monkeypatch.setattr(downloader, "ReleaseStore", Store)
    monkeypatch.setattr(downloader, "RapidTennisClient", Provider)
    monkeypatch.setattr(downloader, "download_days", fail_download)
    monkeypatch.setattr(downloader, "settings", replace(downloader.settings, rapidapi_key="test"))
    monkeypatch.setattr("sys.argv", [
        "download", "--start", "2025-01-01", "--end", "2025-01-01",
        "--history-dir", str(tmp_path), "--max-requests", "100",
        "--publish", "--data-repository", "test/private",
    ])

    with pytest.raises(RuntimeError, match="provider-primary-error") as caught:
        downloader.main()
    assert isinstance(caught.value.__cause__, RuntimeError)
    assert "checkpoint-upload-failed" in str(caught.value.__cause__)
    report = json.loads((tmp_path / "download_report.json").read_text())
    assert report["checkpoint_failed"] == 1

@pytest.mark.parametrize("interrupt", [False, True, "write_error"])
def test_auto_publishes_once_and_verifies_independent_mock_release(monkeypatch, match_factory, tmp_path, interrupt):
    if interrupt:
        import cdb_fill_priority as priority
        monkeypatch.setenv("BLINQ_CDB_PRIORITY_GUARD", "1")
        monkeypatch.setattr(priority, "defer", lambda collecting: True)
    import hashlib
    import shutil
    from pathlib import Path
    from tbt.data.history_snapshot import sync_year_partition
    import verify_targeted_statistics as readback

    remote, local = tmp_path / "remote", tmp_path / "local"
    remote.mkdir()
    local.mkdir()
    row = match_factory("42", "1", "2", "1")
    row.provider_payload = {"id": "42", "_tbt_event_identity": {
        "event_id": "42", "status": "finished", "home": "1", "away": "2"}}
    row.stats = {"p1_aces": 6}
    sync_year_partition([row], remote, 2025)
    feed = tmp_path / "feed.json"
    feed.write_text('{"upcoming":[]}')
    for key, value in {
        "CDB_FILL_FEED": str(feed), "BLINQ_CDB_FILL_AUTO": "1",
        "BLINQ_SHARED_API_BUDGET_PURPOSE": "history",
        "BLINQ_SHARED_API_BUDGET_URL": "https://quota.example.test/api/v1/internal/api-budget/reserve",
    }.items():
        monkeypatch.setenv(key, value)
    uploaded = []
    calls = []

    class Store:
        def __init__(self, *_):
            pass

        def download(self):
            shutil.copytree(remote, local, dirs_exist_ok=True)

        def upload_bundle(self, paths):
            uploaded.append([p.name for p in paths])
            for path in paths:
                shutil.copyfile(path, remote / path.name)
                if interrupt == "write_error" and len(uploaded) == 1:
                    raise RuntimeError("interrupted publication")
            inventory = {p.name: {"sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                         for p in remote.glob("*.parquet")}
            (remote / "_tbt_bundle_manifest.json").write_text(json.dumps({"files": inventory}))

    class Provider:
        def __init__(self, **_):
            self.client = SimpleNamespace(close=lambda: None)
            self.request_count = 0
            self._shared_reservation = SimpleNamespace(reservations=0, last_budget=None)

        def _get(self, path, **_):
            assert path == "/api/tennis/event/42/statistics"
            self._shared_reservation.reservations += 1
            self._shared_reservation.last_budget = {"global_remaining": 14499}
            self.request_count += 1
            calls.append(path)
            fixture = Path(__file__).parent / "fixtures/tennisapi_stats_14232981_minimal.json"
            return json.loads(fixture.read_bytes())

    def gh_download(command, **_):
        assert command[:3] == ["gh", "release", "download"]
        name = command[command.index("--pattern") + 1]
        destination = Path(command[command.index("--dir") + 1])
        shutil.copyfile(remote / name, destination / name)

    monkeypatch.setattr(downloader, "ReleaseStore", Store)
    monkeypatch.setattr(downloader, "RapidTennisClient", Provider)
    monkeypatch.setattr(downloader, "settings", replace(downloader.settings, rapidapi_key="test"))
    # Night runs may add a history backfill; test_history_backfill covers it.
    monkeypatch.setattr(downloader, "provider_history_phase", lambda _now: "day")
    for expected in (1, 0):
        monkeypatch.setattr("sys.argv", ["download", "--mode", "statistics", "--targeted-statistics",
                            "--publish", "--max-requests", "600", "--history-dir", str(local),
                            "--start", "2020-01-01", "--data-repository", "test/private"])
        if interrupt == "write_error" and expected:
            with pytest.raises(RuntimeError, match="interrupted publication"):
                downloader.main()
            assert not (local / "statistics_readback.json").exists()
            assert not (remote / "_tbt_bundle_manifest.json").exists()
            assert load_partitions(remote)[0].stats["p1_aces"] == 6
            return
        downloader.main()
        report = json.loads((local / "download_report.json").read_bytes())
        assert report["reserved_calls"] == report["used_calls"] == expected
        if interrupt and expected:
            assert report["budget_stopped"] == 1
        monkeypatch.setattr("sys.argv", ["verify", "--data-repository", "test/private", "--history-dir", str(local)])
        monkeypatch.setattr(readback.subprocess, "run", gh_download)
        readback.main()
        proof = json.loads((local / "statistics_readback.json").read_bytes())
        assert proof["repeat_new_values"] == 0
        assert bool(proof["persisted_new_statistic_values"]) == bool(expected)
    assert len(uploaded) == len(calls) == 1
    persisted = load_partitions(remote)[0].stats
    assert persisted["p1_aces"] == 6 and persisted["p1_service_points_won_n"] == 30
