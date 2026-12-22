from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from tbt.data.atp_rank_history import ATPRankHistory
from tbt.data.current_rank_snapshots import KEEP_WEEKS, MIN_ROWS, add_weekly_snapshot
from tbt.data.wta_rank_history import WTARankHistory

MONDAY = datetime(2026, 12, 21, 9, tzinfo=timezone.utc)


def tour_list(**ranks):
    named = [{"id": pid, "name": f"Player {pid}", "rank": rank, "ranking_points": 5000 - rank,
              "best_rank": 1} for pid, rank in ranks.items()]
    filler = [{"id": f"x{i}", "name": f"Filler {i}", "rank": 1000 + i} for i in range(MIN_ROWS)]
    return named + filler


def match(tour, day, p1="a", p2="b"):
    return SimpleNamespace(tour=tour, scheduled_at=datetime(2026, 12, day, 12, tzinfo=timezone.utc),
                           player1_id=p1, player1_name=f"Player {p1}",
                           player2_id=p2, player2_name=f"Player {p2}")


def archive(cls, **kwargs):
    old = date(2026, 6, 8)
    return cls([{"date": old, "rank": 30, "points": 900, "name": "Player a", "sackmann_player_id": "1"},
                {"date": old, "rank": 40, "points": 800, "name": "Player b", "sackmann_player_id": "2"}],
               **kwargs)


@pytest.mark.parametrize("tour,cls", [("atp", ATPRankHistory), ("wta", WTARankHistory)])
def test_expired_archive_continues_with_the_dated_list(tour, cls):
    history = archive(cls)
    assert history.features_for_match(match(tour, 22))[f"{tour}_hist_known_both"] == 0
    snapshots, status = add_weekly_snapshot(None, tour, tour_list(a=10, b=50), MONDAY)
    assert status == "stored"
    history.extend_with_current(snapshots)
    values = history.features_for_match(match(tour, 22))
    assert values[f"{tour}_hist_known_both"] == 1
    assert values[f"{tour}_hist_rank_advantage"] == pytest.approx(math.log1p(50) - math.log1p(10))
    # No list from four weeks earlier: momentum stays unknown, never invented.
    assert values[f"{tour}_hist_momentum_4w_known_both"] == 0


@pytest.mark.parametrize("tour,cls", [("atp", ATPRankHistory), ("wta", WTARankHistory)])
def test_list_is_never_used_for_its_own_day_or_earlier(tour, cls):
    history = archive(cls)
    history.extend_with_current(add_weekly_snapshot(None, tour, tour_list(a=10, b=50), MONDAY)[0])
    for day in (20, 21):
        assert history.features_for_match(match(tour, day))[f"{tour}_hist_known_both"] == 0


@pytest.mark.parametrize("tour,cls", [("atp", ATPRankHistory), ("wta", WTARankHistory)])
def test_archive_dates_are_never_rewritten(tour, cls):
    history = archive(cls)
    early = datetime(2026, 6, 8, 9, tzinfo=timezone.utc)
    snapshots, _ = add_weekly_snapshot(None, tour, tour_list(a=1, b=2), early)
    assert history.extend_with_current(snapshots) == 0


def test_wta_uses_the_identity_crosswalk_when_the_name_differs():
    history = archive(WTARankHistory, canonical_to_sackmann={"a": "1", "b": "2"})
    snapshots, _ = add_weekly_snapshot(None, "wta", tour_list(a=10, b=50), MONDAY)
    history.extend_with_current(snapshots)
    fixture = match("wta", 22)
    fixture.player1_name = "Married Name"
    assert history.features_for_match(fixture)["wta_hist_known_both"] == 1


def test_shared_name_is_not_guessed():
    rows = tour_list(a=10, b=50) + [{"id": "other", "name": "Player a", "rank": 300}]
    history = archive(ATPRankHistory)
    history.extend_with_current(add_weekly_snapshot(None, "atp", rows, MONDAY)[0])
    assert history.features_for_match(match("atp", 22))["atp_hist_known_both"] == 0


def test_first_list_of_the_week_is_kept_and_partial_lists_are_refused():
    first, _ = add_weekly_snapshot(None, "atp", tour_list(a=10, b=50), MONDAY)
    same, status = add_weekly_snapshot(first, "atp", tour_list(a=99, b=98), MONDAY + timedelta(days=3))
    assert status == "week_already_stored" and same == first
    partial, status = add_weekly_snapshot(first, "atp", tour_list(a=10)[:20], MONDAY + timedelta(days=7))
    assert status == "rejected_incomplete_list" and partial == first


def test_only_recent_weeks_are_stored():
    snapshots = None
    for week in range(KEEP_WEEKS + 4):
        snapshots, _ = add_weekly_snapshot(snapshots, "atp", tour_list(a=10, b=50), MONDAY + timedelta(weeks=week))
    assert len(snapshots["atp"]) == KEEP_WEEKS and snapshots["wta"] == []


def test_momentum_returns_once_enough_weeks_are_stored():
    snapshots = None
    for week, rank in enumerate((40, 35, 30, 20, 10)):
        snapshots, _ = add_weekly_snapshot(
            snapshots, "atp", tour_list(a=rank, b=50), MONDAY - timedelta(weeks=4 - week))
    history = archive(ATPRankHistory)
    history.extend_with_current(snapshots)
    values = history.features_for_match(match("atp", 22))
    assert values["atp_hist_momentum_4w_known_both"] == 1
    assert values["atp_hist_rank_momentum_4w_diff"] == pytest.approx(math.log1p(40) - math.log1p(10))
