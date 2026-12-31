from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from adaptive_statistics_queue import AdaptiveStatisticsQueue
from historical_statistics_cohorts import allowance, batch_limit, choose, collectable, deadline, family, keys, measure
from tbt.services.statistics_gapfill import identity_quarantined

UTC = timezone.utc
NOW = datetime(2026,11,27,12,tzinfo=UTC)
STOP = NOW.replace(hour=22,minute=7)


def evidence(remaining, calls, fields):
    return ({"requests_including_retries":calls,"statistics_adaptive_priority":{"remaining_rows":remaining}},
            {"status":"VERIFIED","persisted_new_statistic_values":fields},
            {"status":"VERIFIED_CDB_GAIN" if fields else "VERIFIED_NO_GAIN","run_id":"9",
             "requests_including_retries":calls,"persisted_new_statistic_values":fields,"paid_new_statistic_values":fields})


def test_primary_first_and_empty_fallback():
    assert allowance(*evidence(20,100,101),5000,"9") == 0
    assert allowance(*evidence(0,0,0),5000,"9") == 5000
    assert allowance(*evidence(30,100,99),5000,"9") == 4900
    with pytest.raises(ValueError):
        allowance(*evidence(0,0,0),5000,"other")
    counts = {"serve:challenger:2023":0,"serve:wta125:2022":3,"bp:atp:2019":99}
    key = choose(counts,{},set(),NOW)
    assert key == "bp:atp:2019" and batch_limit(key,{},4000) == 100
    assert choose(counts,{}, {key}, NOW) == "serve:wta125:2022"


def test_yield_and_boundary_cooldown():
    key = "serve:atp:2021"
    for calls,fields,bad,observed in [(100,99,0,100),(100,400,26,50)]:
        state = {key:measure({},calls,fields,bad,observed,NOW)}
        assert choose({key:8},state,set(),NOW+timedelta(days=6,hours=23)) is None
        assert choose({key:8},state,set(),NOW+timedelta(days=7)) == key
    assert measure({},100,199,50,100,NOW)["status"]=="pilot_next_run"
    assert measure({},100,200,50,100,NOW)["status"]=="productive"


def test_bp_pilot_and_capped_continuations():
    key = "bp:wta:2020"
    first = measure({},45,135,0,30,NOW)
    assert batch_limit(key,first,4800)==55
    ready = measure(first,55,165,0,40,NOW)
    assert ready["status"]=="productive"
    assert [batch_limit(key,ready,r) for r in (4800,501,500,17)] == [500,500,500,17]


def test_time_fences():
    night = NOW.replace(hour=3)
    for hour, minute in [(3, 0), (4, 14), (22, 7), (22, 8)]:
        now = NOW.replace(hour=hour, minute=minute)
        assert deadline(now, STOP) is None
        assert deadline(now, night) is None
    assert deadline(NOW.replace(hour=4, minute=15), STOP) == STOP
    assert deadline(NOW.replace(hour=21, minute=30), STOP) == STOP
    assert deadline(NOW, NOW.replace(hour=21, minute=30)) is None
    assert deadline(NOW.replace(hour=2, minute=59), night) == night
    assert deadline(NOW.replace(hour=2, minute=59), STOP) is None
    assert deadline(NOW, STOP + timedelta(days=1)) is None
    assert deadline(NOW.replace(hour=22, minute=31), night + timedelta(days=1)) == night + timedelta(days=1)
    summer = datetime(2026, 7, 1, 1, 59, tzinfo=UTC)
    summer_night = summer.replace(hour=2, minute=0)
    assert deadline(summer, summer_night) == summer_night
    assert deadline(summer_night, summer_night) is None


def match(year=2021,tour="atp",level="ATP 250",cid=3):
    return SimpleNamespace(tour=tour,tournament_level=level,tournament=level,stats={},
                           player1_id="1",player2_id="2",match_id="m",is_completed=True,
                           scheduled_at=NOW.replace(year=year),provider_payload={"id":"42","_tbt_source_category_id":cid})


