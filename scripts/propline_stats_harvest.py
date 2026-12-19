"""PropLine historical player-log harvest on the supplemental keys.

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
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import httpx

import propline_nightly_cdb as cdb
import propline_nightly_closeout as n
from tbt.data.offline_odds import norm_text
from tbt.services.propline_live import (
    ACCOUNT_STOPS, SUPPLEMENTAL_SUFFIXES as SUFFIXES, PropLineClient, supplemental_keys,
)

PROBE_CALLS = 40
ROOT = "research/propline-stats-harvest"
REGISTRY = ROOT + "/registry.json.gz"
SEED_DIRS = ("research/propline-serve-pilot/2026-12-12/49037517713-1",)
RESERVE = 10            # requests left untouched on every key
MAX_MISSES = 400        # full harvest only, after the strict probe succeeds
MAX_ERRORS = 3
PAGE = 100
YEAR_START = "2026-01-01"


def accounts(env):
    """Distinct supplemental keys; never the production key PROPL."""
    return dict(supplemental_keys(env))


def claim_probe(path, day, run):
    """First tick owns this UTC day, even if the runner dies after a request.

    A create-only Contents PUT (no sha) prevents a second owner on races.
    Never retry a claim by overwriting it or resuming a previous attempt.
    """
    raw = json.dumps({"day": day, "run": run, "max_probe_attempts": PROBE_CALLS}).encode()
    body = {"message": "research: reserve nightly PropLine probe",
            "content": base64.b64encode(raw).decode()}
    n.github(path, "PUT", json.dumps(body).encode())
    for delay in (1, 2, 4, 8):
        saved = n.github(path, optional=True)
        if saved and saved.get("sha") == n.blob_sha(raw):
            return
        time.sleep(delay)
    raise RuntimeError("Nightly probe claim could not be verified")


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
                name = norm_text(rec.get("player_name") or "")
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
                (norm_text(m.player1_name), norm_text(m.player2_name)))))].append(m)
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
            p = norm_text(name)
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


class Budget(PropLineClient):
    """Keep the harvest transport and telemetry under the shared account policy."""

    def __init__(self, keys, client, cap, *, day=None, probe=None):
        first, *fallback = keys.values()
        super().__init__(first, max_calls=cap, min_remaining=RESERVE, fallback_keys=fallback)
        self.client, self.day, self.probe = client, day, probe
        self.labels = {key: suffix for suffix, key in keys.items()}
        self.left = {k: 1000 for k in keys}
        self.attempts, self.reported, self.outcomes = Counter(), {}, {}
        self.errors = 0

    def get(self, path, params):
        try:
            return super().get(path, params)
        except RuntimeError as exc:
            if str(exc) not in ACCOUNT_STOPS:
                raise
            raise StopIteration("limits") from None

    def _get_once(self, path, params):
        k = self.labels[self.key]
        if self.calls >= self.max_calls:
            raise StopIteration("run_cap")
        if self.left[k] <= RESERVE:
            raise RuntimeError("PropLine daily quota reserve reached")
        # This is inside account failover: attempt 41 always needs proof, even
        # when attempt 40 was a rejected HTTP request for the same player.
        if self.calls >= PROBE_CALLS and (self.probe is None or not self.probe()):
            raise StopIteration("probe_no_gain")
        time.sleep(0.3)
        now = n.now()
        if reset_window(now) or (self.day and now.date().isoformat() != self.day):
            raise StopIteration("reset_window")
        self.calls += 1
        self.attempts[k] += 1
        self.left[k] -= 1
        try:
            r = self.client.get(n.API + "/sports/tennis/" + path, params=params,
                                headers={"X-API-Key": self.key, "Accept": "application/json"})
        except httpx.TransportError:
            self.outcomes[k] = "transport_unknown"
            self.reported.pop(k, None)
            return self._error(k)
        self.outcomes[k] = f"http_{r.status_code}"
        self.reported.pop(k, None)
        n.observe_quota("prop" + k, r)
        if r.status_code in (401, 403, 429):
            self.left[k] = 0
            raise RuntimeError(f"PropLine HTTP {r.status_code}")
        if r.status_code == 404:
            remaining = r.headers.get("X-Daily-Remaining", "")
            if remaining.isdecimal():
                self.left[k] = min(self.left[k], int(remaining))
                self.reported[k] = int(remaining)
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
        pair = tuple(sorted((norm_text(g.get("home_team") or ""), norm_text(g.get("away_team") or ""))))
        m = matches_by_key.get((day, pair))
        if m is None or player not in pair:
            continue
        side = 1 if player == norm_text(m.player1_name) else 2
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
        raise SystemExit("No supplemental PropLine keys")
    if n.REPO != "BackstageTalks/tbt-data":
        raise SystemExit("Private BlinQ archive required")
    args.reports.mkdir(parents=True, exist_ok=True)
    now = n.now()
    run = os.getenv("GITHUB_RUN_ID", "local") + "-" + os.getenv("GITHUB_RUN_ATTEMPT", "1")
    day = now.date().isoformat()
    base = f"{ROOT}/{day}/{run}"

    claim = f"{ROOT}/{day}/probe.json"
    if reset_window(now) or n.github(claim, optional=True) is not None:
        print(json.dumps({"run": run, "reason": "reset_window" if reset_window(now)
                          else "night_already_claimed", "attempts": {}}), flush=True)
        return
    if any(args.reports.glob("*.json.gz")):
        raise RuntimeError("Nightly probe requires an empty report directory")
    matches, sha = cdb.fetch_current(Path(".cache/tbt/propline-harvest/history"))
    by_key = defaultdict(list)
    for m in matches:
        if m.is_completed and m.scheduled_at.year == 2026 and str(m.tour or "").lower() in {"atp", "wta"}:
            by_key[(m.scheduled_at.date().isoformat(), tuple(sorted(
                (norm_text(m.player1_name), norm_text(m.player2_name)))))].append(m)
    unique = {k: v[0] for k, v in by_key.items() if len(v) == 1 and cdb.api_pro_gap_reason(v[0]) is not None}
    reg = load_registry()
    queue = plan(matches, reg, now)
    print(json.dumps({"keys": sorted(keys), "queue_players": len(queue), "cdb_sha": sha}), flush=True)

    # A failed CDB/registry preflight must not consume the next scheduled
    # tick. From this create-only claim onward, all retries skip the day.
    claim_probe(claim, day, run)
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

    probe_cells = None

    def validate_probe():
        # Use the actual importer's same-day unique identity, conflict and
        # NULL-only checks, never the cheaper per-page gain heuristic.
        nonlocal probe_cells
        if probe_cells is None:
            for k in list(raw):
                flush(k)
            staged, _ = cdb.stage_additions(matches, args.reports, n.now())
            probe_cells = sum(len(row["incoming_stats"]) for row in staged)
        return probe_cells

    with httpx.Client(timeout=25, follow_redirects=False) as client:
        cap = max(1, min(args.max_requests, 4000, 1000 * len(keys)))
        b = Budget(keys, client, cap, day=day, probe=validate_probe)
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
                if data is None:          # 404/5xx/transport: keep state, retry later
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
                    print(json.dumps({"calls": b.attempts, "candidate_cells": len(seen)}), flush=True)
        except StopIteration as exc:
            reason = str(exc)
        finally:
            for k in list(raw):
                flush(k)
            validate_probe()
            reg["updated_at_utc"] = n.now().isoformat()
            # Registry is committed only after a successful CDB publish
            # (--commit-registry), so a failed import is re-fetched next run.
            (args.reports.parent / "harvest-registry.json").write_text(json.dumps(reg))
            _store(f"{base}/registry.pending.json.gz", reg)
            summary = {"run": run, "cdb_sha": sha, "attempts": dict(b.attempts),
                       "probe_calls": min(PROBE_CALLS, b.calls), "probe_staged_cells": probe_cells,
                       "full_harvest_calls": max(0, b.calls - PROBE_CALLS),
                       "remaining": {k: b.reported.get(k) for k in keys},
                       "last_outcome": b.outcomes, "local_headroom": b.left, "reported": b.reported, "reason": reason,
                       "candidate_cells": len(seen), "batches": batches,
                       "cdb_writes": 0, "next_step": "propline_nightly_cdb.py publish"}
            _store(f"{base}/summary.json.gz", summary)
            print(json.dumps(summary), flush=True)
    if os.getenv("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            print("harvested=true", file=output)


if __name__ == "__main__":
    main()
