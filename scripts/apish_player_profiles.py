"""Archive Tennis Abstract player profiles (year-end surface Elo, serve/return splits) once.

One ASH account, one credit per player, hard cap. Each chunk is persisted to private
tbt-data before the next calls, and archived players are never requested again.
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import os
import subprocess
import time
from collections import Counter, defaultdict
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from apish_reference_snapshot import BASE, ROOT, NoRedirect, store
from matchstat_draws_pair import keys, norm

REPO = os.environ.get("TBT_DATA_REPOSITORY", "BackstageTalks/tbt-data")
FOLDER = ROOT + "/players"
HARD_CAP = 320
CHUNK = 25
SEASONS = range(2023, 2027)


class Stop(Exception):
    """Account-level refusal: no further calls."""


def gh(path, raw=False):
    args = ["gh", "api", f"repos/{REPO}/contents/{path}"]
    if raw:
        args += ["-H", "Accept: application/vnd.github.raw"]
    res = subprocess.run(args, capture_output=True, timeout=180)
    if res.returncode:
        if b"404" in res.stderr:
            return None
        raise RuntimeError("tbt-data read failed")
    return res.stdout


def listing(path):
    out = gh(path)
    return sorted(x["name"] for x in json.loads(out)) if out else []


def read(path):
    return json.loads(gzip.decompress(gh(path, raw=True)))


def archived():
    """CDB player id -> archived record (status ok / not_found / wrong_player)."""
    out = {}
    for name in listing(FOLDER):
        if name.endswith(".json.gz"):
            out.update(read(f"{FOLDER}/{name}")["players"])
    return out


def boards():
    """Latest weekly Elo boards, used only to resolve slugs."""
    out = {}
    days = [d for d in listing(ROOT) if d[:2] == "20"]
    for tour in ("atp", "wta"):
        for day in reversed(days):
            if f"elo-{tour}.json.gz" in listing(f"{ROOT}/{day}"):
                out[tour] = read(f"{ROOT}/{day}/elo-{tour}.json.gz")["payload"]["ratings"]
                break
    return out


def choose(rows, per_tour):
    """Most frequent Jan-Mar players 2023-2026, so retired players count too (no current-rank bias)."""
    seen, names = defaultdict(Counter), {}
    for r in rows:
        if r["day"].year in SEASONS and r["day"].month <= 3 and r["group"] in ("main tour", "unclassified"):
            for pid, name in r["p"]:
                seen[r["tour"]][pid] += 1
                names[pid] = name
    return [(tour, pid, names[pid]) for tour in ("atp", "wta")
            for pid, _ in sorted(seen[tour].items(), key=lambda x: (-x[1], x[0]))[:per_tour]]


def resolve(name, board):
    """Unique board slug, else the full CDB name; None when only initials are known."""
    hits = {r.get("player_slug") for r in board if keys(r.get("player")) & keys(name)} - {None, ""}
    if len(hits) == 1:
        return hits.pop()
    tokens = norm(name)
    return name if len(tokens) > 1 and all(len(t) > 1 for t in tokens) else None


def fetch(key, player, tour):
    req = Request(BASE + "player?" + urlencode({"player": player, "tour": tour, "raw": 0}),
                  headers={"x-api-key": key, "Accept": "application/json"})
    try:
        with build_opener(NoRedirect()).open(req, timeout=60) as res:
            payload = json.loads(res.read(8_000_000))
    except HTTPError as exc:
        if exc.code in (401, 402, 403, 429):
            raise Stop(f"HTTP_{exc.code}") from None
        return None, "not_found" if exc.code == 404 else "error"
    except (URLError, OSError, ValueError):
        return None, "error"
    return (payload, "ok") if isinstance(payload, dict) and payload.get("player") else (None, "error")


def collect(key, wanted, have, board, calls, get=fetch, put=store, run_id="local"):
    c, chunk, used, part = Counter(), {}, 0, 0

    def flush():
        nonlocal chunk, part
        if chunk:
            part += 1
            put(f"{FOLDER}/{run_id}-{part:03d}.json.gz", {"schema": 1, "source": "Tennis Abstract via API.SH",
                "observed_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "players": chunk})
            chunk = {}
    errors = 0
    try:
        for tour, pid, name in wanted:
            if pid in have:
                c["already_archived"] += 1
                continue
            player = resolve(name, board.get(tour, []))
            if player is None:
                c["unresolvable_name"] += 1
                continue
            if used >= min(calls, HARD_CAP) or errors >= 10:
                c["not_reached"] += 1
                continue
            used += 1
            try:
                payload, state = get(key, player, tour)
            except Stop as exc:
                c["stopped_" + str(exc)] += 1
                break
            if state == "error":  # transient: may be retried by a later run
                c["error"] += 1
                errors += 1
                continue
            errors = 0
            if state == "ok" and not keys(name) & keys(payload["player"].get("name")):
                state = "wrong_player"
            c[state] += 1
            chunk[pid] = {"tour": tour, "status": state, **({"payload": payload} if state == "ok" else {})}
            if len(chunk) >= CHUNK:
                flush()
            time.sleep(0.2 if get is fetch else 0)
    finally:
        flush()
    return {"calls": used, "counts": dict(c)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--history", type=Path, required=True)
    p.add_argument("--per-tour", type=int, default=150)
    p.add_argument("--calls", type=int, default=300)
    a = p.parse_args()
    key = os.environ.get("APISH_KEY", "")
    if not key:
        raise SystemExit("ASH missing")
    from apish_cdb_pilot import load
    wanted = choose(load(a.history, min(SEASONS)), a.per_tour)
    report = collect(key, wanted, archived(), boards(), a.calls, run_id=os.environ.get("GITHUB_RUN_ID", "local")
                     + "-" + os.environ.get("GITHUB_RUN_ATTEMPT", "1"))
    print("APISH_PROFILES", json.dumps({"wanted": len(wanted), **report}, sort_keys=True))


if __name__ == "__main__":
    main()