def test_cohort_scope_and_permanent_quarantine():
    m=match()
    assert set(keys(m,2023))=={"serve:atp:2021","bp:atp:2021"}
    assert set(keys(match(2025,"wta","WTA 125",871),2023))=={"serve:wta125:2025","bp:wta125:2025"}
    assert set(keys(match(2024,"atp","Challenger",72),2023))=={"serve:challenger:2024","bp:challenger:2024"}
    assert set(keys(match(2026),2016)) == {"serve:atp:2026", "bp:atp:2026"}
    assert list(keys(match(2027),2023,now=NOW)) == []
    assert list(keys(match(2027,"wta","WTA 125",871),2023,now=NOW)) == []
    assert list(keys(match(2015),2023)) == []
    assert list(keys(match(2015,"atp","Challenger",72),2023)) == []
    assert list(keys(match(2020,"atp","ITF",785),2023))==[]
    m.provider_payload["_tbt_statistics"]={"status":"conflict","reason":"provider_identity_mismatch","event_id":"42"}
    assert identity_quarantined(m)
    m.provider_payload["id"]="43"
    assert not identity_quarantined(m)


def test_issued_or_new_precedes_other_primary_targets():
    m, urgent = match(), match(2026)
    q=AdaptiveStatisticsQueue([m,urgent],priority_ids={id(urgent)})
    assert next(q) is urgent
    assert not q.priority_remaining and next(q) is m


def test_hourly_controller_runs_readback_batches_and_restores_primary(tmp_path, monkeypatch):
    import json
    import historical_statistics_cohorts
    # Exercise the optional break-point path explicitly; it is disabled by default.
    monkeypatch.setattr(historical_statistics_cohorts, "COLLECT_BREAK_POINTS", True)
    from unittest.mock import MagicMock
    from azure.core.exceptions import ResourceNotFoundError
    from tbt.services import media_storage
    import cdb_global_writer_lock
    import historical_statistics_cohorts as runner
    root = tmp_path/".cache/tbt/history"
    root.mkdir(parents=True)
    download, proof, audit = evidence(0,10,9)
    for name, value in (("download_report.json",download),("statistics_readback.json",proof),
                        ("adaptive_cdb_evidence.json",audit),("statistics_expected.json",{}),("statistics_gap_plan.json",{})):
        (root/name).write_text(json.dumps(value))
    monkeypatch.setattr(runner,"ROOT",tmp_path)
    monkeypatch.setenv("MAX_REQUESTS","800")
    monkeypatch.setenv("GITHUB_RUN_ID","9")
    monkeypatch.setenv("TBT_DATA_REPOSITORY","mock")
    monkeypatch.setenv("BLINQ_API_AUTOFILL_STOP_AT_UTC",STOP.isoformat())
    monkeypatch.setattr(runner,"deadline",lambda *_: STOP)
    monkeypatch.setattr(cdb_global_writer_lock,"verify",lambda *args: None)
    first, second, fallback = "serve:atp:2021", "bp:wta:2020", "serve:challenger:2021"
    monkeypatch.setattr(runner,"inventory",lambda *args: {first:400,second:2000,fallback:400})
    blob = MagicMock()
    saved = []
    blob.upload_blob.side_effect = lambda body,overwrite: saved.append(body)
    def download_blob():
        if not saved:
            raise ResourceNotFoundError()
        return SimpleNamespace(readall=lambda:saved[-1])
    blob.download_blob.side_effect = download_blob
    service = MagicMock()
    service.__enter__.return_value.get_blob_client.return_value = blob
    monkeypatch.setattr(media_storage,"_blob_service",lambda:service)
    batches = []
    def collect(root,key,cap,stop,oldest):
        batches.append((key,cap))
        (root/"download_report.json").write_text("{}")
        return ({"historical_paid_bad":0,"historical_paid_responses":cap,
                 "statistics_candidate_rows":2000,"historical_processed":cap},
                {"attempts":cap,"verified":True,"paid_by_purpose":{"bp":3*cap}, "paid_statistic_values":0 if key==first else 3*cap})
    monkeypatch.setattr(runner,"collect",collect)
    runner.main()
    assert batches == [(first,100),(second,100),(second,400),(fallback,100)]
    assert runner.read(root,"download_report.json") == download
    result = runner.read(root,"historical_collection.json")
    assert result["attempts"] == 700 and result["cohorts"][first]["status"] == "cooldown"


