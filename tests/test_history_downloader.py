from dataclasses import replace
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from download_tennis_history import download_days, merge_match
import history_download_budget as local_budget
from history_download_budget import LocalRequestBudget, reserve_allocation
from tbt.providers.budget import RequestBudgetExceeded


def test_cancelled_runs_keep_reserved_allowance():
    # Unused reservations stay committed until 22:09 UTC, never for 28 hours.
    now = datetime(2026, 9, 5, 16, 0, tzinfo=timezone.utc)
    ledger, granted = reserve_allocation({}, 9000, now)
    assert granted == 9000
    ledger, granted = reserve_allocation(ledger, 5000, now)
    assert granted == 5000
    ledger, granted = reserve_allocation(ledger, 1000, now)
    assert granted == 500
    assert reserve_allocation(ledger, 1000, now)[1] == 0
    with pytest.raises(RequestBudgetExceeded):
        reserve_allocation(ledger, 5000, datetime(2026, 9, 5, 22, 8, tzinfo=timezone.utc))
    assert reserve_allocation(
        ledger, 5000, datetime(2026, 9, 5, 22, 10, tzinfo=timezone.utc)
    )[1] == 5000


def test_local_budget_is_shared_across_instances_and_restarts(monkeypatch, tmp_path):
    fixed = datetime(2026, 12, 1, 17, 6, tzinfo=timezone.utc)
    monkeypatch.setattr(local_budget, "time", SimpleNamespace(
        time=lambda: fixed.timestamp(), monotonic=local_budget.time.monotonic,
    ))
    path = tmp_path / "budget.sqlite"
    first = LocalRequestBudget(path, limit=2)
    second = LocalRequestBudget(path, limit=2)
    first()
    second()
    first.close()
    with pytest.raises(RequestBudgetExceeded, match="allowance exhausted"):
        second()
    second.close()
    resumed = LocalRequestBudget(path, limit=2)
    with pytest.raises(RequestBudgetExceeded, match="allowance exhausted"):
        resumed()
    resumed.close()


def test_incomplete_day_is_retried_without_duplicate_rows(match_factory):
    class Provider:
        request_count = 0
        stop = True
        def matches_for_day(self, tour, day, historical):
            self.request_count += 1
            if tour == "wta" and self.stop:
                raise RequestBudgetExceeded()
            return [match_factory(tour, "A", "B", "A", tour=tour)]
    provider = Provider()
    matches, progress = {}, {"completed_days": []}
    day = date(2025, 1, 1)
    with pytest.raises(RequestBudgetExceeded):
        download_days(provider, matches, progress, day, day, lambda *a: None)
    assert progress["completed_days"] == []
    provider.stop = False
    download_days(provider, matches, progress, day, day, lambda *a: None)
    assert len(matches) == 2
    assert progress["completed_days"] == ["2025-01-01"]
    calls = provider.request_count
    download_days(provider, matches, progress, day, day, lambda *a: None)
    assert provider.request_count == calls


def test_cross_year_provider_correction_preserves_frozen_original(match_factory):
    old_time = datetime(2024, 12, 31, 23, tzinfo=timezone.utc)
    new_time = datetime(2025, 1, 1, 1, tzinfo=timezone.utc)
    old = replace(
        match_factory("old", "A", "B", "A"),
        scheduled_at=old_time,
        provider_payload={"_tbt_provider_event_id": "event-123"},
    )
    incoming = replace(
        old,
        match_id="new",
        scheduled_at=new_time,
        provider_payload={"_tbt_provider_event_id": "event-123"},
    )

    class Provider:
        request_count = 0
        def matches_for_day(self, tour, day, historical):
            self.request_count += 1
            return [incoming] if tour == "atp" else []

    matches = {old.match_id: old}
    progress = {"completed_days": []}
    checkpoints = []
    download_days(
        Provider(),
        matches,
        progress,
        new_time.date(),
        new_time.date(),
        lambda years, publish=False: checkpoints.append((set(years), publish)),
    )

    # An incoming rekey/reschedule is not a correction that may mutate the
    # original CDB identity. There must be no dirty canonical partitions.
    # The completed-day progress callback can checkpoint with zero dirty years.
    assert checkpoints == [(set(), False)]
    assert list(matches) == ["old"]
    only = next(iter(matches.values()))
    assert only.scheduled_at == old_time
    assert progress["completed_days"] == ["2025-01-01"]


def test_merge_preserves_statistics_when_provider_changes_orientation(match_factory):
    old = match_factory("m", "A", "B", "A")
    old.stats = {"p1_service_points_won": .7, "p2_service_points_won": .6}
    incoming = old.swapped()
    incoming.stats = {}
    merged = merge_match(old, incoming)
    assert merged.stats == {"p1_service_points_won": .6, "p2_service_points_won": .7}


def test_invalid_ledger_fails_closed():
    fixed = datetime(2026, 12, 1, 17, 6, tzinfo=timezone.utc)
    with pytest.raises(ValueError, match="Unsupported request ledger schema"):
        reserve_allocation({"schema": 99}, 1000, now=fixed)


def test_reopen_history_gap_days_for_missing_partition(match_factory):
    from download_tennis_history import reopen_history_gap_days
    progress = {"completed_days": ["2026-01-01", "2026-01-02", "2025-12-31"]}
    result = reopen_history_gap_days({}, progress, date(2026, 1, 1), date(2026, 1, 2), {2025})
    assert result["missing_partition_years"] == [2026]
    assert result["partial_partition_years"] == []
    assert sorted(result["reopened_days"]) == ["2026-01-01", "2026-01-02"]
    assert progress["completed_days"] == ["2025-12-31"]


