from datetime import datetime, timezone

import pytest

from api.tbt.providers.quota_clock import BRATISLAVA, daytime_collection_ceiling


def test_daytime_ceiling_keeps_live_reserve_until_evening():
    for month in (1, 7):
        for hour in range(24):
            local = datetime(2026, month, 8, hour, 0, tzinfo=BRATISLAVA)
            assert daytime_collection_ceiling(local.astimezone(timezone.utc)) == (14500 if hour >= 22 else 11500)


def test_collection_starts_after_morning_and_never_takes_the_live_reserve():
    from api.tbt.providers.shared_budget import calculate, SharedBudgetExhausted

    with pytest.raises(SharedBudgetExhausted, match="permitted window"):
        calculate(None, "history", 1, staged=True, now=datetime(2026, 12, 8, 5, tzinfo=BRATISLAVA))
    now = datetime(2026, 12, 8, 8, tzinfo=BRATISLAVA)
    ledger, _ = calculate(None, "refresh", 3000, now=now)
    for amount in (3000, 3000, 2499):
        ledger, _ = calculate(ledger, "history", amount, staged=True, now=now)
    ledger, _ = calculate(ledger, "itf", 1, staged=True, now=now)
    for purpose in ("history", "itf"):
        with pytest.raises(SharedBudgetExhausted, match="hourly allocation"):
            calculate(ledger, purpose, 1, staged=True, now=now)
    _, result = calculate(ledger, "refresh", 3000, now=now)
    assert result["global_spent"] == 14500
