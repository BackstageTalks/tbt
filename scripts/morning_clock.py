"""Local-time clock for a single pre-dawn BlinQ morning refresh.

Provider calls use the real wall clock; only selection and publication-day
eligibility are evaluated against the upcoming 06:01 Bratislava boundary.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo


def morning_publication_at(
    now: datetime, *, start_hour: int = 6, timezone_name: str = "Europe/Bratislava"
) -> datetime:
    if now.tzinfo is None:
        raise ValueError("Morning refresh clock requires an aware datetime")
    if not 0 <= start_hour <= 23:
        raise ValueError("start_hour must be 0..23")
    local = now.astimezone(ZoneInfo(timezone_name))
    # The 1-minute margin makes the rollover unambiguous for GitHub deploys,
    # including CET/CEST transitions.
    publish_local = local.replace(
        hour=start_hour, minute=1, second=0, microsecond=0
    )
    return publish_local.astimezone(timezone.utc)


def morning_selection_now(
    now: datetime, *, start_hour: int = 6, timezone_name: str = "Europe/Bratislava"
) -> datetime:
    """Select the upcoming betting day before 06:00, never backdate after it."""
    return max(
        now,
        morning_publication_at(
            now, start_hour=start_hour, timezone_name=timezone_name
        ),
    )


DEFAULT_PUBLICATION_NOT_BEFORE = "05:30"
EARLY_PUBLICATION_ENV = "TBT_MORNING_EARLY_PUBLICATION"
NOT_BEFORE_ENV = "TBT_MORNING_PUBLICATION_NOT_BEFORE"


def early_publication_enabled(environ=None) -> bool:
    """C-011 opt-in. Off by default: legacy 06:01 publication wait stays."""
    env = os.environ if environ is None else environ
    return str(env.get(EARLY_PUBLICATION_ENV, "")).strip().lower() == "true"


def _parse_not_before(value) -> tuple[int, int]:
    text = DEFAULT_PUBLICATION_NOT_BEFORE if value in (None, "") else str(value).strip()
    match = re.fullmatch(r"(\d{2}):(\d{2})", text)
    if not match:
        raise ValueError("publication not-before must be HH:MM")
    hour, minute = int(match.group(1)), int(match.group(2))
    # Bounded to [05:00, 06:00): never earlier than the feed's prepared
    # window and never after the 06:00 day switch.
    if not (5 <= hour < 6 and 0 <= minute <= 59):
        raise ValueError("publication not-before must be within 05:00-05:59")
    return hour, minute


def morning_publication_not_before(
    now: datetime, *, not_before=None, timezone_name: str = "Europe/Bratislava"
) -> datetime:
    """Earliest publication instant (default 05:30 local) for today's morning."""
    if now.tzinfo is None:
        raise ValueError("Morning refresh clock requires an aware datetime")
    if not_before is None:
        not_before = os.environ.get(NOT_BEFORE_ENV)
    hour, minute = _parse_not_before(not_before)
    local = now.astimezone(ZoneInfo(timezone_name))
    return local.replace(hour=hour, minute=minute, second=0, microsecond=0).astimezone(timezone.utc)


def morning_selection_delay(
    now: datetime, *, start_hour: int = 6, timezone_name: str = "Europe/Bratislava"
) -> float:
    """Legacy: seconds until the 06:01 selection boundary."""
    return max(
        0.0,
        (
            morning_publication_at(
                now, start_hour=start_hour, timezone_name=timezone_name
            ) - now
        ).total_seconds(),
    )


def morning_publication_delay(
    now: datetime, *, start_hour: int = 6, timezone_name: str = "Europe/Bratislava",
    not_before=None,
) -> float:
    """Seconds to pause before making the private candidate deployable.

    C-011: publication no longer waits for 06:01. It happens right after
    completion, but never before the configurable not-before (05:30 local).
    Selection stays at 06:01 via `morning_selection_now`.
    """
    if not 0 <= start_hour <= 23:
        raise ValueError("start_hour must be 0..23")
    gate = morning_publication_not_before(
        now, not_before=not_before, timezone_name=timezone_name
    )
    return max(0.0, (gate - now).total_seconds())


def morning_odds_gate_delay(
    now: datetime, *, lead_seconds: float = 15 * 60, start_hour: int = 6,
    timezone_name: str = "Europe/Bratislava", not_before=None, early=None,
) -> float:
    """Pre-odds wait: price at most `lead_seconds` before publication.

    Early mode anchors to the not-before instant; legacy mode to 06:01.
    """
    if early is None:
        early = early_publication_enabled()
    wait = (
        morning_publication_delay(now, start_hour=start_hour,
                                  timezone_name=timezone_name, not_before=not_before)
        if early else
        morning_selection_delay(now, start_hour=start_hour, timezone_name=timezone_name)
    )
    return max(0.0, wait - lead_seconds)
