import json
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import download_tennis_history as downloader
import history_backfill as backfill
from tbt.data.history_snapshot import load_partitions, sync_year_partition
from tbt.errors import ProviderError
from tbt.providers.budget import RequestBudgetExceeded


def _days(start, end):
    return [(start + timedelta(n)).isoformat() for n in range((end - start).days + 1)]


def test_block_is_newest_missing_days_and_ends_when_complete():
    done = _days(date(2022, 5, 10), date(2022, 5, 19))
    assert backfill.next_block(done, limit=3) == (date(2022, 5, 7), date(2022, 5, 9))
    assert backfill.next_block(_days(backfill.BACKFILL_START, backfill.BACKFILL_END)) is None


def _named(match, first, second, when):
    return replace(match, player1_name=first, player2_name=second, scheduled_at=when)


def test_legacy_twin_is_skipped_only_for_same_week_tour_and_pair(match_factory):
    monday = datetime(2022, 1, 3, 12, tzinfo=timezone.utc)
    legacy = _named(match_factory("hist-js:atp:1", "9", "8", "9"), "Félix  Einig", "Pedro Iamachkine", monday)
    legacy = replace(legacy, tournament_level="itf futures")
    twins = backfill.LegacyTwinFilter([legacy])
    same = _named(match_factory("1", "1", "2", "2"), "P. Iamachkine", "Felix Einig", monday + timedelta(3))
    later = replace(same, match_id="2", scheduled_at=monday + timedelta(8))
    other = replace(same, match_id="3", player2_name="Someone Else")
    twins.provider_id = lambda match: {"1": "501"}.get(match.match_id)
    assert [m.match_id for m in twins([same, later, other])] == ["2", "3"]
    assert twins.skipped == 1
    # The legacy row has no statistics: remember the proven event and that the order is reversed.
    assert twins.links == {"hist-js:atp:1": ["501", 0]}

    # Another player with the same surname, or another winner, is not a proven twin.
    relative = replace(same, match_id="4", player2_name="Oskar Einig")
    reversed_result = replace(same, match_id="5", winner_id="1")
    assert twins([relative, reversed_result]) == [] and twins.skipped == 1
    assert [(row["match_id"], row["legacy_ids"]) for row in twins.review] == [
        ("4", ["hist-js:atp:1"]), ("5", ["hist-js:atp:1"])]


def test_other_weeks_need_the_same_event_name(match_factory):
    start = datetime(2018, 7, 2, 12, tzinfo=timezone.utc)
    legacy = replace(_named(match_factory("hist-js:atp:7", "9", "8", "9"), "Ann One", "Bob Two", start),
                     tournament="Wimbledon", tournament_level="grand slam")
    twins = backfill.LegacyTwinFilter([legacy])
    native = _named(match_factory("1", "1", "2", "1"), "Ann One", "Bob Two", start + timedelta(9))
    second_week = replace(native, tournament="Wimbledon, London, Great Britain")
    qualifying = replace(second_week, match_id="2", scheduled_at=start - timedelta(6))
    elsewhere = replace(native, match_id="3", tournament="Bastad, Sweden")
    next_year = replace(second_week, match_id="4", scheduled_at=start + timedelta(300))
    assert [m.match_id for m in twins([second_week, qualifying, elsewhere, next_year])] == ["4"]
    assert twins.skipped == 2 and [row["match_id"] for row in twins.review] == ["3"]

    # A challenger lasts one week; the next edition is another match.
    first = replace(legacy, tournament="Oeiras CH", tournament_level="challenger")
    following = replace(native, tournament="Oeiras 2, Portugal", scheduled_at=start + timedelta(8))
    sunday = replace(following, match_id="5", scheduled_at=start - timedelta(1))
    twins = backfill.LegacyTwinFilter([first])
    assert [m.match_id for m in twins([following, sunday])] == ["1"] and twins.skipped == 1


def test_event_stored_under_another_year_is_not_added_again(match_factory):
    when = datetime(2022, 1, 3, 12, tzinfo=timezone.utc)
    near = _named(match_factory("a", "1", "2", "1"), "A One", "B Two", when)
    far = replace(near, match_id="b", scheduled_at=when.replace(year=2025))
    assert backfill.split_years([near, far], (date(2021, 12, 30), date(2022, 1, 8))) == ([near], [far])
    keep = backfill.LegacyTwinFilter([near], elsewhere=[far], provider_id=lambda m: {"b": "77", "c": "77"}.get(m.match_id))
    assert keep([replace(near, match_id="b"), replace(near, match_id="c"), replace(near, match_id="d")])[0].match_id == "d"
    assert keep.known_skipped == 2


