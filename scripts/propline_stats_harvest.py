"""PropLine historical player-log harvest on the supplemental keys (B/M/K/D).

Collects ``players/{name}/games`` logs (aces, double faults, converted break
points) for 2026 ATP/WTA CDB matches with missing cells. Raw batches go to the
private tbt-data archive and to ``--reports`` in the exact bundle format read
by ``propline_nightly_cdb.py publish`` (NULL-only, locked, read-back verified).
This script itself never writes the CDB.

Never spends the production key ``PROPL``. A registry in tbt-data records which
player pages were already fetched, so paid data is not downloaded twice.
"""
from __future__ import annotations

import argparse
import base64
import gzip
import json
import os
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import httpx

import propline_nightly_cdb as cdb
import propline_nightly_closeout as n

SUFFIXES = ("B", "M", "K", "D", "L", "BT")
ROOT = "research/propline-stats-harvest"
REGISTRY = ROOT + "/registry.json.gz"
SEED_DIRS = ("research/propline-serve-pilot/2026-12-12/49037517713-1",)
RESERVE = 10            # requests left untouched on every key
MAX_MISSES = 400        # consecutive calls without a new candidate cell (unused quota expires at reset anyway)
MAX_ERRORS = 3
PAGE = 100
YEAR_START = "2026-01-01"


def accounts(env):
    """Distinct supplemental keys; never the production key PROPL."""
    prod = env.get("PROPL", "").strip()
    keys = {s: env.get("PROPL_" + s, "").strip() for s in SUFFIXES}
    values = [v for v in keys.values() if v]
    return {s: v for s, v in keys.items()
            if v and v != prod and values.count(v) == 1}


def reset_window(t):
    """Provider daily reset at 00:00 UTC: keep 23:55-00:05 UTC untouched."""
    return (t.hour == 23 and t.minute >= 55) or (t.hour == 0 and t.minute < 5)


def _store(path, obj):
    raw = gzip.compress(json.dumps(obj, sort_keys=True).encode(), mtime=0)
    old = n.github(path, optional=True)
    body = {"message": "research: PropLine stats harvest",
            "content": base64.b64encode(raw).decode()}
    if old:
        body["sha"] = old["sha"]
    n.github(path, "PUT", json.dumps(body).encode())
    for delay in (1, 2, 4, 8):
        saved = n.github(path, optional=True)
        if saved and saved["sha"] == n.blob_sha(raw):
            return
        time.sleep(delay)
    raise RuntimeError("archive verification failed: " + path)


def _read(path):
    obj = n.github(path, optional=True)
    if not obj:
        return None
    raw = base64.b64decode(obj["content"]) if obj.get("content") else None
    if raw is None or n.blob_sha(raw) != obj["sha"]:
        return None
    return json.loads(gzip.decompress(raw))


def load_registry():
    reg = _read(REGISTRY)
    if reg:
        return reg
    reg = {"schema": 1, "players": {}}
    for d in SEED_DIRS:
        listing = n.github(d, optional=True) or []
        for item in listing if isinstance(listing, list) else []:
            if not item["name"].endswith(".json.gz") or item["name"][0] not in "BM":
                continue
            bundle = _read(item["path"]) or {}
            for rec in bundle.get("records") or []:
                name = n.norm_text(rec.get("player_name") or "")
                if name:
                    reg["players"][name] = {"before": "2026-12-01T00:00:00Z", "done": True}
    return reg


COOLDOWN_DAYS = 7
# Observed PropLine detail coverage (archive audit 2026-12-13): Aug-Nov only,
# with a lag of a few weeks. Only gaps inside this window are queued.
COVERAGE_START = "2026-08-01"
LAG_DAYS = 21


def level_weight(level):
    """#2169: main tours first, Challenger/WTA125 next (BP gap), ITF last (off-season fill)."""
    lv = str(level or "").lower()
    if "itf" in lv or "futures" in lv:
        return 1
    if "challenger" in lv or "125" in lv:
        return 10
    if lv.startswith(("atp", "wta", "grand slam", "masters")):
        return 25
    return 1