def test_2023_quarantine_uses_coverage_without_inventing_identity_conflicts():
    from historical_statistics_cohorts import seed_november_cooldown
    state = {}
    seed_november_cooldown(state,NOW+timedelta(days=1))
    assert state["bp:wta:2023"]["calls"] == 393
    assert state["bp:atp:2023"]["responses"] == 107
    assert choose({"bp:wta:2023":42},state,set(),NOW+timedelta(days=1)) is None
    assert choose({"bp:wta:2023":42},state,set(),NOW+timedelta(days=8)) == "bp:wta:2023"


def test_2016_floor_and_main_tour_priority():
    assert list(keys(match(2015), 2023)) == []
    assert list(keys(match(2015, "atp", "Challenger", 72), 2023)) == []
    assert "serve:atp:2026" in keys(match(2026), 2023)
    assert choose({"serve:challenger:2025":9, "serve:atp:2016":1}, {}, set(), NOW) == "serve:atp:2016"
    assert measure({},100,100,0,100,NOW,"bp")["status"] == "productive"
    assert measure({},100,100,0,100,NOW,"serve")["status"] == "pilot_next_run"


def test_missing_state_storage_preserves_incomplete_receipt_without_paid_calls(tmp_path, monkeypatch):
    import json
    import cdb_global_writer_lock
    import historical_statistics_cohorts as runner
    from tbt.services import media_storage
    root = tmp_path / ".cache/tbt/history"
    root.mkdir(parents=True)
    download, proof, audit = evidence(0, 0, 0)
    for name, value in (("download_report.json", download), ("statistics_readback.json", proof),
                        ("adaptive_cdb_evidence.json", audit), ("statistics_expected.json", {}),
                        ("statistics_gap_plan.json", {})):
        (root / name).write_text(json.dumps(value))
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setenv("MAX_REQUESTS", "800")
    monkeypatch.setenv("GITHUB_RUN_ID", "9")
    monkeypatch.setenv("TBT_DATA_REPOSITORY", "mock")
    monkeypatch.setenv("BLINQ_API_AUTOFILL_STOP_AT_UTC", STOP.isoformat())
    monkeypatch.setattr(runner, "deadline", lambda *_: STOP)
    monkeypatch.setattr(cdb_global_writer_lock, "verify", lambda *_: None)
    def unavailable():
        raise media_storage.MediaStorageUnavailable("Media storage is not configured")
    monkeypatch.setattr(media_storage, "_blob_service", unavailable)
    def never(*args):
        pytest.fail("Missing durable state must not start a paid cohort")
    monkeypatch.setattr(runner, "collect", never)
    with pytest.raises(media_storage.MediaStorageUnavailable):
        runner.main()
    receipt = runner.read(root, "historical_collection.json")
    assert receipt["attempts"] == 0
    assert receipt["phases"]["historical_state"]["verified"] is False
    assert runner.read(root, "download_report.json") == download


