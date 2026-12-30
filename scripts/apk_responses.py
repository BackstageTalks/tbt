"""Offline daily APK response counter. Input is a complete, disjoint UTC day.

Project at source to JSONL with ONLY day, path (no query), method, status,
body_bytes and completed. Never export access logs or request identifiers.
Replace the day atomically on replay, never add snapshots. Missing partitions
are unknown. A complete response cannot prove a client save or installation.
"""
import json
import sys
from datetime import date

SIZES = {"/assets/app/BlinQ-1.0.2.apk": 3988045}


def aggregate(day, lines):
    if date.fromisoformat(day).isoformat() != day:
        raise ValueError("Invalid day")
    counts = dict.fromkeys(SIZES, 0)
    seen = False
    for line in lines:
        row = json.loads(line)
        if (type(row) is not dict or set(row) != {
                "day", "path", "method", "status", "body_bytes", "completed"}
                or row["day"] != day or row["path"] not in SIZES
                or type(row["status"]) is not int or type(row["body_bytes"]) is not int
                or type(row["completed"]) is not bool or type(row["method"]) is not str):
            raise ValueError("Invalid projection")
        seen = True
        path = row["path"]
        if (row["method"] == "GET" and row["status"] == 200
                and row["completed"] and row["body_bytes"] == SIZES[path]):
            counts[path] += 1
    if not seen:
        raise ValueError("No evidence")
    return {"utc_day": day, "full_responses": counts}


if __name__ == "__main__":
    try:
        print(json.dumps(aggregate(sys.argv[1], sys.stdin)))
    except (IndexError, ValueError, TypeError):
        sys.exit("Missing or invalid APK partition")
