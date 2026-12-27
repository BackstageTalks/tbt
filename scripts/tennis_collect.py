"""Nightly API.SH (Tennis Abstract) collection on GitHub Actions.

Read-only towards the CDB. Every response is archived in private tbt-data and never
requested twice. Requests are written to the state before they are sent, so one with
an unknown outcome (timeout, killed runner) is not repeated. Logs hold aggregates only.
"""
import argparse
import datetime as dt
import json
import os
import re
import time
from collections import Counter, defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

from tennis_state import State

TZ = ZoneInfo("Europe/Bratislava")
SLOTS = ("main", "B", "BT", "D", "K", "L", "M")
DAILY, MONTHLY, CHUNK = 30, 960, 10  # 1 000/month per account, spread over the month
ABSTRACT = "https://api.api.sh/tennisabstract/v1/"
REFUSED = (401, 402, 403, 429)


class Stop(Exception):
    """Account refused or exhausted: no further calls on it."""


def secret(slot):
    return "ASH" + ("" if slot == "main" else "_" + slot)


def accounts(text):
    chosen = [s.strip() for s in text.split(",") if s.strip()]
    if not chosen or len(set(chosen)) != len(chosen) or not set(chosen) <= set(SLOTS):
        raise SystemExit("accounts: choose from " + ",".join(SLOTS))
    return [s for s in SLOTS if s in chosen]


def full(name):
    from matchstat_draws_pair import norm
    tokens = norm(name)
    return " ".join(sorted(tokens)) if len(tokens) > 1 and min(map(len, tokens)) > 1 else ""


# ---- transport ---------------------------------------------------------------

def ash_get(slot, path, params):
    from tbt.providers.quota_sample import observe
    name = secret(slot)
    res = httpx.get(ABSTRACT + path, params={**params, "raw": 0}, timeout=60, follow_redirects=False,
                    headers={"x-api-key": os.environ[name].strip(), "Accept": "application/json"})
    observe(name, res)
    return res


def http_get(slot, path, params):
    """One attempt: (payload or None, status). Stop = refused; httpx errors = unknown outcome."""
    res = ash_get(slot, path, params)
    if res.status_code in REFUSED:
        raise Stop(f"HTTP_{res.status_code}")
    if not 200 <= res.status_code < 300:
        return None, f"HTTP_{res.status_code}"
    try:
        data = res.json()
    except ValueError:
        return None, "bad_json"
    if not isinstance(data, dict) or data.get("success") is False:
        return None, "bad_payload"
    return data, "ok"


class Account:
    """Reserve, send, archive. `requests` are (id, path, params, handler)."""

    def __init__(self, state, slot, cap, get, clock, stamp, pause=1.1):
        self.state, self.slot, self.cap = state, slot, cap
        self.get, self.clock, self.stamp, self.pause = get, clock, stamp, pause
        self.name = "ash:" + slot
        self.seen = state.data.setdefault("seen", {}).setdefault(self.name, {})
        self.c, self.stop, self.part, self.down = Counter(), None, 0, 0
        self.later = set()  # HTTP 5xx in this run: not before another day

    @property
    def room(self):
        return 0 if self.stop else max(0, self.cap - self.c["calls"])

    def open(self, rid):
        return rid not in self.seen and rid not in self.later

    def send(self, requests):
        day = self.clock().astimezone(TZ).date().isoformat()
        todo = [r for r in requests if self.open(r[0])][:min(self.room, CHUNK)]
        if not todo:
            return 0
        for r in todo:
            self.seen[r[0]] = "?"  # unknown until answered
        self.state.save()
        pages, sent = {}, 0
        for rid, path, params, handle in todo:
            if self.clock().astimezone(TZ).date().isoformat() != self.stamp[:10]:
                self.stop = self.stop or "day_changed"
            if self.stop:
                del self.seen[rid]  # proven not sent
                continue
            self.c["calls"] += 1
            sent += 1
            try:
                data, status = self.get(self.slot, path, params)
            except Stop as exc:
                self.stop = str(exc)
                del self.seen[rid]  # refused, nothing was delivered
                continue
            except httpx.HTTPError:
                self.c["unknown_outcome"] += 1
                if self.c["unknown_outcome"] >= 3:
                    self.stop = "network"
                continue
            finally:
                time.sleep(self.pause)
            if data is None:
                self.c[status] += 1
                if status.startswith("HTTP_5"):
                    del self.seen[rid]  # answered "not served": ask again on another day
                    self.later.add(rid)
                    self.down += 1
                    if self.down >= 3:
                        self.stop = "unavailable"
                    else:
                        time.sleep(10 * self.down)
                    continue
                self.seen[rid] = status
                if sum(n for k, n in self.c.items() if k.startswith("bad_")) >= 3:
                    self.stop = "provider_errors"
                continue
            self.down = 0
            self.seen[rid] = day
            pages[rid] = data
            try:
                handle(data)
            except (KeyError, TypeError, ValueError, AttributeError):
                self.c["bad_shape"] += 1  # archived, only not counted
        if pages:
            self.part += 1
            self.state.archive(f"pages/{self.stamp}-ash-{self.slot}-{self.part:02d}",
                               {"schema": 1, "account": self.name, "day": day, "responses": pages})
        self.state.save()  # pages are safe before the cursor moves on
        return sent

    def report(self):
        c = self.c
        bad = self.stop in ("HTTP_401", "HTTP_403", "network", "provider_errors")
        quota = self.stop == "HTTP_429" or (not self.cap and not bad)
        return dict(c, outcome="refused" if self.stop == "HTTP_402" else "cooldown" if self.stop == "payment_cooldown" else "failure" if bad else "data" if c["usable"] else "unavailable" if self.down else "quota" if quota else "no_new_data",
                    stop=self.stop, calls=c["calls"], usable=c["usable"], candidates=c["candidates"],
                    candidates_per_call=round(c["candidates"] / c["calls"], 2) if c["calls"] else None)


