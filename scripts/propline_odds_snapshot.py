"""Whole-tennis PropLine odds snapshots on the supplemental keys (B/M/K/D).

One ``GET /sports/tennis/odds`` returns game lines for every tennis event, so a
snapshot every 5 minutes costs ~288 requests/day. One workflow run loops for
about an hour and writes ONE gzip file to tbt-data:

    research/propline-odds-snapshots/<UTC day>/<HH>.json.gz

The file holds event metadata, the first full state of the hour and then only
changed quotes (event, book, market, outcome, point -> price, seen_at). From
these files we build our own closing lines (CLV) and intraday line movement
without paid history endpoints. Read-only: no CDB, picks or UI are touched.
"""
from __future__ import annotations

import argparse
import base64
import gzip
import json
import os
import time
from datetime import datetime, timezone

import httpx

import propline_nightly_closeout as n
from propline_stats_harvest import accounts, reset_window

ROOT = "research/propline-odds-snapshots"
RESERVE = 50      # leave room for the night harvest on every key


def quotes(payload):
    """Flatten an /odds response into {(event, book, market, outcome, point): price}."""
    events = payload if isinstance(payload, list) else (
        payload.get("data") or payload.get("events") or payload.get("results") or [])
    meta, flat = {}, {}
    for e in events if isinstance(events, list) else []:
        eid = str(e.get("id") or e.get("event_id") or "")
        if not eid:
            continue
        meta[eid] = {k: e.get(k) for k in ("commence_time", "home_team", "away_team",
                                            "tournament", "tour", "tier", "qualifying", "doubles")}
        for b in e.get("bookmakers") or []:
            book = str(b.get("key") or b.get("title") or "")
            for m in b.get("markets") or []:
                for o in m.get("outcomes") or []:
                    if o.get("price") is None:
                        continue
                    key = (eid, book, str(m.get("key")), str(o.get("name")),
                           None if o.get("point") is None else str(o.get("point")))
                    flat[key] = o.get("price")
    return meta, flat


def pick_key(keys, left):
    usable = [k for k in keys if left.get(k, 1000) > RESERVE]
    return max(usable, key=lambda k: left.get(k, 1000)) if usable else None


def store(path, obj):
    raw = gzip.compress(json.dumps(obj, separators=(",", ":")).encode(), mtime=0)
    old = n.github(path, optional=True)
    body = {"message": "research: PropLine odds snapshots",
            "content": base64.b64encode(raw).decode()}
    if old:
        body["sha"] = old["sha"]
    n.github(path, "PUT", json.dumps(body).encode())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshots", type=int, default=12)
    ap.add_argument("--interval", type=int, default=300)
    args = ap.parse_args()
    keys = accounts(os.environ)
    if not keys:
        raise SystemExit("No supplemental PropLine keys (PROPL_B/M/K/D)")
    start = n.now()
    run = os.getenv("GITHUB_RUN_ID", "local") + "-" + os.getenv("GITHUB_RUN_ATTEMPT", "1")
    # One file per run: a second dispatch in the same hour can never replace samples.
    path = f"{ROOT}/{start.date().isoformat()}/{start.hour:02d}-{run}.json.gz"
    out = {"schema": 1, "started_at_utc": start.isoformat(), "events": {},
           "base": [], "changes": [], "snapshots": [], "attempts": {}}
    last, left = {}, {}
    with httpx.Client(timeout=40, follow_redirects=False) as client:
        for i in range(max(1, min(args.snapshots, 14))):
            t = n.now()
            if t.hour != start.hour and i:
                break   # never cross into the next hourly file
            if reset_window(t):
                out["snapshots"].append({"at": t.isoformat(), "ok": False, "skipped": "reset_window"})
                time.sleep(max(0, args.interval - (n.now() - t).total_seconds()))
                continue   # skip the tick, keep the hourly run alive
            k = pick_key(keys, left)
            if k is None:
                out["stop"] = "limits"
                break
            out["attempts"][k] = out["attempts"].get(k, 0) + 1
            try:
                r = client.get(n.API + "/sports/tennis/odds",
                               headers={"X-API-Key": keys[k], "Accept": "application/json",
                                        "Accept-Encoding": "gzip"})
                n.observe_quota("prop" + k, r)
                ok = r.status_code == 200
                if "X-Daily-Remaining" in r.headers:
                    left[k] = int(r.headers["X-Daily-Remaining"])
                if r.status_code == 429:
                    left[k] = 0
                meta, flat = quotes(r.json()) if ok else ({}, {})
            except (httpx.HTTPError, ValueError):
                ok, meta, flat = False, {}, {}
            # Observation time = after the response arrived (pre-start safety).
            seen = n.now().isoformat()
            out["snapshots"].append({"at": seen, "requested_at": t.isoformat(), "key": k, "ok": ok,
                                     "events": len(meta), "quotes": len(flat)})
            if ok:
                out["events"].update(meta)
                first = not out["base"]
                for q, price in flat.items():
                    if first:
                        out["base"].append([*q, price, seen])
                    elif last.get(q) != price:      # changed or (re)appeared
                        out["changes"].append([*q, price, seen])
                if not first:
                    for q in last.keys() - flat.keys():
                        out["changes"].append([*q, None, seen])   # quote withdrawn
                last = flat   # compare with the previous successful state only
            print(json.dumps(out["snapshots"][-1]), flush=True)
            if i + 1 < args.snapshots:
                time.sleep(max(0, args.interval - (n.now() - t).total_seconds()))
    out["remaining"] = left
    out["finished_at_utc"] = n.now().isoformat()
    if any(s["ok"] for s in out["snapshots"]):
        store(path, out)
    print(json.dumps({"path": path, "events": len(out["events"]), "base": len(out["base"]),
                      "changes": len(out["changes"]), "attempts": out["attempts"],
                      "remaining": left}), flush=True)
    if not any(s["ok"] for s in out["snapshots"]) and not all(
            s.get("skipped") for s in out["snapshots"]):
        raise SystemExit("No successful snapshot")


if __name__ == "__main__":
    main()
