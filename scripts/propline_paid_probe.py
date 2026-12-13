"""One-shot probe of the paid PropLine key (PROPL_T_TENNIS): tennis Pinnacle coverage
and closing/history depth. <= 12 requests, prints summaries only (no prices, no key)."""
import json, os, sys
from datetime import datetime, timezone
import httpx

API = "https://api.prop-line.com/v1/sports/tennis"
key = os.environ.get("PROPL_T_TENNIS")
if not key:
    sys.exit("PROPL_T_TENNIS missing")
c = httpx.Client(timeout=25, headers={"X-API-Key": key, "Accept": "application/json"})
calls = 0


def get(path, **params):
    global calls
    calls += 1
    r = c.get(API + path, params=params)
    hdr = {k: v for k, v in r.headers.items() if k.lower().startswith(("x-daily", "x-plan", "x-tier", "x-requests"))}
    try:
        body = r.json()
    except ValueError:
        body = None
    return r.status_code, hdr, body


def snap_summary(body):
    """Non-price shape: redaction flag, snapshot count and time bounds."""
    if not isinstance(body, (dict, list)):
        return {}
    ts, n = [], 0
    def walk(x):
        nonlocal n
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("timestamp", "last_update", "captured_at", "snapshot_at") and isinstance(v, str):
                    ts.append(v); n += 1
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(body)
    red = body.get("redacted") if isinstance(body, dict) else None
    return {"redacted": red, "snapshots": n, "first": min(ts) if ts else None, "last": max(ts) if ts else None}


def books(body):
    ev = body if isinstance(body, list) else [body] if isinstance(body, dict) else []
    out = {}
    for e in ev:
        for b in (e or {}).get("bookmakers") or []:
            out[b.get("key")] = out.get(b.get("key"), 0) + 1
    return out


out = {}
s, h, odds = get("/odds", markets="h2h")
out["live_odds"] = {"status": s, "headers": h, "events": len(odds) if isinstance(odds, list) else None,
                    "books": books(odds)}
s, h, evs = get("/events", status="final")
out["final_events"] = {"status": s, "n": len(evs) if isinstance(evs, list) else None}
probe = []
if isinstance(evs, list):
    now = datetime.now(timezone.utc).isoformat()
    evs = sorted((e for e in evs if str(e.get("commence_time")) < now), key=lambda e: str(e.get("commence_time")))
    picks = [evs[-1], evs[len(evs) // 2], evs[0]] if evs else []
    for e in picks:
        eid = e.get("id")
        row = {"commence": e.get("commence_time"), "tournament": e.get("sport_title") or e.get("tournament")}
        s, h, b = get(f"/events/{eid}/odds/closing", markets="h2h")
        row["closing"] = {"status": s, "books": books(b), **snap_summary(b)}
        s, h, b = get(f"/events/{eid}/odds/history", markets="h2h")
        row["history"] = {"status": s, "books": books(b), **snap_summary(b)}
        probe.append(row)
out["events_probe"] = probe
out["calls"] = calls
out["at"] = datetime.now(timezone.utc).isoformat()
print(json.dumps(out, indent=1, default=str))
