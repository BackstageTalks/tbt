"""Map PropLine tennis markets on a free key: coverage per market, timing vs start.
<= ~25 requests. Prints counts only (no prices, no key)."""
import json, os, sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
import httpx

API = "https://api.prop-line.com/v1/sports/tennis"
key = os.environ.get("PROPL_KEY") or sys.exit("PROPL_KEY missing")
c = httpx.Client(timeout=30, headers={"X-API-Key": key, "Accept": "application/json"})
MARKETS = ["h2h", "spreads", "totals", "total_sets", "total_tiebreaks", "total_aces",
           "player_aces", "player_double_faults", "player_games_won", "player_break_points_won"]
now = datetime.now(timezone.utc)
out, calls = {}, 0


def hours_to(e):
    try:
        t = datetime.fromisoformat(str(e.get("commence_time")).replace("Z", "+00:00"))
        return (t - now).total_seconds() / 3600
    except ValueError:
        return None


def bucket(h):
    return "live/started" if h is None or h <= 0 else "<2h" if h < 2 else "2-6h" if h < 6 else "6-12h" if h < 12 else "12-24h" if h < 24 else ">24h"


for m in MARKETS:
    calls += 1
    r = c.get(API + "/odds", params={"markets": m})
    try:
        evs = r.json()
    except ValueError:
        evs = None
    row = {"status": r.status_code}
    if isinstance(evs, list):
        withm = [e for e in evs if any((mk.get("key") == m) for b in e.get("bookmakers") or [] for mk in b.get("markets") or [])]
        row.update(events=len(evs), with_market=len(withm),
                   by_time=dict(Counter(bucket(hours_to(e)) for e in withm)),
                   books=dict(Counter(b.get("key") for e in withm for b in e.get("bookmakers") or []
                                      if any(mk.get("key") == m for mk in b.get("markets") or [])).most_common(6)),
                   tournaments=dict(Counter((e.get("sport_title") or e.get("tournament") or "?")[:30] for e in withm).most_common(5)),
                   redacted=any(isinstance(e, dict) and e.get("redacted") for e in evs[:5]))
        if withm:
            e = withm[0]
            for b in e.get("bookmakers") or []:
                for mk in b.get("markets") or []:
                    if mk.get("key") == m:
                        row["sample_outcome_keys"] = sorted({k for o in mk.get("outcomes") or [] for k in o})
                        row["sample_points"] = [o.get("point") for o in (mk.get("outcomes") or [])][:4]
                        break
    out[m] = row
calls += 1
r = c.get(API + "/events")
evs = r.json() if r.status_code == 200 else []
up = [e for e in evs if (hours_to(e) or -1) > 0][:3] if isinstance(evs, list) else []
mk = {}
for e in up:
    calls += 1
    r = c.get(API + f"/events/{e.get('id')}/markets")
    b = r.json() if r.status_code == 200 else None
    mk[str(e.get("id"))] = {"hours_to_start": round(hours_to(e) or 0, 1), "status": r.status_code,
                            "markets": (sorted({x.get("key") if isinstance(x, dict) else str(x) for x in b})
                                        if isinstance(b, list) else (sorted(b.keys())[:20] if isinstance(b, dict) else None))}
out["event_markets"] = mk
out["calls"] = calls
out["at"] = now.isoformat()
print(json.dumps(out, indent=1, default=str))