def test_historical_main_produces_verified_empty_queue_receipt(tmp_path, monkeypatch, capsys):
    import json
    from historical_statistics_cohorts import main
    import historical_statistics_cohorts as h
    import cdb_global_writer_lock
    from tbt.services import media_storage

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz)

    monkeypatch.setattr(h, "datetime", Frozen)
    monkeypatch.setattr(h, "ROOT", tmp_path)
    root = tmp_path / ".cache/tbt/history"
    root.mkdir(parents=True)
    download, proof, summary = evidence(0, 0, 0)
    proof["status"] = "VERIFIED_NO_NEW_FIELDS"
    for filename, value in {
        "download_report.json": download, "statistics_readback.json": proof,
        "adaptive_cdb_evidence.json": summary, "statistics_expected.json": {},
        "statistics_gap_plan.json": {},
    }.items():
        (root / filename).write_text(json.dumps(value))
    for key, value in {
        "MAX_REQUESTS": "5000", "GITHUB_RUN_ID": "9", "LOOKBACK_DAYS": "1095",
        "TBT_DATA_REPOSITORY": "example/private", "BLINQ_API_AUTOFILL_STOP_AT_UTC": STOP.isoformat(),
    }.items():
        monkeypatch.setenv(key, value)

    class FakeStorage:
        body = "{}"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def get_blob_client(self, *_):
            return self

        def upload_blob(self, body, *, overwrite):
            assert overwrite is True
            self.body = body

        def download_blob(self):
            return self

        def readall(self):
            return self.body

    monkeypatch.setattr(media_storage, "_blob_service", FakeStorage)
    monkeypatch.setattr(media_storage, "_container_name", lambda: "test")
    monkeypatch.setattr(cdb_global_writer_lock, "verify", lambda *_: None)
    monkeypatch.setattr(h, "inventory", lambda *_: {})
    monkeypatch.setattr(h, "collect", lambda *_: pytest.fail("unexpected paid collection"))
    main()
    receipt = json.loads((root / "historical_collection.json").read_text())
    assert receipt["run_id"] == "9"
    assert receipt["exit_reason"] == "no_ready_historical_cohort"
    assert receipt["attempts"] == 0 and receipt["phases"] == {}
    assert receipt["remaining"] == 5000
    assert "no_ready_historical_cohort" in capsys.readouterr().out


def test_current_season_precedes_higher_yield_older_season():
    counts = {"serve:atp:2022": 50, "serve:atp:2026": 50, "bp:atp:2026": 9}
    state = {"serve:atp:2022": {"yield": 8.0}, "serve:atp:2026": {"yield": 1.0}}
    assert choose(counts, state, set(), NOW) == "serve:atp:2026"
    # Tier order is unchanged: serve before break points, tour before lower levels.
    assert choose(counts, state, {"serve:atp:2026"}, NOW) == "serve:atp:2022"


def test_break_point_cohorts_are_not_collected():
    from historical_statistics_cohorts import collectable
    counts = {"bp:atp:2026": 500, "serve:atp:2020": 3}
    assert choose(collectable(counts), {}, set(), NOW) == "serve:atp:2020"
    assert choose(collectable({"bp:atp:2026": 500}), {}, set(), NOW) is None


@pytest.mark.parametrize("instant, expected", [
    ("2026-12-31T23:59:00+00:00", None),
    ("2027-01-01T00:01:00+00:00", 0),
    ("2027-01-02T00:01:00+00:00", 1),
])
def test_utc_year_rollover(instant, expected, tmp_path, monkeypatch):
    import historical_statistics_cohorts as cohorts
    from tbt.data import history_snapshot

    now = datetime.fromisoformat(instant)
    row = match(2027)
    row.scheduled_at = datetime(2027, 1, 1, tzinfo=UTC)
    for year in (2026, 2027, 2028):
        (tmp_path / f"history-{year}.parquet").touch()
    monkeypatch.setattr(history_snapshot, "load_snapshot",
                        lambda path: [row] if path.stem == "history-2027" else [])
    monkeypatch.setattr(cohorts, "retry_due", lambda *a, **kw: True)
    counts = cohorts.inventory(tmp_path, now, 2023)
    assert counts["serve:atp:2026"] == 0
    assert counts.get("serve:atp:2027") == expected
    assert "serve:atp:2028" not in counts
    assert ("serve:atp:2027" in keys(row, 2023, now=now)) == (expected is not None)