def plan(matches, reg, now):
    """Players ranked by missing cells; ATP/WTA main level weighted highest."""
    index = defaultdict(list)
    for m in matches:
        if m.is_completed and m.scheduled_at.year == 2026 and str(m.tour or "").lower() in {"atp", "wta"}:
            index[(m.scheduled_at.date().isoformat(), tuple(sorted(
                (n.norm_text(m.player1_name), n.norm_text(m.player2_name)))))].append(m)
    weights, names, latest = Counter(), {}, {}
    lag_end = (now - timedelta(days=LAG_DAYS)).date().isoformat()
    for key, ms in index.items():
        m = ms[0]
        if not (COVERAGE_START <= key[0] <= lag_end):
            continue
        if len(ms) != 1 or len(set(key[1])) != 2 or m.scheduled_at > now:
            continue
        if not all(cdb._valid_name(p) for p in (m.player1_name, m.player2_name)):
            continue
        if cdb.api_pro_gap_reason(m) is None:   # quarantined conflict
            continue
        old = m.stats or {}
        level = level_weight(m.tournament_level)
        for i, name in enumerate((m.player1_name, m.player2_name), 1):
            missing = sum((2 if "break" in f else 1) * (old.get(f"p{i}_{f}") is None)
                          for f in cdb.STAT_FIELDS)
            if not missing:
                continue
            p = n.norm_text(name)
            names[p] = name
            weights[p] += missing * level
            latest[p] = max(latest.get(p, ""), key[0])
    queue = []
    for p, w in weights.items():
        state = reg["players"].get(p)
        if state and state.get("done") and state.get("fetched_at", "") >= latest[p]:
            continue          # nothing new since the last full fetch
        if state and state.get("cooldown_until", "") > now.isoformat() \
                and state.get("fetched_at", "") >= latest[p]:
            continue          # #2169: unproductive cohort, terminal until a new match
        before = (state or {}).get("before") if state and not state.get("done") else None
        # PropLine keeps break points only for a minority of players; a known
        # sets-only player is retried only when they played a new match.
        detail = (state or {}).get("detail")
        rank = (0 if detail else 1 if detail is None else 2)
        queue.append(((rank, -w, -int(latest[p].replace("-", ""))), (p, names[p], before)))
    queue.sort(key=lambda x: x[0])   # known detail players, most weighted gaps, newest
    return [item for _, item in queue]


class Budget:
    def __init__(self, keys, client, cap):
        self.keys, self.client, self.cap = keys, client, cap
        self.left = {k: 1000 for k in keys}
        self.calls, self.reported = Counter(), {}
        self.errors = 0

    def active(self):
        return [k for k in self.keys if self.left[k] > RESERVE]

    def get(self, path, params):
        keys = self.active()
        if not keys:
            raise StopIteration("limits")
        if sum(self.calls.values()) >= self.cap:
            raise StopIteration("run_cap")
        now = n.now()
        if reset_window(now):
            raise StopIteration("reset_window")
        k = min(keys, key=lambda x: self.calls[x])
        time.sleep(0.3)
        self.calls[k] += 1
        self.left[k] -= 1
        try:
            r = self.client.get(n.API + "/sports/tennis/" + path, params=params,
                                headers={"X-API-Key": self.keys[k], "Accept": "application/json"})
        except httpx.TransportError:
            return self._error(k)
        n.observe_quota("prop" + k, r)
        if r.status_code == 429:
            self.left[k] = 0
            return None, k
        if r.status_code == 404:
            self.errors = 0
            return None, k
        if r.status_code >= 500:
            return self._error(k)
        if r.status_code != 200:
            raise StopIteration(f"http_{r.status_code}")
        try:
            remaining = int(r.headers["X-Daily-Remaining"])
        except (KeyError, ValueError):
            raise StopIteration("quota_header")
        self.left[k] = min(self.left[k], remaining)
        self.reported[k] = remaining
        self.errors = 0
        return r.json(), k

    def _error(self, k):
        self.errors += 1
        if self.errors >= MAX_ERRORS:
            raise StopIteration("repeated_errors")
        return None, k


