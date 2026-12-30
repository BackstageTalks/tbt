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
from copy import deepcopy
from apish_free_proof import Stop, ProofError, ReceiptError, FreeMetered, account_proof, utc_reset
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

from tennis_state import State

TZ = ZoneInfo("Europe/Bratislava")
SLOTS = ("main", "B", "BT", "D", "K", "L", "M")
DAILY, MONTHLY, CHUNK = 30, 960, 10  # 1 000/month per account, spread over the month
ABSTRACT = "https://api.api.sh/tennisabstract/v1/"
REFUSED = (401, 402, 403, 429)
PROFILES = 5  # player profiles a day, the rest of the WTA key goes to histories
# Daily run: two keys, each with its own tasks and limits. One key never takes over for the other.
KEYS = {"main": ("M", "BT", "main"), "B": ("D", "B")}  # ATP: surface speed, Elo, histories; WTA: profiles, histories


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
            except ReceiptError:
                self.stop = "credit_receipt"
                self.c["unknown_outcome"] += 1
                continue  # preserve unknown request reservation; never resend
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
        bad = self.stop in ("HTTP_401", "HTTP_403", "network", "provider_errors", "credit_receipt")
        quota = self.stop == "HTTP_429" or (not self.cap and not bad)
        return dict(c, outcome="refused" if self.stop == "HTTP_402" else "cooldown" if self.stop == "payment_cooldown" else "failure" if bad else "data" if c["usable"] else "unavailable" if self.down else "quota" if quota else "no_new_data",
                    stop=self.stop, calls=c["calls"], usable=c["usable"], candidates=c["candidates"],
                    candidates_per_call=round(c["candidates"] / c["calls"], 2) if c["calls"] else None)


# ---- API.SH ------------------------------------------------------------------

def strict_history(payload, pid, index, evidence, conflicts, counts, *, observe=None):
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




def selection_candidates(planner, more, open_request, tour, target_year=None):
    return [(pid, name, offset) for pid, original in planner.names.items()
            for name, offset in [more.get(pid, (original, 0))]
            if open_request(f"history/{tour}/{pid}/{offset}")
            and (not target_year or not offset or
                 (planner.cursors.get(pid, {}).get("offset") == offset and
                  (planner.cursors[pid].get("through") or "") >= f"{target_year}-01-01"))]


def scoped_planner(rows, full_planner, cursors, year):
    from apish_priority import Planner
    scoped = Planner([r for r in rows if r["day"].year == year], deepcopy(cursors))
    scoped.names = {pid: full_planner.names[pid] for pid in scoped.names}
    return scoped


def scope_summary(state, rows, manual, year, cap):
    """Same first-chunk planner as collection; no mutation or provider call."""
    from apish_priority import Planner
    slot = MANUAL[manual]
    tour = "atp" if slot == "main" else "wta"
    subset = [r for r in rows if r["tour"] == tour]
    cursors = state.data.get("ash_page_yield", {}).get(slot, {})
    more = state.data.get("ash_next", {}).get(slot, {})
    seen = state.data.get("seen", {}).get(manual, {})
    scoped = scoped_planner(subset, Planner(subset, deepcopy(cursors)), cursors, year)
    open_pages = selection_candidates(scoped, more, lambda rid: rid not in seen, tour, year)
    initial = scoped.pick(open_pages, min(CHUNK, cap))
    return {"target_year": year, "target_tour": tour,
            "eligible_matches": len(scoped.stats), "eligible_players": len(scoped.names),
            "open_page_candidates": len(open_pages),
            "initial_planned_requests": len(initial), "local_cap": cap if initial else 0}


def ash_history(acc, rows, tour, target_year=None):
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
    selector = scoped_planner(rows, planner, cursors, target_year) if target_year else planner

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
                if selector is not planner:
                    selector.record(mid, values, raw)

            strict_history(data, pid, index, evidence, conflicts, acc.c, observe=record)
            kind = "continuation" if offset else "first"
            acc.c[kind + "_pages"] += 1
            acc.c[kind + "_target_matches"] += planner.observe(pid, data, matched)
            if selector is not planner:
                acc.c[kind + "_2026_target_matches"] += selector.observe(pid, data, matched)
            acc.c["usable"] = len(evidence) - len(conflicts)
            acc.c["candidates"] = sum(n for mid, (_,n) in evidence.items() if mid not in conflicts)
            acc.c["conflicts"] = len(conflicts)
            nxt = data.get("next_offset")
            if type(nxt) is int and nxt > offset and data["matches"] :
                more[pid] = [name, nxt]
        return f"history/{tour}/{pid}/{offset}", "matches", params, handle

    while acc.room:
        candidates = selection_candidates(selector, more, acc.open, tour, target_year)
        chosen = selector.pick(candidates, min(CHUNK, acc.room))
        if not chosen or not acc.send([request(*q) for q in chosen]):
            break
    planner.report(acc.c)
    if selector is not planner:
        scoped_counts = {}
        selector.report(scoped_counts)
        acc.c.update({"target_2026_" + k: v for k, v in scoped_counts.items()})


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