def test_reopen_history_gap_days_for_catastrophically_partial_partition(match_factory):
    from download_tennis_history import reopen_history_gap_days
    completed = [f"2026-01-{day:02d}" for day in range(1, 21)]
    progress = {"completed_days": completed.copy()}
    match = replace(
        match_factory("m1", "A", "B", "A"),
        scheduled_at=datetime(2026, 1, 20, 12, tzinfo=timezone.utc),
    )
    result = reopen_history_gap_days(
        {match.match_id: match}, progress, date(2026, 1, 1), date(2026, 1, 20), {2026}
    )
    assert result["missing_partition_years"] == []
    assert result["partial_partition_years"] == [2026]
    assert len(result["reopened_days"]) == 19
    assert progress["completed_days"] == ["2026-01-20"]


def test_reopen_history_gap_days_does_not_touch_healthy_partition(match_factory):
    from download_tennis_history import reopen_history_gap_days
    completed = [f"2026-01-{day:02d}" for day in range(1, 21)]
    matches = {}
    for day in range(1, 16):
        match = replace(
            match_factory(f"m{day}", f"A{day}", f"B{day}", f"A{day}"),
            scheduled_at=datetime(2026, 1, day, 12, tzinfo=timezone.utc),
        )
        matches[match.match_id] = match
    progress = {"completed_days": completed.copy()}
    result = reopen_history_gap_days(matches, progress, date(2026, 1, 1), date(2026, 1, 20), {2026})
    assert result["partial_partition_years"] == []
    assert result["reopened_days"] == []
    assert progress["completed_days"] == completed


def test_history_monthly_category_prefetch_preserves_original_daily_work():
    class Provider:
        request_count = 0
        batches = []
        calls = []
        calendar_batch_metrics = {"invalid_responses": 0}
        def prefetch_calendar_categories(self, days):
            self.batches.append([d.isoformat() for d in days])
            self.request_count += 1
            return len(days)
        def matches_for_day(self, tour, day, historical):
            self.calls.append((tour, day.isoformat(), historical))
            return []
    provider = Provider()
    progress = {"completed_days": []}
    download_days(provider, {}, progress, date(2026, 11, 1),
                  date(2026, 11, 5), lambda *args: None)
    assert provider.batches[0] == [
        "2026-11-05", "2026-11-04", "2026-11-03",
        "2026-11-02", "2026-11-01"]
    assert len(provider.calls) == 10
    assert all(call[2] is True for call in provider.calls)
    assert progress["completed_days"] == [
        "2026-11-01", "2026-11-02", "2026-11-03",
        "2026-11-04", "2026-11-05"]


def test_history_monthly_prefetch_propagates_shared_budget_stop():
    class Provider:
        request_count = 0
        calendar_batch_metrics = {"invalid_responses": 0}
        def prefetch_calendar_categories(self, days):
            raise RequestBudgetExceeded("shared reserve exhausted")
        def matches_for_day(self, tour, day, historical):
            raise AssertionError("daily work must not run after global quota stop")
    progress = {"completed_days": []}
    with pytest.raises(RequestBudgetExceeded, match="shared reserve exhausted"):
        download_days(Provider(), {}, progress, date(2026, 11, 1),
                      date(2026, 11, 2), lambda *args: None)
    assert progress["completed_days"] == []


def test_history_monthly_provider_error_falls_back_to_daily():
    from tbt.errors import ProviderError

    class Provider:
        request_count = 0
        calendar_batch_metrics = {"invalid_responses": 0}
        calls = []
        def prefetch_calendar_categories(self, days):
            raise ProviderError("optional monthly calendar unavailable")
        def matches_for_day(self, tour, day, historical):
            self.calls.append((tour, day.isoformat(), historical))
            return []
    provider = Provider()
    progress = {"completed_days": []}
    download_days(provider, {}, progress, date(2026, 11, 1),
                  date(2026, 11, 2), lambda *args: None)
    assert len(provider.calls) == 4
    assert all(row[2] is True for row in provider.calls)
    assert progress["completed_days"] == ["2026-11-01", "2026-11-02"]

def test_2016_native_backfill_does_not_rewrite_2026_ambiguous_cdb_rows(match_factory):
    """History checkpoints include only the new year, preserving ITF collisions."""
    old1 = replace(
        match_factory("itf-1", "A", "B", "A", tour="wta"),
        scheduled_at=datetime(2026, 10, 23, 18, 55, tzinfo=timezone.utc),
        provider_payload={"_tbt_provider_event_id": "ambiguous-itf"},
    )
    old2 = replace(
        match_factory("itf-2", "C", "D", "C", tour="wta"),
        scheduled_at=old1.scheduled_at,
        provider_payload={"_tbt_provider_event_id": "ambiguous-itf"},
    )
    final = replace(
        match_factory("wimbledon-2016", "Serena", "Kerber", "Serena", tour="wta"),
        scheduled_at=datetime(2016, 7, 9, 12, tzinfo=timezone.utc),
        provider_payload={"_tbt_provider_event_id": "7115726"},
    )

    class Provider:
        request_count = 0
        def matches_for_day(self, tour, day, historical):
            self.request_count += 1
            return [final] if tour == "wta" else []

    records = {old1.match_id: old1, old2.match_id: old2}
    progress = {"completed_days": []}
    checkpoints = []
    download_days(
        Provider(), records, progress, date(2016, 7, 9), date(2016, 7, 9),
        lambda years, publish=False: checkpoints.append((set(years), publish))
    )
    assert len(records) == 3
    assert {record.match_id for record in records.values()
            if record.scheduled_at.year == 2026} == {"itf-1", "itf-2"}
    assert checkpoints == [({2016}, False)]
    assert progress["completed_days"] == ["2016-07-09"]
