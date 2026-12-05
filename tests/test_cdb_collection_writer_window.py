from datetime import datetime, timezone


import pytest

from scripts.cdb_collection_writer_window import wait_plan


def at(hour, minute, day=5):
    return datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc)


def test_midday_and_night_budget_waits_remain_bounded():
    assert wait_plan(at(19, 0), "2026-12-05T21:30:00+00:00") == (
        3600, at(21, 25), at(21, 30)
    )
    assert wait_plan(at(2, 30, day=6), "2026-12-06T03:00:00Z") == (
        1500, at(2, 55, day=6), at(3, 0, day=6)
    )


def test_evening_wait_stops_before_window_start_margin_and_cannot_roll_over():
    assert wait_plan(at(21, 20), "2026-12-05T21:30:00Z") == (
        300, at(21, 25), at(21, 30)
    )
    with pytest.raises(ValueError, match="Not enough time"):
        wait_plan(at(21, 25), "2026-12-05T21:30:00Z")
    assert wait_plan(at(22, 0), "") == (120, at(22, 2), at(22, 7))
    with pytest.raises(ValueError, match="rollover pause"):
        wait_plan(at(22, 9), "")


def test_invalid_or_unaware_cutoff_never_authorizes_a_writer_wait():
    with pytest.raises(ValueError):
        wait_plan(at(15, 30), "bad")
    with pytest.raises(ValueError, match="timezone aware"):
        wait_plan(at(15, 30), "2026-12-05T21:30:00")
    with pytest.raises(ValueError, match="timezone aware"):
        wait_plan(at(15, 30).replace(tzinfo=None), "")
