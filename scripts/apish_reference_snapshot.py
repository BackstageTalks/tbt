"""API.SH Tennis Abstract reference snapshots -> private tbt-data (one ASH account).

elo:   ATP + WTA surface Elo (weekly, 2 credits; a 3rd/4th only if a tour has >1000 players)
probe: elo + surface-speed reports + one player profile per tour (6 credits)
Every accepted response is archived once under research/apish/<day>/ with its
observation time. Research only: no CDB, model or offer change. Logs: aggregates.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import gzip
import json
import os
from time import sleep
from collections import Counter, defaultdict
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from matchstat_draws_pair import keys

BASE = "https://api.api.sh/tennisabstract/v1/"
ROOT = "research/apish"
SURFACES = ("elo", "hard_elo", "clay_elo", "grass_elo")
PROFILES = {"atp": "CarlosAlcaraz", "wta": "IgaSwiatek"}
MAX_AGE_DAYS = 45  # ratings may pause in the off-season; older is reported as a failure
MAX_CALLS = 8


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(key, path, params, *, on_response=None):
    req = Request(BASE + path + "?" + urlencode({**params, "raw": 0}),
                  headers={"x-api-key": key, "Accept": "application/json"})
    try:
        with build_opener(NoRedirect()).open(req, timeout=60) as res:
            if on_response is not None:
                on_response(res)
            payload = json.loads(res.read(16_000_000))
    except HTTPError as exc:
        if on_response is not None:
            on_response(exc)
        raise RuntimeError(f"{path} HTTP_{exc.code}") from None
    except (URLError, OSError, ValueError):
        raise RuntimeError(f"{path} network_or_json") from None
    if not isinstance(payload, dict) or payload.get("success") is False:
        raise RuntimeError(f"{path} unexpected_response")
    return payload


def number(v):
    return type(v) in (int, float) and v == v


def check_elo(rows, updated, today):
    """Problems that make an Elo snapshot unfit to archive as a valid week."""
    bad = []
    if len(rows) < 200:
        bad.append("too_few_players")
    if any(not r.get("player") or not number(r.get("elo")) or not 500 < r["elo"] < 3500 for r in rows):
        bad.append("bad_name_or_elo")
    top = rows[:100]
    if any(sum(number(r.get(f)) for r in top) < 90 for f in SURFACES[1:3]):
        bad.append("top100_hard_or_clay_missing")
    try:
        age = (today - dt.date.fromisoformat(str(updated)[:10])).days
    except ValueError:
        bad.append("no_updated_date")
    else:
        if not -1 <= age <= MAX_AGE_DAYS:
            bad.append("stale_or_future")
    return bad


def elo(key, tour, get):
    rows, offset, first, calls = [], 0, None, 0
    while calls < 2:
        params = {"tour": tour, "limit": 1000}
        if offset:
            params["offset"] = offset
        page = get(key, "elo", params)
        calls += 1
        first = first or page
        rows += page.get("ratings") or []
        offset = page.get("next_offset")
        if not offset:
            break
    return {**first, "ratings": rows, "next_offset": offset}, calls


def shape(rows):
    """Column -> non-null count and numeric range; no names or row values."""
    out = {}
    for r in rows:
        for k, v in (r.items() if isinstance(r, dict) else ()):
            c = out.setdefault(str(k)[:40], {"n": 0})
            if v not in (None, ""):
                c["n"] += 1
            if number(v):
                c["min"], c["max"] = min(v, c.get("min", v)), max(v, c.get("max", v))
    return out


def row_list(payload):
    lists = {k: v for k, v in payload.items() if isinstance(v, list) and v and isinstance(v[0], (dict, list))}
    if not lists:
        return None, [], []
    k = max(lists, key=lambda x: len(lists[x]))
    cols = payload.get("columns") if isinstance(payload.get("columns"), list) else []
    rows = [dict(zip(map(str, cols), r)) if isinstance(r, list) else r for r in lists[k]]
    return k, rows, cols


def active_coverage(history, boards):
    """Share of current-season main-tour players (5+ matches) with a unique Elo row."""
    from apish_cdb_pilot import load
    year = dt.datetime.now(dt.timezone.utc).year
    seen = defaultdict(Counter)
    for r in load(history, year):
        if r["group"] == "main tour":
            for p in r["p"]:
                seen[r["tour"]][p] += 1
    out = {}
    for tour, rows in boards.items():
        index = defaultdict(set)
        for i, r in enumerate(rows):
            for k in keys(r.get("player")):
                index[k].add(i)
        c = Counter()
        for (_, name), n in seen[tour].items():
            if n < 5:
                continue
            c["active"] += 1
            hits = set().union(*(index.get(k, set()) for k in keys(name)))
            c["matched" if len(hits) == 1 else "ambiguous" if hits else "missing"] += 1
            if len(hits) == 1:
                row = rows[next(iter(hits))]
                for f in SURFACES[1:]:
                    c["with_" + f] += number(row.get(f))
        out[tour] = dict(c)
    return out


def store(path, obj):
    """Create-only archive; an existing snapshot of the same day is never replaced."""
    import propline_nightly_closeout as n
    if n.github(path, optional=True):
        return "exists"
    raw = gzip.compress(json.dumps(obj, separators=(",", ":"), sort_keys=True).encode(), mtime=0)
    n.github(path, "PUT", json.dumps({"message": "research: API.SH reference snapshot",
                                      "content": base64.b64encode(raw).decode()}).encode())
    # GitHub may answer 404 for a few seconds after a successful PUT (run 49726719337).
    for wait in (0, 2, 4, 8, 16, 30):
        sleep(wait)
        back = n.github(path, optional=True)
        if back:
            if back.get("sha") != n.blob_sha(raw):
                raise RuntimeError("archive read-back mismatch")
            return "stored"
    raise RuntimeError("archive not readable after write")


def run(mode, key, get=fetch, put=store, now=None, history=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    day, report, boards, problems, calls = now.date(), {"mode": mode}, {}, [], 0

    def keep(name, payload):
        return put(f"{ROOT}/{day.isoformat()}/{name}.json.gz",
                   {"schema": 1, "source": "Tennis Abstract via API.SH", "name": name,
                    "observed_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "payload": payload})

    for tour in ("atp", "wta"):
        try:
            payload, used = elo(key, tour, get)
        except RuntimeError as exc:
            problems.append(f"{tour}:{exc}")
            continue
        calls += used
        rows = boards[tour] = payload["ratings"]
        bad = check_elo(rows, payload.get("updated"), day)
        problems += [f"{tour}:{b}" for b in bad]
        report["elo_" + tour] = {"players": len(rows), "updated": str(payload.get("updated"))[:10],
                                 "with": {f: sum(number(r.get(f)) for r in rows) for f in SURFACES},
                                 "top100_with": {f: sum(number(r.get(f)) for r in rows[:100]) for f in SURFACES},
                                 "archive": "rejected" if bad else keep("elo-" + tour, payload)}
    if mode == "probe":
        for tour in ("atp", "wta"):
            for name, path, params in (("surface-speed-" + tour, "report",
                                        {"report": "surface-speed", "tour": tour, "limit": 1000}),
                                       ("player-" + tour, "player", {"player": PROFILES[tour], "tour": tour})):
                if calls >= MAX_CALLS:
                    break
                calls += 1
                try:
                    payload = get(key, path, params)
                except RuntimeError as exc:
                    problems.append(f"{name}:{exc}")
                    continue
                if path == "report":
                    where, rows, _ = row_list(payload)
                    report[name] = {"rows": len(rows), "list": where, "columns": shape(rows),
                                    "top_level": sorted(k for k in payload if k != where),
                                    "archive": keep(name, payload) if rows else "empty"}
                else:
                    report[name] = {"sections": {
                        str(s.get("id")): {"rows": len(s.get("rows") or []), "columns": s.get("columns")}
                        for s in payload.get("sections") or [] if isinstance(s, dict)}, "archive": keep(name, payload)}
    if history and boards:
        report["active_main_tour_coverage"] = active_coverage(history, boards)
    report.update(calls=calls, problems=problems)
    return report


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=("elo", "probe"), default="elo")
    p.add_argument("--history", type=Path)
    a = p.parse_args()
    key = os.environ.get("APISH_KEY", "")
    if not key:
        raise SystemExit("ASH missing")
    report = run(a.mode, key, history=a.history)
    text = json.dumps(report, indent=1, sort_keys=True)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as fh:
            fh.write("```json\n" + text + "\n```\n")
    if report["problems"]:
        raise SystemExit("API.SH snapshot problems: " + ", ".join(report["problems"]))


if __name__ == "__main__":
    main()