# ---- API.SH ------------------------------------------------------------------

def strict_history(payload, pid, index, evidence, conflicts, counts, *, observe=None, observe_candidates=None):
    """Audit per match. A conflicting duplicate vetoes the entire match."""
    from apish_cdb_pilot import derive
    player = full((payload.get("player") or {}).get("name"))
    if not player:
        return
    for m in payload["matches"]:
        counts["listed"] += 1
        if not isinstance(m, dict) or m.get("result") not in ("win", "loss"):
            continue
        me, them = m.get("stats"), m.get("opponent_stats")
        mine = derive(me, them)
        if not mine:
            counts["invalid_counts"] += 1
            continue
        try:
            day = dt.date.fromisoformat(str(m.get("date"))[:10])
        except ValueError:
            continue
        tokens = str(m.get("score") or "").split()
        if not 2 <= len(tokens) <= 5 or not all(re.fullmatch(r"[0-7]-[0-7](?:\(\d+\))?", t) for t in tokens):
            counts["score_format"] += 1
            continue
        sets = [(int(t[0]), int(t[2])) for t in tokens]
        if any(sorted(pair) not in ([0,6],[1,6],[2,6],[3,6],[4,6],[5,7],[6,7]) for pair in sets):
            continue
        wins = sum(a > b for a,b in sets)
        if wins not in (2,3) or wins <= len(sets)/2 or sets[-1][0] < sets[-1][1]:
            continue
        opponent = full((m.get("opponent") or {}).get("name"))
        if not opponent or player == opponent:
            continue
        hits = []
        oriented = False
        for r in index.get(pid, ()):
            if not -3 <= (r["day"] - day).days <= 16:
                continue
            i = 1 if r["p"][0][0] == pid else 2
            if (full(r["p"][i-1][1]), full(r["p"][2-i][1])) != (player, opponent):
                continue
            w = i if m["result"] == "win" else 3-i
            st = r["st"]
            if r["p"][0][0] == r["p"][1][0] or r["winner"] != r["p"][w-1][0]:
                continue
            oriented = True
            if st.get("total_sets") != len(sets):
                continue
            if all(st.get(f"p{j}_set{n}_games") == games for n,pair in enumerate(sets,1)
                   for j,games in zip((w,3-w),pair)):
                hits.append((r,i))
        if hits and observe_candidates is not None:
            # Keep all compatible canonical IDs before rejecting an ambiguous
            # observation. The extended offline review can veto a reciprocal
            # source copy that would otherwise hide these competing candidates.
            observe_candidates(m, tuple(r["id"] for r, _ in hits))
        if len(hits) != 1:
            counts["ambiguous" if hits else "score_mismatch" if oriented else "identity_or_window"] += 1
            continue
        r,i = hits[0]
        mid, st = r["id"], r["st"]
        values = {f"p{j}_{k}": v for j,d in ((i,mine),(3-i,derive(them,me))) for k,v in d.items()}
        if observe is not None:
            observe(mid, values, (me, them) if i == 1 else (them, me))
        if mid in evidence:
            counts["duplicate"] += 1
            if evidence[mid][0] != values:
                conflicts.add(mid)
        if any(st.get(k) is not None and abs(st[k]-v) > 1e-8 for k,v in values.items()):
            conflicts.add(mid)
        evidence[mid] = (values, sum(st.get(k) is None for k in values))




