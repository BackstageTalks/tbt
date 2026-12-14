"""Read-only Live Tennis API probe (LTA_M): plan, upcoming coverage, odds coverage.

Max ~60 billable calls. Prints one JSON report; writes nothing.
"""
import collections, json, os, sys
import httpx

BASE = "https://api.livetennisapi.com/api/public/v1"
key = os.environ.get("LTA_M") or sys.exit("LTA_M missing")
c = httpx.Client(base_url=BASE, timeout=30, headers={"X-API-Key": key, "Authorization": f"Bearer {key}", "Accept": "application/json"})
rep = {}

def get(path, **params):
    r = c.get(path, params=params)
    return r.status_code, (r.json() if "json" in r.headers.get("content-type", "") else r.text[:300])

def rows(p):
    if isinstance(p, list): return p
    if isinstance(p, dict):
        for k in ("data", "matches", "results", "items"):
            if isinstance(p.get(k), list): return p[k]
    return []

rep["usage"] = get("/usage")
st, up = get("/matches", status="upcoming", limit=200)
ups = rows(up)
rep["upcoming_status"] = st
rep["upcoming_count"] = len(ups)
rep["upcoming_sample"] = ups[:2]
tour = collections.Counter()
for m in ups:
    t = m.get("tour") or (m.get("tournament") or {}).get("tour") if isinstance(m.get("tournament"), dict) else m.get("tour")
    tour[str(t or m.get("category") or m.get("level"))] += 1
rep["upcoming_by_tour"] = tour.most_common()
st, fx = get("/fixtures", limit=200)
rep["fixtures_status"] = st
rep["fixtures_count"] = len(rows(fx))
odds = collections.Counter(); sample = None
for m in ups[:50]:
    mid = m.get("id") or m.get("match_id")
    s, p = get("/markets", match_id=mid)
    if s == 403:
        odds["403_plan"] += 1; break
    n = len(rows(p)) if s == 200 else 0
    odds["with_market" if n else f"none_{s}"] += 1
    if n and sample is None: sample = p
rep["odds_on_first_50_upcoming"] = dict(odds)
rep["odds_sample"] = sample
rep["usage_after"] = get("/usage")
print(json.dumps(rep, ensure_ascii=False, indent=1, default=str)[:20000])
