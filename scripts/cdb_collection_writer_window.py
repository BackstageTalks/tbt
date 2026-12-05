"""Plan a bounded CDB writer wait without borrowing the next provider day."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone

from tbt.providers.quota_clock import ROLLOVER_STOP_BEFORE, next_provider_reset, rollover_pause

WAIT_LIMIT = 3600
START_MARGIN = timedelta(minutes=5)


def wait_plan(now: datetime, explicit_cutoff: str) -> tuple[int, datetime, datetime]:
    if now.utcoffset() is None:
        raise ValueError("Writer collection time must be timezone aware")
    now = now.astimezone(timezone.utc)
    if rollover_pause(now):
        raise ValueError("CDB collection cannot start in the provider rollover pause")
    stop = next_provider_reset(now) - ROLLOVER_STOP_BEFORE
    if explicit_cutoff:
        cutoff = datetime.fromisoformat(explicit_cutoff.replace("Z", "+00:00"))
        if cutoff.utcoffset() is None:
            raise ValueError("CDB collection cutoff must be timezone aware")
        stop = min(stop, cutoff.astimezone(timezone.utc))
    latest_start = stop - START_MARGIN
    seconds = min(WAIT_LIMIT, int((latest_start - now).total_seconds()))
    if seconds < 1:
        raise ValueError("Not enough time left to wait for the CDB writer and start collection")
    return seconds, latest_start, stop


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cutoff", default="")
    args = parser.parse_args()
    seconds, latest_start, stop = wait_plan(datetime.now(timezone.utc), args.cutoff)
    print(f"{seconds} {int(latest_start.timestamp())} {stop.isoformat()}")


if __name__ == "__main__":
    main()