def ash_history(acc, rows, tour):
    """Re-rank open main-tour pages after each reserved chunk."""
    from apish_priority import Planner
    rows = [r for r in rows if r["tour"] == tour]
    index, evidence, conflicts = defaultdict(list), {}, set()
    for r in rows:
        for pid, _ in r["p"]:
            index[pid].append(r)
    more = acc.state.data.setdefault("ash_next", {}).setdefault(acc.slot, {})

    cursors = acc.state.data.setdefault("ash_page_yield", {}).setdefault(acc.slot, {})
    planner = Planner(rows, cursors)

    def request(pid, name, offset):
        params = {"player": name, "tour": tour, "limit": 500, **({"offset": offset} if offset else {}),
                  **({"career": "true"} if tour == "wta" else {})}

        def handle(data):
            more.pop(pid, None)
            if not isinstance(data.get("matches"), list):
                acc.c["bad_list"] += 1
                return
            if not full(name) or full(name) != full((data.get("player") or {}).get("name")):
                acc.c["wrong_player"] += 1
                return
            matched = set()

            def record(mid, values, raw):
                matched.add(mid)
                planner.record(mid, values, raw)

            strict_history(data, pid, index, evidence, conflicts, acc.c, observe=record)
            kind = "continuation" if offset else "first"
            acc.c[kind + "_pages"] += 1
            acc.c[kind + "_target_matches"] += planner.observe(pid, data, matched)
            acc.c["usable"] = len(evidence) - len(conflicts)
            acc.c["candidates"] = sum(n for mid, (_,n) in evidence.items() if mid not in conflicts)
            acc.c["conflicts"] = len(conflicts)
            nxt = data.get("next_offset")
            if type(nxt) is int and nxt > offset and data["matches"] :
                more[pid] = [name, nxt]
        return f"history/{tour}/{pid}/{offset}", "matches", params, handle

    while acc.room:
        candidates = []
        for pid, name in planner.names.items():
            name, offset = more.get(pid, (name, 0))
            if acc.open(f"history/{tour}/{pid}/{offset}"):
                candidates.append((pid, name, offset))
        chosen = planner.pick(candidates, min(CHUNK, acc.room))
        if not chosen or not acc.send([request(*q) for q in chosen]):
            break
    planner.report(acc.c)


def ash_profiles(acc, rows, have):
    """One profile per player, most CDB gaps first; those archived earlier are skipped."""
    from apish_cdb_pilot import choose
    from matchstat_draws_pair import keys
    todo = []
    for pid, name, tour in choose(rows, 4000):
        if pid in have:
            continue

        def handle(data, name=name):
            acc.c["usable"] += bool(keys(name) & keys((data.get("player") or {}).get("name")))
        todo.append((f"profile/{tour}/{pid}", "player", {"player": name, "tour": tour}, handle))
    while acc.room:
        batch = [r for r in todo if acc.open(r[0])]
        if not batch or not acc.send(batch):
            break


def ash_weekly(acc, today, path, extra, tours=("atp", "wta")):
    """Small boards, once per ISO week and tour."""
    week = "%d-%02d" % today.isocalendar()[:2]

    def handle(data):
        acc.c["usable"] += max((len(v) for v in data.values() if isinstance(v, list)), default=0)
    acc.send([(f"{path}/{tour}/{week}", path, {**extra, "tour": tour}, handle) for tour in tours])


def ash(acc, rows, today, have):
    if acc.slot in ("main", "B"):
        ash_history(acc, rows, "atp" if acc.slot == "main" else "wta")
    elif acc.slot == "BT":
        ash_weekly(acc, today, "elo", {"limit": 1000})
    elif acc.slot == "D":
        ash_profiles(acc, rows, have)
    elif acc.slot == "M":
        ash_weekly(acc, today, "report", {"report": "surface-speed", "limit": 1000}, ("atp",))  # WTA: HTTP 400
    else:
        acc.c["not_configured"] = 1  # K charting needs a match reference, L `players` answered HTTP 400


# ---- entry point -------------------------------------------------------------

MANUAL = {f"ash:{s}": s for s in SLOTS if s not in ("K", "L")}


def manual_room(state, name, day):
    # A manual run can use the unused part of a completed nightly allocation.
    nightly = state.data.get("days", {}).get(day, {})
    report = nightly.get("report", {}).get(name, {})
    if name in state.data.get("manual", {}).get(day, {}):
        return 0
    if nightly.get("used", {}) is None or report.get("stop") or any(k.startswith("HTTP_5") for k in report):
        return 0
    return max(0, min(DAILY - state.spent(name, day, days=1), MONTHLY - state.spent(name, day)))


