from datetime import datetime, timezone

import pytest

from scripts.cdb_opening_budget import opening_balance


@pytest.mark.parametrize("hour,left,available,reason", [
    (14, 2842, 0, "prediction_reserve"),
    (14, 3000, 0, "prediction_reserve"),
    (14, 3001, 1, "subject_to_other_limits"),
    (14, 0, 0, "global_ceiling"),
    (21, 2842, 2842, "subject_to_other_limits"),
])
def test_opening(hour, left, available, reason):
    result = opening_balance(left, datetime(2026, 12, 21, hour, tzinfo=timezone.utc))
    assert result["constraint"] == reason
    assert result["daytime_headroom"] == available


def test_night_is_separate():
    assert opening_balance(8000, datetime(2026, 12, 21, 1, tzinfo=timezone.utc)) == {
        "phase": "night", "global_remaining": 8000}
