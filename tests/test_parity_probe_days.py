"""The optional Results probe must stay inside the API's betting-day window."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from scripts.confirm_prediction_publication import parity_probe_days


@pytest.mark.parametrize("instant, expected", [
    # The observed deploy was 00:18 CET on Nov 30, still the Nov 29 betting day.
    ("2026-11-29T23:18:00+00:00", ("2026-11-28", "2026-11-29")),
    ("2026-11-30T04:59:59.999999+00:00", ("2026-11-28", "2026-11-29")),
    ("2026-11-30T05:00:00+00:00", ("2026-11-29", "2026-11-30")),
    # Summer's local 06:00 boundary is 04:00 UTC, rather than winter's 05:00.
    ("2026-06-30T03:59:59+00:00", ("2026-06-28", "2026-06-29")),
    ("2026-06-30T04:00:00+00:00", ("2026-06-29", "2026-06-30")),
    # The skipped spring hour does not advance the betting day.
    ("2026-03-29T00:59:59+00:00", ("2026-03-27", "2026-03-28")),
    ("2026-03-29T01:00:00+00:00", ("2026-03-27", "2026-03-28")),
    ("2026-03-29T04:00:00+00:00", ("2026-03-28", "2026-03-29")),
    # Subtracting 24 elapsed hours here would incorrectly skip March 28.
    ("2026-03-29T04:30:00+00:00", ("2026-03-28", "2026-03-29")),
    # Both occurrences of 02:30 during the fall clock change are the same day.
    ("2026-10-25T00:30:00+00:00", ("2026-10-23", "2026-10-24")),
    ("2026-10-25T01:30:00+00:00", ("2026-10-23", "2026-10-24")),
    # Subtracting 24 elapsed hours here would incorrectly duplicate Oct 24.
    ("2026-10-25T04:30:00+00:00", ("2026-10-23", "2026-10-24")),
    ("2026-10-25T05:00:00+00:00", ("2026-10-24", "2026-10-25")),
])
def test_previous_and_current_eligible_betting_dates(instant, expected):
    assert parity_probe_days(datetime.fromisoformat(instant)) == expected


@pytest.mark.parametrize("zone", ["UTC", "Europe/Bratislava", "America/New_York"])
def test_input_timezone_does_not_change_the_betting_dates(zone):
    instant = datetime.fromisoformat("2026-11-29T23:18:00+00:00").astimezone(ZoneInfo(zone))
    assert parity_probe_days(instant) == ("2026-11-28", "2026-11-29")


def test_ambiguous_naive_probe_clock_is_rejected():
    with pytest.raises(ValueError, match="timezone-aware"):
        parity_probe_days(datetime(2026, 11, 30, 6))