def run(state, rows, chosen=SLOTS, get=http_get, clock=lambda: dt.datetime.now(TZ), run_id="local", pause=1.1,
        have=(), manual=None, max_requests=None):
    if max_requests is not None and (manual is None or not 1 <= max_requests <= DAILY):
        raise ValueError(f"max_requests requires a manual account and a value from 1 to {DAILY}")
    start = clock()
    today = start.astimezone(TZ).date()
    day, plan = today.isoformat(), list(chosen)
    caps = {f"ash:{s}": max(0, min(DAILY, MONTHLY - state.spent(f"ash:{s}", day))) for s in plan}
    if manual is not None:
        plan = [MANUAL[manual]]
        caps = {manual: min(manual_room(state, manual, day), max_requests or DAILY)}
        if not caps[manual]:
            return {"status": "already_claimed_or_blocked", "account": manual, "calls": 0}
        # Separate from the nightly day claim so the other accounts stay eligible.
        ledger = state.data.setdefault("manual", {})
        entry = {"run": str(run_id), "reserved": caps[manual], "used": None}
        ledger.setdefault(day, {})[manual] = entry
        for old in sorted(ledger)[:-40]:
            del ledger[old]
        state.save()
    else:
        claimed = state.data.get("manual", {}).get(day, {})
        plan = [s for s in plan if f"ash:{s}" not in claimed]
        if not state.claim(day, run_id, {k: v for k, v in caps.items() if k not in claimed}):
            return {"status": "already_claimed"}
    report = {}
    for slot in plan:
        acc = Account(state, slot, caps[f"ash:{slot}"], get, clock, f"{day}-{run_id}", pause)
        # Do not repeat yesterday's payment refusal on each daily schedule.
        refused = max((key for key, entry in state.data.get("days", {}).items()
                       if key < day and entry.get("report", {}).get(acc.name, {}).get("stop") == "HTTP_402"),
                      default=None)
        try:
            manual_refusals = [d for d, entries in state.data.get("manual", {}).items()
                               if d < day and entries.get(acc.name, {}).get("report", {}).get("stop") == "HTTP_402"]
            refused = max(manual_refusals + ([refused] if refused else []), default=None)
            if refused and (today - dt.date.fromisoformat(refused)).days < 7:
                acc.stop = "payment_cooldown"
            else:
                ash(acc, rows, today, have)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            acc.stop = "provider_errors"
            acc.c["error_" + type(exc).__name__] += 1
        report[acc.name] = acc.report()
    if manual is not None:
        entry.update(used=report[manual]["calls"], finished=clock().isoformat(), report=report[manual])
    else:
        row = state.data["days"][day]
        row.update(used={k: v["calls"] for k, v in report.items()}, finished=clock().isoformat(), report=report)
        for old in sorted(state.data["days"])[:-40]:
            del state.data["days"][old]
    state.save()
    return {"status": "failed" if any(v["outcome"] == "failure" for v in report.values()) else "ok", "accounts": report}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--manual", choices=sorted(MANUAL))
    p.add_argument("--max-requests", type=int, help=f"Manual attempt ceiling (1–{DAILY})")
    p.add_argument("--history", type=Path)
    p.add_argument("--ash-accounts", default=",".join(SLOTS))
    p.add_argument("--check", action="store_true", help="verify everything, no provider call and no state write")
    a = p.parse_args()
    if a.max_requests is not None and (not a.manual or not 1 <= a.max_requests <= DAILY):
        p.error(f"--max-requests requires --manual and an integer from 1 to {DAILY}")
    now = dt.datetime.now(TZ)
    chosen = accounts(a.ash_accounts)
    if a.manual:
        chosen = [MANUAL[a.manual]]
    names = [secret(s) for s in chosen]
    absent = [n for n in names if not os.environ.get(n, "").strip()]
    if absent:
        raise SystemExit("missing secrets: " + ", ".join(absent))
    if len({os.environ[n].strip() for n in names}) != len(names):
        raise SystemExit("two accounts share one key")
    from apish_cdb_pilot import load
    rows = load(a.history, 2015, totals=True, rounds=True)
    if not rows:
        raise SystemExit("no CDB rows")
    state = State("nightly")
    if a.check:
        today = now.date()
        info = {}
        if a.manual:
            remaining = manual_room(state, a.manual, today.isoformat())
            info = {"manual": a.manual, "remaining": remaining,
                    "max_requests": min(remaining, a.max_requests or DAILY)}
        print(json.dumps({**info, "check": "ok", "cdb_rows": len(rows), "accounts": len(names), "provider_calls": 0,
                          "claimed_today": today.isoformat() in state.data.get("days", {})}, indent=1))
        return
    have = ()
    if "D" in chosen:
        from apish_player_profiles import archived
        have = archived()
    result = run(state, rows, chosen, have=have, manual=a.manual, max_requests=a.max_requests, run_id=os.environ.get("GITHUB_RUN_ID", "local"))
    print(json.dumps(result, indent=1, sort_keys=True), flush=True)
    if result["status"] == "failed":
        raise SystemExit("nightly collection: " + result["status"])


if __name__ == "__main__":
    main()
