"""Private persistent runner. Queue entries are immutable per collection batch."""
import argparse
import fcntl
import json
import os
import sqlite3
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from tennis_purpose_plan import ROUTES, schedule_once
from tennis_reservations import Ledger

TZ = ZoneInfo("Europe/Bratislava")
RAPTOR = "tennisraptor-data-api.p.rapidapi.com"
ENDPOINTS = {
    "atp_history": "matches", "wta_history": "matches", "player_profiles": "player",
    "surface_elo": "elo", "charting_match": "charting-match", "player_lookup": "players",
    "performance_reports": "report", "historical_odds": "/predictions",
    "historical_rankings": "/rankings", "tournaments_venues": "/tournaments",
}
SEGMENTS = {"challenger_stats": ("atp","challenger"), "wta125": ("wta","challenger"),
            "itf_men": ("atp","itf"), "itf_women": ("wta","itf")}


def request_for(route, params):
    provider, purpose = route
    p = dict(params)
    if any(k in p for k in ("cursor","offset","limit","raw","fresh","output","fields")):
        raise ValueError("pagination and response format controlled by worker")
    if purpose in SEGMENTS:
        circuit, level = SEGMENTS[purpose]
        return "/matches", dict(p, circuit=circuit, level=level, limit=100)
    if purpose in ("atp_history","wta_history"):
        tour = purpose[:3]
        if not p.get("player"):
            raise ValueError("player required")
        p.update(tour=tour, limit=500)
        if tour == "wta":
            p["career"] = "true"
    if purpose == "player_lookup":
        p["limit"] = 100
    if purpose == "tournaments_venues" and p.pop("venues",False):
        return "/venues", p
    return ENDPOINTS[purpose], p


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",",":"), allow_nan=False)


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS pages(
            batch TEXT, purpose TEXT, query TEXT, payload TEXT,
            PRIMARY KEY(batch,purpose,query))""")

        self.db.execute("""CREATE TABLE IF NOT EXISTS claims(
            batch TEXT, purpose TEXT, query TEXT, PRIMARY KEY(batch,purpose,query))""")

    def queue(self, route, batch, queries, gap_ids, fetch, stats):
        provider, purpose = route
        seen = set()
        def page(endpoint, params):
            query = canonical([endpoint,params])
            identity = (batch,purpose,query)
            if query in seen:
                return None
            seen.add(query)
            row = self.db.execute("SELECT payload FROM pages WHERE batch=? AND purpose=? AND query=?", identity).fetchone()
            if row:
                stats["cached"] += 1
                return json.loads(row[0])
            if self.db.execute("SELECT 1 FROM claims WHERE batch=? AND purpose=? AND query=?", identity).fetchone():
                stats["ambiguous"] += 1
                return None
            result = []
            def attempt():
                data = fetch(route, endpoint, params)
                if not isinstance(data,dict) or data.get("success") is False:
                    raise ValueError("invalid response")
                if provider == "raptor" and data.get("data") is None:
                    raise ValueError("missing data")
                if endpoint in ("matches","/matches"):
                    rows = data.get("matches" if provider=="abstract" else "data")
                    if not isinstance(rows,list) or len(rows)>params["limit"]:
                        raise ValueError("invalid page")
                    ids = [r.get("match_id" if provider=="abstract" else "id") for r in rows]
                    if not all(ids) or len(set(ids))!=len(ids):
                        raise ValueError("invalid identifiers")
                    stats["listed"] += len(rows)
                    stats["pages"] += 1
                    stats["empty_pages"] += int(not rows)
                if endpoint.endswith("/stats"):
                    if str(data["data"].get("match_id")) != endpoint.split("/")[2]:
                        raise ValueError("wrong match")
                    stats["details"] += 1
                with self.db:
                    self.db.execute("INSERT INTO pages VALUES(?,?,?,?)", (*identity,canonical(data)))
                result.append(data)
                stats["stored"] += 1
            def claim():
                with self.db:
                    return self.db.execute("INSERT OR IGNORE INTO claims VALUES(?,?,?)", identity).rowcount == 1
            attempt.claim = claim
            yield attempt
            return result[0]

        for params in queries:
            endpoint, p = request_for(route,params)
            listed_ids = set()
            while True:
                data = yield from page(endpoint,p)
                if data is None:
                    break
                if endpoint in ("matches","/matches"):
                    rows = data["matches" if provider=="abstract" else "data"]
                    if not rows:
                        break
                    ids = {r["match_id" if provider=="abstract" else "id"] for r in rows}
                    if ids <= listed_ids:
                        stats["repeated_pages"] += 1
                        break
                    listed_ids.update(ids)
                if endpoint == "/matches":
                    for row in data["data"]:
                        mid = row["id"]
                        if (type(mid) is int and mid>0 and mid in gap_ids and
                                row.get("has_stats") is True and not row.get("stats")):
                            yield from page(f"/matches/{mid}/stats",{})
                if provider == "abstract":
                    nxt = data.get("next_offset")
                    if nxt is None:
                        break
                    if type(nxt) is not int or nxt <= p.get("offset",0):
                        raise ValueError("invalid offset")
                    p = dict(p,offset=nxt)
                else:
                    nxt = (data.get("meta") or {}).get("next_cursor")
                    if not nxt:
                        break
                    if nxt == p.get("cursor"):
                        raise ValueError("repeated cursor")
                    p = dict(p,cursor=nxt)


def execute(root, config, fetch, clock=lambda:datetime.now(TZ)):
    from collections import Counter
    if not root.is_dir() or root.stat().st_mode & 0o077:
        raise ValueError("private persistent directory required")
    with (root/"worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # An old ledger records amounts but cannot identify ambiguous requests.
        # Never silently start request claims on top of previously spent quota.
        marker = root / "request-claims-v1"
        prior_ledger = (root / "quota.db").exists()
        ledger = Ledger(root/"quota.db",clock,account_for=lambda route: route[0])
        cycles = {}
        stores, pending, balances, reports = {}, {}, {}, {}
        try:
            if not marker.exists():
                if prior_ledger and ledger.db.execute("SELECT 1 FROM attempts LIMIT 1").fetchone():
                    raise ValueError("legacy reservations require reconciliation")
                marker.touch(exist_ok=False)
            for item in config:
                route = (item["provider"],item["purpose"])
                if route not in ROUTES or route in pending or not item["batch"]:
                    raise ValueError("invalid route or batch")
                reset = datetime.fromisoformat(item["reset"])
                remaining = item["remaining"]
                if type(remaining) is not int or not 0 <= remaining <= 1000 or reset <= clock():
                    raise ValueError("invalid or expired quota")
                if cycles.setdefault(route[0], (remaining,reset)) != (remaining,reset):
                    raise ValueError("inconsistent provider quota")
                db = stores[route] = Store(root/(item["purpose"]+".db"))
                stats = reports[item["purpose"]] = Counter()
                pending[route] = db.queue(route,item["batch"],item["queries"],
                                          set(item.get("verified_gap_ids",[])),fetch,stats)
                # Conservative, immutable cycle allowance, including prior worker attempts.
                consumed = ledger.db.execute("SELECT COALESCE(SUM(n),0) FROM attempts WHERE provider=? AND account=? AND cycle=?",
                    (route[0],route[0],int(reset.timestamp()))).fetchone()[0]
                balances[route] = (max(0,remaining-consumed),0,reset)
            snapshots, reserve = ledger.reservation(lambda:balances)
            def send(route, _, action):
                try:
                    action()
                except Exception as exc:
                    reports[route[1]]["failed"] += 1
                    print("STOP",route[1],type(exc).__name__,flush=True)
                    return False
                return True
            count = schedule_once(pending,snapshots,reserve,send,clock)
            return count,reports
        finally:
            ledger.close()
            for store in stores.values():
                store.db.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--private-dir",type=Path,required=True)
    parser.add_argument("--plan",type=Path,required=True)
    args = parser.parse_args()
    os.umask(0o077)
    config = json.loads(args.plan.read_text())
    for item in config:
        if not os.environ.get({"raptor":"RAPIDAPI_KEY","abstract":"ASH"}[item["provider"]]):
            raise SystemExit("missing provider credential")
    # One authorized subscription per provider for the BlinQ deployment.
    # Purpose labels do not confer independent quota entitlements.
    from apish_reference_snapshot import fetch as direct
    from tbt.providers.rapidapi import RapidTennisClient
    from tbt.config import settings
    client = None
    if any(i["provider"]=="raptor" for i in config):
        client = RapidTennisClient(replace(settings,rapidapi_host=RAPTOR,rapidapi_base_url="https://"+RAPTOR))
        client.retry_attempts = 1
        if client.request_budget is None:
            raise SystemExit("shared RapidAPI budget required")
    def fetch(route,endpoint,params):
        now = datetime.now(ZoneInfo("UTC"))
        if (22,7) <= (now.hour,now.minute) < (22,10):
            raise RuntimeError("rollover pause")
        if route[0]=="raptor":
            return client._get(endpoint,params=params)
        time.sleep(1)
        return direct(os.environ["ASH"],endpoint,params)
    try:
        count,reports = execute(args.private_dir,config,fetch)
        print("ATTEMPTS",count,canonical(reports))
        if any(s["failed"] for s in reports.values()):
            raise SystemExit(1)
    finally:
        if client:
            client.close()


if __name__=="__main__":
    main()
