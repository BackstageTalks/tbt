from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from scripts.download_tennis_history import _only_itf_denied
from tbt.providers.shared_budget import ItfDailyExhausted, SharedBudgetExhausted


DAY = datetime(2026, 12, 21, 21, 5, tzinfo=timezone.utc)
ITF = SimpleNamespace(tournament_level="ITF")
NORMAL = SimpleNamespace(tournament_level="ATP 250")
DENIAL = dict(reason="itf_daily_limit", global_remaining=1199, purpose_remaining=1199,
              itf_remaining=0, observed_at_utc=DAY.isoformat())


def test_only_confirmed_daytime_itf_can_be_skipped():
    exc = ItfDailyExhausted(denial=DENIAL)
    assert _only_itf_denied(exc, ITF, DAY)
    assert not _only_itf_denied(exc, NORMAL, DAY)
    assert not _only_itf_denied(SharedBudgetExhausted(denial=DENIAL), ITF, DAY)
    for hour in (22, 23):
        now = DAY.replace(hour=hour, minute=9)
        assert not _only_itf_denied(exc, ITF, now)
        night = ItfDailyExhausted(denial=dict(DENIAL, observed_at_utc=now.isoformat()))
        assert not _only_itf_denied(night, ITF, now)


@pytest.mark.parametrize("override", [
    {"reason": "unknown"}, {"reason": "global_limit"}, {"reason": "rollover"},
    {"purpose_remaining": 0}, {"purpose_remaining": 18}, {"global_remaining": 0},
    {"global_remaining": None}, {"itf_remaining": 1}, {"itf_remaining": False},
    {"observed_at_utc": None}, {"observed_at_utc": "2026-12-21T21:05:00"},
    {"observed_at_utc": DAY.replace(day=20).isoformat()},
])
def test_unverified_or_broader_denial_stops(override):
    exc = ItfDailyExhausted(denial={**DENIAL, **override})
    assert not _only_itf_denied(exc, ITF, DAY)


def test_skew_and_prior_denial():
    from datetime import timedelta
    from scripts.download_tennis_history import _record_budget_stop

    exc = ItfDailyExhausted(denial=DENIAL)
    for offset in (-61, -60, 60, 61):
        assert _only_itf_denied(exc, ITF, DAY + timedelta(seconds=offset)) == (abs(offset) <= 60)
    report = {"budget_denial": DENIAL}
    unknown = SharedBudgetExhausted("Shared Tennis API budget exhausted")
    assert _record_budget_stop(report, unknown) == "unknown"
    assert report["budget_denial"]["reason"] == "unknown"
    assert report["prior_itf_denial"] == DENIAL
    assert report["budget_stopped"] == 1
