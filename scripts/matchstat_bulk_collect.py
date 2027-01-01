"""Read-only bulk collector for the free Matchstat (SportsAPI365) Tennis API (#2160).

Phase 1 of the bulk CDB enrichment: discover editions from the season calendar
and capture complete tournament draws (includeAll=true) into a PRIVATE store.
No CDB writes. Canonical writes stay with the existing guarded
cdb-staged-stats-import.yml (matchstat_draws_v1 batch) after pairing.

Budget rules (fail closed):
- every request first reserves the shared atomic BlinQ budget (conservative
  over-count against the primary ledger, never under-count);
- the provider's own x-ratelimit-requests-remaining header for THIS host is
  mandatory; the run stops when it is missing or reaches --keep;
- 401/402/403/429 stop immediately; no blind retry of empty/error responses;
- at most --max-requests attempts per subscription key, <= 1 request/second;
- several keys are used one after another: a key that is exhausted, rejected or
  returns no quota header is dropped for the whole run and the next one is used.
Public output is aggregate-only (counts and JSON key shapes, no values).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import time
from pathlib import Path

import httpx

from _bootstrap import ROOT  # noqa: F401
from tbt.providers.budget import RequestBudgetExceeded
from tbt.providers.guarded_rapidapi import GuardedRapidApiHttp
from matchstat_window_budget import Hold, WindowBudget

HOST = "tennis-api-atp-wta-itf.p.rapidapi.com"
BASE = f"https://{HOST}/tennis/v2"
STOP_STATUSES = {401, 402, 403, 429}


class _OwnQuotaBudget:
    """No-op reservation: Matchstat is guarded by its own remaining header."""

    def __call__(self, *a, **k):
        return None

    def close(self):
        return None


_own_quota_budget = _OwnQuotaBudget()


class Stop(Exception):
    pass


KEY_ENVS = ("MATCHSTAT_RAPIDAPI_KEY", "RAPIDAPI_KEY_B", "RAPIDAPI_KEY_BT", "RAPIDAPI_KEY_D",
            "RAPIDAPI_KEY_K", "RAPIDAPI_KEY_L", "RAPIDAPI_KEY_M",
            "RAPIDAPI_KEY_HBTBT", "RAPIDAPI_KEY_TTTBT")


def accounts(env):
    """Configured (label, key) pairs in order; blanks and duplicate keys dropped."""
    out, used = [], set()
    for name in KEY_ENVS:
        key = (env.get(name) or "").strip()
        if key and key not in used:
            used.add(key)
            out.append((name.rsplit("_", 1)[1] if name.startswith("RAPIDAPI_KEY_") else "primary", key))
    return out


class Client:
    def __init__(self, key, max_requests, keep, http=None, sleep=time.sleep, window_budget=None):
        if not key and http is None:
            raise Stop("credentials_missing")
        self.max, self.keep = max_requests, keep
        self.window_budget = window_budget
        if window_budget is not None:
            window_budget.limit, window_budget.keep = max_requests, keep
        if http is None:
            try:
                # Shared atomic reservation + mandatory provider header live in the adapter.
                # Separate free subscription with its own provider quota header; it must
                # not consume or be gated by the paid TennisAPI shared daily budget.
                http = GuardedRapidApiHttp(key, HOST, timeout=30.0, provider_reserve=keep,
                                           budget=window_budget if window_budget is not None else _own_quota_budget)
            except Exception as exc:
                raise Stop("shared_budget_unavailable") from exc
        self.http = http
        self.sleep, self.attempts, self.remaining, self._last = sleep, 0, None, 0.0
        self.by_endpoint = {}

    def get(self, kind, path, params=None):
        if self.window_budget is not None:
            return self._once(kind, path, params)  # never retry an uncertain debit
        for attempt in range(2):
            try:
                return self._once(kind, path, params)
            except Stop as exc:
                if attempt or not str(exc).startswith(("transport_timeout", "http_5")):
                    raise
                self.sleep(2)

    def _once(self, kind, path, params):
        if self.attempts >= self.max:
            raise Stop("run_cap_reached")
        if self.remaining is not None and self.remaining <= self.keep:
            raise Stop("provider_remaining_reached")
        if self.window_budget is not None:
            try:
                self.remaining = self.window_budget.available()
            except Hold as exc:
                raise Stop(str(exc)) from None
            if self.remaining <= self.keep:
                raise Stop("provider_remaining_reached")
        wait = 1.0 - (time.monotonic() - self._last)
        if wait > 0:
            self.sleep(wait)
        self._last = time.monotonic()
        self.attempts += 1
        self.by_endpoint[kind] = self.by_endpoint.get(kind, 0) + 1
        try:
            resp = self.http.get(BASE + path, params=params)
        except Hold as exc:
            raise Stop(str(exc)) from None
        except RequestBudgetExceeded as exc:
            raise Stop("guard: " + str(exc)[:120]) from None
        except httpx.TimeoutException as exc:
            # Unknown debit. Never cross the reserve or retry without a baseline.
            previous, self.remaining = self.remaining, None
            if previous is None or previous - 1 <= self.keep or self.attempts >= self.max:
                raise Stop("transport_" + type(exc).__name__) from None
            raise Stop("transport_timeout") from None
        except httpx.HTTPError as exc:
            self.remaining = None
            # Keep everything captured so far; never include the URL or headers.
            raise Stop("transport_" + type(exc).__name__) from None
        if self.window_budget is not None:
            if not 200 <= resp.status_code < 300:
                raise Stop(f"http_{resp.status_code}")  # pending reservation stays spent
            try:
                self.window_budget.confirm(resp)
            except Hold as exc:
                raise Stop(str(exc)) from None
        raw = resp.headers.get("x-ratelimit-requests-remaining")
        if raw is None or not str(raw).strip().isdigit():
            self.remaining = None
            raise Stop("provider_remaining_header_missing")
        self.remaining = int(raw)
        if resp.status_code in STOP_STATUSES or 500 <= resp.status_code < 600:
            raise Stop(f"http_{resp.status_code}")
        if not 200 <= resp.status_code < 300 or not resp.content:
            return None
        try:
            return resp.json()
        except ValueError:
            return None


class KeyPool:
    """Client facade over several keys; moves on only when the current key stops."""

    def __init__(self, clients, strict=False):
        self.strict = strict
        self.failed_targets = set()
        self.clients = list(clients)   # [(label, Client)]
        if not self.clients:
            raise Stop("credentials_missing")
        self.index, self.stops = 0, {}

    def get(self, kind, path, params=None):
        target = (kind,path,json.dumps(params,sort_keys=True)) if self.strict else None
        if target in self.failed_targets:
            raise Stop("target_skipped")
        while self.index < len(self.clients):
            label, client = self.clients[self.index]
            try:
                return client.get(kind, path, params)
            except Stop as exc:
                self.stops[label] = str(exc)
                if self.strict and str(exc) not in ("run_cap_reached", "provider_remaining_reached"):
                    self.index += 1
                    self.failed_targets.add(target)
                    if self.index < len(self.clients):
                        raise Stop("target_skipped") from None
                    raise
                self.index += 1
        raise Stop("all_keys_stopped")

    def close(self):
        if self.strict:
            for _,client in self.clients:
                client.window_budget.close()

    @property
    def attempts(self):
        return sum(c.attempts for _, c in self.clients)

    @property
    def remaining(self):
        known = [c.remaining for _, c in self.clients if c.remaining is not None]
        return sum(known) if len(known) == len(self.clients) else None

    @property
    def by_endpoint(self):
        total = {}
        for _, c in self.clients:
            for k, n in c.by_endpoint.items():
                total[k] = total.get(k, 0) + n
        return total

    def key_report(self):
        return {label: {"requests": c.attempts, "remaining": c.remaining,
                        "stop_reason": self.stops.get(label)} for label, c in self.clients}


def build_pool(found, cap, keep, env=os.environ):
    flag = env.get("BLINQ_MATCHSTAT_DURABLE_BUDGET", "off")
    if flag not in ("", "off", "on"):
        raise Stop("quota_flag_invalid")
    strict = flag == "on"
    return KeyPool(((label, Client(key, cap, keep,
                    window_budget=WindowBudget(label, key) if strict else None))
                    for label, key in found), strict=strict)


def rows_of(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("data", "results", "items", "tournaments"):
            if isinstance(payload.get(key), list):
                return payload[key]
    return []


def has_next(payload):
    if isinstance(payload, dict):
        for holder in (payload, payload.get("meta") or {}, payload.get("pagination") or {}):
            if isinstance(holder, dict) and "hasNextPage" in holder:
                return bool(holder["hasNextPage"])
    return False


def shape(value, depth=0):
    """Key/type shape only; never values."""
    if depth > 5:
        return "…"
    if isinstance(value, dict):
        return {k: shape(v, depth + 1) for k, v in list(value.items())[:40]}
    if isinstance(value, list):
        return [shape(value[0], depth + 1)] if value else []
    return type(value).__name__


def edition_key(item):
    for key in ("id", "tournamentId", "editionId"):
        if isinstance(item, dict) and isinstance(item.get(key), (int, str)) and str(item[key]).strip():
            return str(item[key])
    return None


def edition_date(item):
    for key in ("date", "startDate", "start", "dateStart"):
        value = item.get(key) if isinstance(item, dict) else None
        if isinstance(value, str) and len(value) >= 10:
            return value[:10]
    return ""


def count_matches(payload):
    """Count dicts that look like matches and those carrying stats for both sides."""
    total = with_stats = 0
    stack = [payload]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            keys = {k.lower() for k in node}
            if any("player1" in k or "home" in k for k in keys) and any(
                    "player2" in k or "away" in k for k in keys):
                total += 1
                p1, p2 = node.get("player1"), node.get("player2")
                st = node.get("stats") if isinstance(node.get("stats"), dict) else {}
                if ((isinstance(p1, dict) and isinstance(p2, dict)
                        and p1.get("stats") and p2.get("stats"))
                        or (st.get("player1") and st.get("player2"))):
                    with_stats += 1
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return total, with_stats


def run(client, state, out_dir, year, tours, today, fallback_years=1):
    """Current season first; when its completed editions are exhausted, older seasons."""
    report = None
    for y in range(year, year - fallback_years - 1, -1):
        part = run_year(client, state, out_dir, y, tours, today)
        if report is None:
            report = part
        else:
            for k in ("editions_fetched", "draw_match_like", "draw_with_stats", "empty_responses"):
                report[k] += part[k]
            report["stop_reason"] = part["stop_reason"]
        report.setdefault("years", []).append(y)
        if part["stop_reason"] != "queue_exhausted":
            break
    report["requests"] = client.attempts
    report["requests_by_endpoint"] = client.by_endpoint
    report["provider_remaining"] = client.remaining
    return report


def run_year(client, state, out_dir, year, tours, today):
    report = {"editions_fetched": 0, "draw_match_like": 0, "draw_with_stats": 0,
              "empty_responses": 0, "shapes": {}}
    cal = state.setdefault("calendar", {})
    seen = state.setdefault("seen_editions", {})
    try:
        for tour in tours:
            key = f"{tour}:{year}"
            if key in cal and cal[key].get("fetched") == today:
                continue
            items, page = [], 1
            interrupted = False
            while True:
                try:
                    payload = client.get("calendar", f"/{tour}/tournament/calendar/{year}",
                                     {"pageSize": 500, "pageNo": page})
                except Stop as exc:
                    if str(exc)!="target_skipped":raise
                    interrupted=True
                    break
                if payload is None:
                    report["empty_responses"] += 1
                    break
                report["shapes"].setdefault("calendar", shape(payload))
                batch = rows_of(payload)
                items.extend({"id": edition_key(i), "date": edition_date(i)}
                             for i in batch if edition_key(i))
                if not batch or not has_next(payload) or page >= 5:
                    break
                page += 1
            if interrupted:continue
            cal[key] = {"fetched": today, "editions": items}
        queue = []
        for tour in tours:
            for item in cal.get(f"{tour}:{year}", {}).get("editions", []):
                ident = f"{tour}:{item['id']}:{year}"
                # Completed editions only (started >= 8 days ago), newest first.
                if ident not in seen and item["date"] and item["date"] <= (
                        dt.date.fromisoformat(today) - dt.timedelta(days=8)).isoformat():
                    queue.append((item["date"], tour, item["id"], ident))
        queue.sort(reverse=True)
        for _, tour, eid, ident in queue:
            try:
                payload = client.get("draws", f"/tournament/{tour}/{eid}/{year}/draws",
                                 {"includeAll": "true"})
            except Stop as exc:
                if str(exc)=="target_skipped":continue
                raise
            if payload is None:
                report["empty_responses"] += 1
                seen[ident] = {"status": "empty", "at": today}
                continue
            report["shapes"].setdefault("draws", shape(payload))
            total, stats = count_matches(payload)
            report["editions_fetched"] += 1
            report["draw_match_like"] += total
            report["draw_with_stats"] += stats
            (out_dir / f"draws-{tour}-{eid}-{year}.json").write_text(
                json.dumps(payload, sort_keys=True), encoding="utf-8")
            seen[ident] = {"status": "captured", "at": today, "matches": total}
    except Stop as exc:
        report["stop_reason"] = str(exc)
    report.setdefault("stop_reason", "queue_exhausted")
    report["requests"] = client.attempts
    report["requests_by_endpoint"] = client.by_endpoint
    report["provider_remaining"] = client.remaining
    return report


PROBE_PATTERNS = (
    (re.compile(r"^/(atp|wta)/player/past-matches/[1-9][0-9]{0,9}$"),
     {"include": "round,tournament.court,tournament.rank,stat", "pageSize": 500, "pageNo": 1}),
    (re.compile(r"^/extend/api/historical-odds/history$"), {"market_id": 1}),
)


PAST_PARAMS = {"include": "round,tournament.court,tournament.rank,stat", "pageSize": 500}
REFRESH_DAYS = 14


def _player_pool(raw_dir, year):
    """(tour, Matchstat player id) -> name from captured private raw files of any season
    (ids are stable across seasons, so a new season bootstraps from older captures)."""
    pool = {}
    for f in sorted(Path(raw_dir).glob("*.json")):
        m = re.match(r"^(draws|past)-(atp|wta)-\d+-(\d{4})\.json$", f.name)
        if not m:
            continue
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        stack = [data]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                for k in ("player1", "player2"):
                    p = node.get(k)
                    if isinstance(p, dict) and isinstance(p.get("id"), int) and p.get("name"):
                        pool.setdefault((m[2], p["id"]), p["name"])
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)
    return pool


# Exact per-side missing mask (#2169). Direct service/return pair outranks the
# rest; absent key or NULL is a gap, zero is an observation (no imputation).
PAIR_FIELDS = ("service_points_total", "return_points_total")
MASK_FIELDS = PAIR_FIELDS + (
    "service_points_won", "return_points_won", "first_serve_win", "second_serve_win",
    "aces", "double_faults", "break_point_serve_win", "break_point_return_win")
PAIR_WEIGHT = 3
BP_WEIGHT = 2   # #2169: BP is the main remaining ATP/WTA/Challenger gap


def side_gap(stats, side):
    """Weighted missing cells for one player side of one match."""
    miss = [f for f in MASK_FIELDS if stats.get(f"p{side}_{f}") is None]
    return sum(PAIR_WEIGHT if f in PAIR_FIELDS else BP_WEIGHT if f.startswith("break_point") else 1
               for f in miss)


def _missing_by_name(history_path, keys_fn):
    """name-key -> weighted missing stat cells over finished CDB matches (no values leave)."""
    import pandas as pd
    d = pd.read_parquet(history_path, columns=["tour", "player1_name", "player2_name", "stats_json", "winner_id"])
    d = d[d.winner_id.notna()]
    miss = {}
    for r in d.itertuples():
        st = json.loads(r.stats_json) if r.stats_json else {}
        if not isinstance(st, dict):
            st = {}
        for side, name in ((1, r.player1_name), (2, r.player2_name)):
            gap = side_gap(st, side)
            if not gap:
                continue
            for k in keys_fn(name):
                miss[(r.tour, k)] = miss.get((r.tour, k), 0) + gap
    return miss


def run_seasons(client, state, out_dir, year, raw_dir, history_path, previous_path, today):
    """Current season first; the calls it leaves go to the previous season on the same day."""
    report = run_players(client, state, out_dir, year, raw_dir, history_path, today)
    report["seasons"] = {str(year): {"candidates": report["candidates"], "players": report["players"],
                                     "matches_with_stats": report["matches_with_stats"], "requests": report["requests"]}}
    if previous_path is None or "stop_reason" in report:
        return report
    before = client.attempts
    part = run_players(client, state, out_dir, year - 1, raw_dir, previous_path, today)
    report["seasons"][str(year - 1)] = {"candidates": part["candidates"], "players": part["players"],
                                         "matches_with_stats": part["matches_with_stats"],
                                         "requests": client.attempts - before}
    for key in ("candidates", "players", "matches_with_stats"):
        report[key] += part[key]
    for key in ("requests", "provider_remaining", "stop_reason"):
        if key in part:
            report[key] = part[key]
    return report


def run_players(client, state, out_dir, year, raw_dir, history_path, today):
    """Per-player season (past-matches): ~80 stat rows per call, prioritised by CDB gaps."""
    from matchstat_draws_pair import keys
    pool = _player_pool(raw_dir, year)
    miss = _missing_by_name(history_path, keys)
    seen = state.setdefault("players", {})
    unanswered = state.setdefault("players_unanswered", {})
    recent = (dt.date.fromisoformat(today) - dt.timedelta(days=REFRESH_DAYS)).isoformat()
    # A finished season does not change any more: one answer from after its end is final.
    cutoff = min(recent, f"{year + 1}-01-01")
    finished = today > f"{year}-12-31"
    ranked = []
    for (tour, pid), name in pool.items():
        last = seen.get(f"{tour}:{pid}:{year}", "")
        if last and last >= cutoff or unanswered.get(f"{tour}:{pid}:{year}", "") >= recent:
            continue
        score = max((miss.get((tour, k), 0) for k in keys(name)), default=0)
        if score > 0:
            # In a finished season the players never asked come before a last look at the others.
            ranked.append((finished and bool(last), -score, pid, tour))
    ranked.sort()
    report = {"strategy": "players", "pool": len(pool), "candidates": len(ranked),
              "players": 0, "matches_with_stats": 0}
    try:
        for _, _, pid, tour in ranked:
            params = dict(PAST_PARAMS, filter=f"GameYear:{year};PlayerGroup:singles")
            try:
                payload = client.get("past-matches", f"/{tour}/player/past-matches/{pid}", params)
            except Stop as exc:
                if str(exc)=="target_skipped":continue
                raise
            if payload is None:     # no capture: never final, asked again after two weeks
                unanswered[f"{tour}:{pid}:{year}"] = today
                continue
            seen[f"{tour}:{pid}:{year}"] = today
            unanswered.pop(f"{tour}:{pid}:{year}", None)
            (out_dir / f"past-{tour}-{pid}-{year}.json").write_text(
                json.dumps(payload, sort_keys=True), encoding="utf-8")
            report["players"] += 1
            report["matches_with_stats"] += count_matches(payload)[1]
    except Stop as exc:
        report["stop_reason"] = str(exc)
    report["requests"] = client.attempts
    report["provider_remaining"] = client.remaining
    return report


def probe(client, path, year, match_key, out_dir):
    """Exactly one whitelisted read-only request; private raw + aggregate report."""
    for pattern, params in PROBE_PATTERNS:
        if pattern.match(path):
            break
    else:
        raise Stop("probe_path_not_allowed")
    params = dict(params)
    if "past-matches" in path:
        params["filter"] = f"GameYear:{year};PlayerGroup:singles"
    else:
        if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,80}", match_key or ""):
            raise Stop("match_key_required")
        params["match_key"] = match_key
    report = {"probe_path": path}
    try:
        payload = client.get("probe", path, params)
    except Stop as exc:
        report["stop_reason"] = str(exc)
        payload = None
    if payload is not None:
        (out_dir / "probe.json").write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
        rows = rows_of(payload)
        total, stats = count_matches(payload)
        report.update(rows=len(rows), match_like=total, with_both_stats=stats,
                      has_next=has_next(payload), shape=shape(payload))
    else:
        report.setdefault("stop_reason", "empty_response")
    report["requests"] = client.attempts
    report["provider_remaining"] = client.remaining
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int, default=dt.date.today().year)
    ap.add_argument("--tours", default="atp,wta")
    ap.add_argument("--max-requests", type=int, default=50)
    ap.add_argument("--keep", type=int, default=0)
    ap.add_argument("--fallback-years", type=int, default=1)
    ap.add_argument("--probe-path", default="")
    ap.add_argument("--match-key", default="")
    ap.add_argument("--strategy", choices=["draws", "players"], default="draws")
    ap.add_argument("--raw-dir", type=Path, help="captured private raw files (players strategy)")
    ap.add_argument("--history", type=Path, help="CDB history-YEAR.parquet (players strategy)")
    ap.add_argument("--previous-history", type=Path, help="CDB history of YEAR-1; gets the calls YEAR leaves (players strategy)")
    ap.add_argument("--state", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--report", type=Path, required=True)
    a = ap.parse_args()
    if not 1 <= a.max_requests <= 50:
        raise SystemExit("max-requests must be 1..50 per key (free plan)")
    tours = [t for t in a.tours.split(",") if t in ("atp", "wta")]
    state = json.loads(a.state.read_text()) if a.state.exists() else {}
    a.out_dir.mkdir(parents=True, exist_ok=True)
    try:
        found = accounts(os.environ)
        if a.probe_path:
            found = found[:1]   # a probe is exactly one call on one key
        client = build_pool(found, a.max_requests, a.keep)
    except Stop as exc:
        raise SystemExit(f"BLOCKED: {exc}") from None
    try:
        if a.probe_path:
            try:
                report = probe(client, a.probe_path, a.year, a.match_key, a.out_dir)
            except Stop as exc:
                raise SystemExit(f"BLOCKED: {exc}") from None
            a.report.write_text(json.dumps(report, indent=1, sort_keys=True), encoding="utf-8")
            print(json.dumps({k: v for k, v in report.items() if k != "shape"}, sort_keys=True))
            return
        if a.strategy == "players":
            if not (a.raw_dir and a.history and a.history.exists()):
                raise SystemExit("BLOCKED: players strategy needs --raw-dir and --history")
            if a.previous_history and not a.previous_history.exists():
                raise SystemExit("BLOCKED: previous season history is missing")
            report = run_seasons(client, state, a.out_dir, a.year, a.raw_dir, a.history,
                                 a.previous_history, dt.date.today().isoformat())
        else:
            report = run(client, state, a.out_dir, a.year, tours, dt.date.today().isoformat(), a.fallback_years)
        report["keys"] = client.key_report()
        a.state.write_text(json.dumps(state, sort_keys=True), encoding="utf-8")
        a.report.write_text(json.dumps(report, indent=1, sort_keys=True), encoding="utf-8")
        print(json.dumps({k: v for k, v in report.items() if k != "shapes"}, sort_keys=True))


    finally:
        client.close()

if __name__ == "__main__":
    main()
