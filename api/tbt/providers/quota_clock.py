"""One fixed UTC clock for the TennisAPI quota and its planning windows."""
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

PROVIDER_RESET_UTC = time(22, 9)
BRATISLAVA = ZoneInfo("Europe/Bratislava")
PROVIDER_BUDGET_WINDOW = f"provider_day_{PROVIDER_RESET_UTC:%H_%M}_utc"
PROVIDER_DAY_WINDOW = PROVIDER_BUDGET_WINDOW
ROLLOVER_STOP_BEFORE = timedelta(minutes=2)
ROLLOVER_RESUME_AFTER = timedelta(minutes=1)
NIGHT_HISTORY_CAP = 10_000
# Shared capacity night history must leave for morning and daytime predictions.
DAYTIME_PROTECTED_REQUESTS = 4_500  # 14,500 shared ceiling minus the night cap
DAYTIME_LIVE_RESERVE = 3_000  # owner: about 3 000 requests cover the daily essentials
NIGHT_START_DELAY = timedelta(minutes=21)  # 22:30 UTC
HISTORY_DAY_STOP_BEFORE = ROLLOVER_STOP_BEFORE  # 22:07 UTC
MORNING_OFFER_SK = time(5, 15)
MORNING_PROTECTED_SK = time(4)
MORNING_PROTECTED_UTC_LATEST = time(3)


def _utc(instant: datetime) -> datetime:
    if instant.utcoffset() is None:
        raise ValueError("Provider budget timestamps must be timezone-aware")
    return instant.astimezone(timezone.utc)


def provider_day_start(instant: datetime) -> datetime:
    utc = _utc(instant)
    edge = datetime.combine(utc.date(), PROVIDER_RESET_UTC, timezone.utc)
    return edge if utc >= edge else edge - timedelta(days=1)


def next_provider_reset(instant: datetime) -> datetime:
    return provider_day_start(instant) + timedelta(days=1)


def rollover_pause(instant: datetime) -> bool:
    """Pause [reset − 2 min, reset + 1 min), regardless of client purpose."""
    utc = _utc(instant)
    start = provider_day_start(utc)
    upcoming = start + timedelta(days=1)
    return utc < start + ROLLOVER_RESUME_AFTER or utc >= upcoming - ROLLOVER_STOP_BEFORE


def rollover_pause_message() -> str:
    sample = datetime.combine(datetime(2000, 1, 1).date(), PROVIDER_RESET_UTC)
    return (f"Provider rollover safety stop: "
            f"{sample - ROLLOVER_STOP_BEFORE:%H:%M}–"
            f"{sample + ROLLOVER_RESUME_AFTER:%H:%M} UTC")


def morning_offer_start(instant: datetime) -> datetime:
    betting_day = next_provider_reset(instant).date()
    return datetime.combine(betting_day, MORNING_OFFER_SK, BRATISLAVA).astimezone(timezone.utc)


def nightly_history_window(instant: datetime) -> tuple[datetime, datetime]:
    """History runs 22:30 UTC to 04:00 SK, never later than 03:00 UTC."""
    start = provider_day_start(instant)
    betting_day = (start + timedelta(days=1)).date()
    local_stop = datetime.combine(betting_day, MORNING_PROTECTED_SK, BRATISLAVA)
    utc_stop = datetime.combine(betting_day, MORNING_PROTECTED_UTC_LATEST, timezone.utc)
    return start + NIGHT_START_DELAY, min(local_stop.astimezone(timezone.utc), utc_stop)


def daytime_history_cutoff(instant: datetime) -> datetime:
    return next_provider_reset(instant) - HISTORY_DAY_STOP_BEFORE


def history_window(instant: datetime) -> str:
    """Describe hard reservation phase; cron also requires morning publication."""
    utc = _utc(instant)
    night_start, night_end = nightly_history_window(utc)
    if night_start <= utc < night_end:
        return "night"
    if morning_offer_start(utc) <= utc < daytime_history_cutoff(utc):
        return "day"
    return "protected"


def budget_notice_window(instant: datetime) -> tuple[datetime, datetime, datetime]:
    """Dispatcher lead, alert target and exclusive catch-up limit, all UTC."""
    reset = next_provider_reset(instant)
    return (reset - timedelta(minutes=84), reset - timedelta(minutes=79),
            reset - timedelta(minutes=63))


def daytime_collection_ceiling(instant: datetime) -> int:
    """Cumulative provider-day spending allowed for a daytime history request.

    The external cron decides when to collect. Only a share for the day's own
    predictions and results is kept back, and it is released in the evening.
    """
    late = _utc(instant).astimezone(BRATISLAVA).hour >= 22
    return 14_500 if late else 14_500 - DAYTIME_LIVE_RESERVE