def ash(acc, rows, today, have, target_year=None):
    if acc.slot in ("main", "B"):
        ash_history(acc, rows, "atp" if acc.slot == "main" else "wta", target_year)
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


def key_spent(state, key, day, days=31):
    """Calls on one key: its own ones and its other tasks on two-key days."""
    first = (dt.date.fromisoformat(day) - dt.timedelta(days=days - 1)).isoformat()
    others = [f"ash:{s}" for s in KEYS[key] if s != key]
    return state.spent(f"ash:{key}", day, days) + sum(
        (entry.get("used") or {}).get(name, 0) for d, entry in state.data.get("days", {}).items()
        if first <= d <= day and entry.get("two_keys") for name in others)


def key_room(state, key, day):
    return max(0, min(DAILY - key_spent(state, key, day, 1), MONTHLY - key_spent(state, key, day)))


def payment_cooldown(state, name, today):
    day = today.isoformat()
    refused = [d for d, entry in state.data.get("days", {}).items()
               if d < day and any(entry.get("report", {}).get(slot, {}).get("stop") == "HTTP_402" for slot in
                                  ([f"ash:{s}" for s in KEYS.get(name[4:], ())] if entry.get("two_keys") else [name]))]
    refused += [d for d, entries in state.data.get("manual", {}).items()
                if d < day and entries.get(name, {}).get("report", {}).get("stop") == "HTTP_402"]
    return bool(refused and (today - dt.date.fromisoformat(max(refused))).days < 7)


def manual_room(state, name, day):
    # A manual run can use the unused part of a completed nightly allocation.
    nightly = state.data.get("days", {}).get(day, {})
    report = nightly.get("report", {}).get(name, {})
    if name in state.data.get("manual", {}).get(day, {}):
        return 0
    if nightly.get("used", {}) is None or report.get("stop") or any(k.startswith("HTTP_5") for k in report):
        return 0
    key = name[4:]
    if key in KEYS:
        if nightly.get("two_keys") and any(nightly.get("report", {}).get(f"ash:{s}", {}).get("stop") for s in KEYS[key]):
            return 0
        return key_room(state, key, day)
    return max(0, min(DAILY - state.spent(name, day, days=1), MONTHLY - state.spent(name, day)))


