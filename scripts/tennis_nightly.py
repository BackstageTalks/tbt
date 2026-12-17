"""One external Linux cron job. Keep the plan and all SQLite files on private disk."""
import argparse
import fcntl
import json
import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tennis_persistent_worker import TZ, SEGMENTS, execute, canonical, RAPTOR


def night(now):
    # Leave ten minutes for in-flight HTTP before 04:00 local / 03:00 UTC.
    local = now.astimezone(TZ)
    utc = now.astimezone(timezone.utc)
    return utc.hour < 3 and (2,30) <= (local.hour, local.minute) < (3,50)


def prepare(items, now):
    yesterday = (now.astimezone(TZ).date()-timedelta(days=1)).isoformat()
    result = []
    for item in items:
        item = dict(item)
        if item.pop("yesterday",False):
            if item["purpose"] not in SEGMENTS or "queries" in item:
                raise ValueError("yesterday requires a Raptor segment without fixed queries")
            item["queries"] = [{"from":yesterday,"to":yesterday}]
            item["batch"] = yesterday
        if not item["queries"]:
            raise ValueError("empty queries")
        result.append(item)
    return result


def collect(root, provider, items, clock):
    from dataclasses import replace
    if provider == "raptor":
        from tbt.providers.rapidapi import RapidTennisClient
        from tbt.config import settings
        if os.environ.get("BLINQ_SHARED_API_BUDGET_PURPOSE") != "history":
            raise ValueError("history budget required")
        client = RapidTennisClient(replace(settings,rapidapi_host=RAPTOR,
                                          rapidapi_base_url="https://"+RAPTOR))
        client.retry_attempts = 1
        def fetch(route,path,params):
            if client.request_budget is None or not night(clock()):
                raise RuntimeError("budget or window unavailable")
            return client._get(path,params=params)
    else:
        from apish_reference_snapshot import fetch as direct
        key = os.environ["ASH"].strip()
        if not key:
            raise ValueError("missing ASH")
        def fetch(route,path,params):
            time.sleep(1)
            if not night(clock()):
                raise RuntimeError("outside window")
            return direct(key,path,params)
    try:
        return execute(root,items,fetch,clock)
    finally:
        if provider=="raptor":
            client.close()


def run(root, plan, worker=collect, clock=lambda:datetime.now(TZ)):
    if not root.is_dir() or root.stat().st_mode & 0o077:
        raise ValueError("private directory required")
    if not plan or any(i["provider"] not in ("raptor","abstract") for i in plan):
        raise ValueError("invalid nightly plan")
    with (root/"nightly.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        start = clock()
        if not night(start):
            return {"dispatch": {"status": "failed", "reason": "outside_local_window"}}
        # Claim before any worker invocation. A crash leaves the day claimed.
        db = sqlite3.connect(root / "nightly-days.db")
        try:
            with db:
                db.execute("CREATE TABLE IF NOT EXISTS days(day TEXT PRIMARY KEY)")
                claimed = db.execute("INSERT OR IGNORE INTO days VALUES (?)",
                                     (start.astimezone(TZ).date().isoformat(),)).rowcount
        finally:
            db.close()
        if not claimed:
            try:
                previous = json.loads((root/"nightly.json").read_text())
                finished = datetime.fromisoformat(previous["started"]).astimezone(TZ).date()
                healthy = finished == start.astimezone(TZ).date() and all(
                    value.get("status") in {"ok", "idle"} for value in previous.values()
                    if isinstance(value, dict))
            except (OSError, ValueError, KeyError, TypeError):
                healthy = False
            return {"dispatch": {"status": "idle" if healthy else "failed",
                                 "reason": "already_claimed"}}
        report = {}
        for provider in ("raptor","abstract"):
            items = [i for i in plan if i["provider"]==provider]
            if not items:
                continue
            try:
                if not night(clock()):
                    raise RuntimeError("outside collection window")
                count,stats = worker(root,provider,prepare(items,start),clock)
                failed = any(s.get("failed") or s.get("ambiguous") for s in stats.values())
                report[provider] = dict(status="failed" if failed else "ok" if count else "idle",
                                        reservations=count,stats=stats)
            except Exception as exc:
                report[provider] = dict(status="failed",error=type(exc).__name__)
        report["started"] = start.isoformat()
        report["finished"] = clock().isoformat()
        temp = root/"nightly.tmp"
        temp.write_text(canonical(report)+"\n")
        temp.replace(root/"nightly.json")
        return report


if __name__=="__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--private-dir",type=Path,required=True)
    args = parser.parse_args()
    root = args.private_dir
    report = run(root,json.loads((root/"plan.json").read_text()))
    print(canonical(report))
    if any(v.get("status")=="failed" for v in report.values() if isinstance(v,dict)):
        raise SystemExit(1)
