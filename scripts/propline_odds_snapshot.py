"""Whole-tennis PropLine odds snapshots on the supplemental keys (B/M/K/D/L/BT).

One ``GET /sports/tennis/odds`` returns the MARKETS of every tennis event, so a
snapshot every 2 minutes costs up to 720 requests/day before reset skips.
One workflow run loops for about an hour and writes ONE gzip file to tbt-data:

    research/propline-odds-snapshots/<UTC day>/<HH>-<run>.json.gz

The file holds event metadata, the first full state of the hour and then only
changed quotes (event, book, market, outcome, point -> price, seen_at). The 22:00
UTC file also has one ``evening`` board with handicaps and rare markets. From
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
from collections import Counter
from datetime import timedelta

import httpx

import propline_nightly_closeout as n
from odds_snapshot import ACCOUNT_STOPS, hourly_supplemental_keys

ROOT = "research/propline-odds-snapshots"
# Without "markets" the provider returns match winner only. All of these together
# are still one request. Handicaps are left out: large and not predicted.
MARKETS = ("h2h", "player_aces", "player_double_faults", "total_aces",
           "total_games", "total_sets", "totals")
# Once an evening, the same request also asks for the markets that only the
# nightly closeout archived. They are kept apart, so hourly readers see no change.
EVENING_MARKETS = ("spreads", "player_games_won", "total_tiebreaks", "player_break_points_won")
EVENING_FROM = (22, 15)  # UTC
INTERVAL = 120
MAX_SNAPSHOTS = 3600 // INTERVAL
RESERVE = 50      # leave room for the other PropLine jobs on every key


def reset_window(t):
    """Provider daily reset at 00:00 UTC: keep 23:55-00:05 UTC untouched."""
    return (t.hour == 23 and t.minute >= 55) or (t.hour == 0 and t.minute < 5)


def quotes(payload):
    """Flatten an /odds response into {(event, book, market, outcome, point, subject): price}.

    ``subject`` is the player of a player market, otherwise None. Without it the
    "4+ Aces" quotes of both opponents would overwrite each other.
    """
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
                           None if o.get("point") is None else str(o.get("point")),
                           str(o["description"]) if o.get("description") and m.get("key") != "h2h" else None)
                    flat[key] = o.get("price")
    return meta, flat


def evening_due(started, now, out):
    """Two attempts at most: an unusable reply must not cost the hourly series."""
    return (started.hour == EVENING_FROM[0] and (now.hour, now.minute) >= EVENING_FROM
            and "evening" not in out and out.get("evening_attempts", 0) < 2)


def row(quote, price, seen):
    """Schema-1 row; readers use the first seven fields, a player is appended."""
    return [*quote[:5], price, seen, *quote[5:]] if quote[5] else [*quote[:5], price, seen]


def pick_key(keys, left):
    # Keep the hourly account until a reserve or an explicit account stop.
    return next((k for k in keys if left.get(k, 1000) > RESERVE), None)


def store(path, obj):
    raw = gzip.compress(json.dumps(obj, separators=(",", ":")).encode(), mtime=0)
    old = n.github(path, optional=True)
    body = {"message": "research: PropLine odds snapshots",
            "content": base64.b64encode(raw).decode()}
    if old:
        body["sha"] = old["sha"]
    n.github(path, "PUT", json.dumps(body).encode())
    return len(raw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshots", type=int, default=MAX_SNAPSHOTS)
    ap.add_argument("--interval", type=int, default=INTERVAL)
    ap.add_argument("--quarter-hour", action="store_true",
                    help="At most 12 five-minute slots with cumulative checkpoints")
    args = ap.parse_args()
    if args.quarter_hour:
        args.interval = 300
        args.snapshots = min(args.snapshots, 12)
    if args.interval < INTERVAL:
        ap.error("minimum interval is 120 seconds")
    start = n.now()
    keys = dict(hourly_supplemental_keys(os.environ, start))
    if not keys:
        raise SystemExit("No supplemental PropLine keys (B/M/K/D/L/BT)")
    run = os.getenv("GITHUB_RUN_ID", "local") + "-" + os.getenv("GITHUB_RUN_ATTEMPT", "1")
    # One file per run: a second dispatch in the same hour can never replace samples.
    path = f"{ROOT}/{start.date().isoformat()}/{start.hour:02d}-{run}.json.gz"
    out = {"schema": 1, "started_at_utc": start.isoformat(), "events": {},
           "base": [], "changes": [], "snapshots": [], "attempts": {}}
    last, left = {}, {}
    count = max(1, min(args.snapshots, MAX_SNAPSHOTS))
    if args.quarter_hour:
        out["checkpoints"] = []
    with httpx.Client(timeout=40, follow_redirects=False) as client:
        # Dispatch actually arrives around :06. Anchor a single hour to this
        # run, not the wall-clock hour. Workflow concurrency serializes runs.
        deadline = start + timedelta(hours=1)
        for i in range(count):
            due = start + timedelta(seconds=i * args.interval)
            if due >= deadline:
                break
            delay = (due - n.now()).total_seconds()
            if delay > 0:
                time.sleep(delay)
            t = n.now()
            if t >= deadline or t.date() != start.date():
                break  # reset covers midnight, never file a new day under yesterday
            if reset_window(t):
                out["snapshots"].append({"at": t.isoformat(), "ok": False, "skipped": "reset_window"})
                continue
            k = pick_key(keys, left)
            if k is None:
                out["stop"] = "limits"
                break
            out["attempts"][k] = out["attempts"].get(k, 0) + 1
            evening = evening_due(start, t, out)
            if evening:
                out["evening_attempts"] = out.get("evening_attempts", 0) + 1
            markets = MARKETS + EVENING_MARKETS if evening else MARKETS
            try:
                r = client.get(n.API + "/sports/tennis/odds", params={"markets": ",".join(markets)},
                               headers={"X-API-Key": keys[k], "Accept": "application/json",
                                        "Accept-Encoding": "gzip"})
                n.observe_quota("prop" + k, r)
                ok = r.status_code == 200
                if ACCOUNT_STOPS.fullmatch(f"prop_line_http_{r.status_code}"):
                    left[k] = 0
                elif ok and "X-Daily-Remaining" in r.headers:
                    left[k] = int(r.headers["X-Daily-Remaining"])
                meta, flat = quotes(r.json()) if ok else ({}, {})
            except (httpx.HTTPError, ValueError):
                ok, meta, flat = False, {}, {}
            # Observation time = after the response arrived (pre-start safety).
            seen = n.now().isoformat()
            out["snapshots"].append({"at": seen, "requested_at": t.isoformat(), "key": k, "ok": ok,
                                     "events": len(meta), "quotes": len(flat)})
            if ok:
                out["events"].update(meta)
                if evening:
                    extra = {q: flat.pop(q) for q in list(flat) if q[2] in EVENING_MARKETS}
                    if extra:
                        out["evening"] = {"at": seen, "rows": [row(q, price, seen) for q, price in extra.items()]}
                first = not out["base"]
                for q, price in flat.items():
                    if first:
                        out["base"].append(row(q, price, seen))
                    elif last.get(q) != price:      # changed or (re)appeared
                        out["changes"].append(row(q, price, seen))
                if not first:
                    for q in last.keys() - flat.keys():
                        out["changes"].append(row(q, None, seen))   # quote withdrawn
                last = flat   # compare with the previous successful state only
            print(json.dumps(out["snapshots"][-1]), flush=True)
            # Same path and cumulative schema: no duplicate series for existing readers.
            if args.quarter_hour and (i + 1) % 3 == 0 and i + 1 < count and any(
                sample["ok"] for sample in out["snapshots"][-3:]
            ):
                out["finished_at_utc"] = n.now().isoformat()
                try:
                    store(path, out)
                except Exception:
                    # Final upload remains mandatory. Never log response bodies.
                    print("::warning::Intermediate snapshot upload failed; retry at next save")
                else:
                    out["checkpoints"].append({"slots": len(out["snapshots"]),
                                               "available_at": n.now().isoformat()})
    out["remaining"] = left
    out["finished_at_utc"] = n.now().isoformat()
    archive_bytes = store(path, out) if any(s["ok"] for s in out["snapshots"]) else 0
    print(json.dumps({"path": path, "events": len(out["events"]), "base": len(out["base"]),
                      "changes": len(out["changes"]), "attempts": out["attempts"],
                      "evening_by_market": dict(Counter(q[2] for q in out.get("evening", {}).get("rows", []))),
                      "base_by_market": dict(Counter(q[2] for q in out["base"])),
                      "remaining": left, "archive_bytes": archive_bytes}), flush=True)
    if not any(s["ok"] for s in out["snapshots"]) and not all(
            s.get("skipped") for s in out["snapshots"]):
        raise SystemExit("No successful snapshot")


if __name__ == "__main__":
    main()