def run(state, rows, chosen=SLOTS, get=http_get, clock=lambda: dt.datetime.now(TZ), run_id="local", pause=1.1,
        have=(), manual=None, max_requests=None, target_year=None, free_only_confirmed=False,
        proof=account_proof, transport=ash_get, two_keys=False):
    if max_requests is not None and (manual is None or not 1 <= max_requests <= DAILY):
        raise ValueError(f"max_requests requires a manual account and a value from 1 to {DAILY}")
    if two_keys and manual is not None:
        raise ValueError("two keys apply to the daily run only")
    if target_year is not None and (target_year != 2026 or manual not in ("ash:main", "ash:B") or not free_only_confirmed):
        raise ValueError("2026 target requires history account and free-only confirmation")
    start = clock()
    today = start.astimezone(TZ).date()
    day, plan = today.isoformat(), list(chosen)
    caps = {f"ash:{s}": max(0, min(DAILY, MONTHLY - state.spent(f"ash:{s}", day))) for s in plan}
    if manual is not None:
        plan = [MANUAL[manual]]
        caps = {manual: min(manual_room(state, manual, day), max_requests or DAILY)}
        if not caps[manual]:
            return {"status": "already_claimed_or_blocked", "account": manual, "calls": 0}
        if target_year:
            if payment_cooldown(state, manual, today):
                return {"status": "payment_cooldown", "calls": 0}
            summary = scope_summary(state, rows, manual, target_year, caps[manual])
            caps[manual] = summary["local_cap"]
            if not caps[manual]:
                return {"status": "no_target_work", "calls": 0, **summary}
            # Verify provider free-only balance/caps before any state mutation.
            available = proof(os.environ[secret(plan[0])].strip(), start)
            if available["free_room"] < caps[manual]:
                raise ProofError("insufficient_verified_free_room")
            get = FreeMetered(available["free_credits"], utc_reset(start.astimezone(dt.timezone.utc)), transport, clock)
        # Separate from the nightly day claim so the other accounts stay eligible.
        ledger = state.data.setdefault("manual", {})
        entry = {"run": str(run_id), "reserved": caps[manual], "used": None}
        ledger.setdefault(day, {})[manual] = entry
        for old in sorted(ledger)[:-40]:
            del ledger[old]
        state.save()
    elif two_keys:
        room = {key: key_room(state, key, day) for key in KEYS}
        cooling = {key: payment_cooldown(state, f"ash:{key}", today) for key in KEYS}
        plan = [s for tasks in KEYS.values() for s in tasks]
        if not state.claim(day, run_id, {f"ash:{key}": n for key, n in room.items()}):
            return {"status": "already_claimed"}
        state.data["days"][day]["two_keys"] = True
        blocked = set()
    else:
        claimed = state.data.get("manual", {}).get(day, {})
        plan = [s for s in plan if f"ash:{s}" not in claimed]
        if not state.claim(day, run_id, {k: v for k, v in caps.items() if k not in claimed}):
            return {"status": "already_claimed"}
    report = {}
    for slot in plan:
        use = get
        if two_keys:
            key = next(k for k, tasks in KEYS.items() if slot in tasks)
            if key in blocked:
                continue  # the same key would be refused again
            caps[f"ash:{slot}"] = min(room[key], PROFILES) if slot == "D" else room[key]
            use = lambda _, path, params, key=key: get(key, path, params)
        acc = Account(state, slot, caps[f"ash:{slot}"], use, clock, f"{day}-{run_id}", pause)
        # Do not repeat yesterday's payment refusal on each daily schedule.
        try:
            if cooling[key] if two_keys else payment_cooldown(state, acc.name, today):
                acc.stop = "payment_cooldown"
            else:
                ash(acc, rows, today, have, target_year)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            acc.stop = "provider_errors"
            acc.c["error_" + type(exc).__name__] += 1
        report[acc.name] = acc.report()
        if two_keys:
            room[key] -= acc.c["calls"]
            if acc.stop and acc.stop != "provider_errors":
                blocked.add(key)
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
    p.add_argument("--two-keys", action="store_true", help="daily run: ATP key and WTA key, each with its own tasks and limits")
    p.add_argument("--check", action="store_true", help="verify everything, no provider call and no state write")
    p.add_argument("--target-year", type=int, choices=[2026])
    p.add_argument("--quota-proof", action="store_true", help="free account GET only; no ledger writes")
    p.add_argument("--free-only-confirmed", action="store_true", help="owner confirms no paid pool, auto-topup, or concurrent spending")
    a = p.parse_args()
    if a.max_requests is not None and (not a.manual or not 1 <= a.max_requests <= DAILY):
        p.error(f"--max-requests requires --manual and an integer from 1 to {DAILY}")
    if a.target_year and a.manual not in ("ash:main", "ash:B"):
        p.error("--target-year requires a manual history account")
    if a.quota_proof and (not a.target_year or a.check or a.free_only_confirmed):
        p.error("--quota-proof requires targeted mode only")
    if a.free_only_confirmed and (not a.target_year or a.check):
        p.error("--free-only-confirmed requires targeted collection")
    if a.target_year and not (a.check or a.quota_proof or a.free_only_confirmed):
        p.error("targeted collection requires --free-only-confirmed")
    now = dt.datetime.now(TZ)
    chosen = accounts(a.ash_accounts)
    if a.manual:
        chosen = [MANUAL[a.manual]]
    if a.two_keys and a.manual:
        p.error("--two-keys applies to the daily run only")
    names = [secret(k) for k in KEYS] if a.two_keys else [secret(s) for s in chosen]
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
    if a.quota_proof:
        try:
            report = account_proof(os.environ[names[0]].strip(), now)
        except ProofError as exc:
            raise SystemExit("free account proof: " + str(exc)) from None
        print(json.dumps({"quota_proof": "ok", "metered_calls": 0, "account_calls": 1, **report}))
        return
    if a.check:
        today = now.date()
        info = {}
        if a.manual:
            remaining = manual_room(state, a.manual, today.isoformat())
            info = {"manual": a.manual, "remaining": remaining,
                    "max_requests": min(remaining, a.max_requests or DAILY)}
            if a.target_year:
                blocked = payment_cooldown(state, a.manual, today)
                info.update(scope_summary(state, rows, a.manual, a.target_year, 0 if blocked else info["max_requests"]))
                info["payment_cooldown"] = blocked
        print(json.dumps({**info, "check": "ok", "cdb_rows": len(rows), "accounts": len(names), "provider_calls": 0,
                          "claimed_today": today.isoformat() in state.data.get("days", {})}, indent=1))
        return
    have = ()
    if a.two_keys or "D" in chosen:
        from apish_player_profiles import archived
        have = archived()
    try:
        result = run(state, rows, chosen, have=have, manual=a.manual, max_requests=a.max_requests,
                     target_year=a.target_year, free_only_confirmed=a.free_only_confirmed,
                     two_keys=a.two_keys, run_id=os.environ.get("GITHUB_RUN_ID", "local"))
    except ProofError as exc:
        raise SystemExit("free account proof: " + str(exc)) from None
    print(json.dumps(result, indent=1, sort_keys=True), flush=True)
    if result["status"] == "failed":
        raise SystemExit("nightly collection: " + result["status"])


if __name__ == "__main__":
    main()
