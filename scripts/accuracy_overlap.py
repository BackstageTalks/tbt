"""Retire the old report only after verified daily runs and 48 hours of overlap."""
from datetime import datetime, timedelta, timezone
import json
import sys
from zoneinfo import ZoneInfo


def overlap_complete(runs, now):
    zone = ZoneInfo("Europe/Bratislava")
    completed = [
        datetime.fromisoformat(run["updatedAt"].replace("Z", "+00:00"))
        for run in runs if run["event"] == "schedule" and run["conclusion"] == "success"
        and run["headBranch"] == "main"
    ]
    days = {ended.astimezone(zone).date() for ended in completed}
    return any(now - ended >= timedelta(days=2)
               and ended.astimezone(zone).date() + timedelta(days=1) in days
               for ended in completed)


if __name__ == "__main__":
    print("true" if overlap_complete(json.load(sys.stdin), datetime.now(timezone.utc)) else "false")