@pytest.mark.parametrize("scenario", ["night", "day", "manual", "empty", "quota", "provider"])
def test_auto_run_backfills_at_night_after_an_empty_queue(monkeypatch, match_factory, tmp_path, scenario):
    legacy = _named(match_factory("hist-js:atp:1", "9", "8", "9"), "Ann Twin", "Bob Pair",
                    datetime(2022, 5, 16, 12, tzinfo=timezone.utc))
    sync_year_partition([legacy], tmp_path, 2022)
    recent = replace(legacy, match_id="hist-js:atp:2", scheduled_at=datetime(2025, 6, 2, 12, tzinfo=timezone.utc))
    sync_year_partition([recent], tmp_path, 2025)
    feed = tmp_path / "feed.json"
    feed.write_text('{"upcoming":[]}')
    for key, value in {
        "CDB_FILL_FEED": str(feed), "BLINQ_CDB_FILL_AUTO": "1",
        "BLINQ_SHARED_API_BUDGET_PURPOSE": "history",
        "BLINQ_SHARED_API_BUDGET_URL": "https://quota.example.test/reserve",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("BLINQ_HISTORY_BACKFILL_NOW", "true" if scenario == "manual" else "false")
    uploads = []

    class Store:
        def __init__(self, *_):
            pass

        def download(self):
            pass

        def upload_bundle(self, paths, **_):
            uploads.append({p.name for p in paths})

    class Provider:
        def __init__(self, **_):
            self.client = SimpleNamespace(close=lambda: None)
            self.request_count = 0
            self._shared_reservation = SimpleNamespace(reservations=0, last_budget=None)

        def matches_for_day(self, tour, day, historical):
            assert historical
            self.request_count += 1
            if day == date(2022, 5, 17) and scenario == "quota":
                raise RequestBudgetExceeded("Per-run request limit exhausted")
            if day == date(2022, 5, 17) and scenario == "provider":
                raise ProviderError("down")
            if tour == "wta" or scenario == "empty":
                return []
            when = datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc)
            fresh = _named(match_factory(f"n{day}", "1", "2", "1"), "New One", f"New {day:%B}", when)
            twin = _named(match_factory(f"t{day}", "3", "4", "3"), "Ann Twin", "Bob Pair", when)
            return [fresh, twin] if day == date(2022, 5, 18) else [fresh]

    monkeypatch.setattr(downloader, "ReleaseStore", Store)
    monkeypatch.setattr(downloader, "RapidTennisClient", Provider)
    monkeypatch.setattr(downloader, "provider_history_phase",
                        lambda _now: "day" if scenario in {"day", "manual"} else "night")
    monkeypatch.setattr(downloader, "settings", replace(downloader.settings, rapidapi_key="test"))
    monkeypatch.setattr("sys.argv", ["download", "--mode", "statistics", "--targeted-statistics",
                        "--publish", "--max-requests", "600", "--history-dir", str(tmp_path),
                        "--start", "2020-01-01", "--data-repository", "test/private"])
    downloader.main()
    report = json.loads((tmp_path / "download_report.json").read_bytes())
    done = json.loads((tmp_path / "download_progress.json").read_text())["completed_days"] if uploads else []
    stored = {m.match_id for m in load_partitions(tmp_path)}
    assert report["eligible_queue_empty"] == 1
    assert report["statistics_candidate_rows"] == 0
    if scenario == "day":
        assert not uploads and "backfill_days" not in report and report["used_calls"] == 0
        return
    expected_days = {"night": backfill.DAYS_PER_RUN, "manual": backfill.DAYS_PER_RUN, "empty": backfill.PROBE_DAYS}.get(scenario, 2)
    assert report["backfill_days"] == len(done) == expected_days
    assert "download_progress.json" in uploads[-1]
    assert len(uploads) == 1  # The whole block is one release write.
    if scenario == "empty":
        assert stored == {"hist-js:atp:1", "hist-js:atp:2"} and report["backfill_new_matches"] == 0
        return
    assert report["backfill_new_matches"] == expected_days == len(stored) - 2
    assert report["backfill_legacy_twins_skipped"] == 1
    if scenario in {"quota", "provider"}:
        assert "2022-05-17" not in done  # An unfinished day is asked again.
    assert bool(report.get("backfill_provider_error")) == (scenario == "provider")