def gained(matches_by_key, player, games, seen):
    """New (match_id, field) cells this page could add (NULL-only)."""
    out = set()
    for g in games:
        if g.get("status") != "final" or not isinstance(g.get("stats"), dict):
            continue
        try:
            day = datetime.fromisoformat(str(g["commence_time"]).replace("Z", "+00:00")).date().isoformat()
        except (KeyError, ValueError):
            continue
        pair = tuple(sorted((n.norm_text(g.get("home_team") or ""), n.norm_text(g.get("away_team") or ""))))
        m = matches_by_key.get((day, pair))
        if m is None or player not in pair:
            continue
        side = 1 if player == n.norm_text(m.player1_name) else 2
        old = m.stats or {}
        for prefix, i in (("", side), ("opp_", 3 - side)):
            for f, field in zip(cdb.PROVIDER_COUNT_FIELDS, cdb.STAT_FIELDS):
                if cdb._number(g["stats"].get(prefix + f)) is not None and old.get(f"p{i}_{field}") is None:
                    out.add((str(m.match_id), f"p{i}_{field}"))
    return out - seen


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reports", type=Path, default=Path("reports-harvest"))
    ap.add_argument("--max-requests", type=int, default=4000)
    ap.add_argument("--commit-registry", type=Path, default=None,
                    help="persist a pending registry after a successful publish")
    args = ap.parse_args()
    if args.commit_registry:
        _store(REGISTRY, json.loads(args.commit_registry.read_text()))
        print("registry committed", flush=True)
        return
    keys = accounts(os.environ)
    if not keys:
        raise SystemExit("No supplemental PropLine keys (PROPL_B/M/K/D)")
    if n.REPO != "BackstageTalks/tbt-data":
        raise SystemExit("Private BlinQ archive required")
    args.reports.mkdir(parents=True, exist_ok=True)
    now = n.now()
    run = os.getenv("GITHUB_RUN_ID", "local") + "-" + os.getenv("GITHUB_RUN_ATTEMPT", "1")
    day = now.date().isoformat()
    base = f"{ROOT}/{day}/{run}"

    matches, sha = cdb.fetch_current(Path(".cache/tbt/propline-harvest/history"))
    by_key = defaultdict(list)
    for m in matches:
        if m.is_completed and m.scheduled_at.year == 2026 and str(m.tour or "").lower() in {"atp", "wta"}:
            by_key[(m.scheduled_at.date().isoformat(), tuple(sorted(
                (n.norm_text(m.player1_name), n.norm_text(m.player2_name)))))].append(m)
    unique = {k: v[0] for k, v in by_key.items() if len(v) == 1 and cdb.api_pro_gap_reason(v[0]) is not None}
    reg = load_registry()
    queue = plan(matches, reg, now)
    print(json.dumps({"keys": sorted(keys), "queue_players": len(queue), "cdb_sha": sha}), flush=True)

    raw, seen = defaultdict(list), set()
    misses, reason, batches = 0, "queue_exhausted", 0

    def flush(k):
        nonlocal batches
        if not raw[k]:
            return
        batches += 1
        bundle = {"research_only": True, "records": raw[k]}
        name = f"{k}-{batches:04d}.json.gz"
        (args.reports / name).write_bytes(gzip.compress(json.dumps(bundle).encode(), mtime=0))
        _store(f"{base}/{name}", bundle)
        raw[k] = []

    with httpx.Client(timeout=25, follow_redirects=False) as client:
        b = Budget(keys, client, max(1, min(args.max_requests, 1000 * len(keys))))
        try:
            pending = list(queue)
            streak = []
            while pending:
                if misses >= MAX_MISSES:
                    reason = f"no_gain_{MAX_MISSES}"
                    # #2169: no blind retries -- park the unproductive streak.
                    until = (n.now() + timedelta(days=COOLDOWN_DAYS)).isoformat()
                    for q in streak:
                        reg["players"].setdefault(q, {})["cooldown_until"] = until
                    break
                player, name, before = pending.pop(0)
                streak.append(player)
                params = {"limit": PAGE}
                if before:
                    params["before"] = before
                data, k = b.get("players/" + quote(name, safe="") + "/games", params)
                if data is None:          # 404/429/5xx/transport: keep state, retry later
                    misses += 1
                    continue
                state = reg["players"].setdefault(player, {})
                state["fetched_at"] = day
                if not isinstance(data, dict) or not isinstance(data.get("games"), list):
                    state.update(done=True)
                    misses += 1
                    continue
                games = data["games"]
                state["detail"] = any(isinstance(g.get("stats"), dict) and "breakpts_w" in g["stats"] for g in games)
                raw[k].append({"stage": "player_game_stats_probe", "player_name": name,
                               "captured_at_utc": n.now().isoformat(), "payload": data})
                gain = gained(unique, player, games, seen)
                seen |= gain
                misses = 0 if gain else misses + 1
                if gain:
                    streak.clear()
                    reg["players"][player].pop("cooldown_until", None)
                oldest = min((str(g.get("commence_time") or "") for g in games if g.get("commence_time")), default="")
                if len(games) >= PAGE and oldest[:10] > YEAR_START:
                    state.update(done=False, before=oldest)       # cursor survives early stops
                    if gain:
                        pending.insert(0, (player, name, oldest))   # productive: next page now
                    else:
                        pending.append((player, name, oldest))      # later in this run
                else:
                    state.update(done=True, before=oldest or before)
                if len(raw[k]) >= 25:
                    flush(k)
                    print(json.dumps({"calls": b.calls, "candidate_cells": len(seen)}), flush=True)
        except StopIteration as exc:
            reason = str(exc)
        finally:
            for k in list(raw):
                flush(k)
            reg["updated_at_utc"] = n.now().isoformat()
            # Registry is committed only after a successful CDB publish
            # (--commit-registry), so a failed import is re-fetched next run.
            (args.reports.parent / "harvest-registry.json").write_text(json.dumps(reg))
            _store(f"{base}/registry.pending.json.gz", reg)
            summary = {"run": run, "cdb_sha": sha, "attempts": dict(b.calls),
                       "remaining": b.left, "reported": b.reported, "reason": reason,
                       "candidate_cells": len(seen), "batches": batches,
                       "cdb_writes": 0, "next_step": "propline_nightly_cdb.py publish"}
            _store(f"{base}/summary.json.gz", summary)
            print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
