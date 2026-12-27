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


@pytest.mark.parametrize("scenario", ["night", "day", "manual", "empty", "adaptive_empty", "quota", "provider"])
def test_auto_run_backfills_at_night_after_an_empty_queue(monkeypatch, match_factory, tmp_path, scenario):
    adaptive = scenario == "adaptive_empty"
    if adaptive:
        scenario = "empty"
    if adaptive or scenario in ("manual", "day"):
        samples = tmp_path / "yield.json"
        samples.write_text(json.dumps([["1", "night", {}, [30, 0]], ["2", "night", {}, [30, 0]]]))
        monkeypatch.setenv("CDB_YIELD_INPUT", str(samples))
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
    monkeypatch.setattr(backfill, "next_rescan", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(backfill, "thin_block", lambda *_args, **_kwargs: None)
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
    if adaptive:
        assert report["api_pro"]["runs"] == 2
        expected_days = report["calendar_trial_days"]
        assert expected_days == 5
    if scenario == "manual":
        assert "api_pro" not in report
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


def test_recent_rescans_come_first_then_new_days_then_older_rescans():
    today = date(2025, 1, 4)
    task, days = backfill.next_task({}, today)
    assert task == "rescan" and days == [date(2025, 1, 3), date(2025, 1, 2), date(2025, 1, 1)]
    recent = {"fact_days": _days(date(2025, 1, 1), date(2025, 1, 3))}
    assert backfill.next_task(recent, today) == ("collect", backfill.next_block([]))
    everything = {**recent, "completed_days": _days(backfill.BACKFILL_START, backfill.BACKFILL_END)}
    task, days = backfill.next_task(everything, today)
    assert task == "rescan" and days[0] == date(2024, 12, 31) and len(days) == backfill.DAYS_PER_RUN
    everything["fact_days"] = _days(backfill.BACKFILL_START, date(2025, 1, 3))
    assert backfill.next_task(everything, today) == (None, None)


def _finished(match, event):
    return replace(match, provider_payload={
        "id": event, "_tbt_provider_event_id": event, "status": {"type": "finished", "code": 100},
        "homeScore": {"period1": 6, "period2": 6}, "awayScore": {"period1": 1, "period2": 2},
        "time": {"period1": 1800, "period2": 1900}})


def test_rescan_fills_gaps_and_never_replaces(match_factory):
    ident = lambda match: (match.provider_payload or {}).get("_tbt_provider_event_id")
    base = match_factory("a", "1", "2", "1")
    empty = replace(base, stats={"p1_aces": 4.0}, provider_payload={"_tbt_provider_event_id": "10"})
    scored = replace(base, match_id="b", stats={"p1_set1_games": 7.0}, provider_payload={"_tbt_provider_event_id": "11"})
    changed = replace(base, match_id="c", stats={}, provider_payload={"_tbt_provider_event_id": "12"})
    fresh = {"p1_set1_games": 6.0, "p2_set1_games": 1.0, "p1_aces": 9.0}
    rows = [_finished(replace(base.swapped(), stats={"p2_set1_games": 6.0, "p1_set1_games": 1.0, "p2_aces": 9.0}), "10"),
            _finished(replace(base, stats=fresh), "11"),
            _finished(replace(base, stats=fresh, winner_id="2"), "12"),
            _finished(replace(base, stats=fresh), "13")]

    class Provider:
        def matches_for_day(self, tour, day, historical):
            if day.day == 2:
                raise RequestBudgetExceeded("stop")
            return rows if tour == "atp" else []

    progress, years, counts = {}, set(), {}
    with pytest.raises(RequestBudgetExceeded):
        backfill.rescan_days(Provider(), [empty, scored, changed], [date(2025, 3, 3), date(2025, 3, 2)], progress,
                             provider_id=ident, years=years, counts=counts)
    assert empty.stats == {"p1_aces": 4.0, "p1_set1_games": 6.0, "p2_set1_games": 1.0}
    assert empty.provider_payload["_tbt_match_facts"]["set_seconds"] == [1800, 1900]
    assert scored.stats == {"p1_set1_games": 7.0} and "_tbt_match_facts" in scored.provider_payload
    assert changed.stats == {} and "_tbt_match_facts" not in changed.provider_payload
    assert progress["fact_days"] == ["2025-03-03"] and years == {base.scheduled_at.year}
    assert counts == {"days": 1, "events": 4, "filled": 2, "unknown": 1}


def test_rescanned_partition_is_listed_for_the_independent_readback(monkeypatch, match_factory, tmp_path):
    row = replace(match_factory("a", "1", "2", "1"), stats={},
                  provider_payload={"id": "10", "_tbt_provider_event_id": "10"})
    sync_year_partition([row], tmp_path, row.scheduled_at.year)
    feed = tmp_path / "feed.json"
    feed.write_text('{"upcoming":[]}')
    for key, value in {"CDB_FILL_FEED": str(feed), "BLINQ_CDB_FILL_AUTO": "1",
                       "BLINQ_SHARED_API_BUDGET_PURPOSE": "history",
                       "BLINQ_SHARED_API_BUDGET_URL": "https://quota.example.test/reserve"}.items():
        monkeypatch.setenv(key, value)

    class Store:
        def __init__(self, *_):
            pass

        def download(self):
            pass

        def upload_bundle(self, paths, **_):
            pass

    class Provider:
        def __init__(self, **_):
            self.client = SimpleNamespace(close=lambda: None)
            self.request_count = 0
            self._shared_reservation = SimpleNamespace(reservations=0, last_budget=None)

    def fill(_provider, matches, _days, _progress, *, provider_id, years, counts):
        matches[0].stats = {"p1_set1_games": 6.0}
        years.add(matches[0].scheduled_at.year)
        counts.update(days=1, filled=1)

    monkeypatch.setattr(downloader, "ReleaseStore", Store)
    monkeypatch.setattr(downloader, "RapidTennisClient", Provider)
    monkeypatch.setattr(downloader, "rescan_days", fill)
    monkeypatch.setattr(downloader, "next_task", lambda *_: ("rescan", [date(2025, 1, 2)]))
    monkeypatch.setattr(downloader, "provider_history_phase", lambda _now: "night")
    # The stored row itself must not enter the statistics queue here.
    monkeypatch.setattr(downloader, "_statistics_candidates",
                        lambda *_a, **_k: ([], {"candidate_rows": 0, "already_quality_ready": 0}))
    monkeypatch.setattr(downloader, "settings", replace(downloader.settings, rapidapi_key="test"))
    monkeypatch.setattr("sys.argv", ["download", "--mode", "statistics", "--targeted-statistics", "--publish",
                        "--max-requests", "600", "--history-dir", str(tmp_path), "--start", "2020-01-01",
                        "--data-repository", "test/private"])
    downloader.main()
    expected = json.loads((tmp_path / "statistics_expected.json").read_bytes())
    assert expected["years"] == [row.scheduled_at.year]
    assert load_partitions(tmp_path)[0].stats == {"p1_set1_games": 6.0}


def test_rescan_completes_partial_facts_and_refuses_a_score_against_the_winner(match_factory):
    base = match_factory("a", "1", "2", "1")
    partial = replace(base, stats={}, provider_payload={"_tbt_match_facts": {"schema": 1, "season_id": 5}})
    fresh = _finished(replace(base, stats={"p1_sets_won": 2.0, "p2_sets_won": 0.0}), "10")
    assert backfill.add_missing(partial, fresh) and not backfill.add_missing(partial, fresh)
    assert partial.provider_payload["_tbt_match_facts"]["season_id"] == 5
    assert partial.provider_payload["_tbt_match_facts"]["set_seconds"] == [1800, 1900]
    empty = replace(base, stats={}, provider_payload={})
    wrong = _finished(replace(base, stats={"p1_sets_won": 0.0, "p2_sets_won": 2.0}), "10")
    assert not backfill.add_missing(empty, wrong) and empty.stats == {} and empty.provider_payload == {}


def test_lost_recent_days_are_collected_once_and_first(match_factory):
    today = date(2026, 12, 23)
    def rows(day, count):
        when = datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc)
        return [replace(match_factory(f"{day}-{n}", "1", "2", "1"), scheduled_at=when) for n in range(count)]
    lost = {date(2026, 12, 12): 69, date(2026, 11, 21): 22, date(2026, 11, 22): 1, date(2026, 11, 23): 0}
    matches, day = [], backfill.THIN_FIRST
    while day <= today:
        matches += rows(day, lost.get(day, 0 if day > date(2026, 12, 20) else backfill.THIN_ROWS))
        day += timedelta(1)
    block = (date(2026, 11, 21), date(2026, 11, 23))
    assert backfill.next_task({}, today, matches) == ("collect", block)
    # Legacy rows do not make a day complete.
    legacy = [replace(row, match_id=f"hist-js:{row.match_id}") for row in rows(date(2026, 11, 22), 200)]
    assert backfill.thin_block(matches + legacy, {}, today) == block
    # A collected day is never asked again, however quiet it was.
    done = {"completed_days": _days(*block)}
    assert backfill.thin_block(matches, done, today) == (date(2026, 12, 12), date(2026, 12, 12))
    done["completed_days"].append("2026-12-12")
    assert backfill.thin_block(matches, done, today) is None
    assert backfill.next_task(done, today, matches)[0] == "rescan"
