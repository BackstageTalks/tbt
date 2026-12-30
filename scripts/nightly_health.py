"""Nightly only: compare the local report with the durable reservation, read-only."""
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from daily_alert import alert
from tennis_state import State

REASONS = {"KEYS", "AUTH", "BLOCKED", "UNFINISHED", "READBACK", "COLLECTION", "EMPTY"}


def key_health(env):
    keys = [env.get(k, "").strip() for k in ("ASH", "ASH_B")]
    return "OK" if all(keys) and len(set(keys)) == 2 else "KEYS"


def verify(report, run_id, day, read, pause=time.sleep):
    status = report.get("status")
    if status == "already_claimed":
        row = read().get(day, {})
        if not row.get("finished") or not row.get("report") or row.get("used") is None:
            return "UNFINISHED"
        return "DUPLICATE"
    accounts = report.get("accounts")
    if status not in ("ok", "failed") or not isinstance(accounts, dict) or not accounts:
        return "READBACK"
    used = {k: v["calls"] for k, v in accounts.items()}
    if any(type(n) is not int or n < 0 for n in used.values()):
        return "READBACK"
    # The storage client already retries transient transport errors. Only a
    # missing or unfinished own receipt warrants one extra consistency read.
    for attempt in range(2):
        rows = [v for v in read().values() if v.get("run") == run_id]
        if len(rows) > 1:
            return "READBACK"
        if rows and rows[0].get("finished"):
            row = rows[0]
            if row.get("two_keys") is not True or row.get("report") != accounts or row.get("used") != used:
                return "READBACK"
            break
        if attempt:
            return "READBACK"
        pause(3)
    if any(v.get("stop") in ("HTTP_401", "HTTP_403") for v in accounts.values()):
        return "AUTH"
    if any(v.get("unknown_outcome") for v in accounts.values()):
        return "COLLECTION"
    if status == "failed" or any(v.get("outcome") == "failure" for v in accounts.values()):
        return "COLLECTION"
    if any(v.get("outcome") in ("quota", "refused", "cooldown", "unavailable") for v in accounts.values()):
        return "BLOCKED"
    return "OK" if sum(used.values()) else "EMPTY"


def main(mode):
    if mode == "alert":
        reason = os.environ.get("HEALTH")
        alert("tennis-nightly.yml", reason if reason in REASONS else "COLLECTION")
        return
    if mode == "keys":
        reason = key_health(os.environ)
    else:
        try:
            report = json.loads(Path(".cache/tennis/collection.json").read_bytes())
            day = datetime.now(ZoneInfo("Europe/Bratislava")).date().isoformat()
            reason = verify(report, os.environ["GITHUB_RUN_ID"], day,
                            lambda: State("nightly").data["days"])
        except Exception:
            reason = "READBACK"
    print("nightly_health=" + reason)
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print("health=" + reason, file=out)
    if reason not in ("OK", "DUPLICATE", "BLOCKED", "EMPTY", "AUTH", "COLLECTION"):
        raise SystemExit(1)


if __name__ == "__main__":
    main(sys.argv[1])
