"""One external Linux cron job. Keep the plan and all SQLite files on private disk."""
import argparse
import fcntl
import json
import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tennis_purpose_plan import ROUTES
from tennis_key_config import selected_key, SLOTS
from tennis_persistent_worker import TZ, SEGMENTS, execute, canonical, RAPTOR


def night(now):
    # Leave ten minutes for in-flight HTTP before 04:00 local / 03:00 UTC.
    local = now.astimezone(TZ)
    return (2,30) <= (local.hour, local.minute) < (3,50)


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


def collect(root, provider, items, clock, *, checkpoint=None):
    from dataclasses import replace
    route = (provider, items[0]["purpose"])
    name = ROUTES[route]
    slot = next(s for s in SLOTS if name.endswith("_"+s)) if name not in ("ASH","RAPIDAPI_KEY") else "main"
    key = selected_key(provider, slot)
    from tbt.providers.quota_sample import observe
    if provider == "raptor":
        from tbt.providers.rapidapi import RapidTennisClient
        from tbt.config import settings
        if os.environ.get("BLINQ_SHARED_API_BUDGET_PURPOSE") != "history":
            raise ValueError("history budget required")
        client = RapidTennisClient(replace(settings,rapidapi_key=key,rapidapi_host=RAPTOR,
                                          rapidapi_base_url="https://"+RAPTOR))
        client.retry_attempts = 1
        client.client.event_hooks["response"].append(lambda response: observe("raptor:" + name, response))
        def fetch(route,path,params):
            if client.request_budget is None or not night(clock()):
                raise RuntimeError("budget or window unavailable")
            return client._get(path,params=params)
    else:
        from apish_reference_snapshot import fetch as direct
        def fetch(route,path,params):
            time.sleep(1)
            if not night(clock()):
                raise RuntimeError("outside window")
            return direct(key,path,params, on_response=lambda response: observe(name, response))
    try:
        return execute(root,items,fetch,clock,scoped=True,checkpoint=checkpoint)
    finally:
        if provider=="raptor":
            client.close()


def run(root, plan, worker=collect, clock=lambda:datetime.now(TZ), *, checkpoint=None):
    if not root.is_dir() or root.stat().st_mode & 0o077:
        raise ValueError("private directory required")
    if not isinstance(plan,list) or not plan:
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
                    value.get("status") in {"ok", "idle", "quota"} for value in previous.values()
                    if isinstance(value, dict))
            except (OSError, ValueError, KeyError, TypeError):
                healthy = False
            return {"dispatch": {"status": "idle" if healthy else "failed",
                                 "reason": "already_claimed"}}
        if checkpoint:
            checkpoint()
        report = {}
        for provider in ("raptor","abstract"):
            items = [i for i in plan if isinstance(i,dict) and i.get("provider") == provider]
            if not items:
                continue
            stats = {}
            count = 0
            try:
                routes = [(provider,i["purpose"]) for i in items]
                if len(set(routes)) != len(routes) or not set(routes) <= ROUTES.keys():
                    raise ValueError("invalid project")
                # A key may never continue another project's cursor.
                keys = [os.getenv(ROUTES[r], "").strip() for r in routes]
                if worker is collect and (not all(keys) or len(set(keys)) != len(keys)):
                    raise ValueError("invalid project credentials")
                for route in ROUTES:
                    if route not in routes:
                        continue
                    item = items[routes.index(route)]
                    if not night(clock()):
                        raise RuntimeError("outside window")
                    n, result = worker(root, provider, prepare([item],start), clock,
                                       **({"checkpoint":checkpoint} if checkpoint else {}))
                    count += n
                    stats.update(result)
                failed = any(s.get("failed") or s.get("ambiguous") or s.get("repeated_pages") for s in stats.values())
                status = "failed" if failed else "ok" if count else "quota" if any(
                    s.get("quota_skip") for s in stats.values()) else "idle"
            except Exception:
                status = "failed"
            calls, usable, candidates = (sum(s.get(k,0) for s in stats.values())
                                         for k in ("calls","usable","candidates"))
            report[provider] = dict(status=status, reservations=count, stats=stats, calls=calls,
                usable=usable, candidates=candidates, candidates_per_call=candidates/calls if calls else None,
                outcome="failure" if status=="failed" else "quota" if status=="quota" else
                        "data" if usable else "no_new_data")
        report["started"] = start.isoformat()
        report["finished"] = clock().isoformat()
        temp = root/"nightly.tmp"
        temp.write_text(canonical(report)+"\n")
        temp.replace(root/"nightly.json")
        if checkpoint:
            checkpoint()
        return report


if __name__=="__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--private-dir",type=Path,required=True)
    args = parser.parse_args()
    root = args.private_dir
    import tempfile
    with tempfile.TemporaryDirectory(dir=root) as spool:
        os.environ["RUNNER_TEMP"] = spool
        os.environ["BLINQ_QUOTA_SAMPLE"] = "1"
        report = run(root,json.loads((root/"plan.json").read_text()))
        if os.getenv("QUOTA_TOKEN"):
            from tbt.providers.quota_sample import publish
            try:
                publish()
            except Exception:
                raise SystemExit("Private quota publication failed") from None
    saved = json.loads((root/"nightly.json").read_text())
    if (datetime.fromisoformat(saved["started"]).astimezone(TZ).date() != datetime.now(TZ).date()
            or any(saved.get(p,{}).get("status") not in {"ok","idle","quota"} for p in ("raptor","abstract"))):
        raise SystemExit(1)
    print(canonical(report))
    if any(v.get("status")=="failed" for v in report.values() if isinstance(v,dict)):
        raise SystemExit(1)
