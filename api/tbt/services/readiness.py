"""Anonymous production readiness: dependency state only, never member content."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from tbt.services.feed import (
    _betting_day_key,
    _parse_utc_timestamp,
    _row_betting_day,
    read_serving_source_cached,
)

# One daily publication plus slack for a late morning run.
STALE_FEED_AFTER = timedelta(hours=30)


def feed_readiness(path: Path, *, now: datetime | None = None) -> dict:
    """Describe the serving feed as ok, degraded or unavailable."""
    now = now or datetime.now(timezone.utc)
    try:
        payload = read_serving_source_cached(path)
        stamp = payload.get("generated_at")
        if stamp is None:
            return {"status": "unavailable", "reason": "feed_missing"}
        generated = _parse_utc_timestamp(stamp, "generated_at")
    except (OSError, ValueError, TypeError):
        return {"status": "unavailable", "reason": "feed_unreadable"}

    today = _betting_day_key(now)
    has_today = any(_row_betting_day(row) == today for row in payload["upcoming"])
    result = {
        "status": "ok",
        "generated_at": generated.isoformat(),
        "age_minutes": max(0, int((now - generated).total_seconds() // 60)),
        "has_predictions_today": has_today,
    }
    if now - generated > STALE_FEED_AFTER:
        result.update(status="degraded", reason="feed_stale")
    elif not has_today:
        result.update(status="degraded", reason="no_predictions_today")
    return result


def build_readiness(feed: dict, storage_available: bool) -> tuple[dict, int]:
    """Zero predictions is degraded (200); a broken dependency is 503."""
    if not storage_available or feed["status"] == "unavailable":
        status, code = "unavailable", 503
    else:
        status, code = feed["status"], 200
    return {
        "status": status,
        "feed": feed,
        "storage": {"status": "ok" if storage_available else "unavailable"},
    }, code
