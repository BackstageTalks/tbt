from datetime import datetime, timezone

from api.tbt.providers.quota_clock import BRATISLAVA, daytime_collection_ceiling


def test_local_hourly_caps_in_winter_and_summer():
    for month in (1, 7):
        for hour, expected in enumerate((0, 5700, 6660, 7620, 8580, 9540, 10500, 11166,
                                         11833, 12500, 13166, 13833, 14500, 14500), start=10):
            local = datetime(2026, month, 8, hour, 0, tzinfo=BRATISLAVA)
            assert daytime_collection_ceiling(local.astimezone(timezone.utc)) == expected


def test_history_and_itf_share_stage_with_refresh():
    import pytest
    from api.tbt.providers.shared_budget import calculate, SharedBudgetExhausted

    now = datetime(2026, 12, 8, 11, tzinfo=BRATISLAVA)
    ledger, _ = calculate(None, "refresh", 3000, now=now)
    ledger, _ = calculate(ledger, "history", 2699, staged=True, now=now)
    ledger, _ = calculate(ledger, "itf", 1, staged=True, now=now)
    for purpose in ("history", "itf"):
        with pytest.raises(SharedBudgetExhausted):
            calculate(ledger, purpose, 1, staged=True, now=now)
    ledger, _ = calculate(ledger, "refresh", 1, now=now)
    _, result = calculate(ledger, "history", 959, staged=True, now=now.replace(hour=12))
    assert result["global_spent"] == 6660
