"""Nightly TennisRaptor + API.SH (Tennis Abstract) collection on GitHub Actions.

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

from tennis_state import State, missed

TZ = ZoneInfo("Europe/Bratislava")
SLOTS = ("main", "B", "BT", "D", "K", "L", "M")
DAILY, MONTHLY, CHUNK = 30, 960, 10  # 1 000/month per account, spread over the month
RAPTOR = "tennisraptor-data-api.p.rapidapi.com"
ABSTRACT = "https://api.api.sh/tennisabstract/v1/"
# One account = one purpose.
SEGMENTS = {"main": ("atp", "challenger", "Challenger/WTA125"), "B": ("wta", "challenger", "Challenger/WTA125"),
            "D": ("atp", "itf", "ITF"), "K": ("wta", "itf", "ITF")}
LISTS = {"BT": "/predictions", "L": "/tournaments", "M": "/rankings"}
FIELDS = ("aces", "double_faults")
REFUSED = (401, 402, 403, 429)
SINCE = 2024  # Raptor has match stats from 2024


class Stop(Exception):
    """Account refused or exhausted: no further calls on it."""


class UnknownQuota(Exception):
    """Sent, but the provider did not say how much is left."""


def secret(provider, slot):
    return {"raptor": "RAPIDAPI_KEY", "ash": "ASH"}[provider] + ("" if slot == "main" else "_" + slot)


def accounts(text):
    chosen = [s.strip() for s in text.split(",") if s.strip()]
    if not chosen or len(set(chosen)) != len(chosen) or not set(chosen) <= set(SLOTS):
        raise SystemExit("accounts: choose from " + ",".join(SLOTS))
    return [s for s in SLOTS if s in chosen]


def in_window(now):
    """02:30 tick with queue delay. 03:00 replaces the missing spring 02:30."""
    local = now.astimezone(TZ)
    return (2, 25) <= (local.hour, local.minute) < (3, 30)


def open_night(now):
    local = now.astimezone(TZ)
    return (2, 0) <= (local.hour, local.minute) < (3, 50)


def full(name):
    from matchstat_draws_pair import norm
    tokens = norm(name)
    return " ".join(sorted(tokens)) if len(tokens) > 1 and min(map(len, tokens)) > 1 else ""


# ---- transport ---------------------------------------------------------------

class OwnQuota:
    """Free TennisRaptor plan: limited by its own header and our ledger, not the paid TennisAPI budget."""

    def __call__(self, *a, **k):
        return None

    def close(self):
        return None


def raptor_get(slot, path, params, clients={}):
    from tbt.providers.budget import RequestBudgetExceeded
    from tbt.providers.guarded_rapidapi import GuardedRapidApiHttp
    from tbt.providers.quota_sample import observe
    name = secret("raptor", slot)
    if slot not in clients:
        http = GuardedRapidApiHttp(os.environ[name], RAPTOR, timeout=60.0, provider_reserve=5, budget=OwnQuota())
        http.status = None

        def seen(res):
            http.status = res.status_code
            observe("raptor:" + name, res)
        http.client.event_hooks["response"].append(seen)
        clients[slot] = http
    http = clients[slot]
    http.status, before = None, http.attempts
    try:
        return http.get("https://" + RAPTOR + path, params=params)
    except RequestBudgetExceeded:
        if http.status in REFUSED:
            raise Stop(f"HTTP_{http.status}") from None
        if http.attempts == before:
            raise Stop("quota_reserve") from None  # blocked before sending
        raise UnknownQuota from None


def ash_get(slot, path, params):
    from tbt.providers.quota_sample import observe
    name = secret("ash", slot)
    res = httpx.get(ABSTRACT + path, params={**params, "raw": 0}, timeout=60, follow_redirects=False,
                    headers={"x-api-key": os.environ[name].strip(), "Accept": "application/json"})
    observe(name, res)
    return res


def http_get(provider, slot, path, params):
    """One attempt: (payload or None, status). Stop = refused; httpx errors = unknown outcome."""
    res = raptor_get(slot, path, params) if provider == "raptor" else ash_get(slot, path, params)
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

    def __init__(self, state, provider, slot, cap, get, clock, stamp, pause=1.1):
        self.state, self.provider, self.slot, self.cap = state, provider, slot, cap
        self.get, self.clock, self.stamp, self.pause = get, clock, stamp, pause
        self.name = provider + ":" + slot
        self.seen = state.data.setdefault("seen", {}).setdefault(self.name, {})
        self.c, self.stop, self.part = Counter(), None, 0

    @property
    def room(self):
        return 0 if self.stop else max(0, self.cap - self.c["calls"])

    def send(self, requests):
        day = self.clock().astimezone(TZ).date().isoformat()
        todo = [r for r in requests if r[0] not in self.seen][:min(self.room, CHUNK)]
        if not todo:
            return 0
        for r in todo:
            self.seen[r[0]] = "?"  # unknown until answered
        self.state.save()
        pages, sent = {}, 0
        for rid, path, params, handle in todo:
            if self.stop or not open_night(self.clock()):
                del self.seen[rid]  # proven not sent
                self.stop = self.stop or "window"
                continue
            self.c["calls"] += 1
            sent += 1
            try:
                data, status = self.get(self.provider, self.slot, path, params)
            except Stop as exc:
                self.stop = str(exc)
                del self.seen[rid]  # refused, nothing was delivered
                if self.stop == "quota_reserve":
                    self.c["calls"] -= 1
                continue
            except UnknownQuota:
                self.stop = "quota_unknown"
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
                self.seen[rid] = status
                if sum(n for k, n in self.c.items() if k.startswith(("HTTP_5", "bad_"))) >= 3:
                    self.stop = "provider_errors"
                continue
            self.seen[rid] = day
            pages[rid] = data
            try:
                handle(data)
            except (KeyError, TypeError, ValueError, AttributeError):
                self.c["bad_shape"] += 1  # archived, only not counted
        if pages:
            self.part += 1
            self.state.archive(f"pages/{self.stamp}-{self.provider}-{self.slot}-{self.part:02d}",
                               {"schema": 1, "account": self.name, "day": day, "responses": pages})
        self.state.save()  # pages are safe before the cursor moves on
        return sent

    def report(self):
        c = self.c
        bad = self.stop in ("HTTP_401", "HTTP_403", "network", "provider_errors", "quota_unknown")
        quota = self.stop in ("HTTP_402", "HTTP_429", "quota_reserve") or (not self.cap and not bad)
        return dict(c, outcome="failure" if bad else "data" if c["usable"] else "quota" if quota else "no_new_data",
                    stop=self.stop, calls=c["calls"], usable=c["usable"], candidates=c["candidates"],
                    candidates_per_call=round(c["candidates"] / c["calls"], 2) if c["calls"] else None)


# ---- TennisRaptor ------------------------------------------------------------

def gaps(row):
    return [f"p{i}_{f}" for i in (1, 2) for f in FIELDS if row["st"].get(f"p{i}_{f}") is None]


def index_of(rows):
    out = defaultdict(list)
    for r in rows:
        a, b = (full(n) for _, n in r["p"])
        if a and b and a != b:
            out[(r["tour"], *sorted((a, b)))].append(r)
    return out


def pair(item, tour, group, index):
    """Unique CDB match by full names, date, winner and games. (row, winner's side) or None."""
    from matchstat_draws_pair import games
    w, l = (full((item.get(k) or {}).get("name")) for k in ("winner", "loser"))
    score = str(item.get("score") or "")
    try:
        day = dt.date.fromisoformat(str(item.get("date"))[:10])
    except ValueError:
        return None
    if not w or not l or w == l or not score or re.search("[a-zA-Z]", score):
        return None
    total, hits = games(score.replace(",", " ")), []
    for r in index.get((tour, *sorted((w, l))), ()):
        side = 1 if full(r["p"][0][1]) == w else 2
        have = [r["st"].get(f"p{s}_games_won") for s in (side, 3 - side)]
        # The source may carry the tournament start date, hence the asymmetric window.
        if (r["group"] == group and -3 <= (r["day"] - day).days <= 16 and r["p"][side - 1][0] == r["winner"]
                and None not in have and list(map(int, have)) == total):
            hits.append((r, side))
    return hits[0] if len(hits) == 1 else None


def months(today):
    y, m = today.year, today.month
    while y >= SINCE:
        first = dt.date(y, m, 1)
        nxt = dt.date(y + m // 12, m % 12 + 1, 1)
        yield first, min(today, nxt - dt.timedelta(days=1))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)


def raptor_matches(acc, rows, today):
    tour, level, group = SEGMENTS[acc.slot]
    mine = [r for r in rows if r["tour"] == tour and r["group"] == group and gaps(r)]
    by_id, index = {str(r["id"]): r for r in mine}, index_of(r for r in rows if r["tour"] == tour)
    work = acc.state.data.setdefault("raptor", {}).setdefault(acc.slot, {"queue": {}, "windows": {}})

    def details():
        while acc.room and work["queue"]:
            batch, taken = [], {}
            for mid, (cdb, side) in list(work["queue"].items())[:min(acc.room, CHUNK)]:
                item = work["queue"].pop(mid)
                row = by_id.get(cdb)
                if not row:
                    acc.c["already_filled"] += 1
                    continue

                def handle(data, mid=mid, row=row, side=side):
                    stats = data.get("data")
                    if not isinstance(stats, dict) or str(stats.get("match_id", mid)) != mid:
                        acc.c["wrong_or_empty_stats"] += 1
                        return
                    new = 0
                    for who, s in (("winner", side), ("loser", 3 - side)):
                        for f in FIELDS:
                            v = (stats.get(who) or {}).get(f)
                            new += type(v) is int and v >= 0 and row["st"].get(f"p{s}_{f}") is None
                    acc.c["usable"] += bool(new)
                    acc.c["candidates"] += new
                taken[mid] = item
                batch.append((f"stats/{mid}", f"/matches/{mid}/stats", {}, handle))
            # Keep in the saved queue until answered; a sent one is blocked by `seen` anyway.
            work["queue"].update(taken)
            acc.send(batch)
            for mid in taken:
                if f"stats/{mid}" in acc.seen:
                    work["queue"].pop(mid, None)
            if acc.stop:
                break

    details()
    for first, last in months(today):
        if not acc.room:
            break
        key = first.isoformat()[:7]
        win = work["windows"].get(key) or {}
        recent = (today - last).days < 20
        wait = 3 if recent else 30 if win.get("incomplete") else 10**6
        if win.get("done") and (today - dt.date.fromisoformat(win["done"])).days < wait:
            continue
        if not any(first <= r["day"] <= last + dt.timedelta(days=16) for r in mine):
            continue  # nothing to fill there, do not spend a call
        if win.get("done") or win.get("to") is None:
            win = {"start": today.isoformat(), "to": last.isoformat(), "cursor": None}
        while acc.room:
            params = {"circuit": tour, "level": level, "from": first.isoformat(), "to": win["to"], "limit": 100}
            if win["cursor"]:
                params["cursor"] = win["cursor"]
            rid = f"matches/{key}/{win['start']}/{win['cursor'] or ''}"
            if rid in acc.seen:  # unanswered page: never resent, the month is listed afresh later
                win = {"done": today.isoformat(), "incomplete": True}
                work["windows"][key] = win
                break

            def handle(data):
                nonlocal win
                listed = data.get("data")
                if not isinstance(listed, list):
                    acc.c["bad_list"] += 1
                    win = {"done": today.isoformat(), "incomplete": True}
                    return
                acc.c["listed"] += len(listed)
                for item in listed:
                    if not isinstance(item, dict) or type(item.get("id")) is not int or item.get("has_stats") is not True:
                        continue
                    hit = pair(item, tour, group, index)
                    if hit and gaps(hit[0]) and f"stats/{item['id']}" not in acc.seen:
                        work["queue"][str(item["id"])] = [str(hit[0]["id"]), hit[1]]
                        acc.c["matched_gaps"] += 1
                nxt = (data.get("meta") or {}).get("next_cursor")
                win = ({**win, "cursor": nxt} if nxt and listed and nxt != win["cursor"]
                       else {"done": today.isoformat()})
                work["windows"][key] = win
            if not acc.send([(rid, "/matches", params, handle)]) or acc.stop:
                break
            details()
            if win.get("done"):
                break


def raptor_lists(acc, today):
    """Reference lists: refreshed weekly, following next_cursor over several nights."""
    path = LISTS[acc.slot]
    work = acc.state.data.setdefault("raptor", {}).setdefault(acc.slot, {})
    if work.get("done") and (today - dt.date.fromisoformat(work["done"])).days < 7:
        return
    if work.get("done") or not work.get("start"):
        work.clear()
        work.update(start=today.isoformat(), cursor=None)
    while acc.room:
        rid = f"{path}/{work['start']}/{work['cursor'] or ''}"
        if rid in acc.seen:
            work["done"] = today.isoformat()
            break

        def handle(data):
            rows = data.get("data")
            acc.c["usable"] += len(rows) if isinstance(rows, list) else 0
            nxt = (data.get("meta") or {}).get("next_cursor")
            if nxt and rows and nxt != work["cursor"]:
                work["cursor"] = nxt
            else:
                work["done"] = today.isoformat()
        params = {"limit": 100, **({"cursor": work["cursor"]} if work["cursor"] else {})}
        if not acc.send([(rid, path, params, handle)]) or acc.stop or work.get("done"):
            break


# ---- API.SH ------------------------------------------------------------------

def ash_history(acc, rows, tour):
    """Match history for the players with most CDB gaps, 500 per page."""
    from apish_cdb_pilot import choose, pair as count_fills
    rows = [r for r in rows if r["tour"] == tour]
    index, used, fills = defaultdict(list), set(), defaultdict(Counter)
    for r in rows:
        for pid, _ in r["p"]:
            index[pid].append(r)
    more = acc.state.data.setdefault("ash_next", {}).setdefault(acc.slot, {})

    def request(pid, name, offset):
        params = {"player": name, "tour": tour, "limit": 500, **({"offset": offset} if offset else {}),
                  **({"career": "true"} if tour == "wta" else {})}

        def handle(data):
            more.pop(pid, None)
            if not isinstance(data.get("matches"), list):
                acc.c["bad_list"] += 1
                return
            c = Counter()
            count_fills(data, pid, name, index, used, c, fills)
            acc.c["listed"] += c["rows"]
            acc.c["usable"] += c["paired"]
            acc.c["candidates"] += c["new_values"]
            acc.c["conflicts"] += c["value_conflict"]
            nxt = data.get("next_offset")
            if type(nxt) is int and nxt > offset and data["matches"] and not c["wrong_player"]:
                more[pid] = [name, nxt]
        return f"history/{tour}/{pid}/{offset}", "matches", params, handle

    queue = [(pid, name, 0) for pid, name, _ in choose(rows, 4000)]
    while acc.room:
        batch = [request(pid, *rest) for pid, rest in more.items()] + [request(*q) for q in queue]
        batch = [r for r in batch if r[0] not in acc.seen]
        if not batch or not acc.send(batch):
            break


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
        batch = [r for r in todo if r[0] not in acc.seen]
        if not batch or not acc.send(batch):
            break


def ash_weekly(acc, today, path, extra):
    """Small boards, once per ISO week and tour."""
    week = "%d-%02d" % today.isocalendar()[:2]

    def handle(data):
        acc.c["usable"] += max((len(v) for v in data.values() if isinstance(v, list)), default=0)
    acc.send([(f"{path}/{tour}/{week}", path, {**extra, "tour": tour}, handle) for tour in ("atp", "wta")])


def ash(acc, rows, today, have):
    if acc.slot in ("main", "B"):
        ash_history(acc, rows, "atp" if acc.slot == "main" else "wta")
    elif acc.slot == "BT":
        ash_weekly(acc, today, "elo", {"limit": 1000})
    elif acc.slot == "D":
        ash_profiles(acc, rows, have)
    elif acc.slot == "L":
        ash_weekly(acc, today, "players", {"limit": 100})
    elif acc.slot == "M":
        ash_weekly(acc, today, "report", {"report": "surface-speed", "limit": 1000})
    else:
        acc.c["not_configured"] = 1  # K: charting needs a match reference we do not have yet


# ---- entry point -------------------------------------------------------------

def run(state, rows, chosen, get=http_get, clock=lambda: dt.datetime.now(TZ), run_id="local", pause=1.1,
        ash_accounts=SLOTS, have=()):
    start = clock()
    if not in_window(start):
        return {"status": "outside_window"}
    today = start.astimezone(TZ).date()
    day, plan = today.isoformat(), [("raptor", s) for s in chosen] + [("ash", s) for s in ash_accounts]
    caps = {f"{p}:{s}": max(0, min(DAILY, MONTHLY - state.spent(f"{p}:{s}", day))) for p, s in plan}
    if not state.claim(day, run_id, caps):
        return {"status": "already_claimed"}
    report = {}
    for provider, slot in plan:
        acc = Account(state, provider, slot, caps[f"{provider}:{slot}"], get, clock, f"{day}-{run_id}", pause)
        try:
            if provider == "ash":
                ash(acc, rows, today, have)
            elif slot in SEGMENTS:
                raptor_matches(acc, rows, today)
            else:
                raptor_lists(acc, today)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            acc.stop = "provider_errors"
            acc.c["error_" + type(exc).__name__] += 1
        report[acc.name] = acc.report()
    row = state.data["days"][day]
    row.update(used={k: v["calls"] for k, v in report.items()}, finished=clock().isoformat(), report=report)
    for old in sorted(state.data["days"])[:-40]:
        del state.data["days"][old]
    state.save()
    return {"status": "failed" if any(v["outcome"] == "failure" for v in report.values()) else "ok", "accounts": report}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--history", type=Path)
    p.add_argument("--accounts", default=",".join(SLOTS))
    p.add_argument("--ash-accounts", default=",".join(SLOTS))
    p.add_argument("--check", action="store_true", help="verify everything, no provider call and no state write")
    p.add_argument("--window", action="store_true", help="exit 1 outside the trigger window")
    a = p.parse_args()
    now = dt.datetime.now(TZ)
    if a.window:
        raise SystemExit(0 if in_window(now) else "Outside 02:30 Europe/Bratislava window")
    chosen, ash_chosen = accounts(a.accounts), accounts(a.ash_accounts)
    names = [secret("raptor", s) for s in chosen] + [secret("ash", s) for s in ash_chosen]
    absent = [n for n in names if not os.environ.get(n, "").strip()]
    if absent:
        raise SystemExit("missing secrets: " + ", ".join(absent))
    if len({os.environ[n].strip() for n in names}) != len(names):
        raise SystemExit("two accounts share one key")
    from apish_cdb_pilot import load
    rows = load(a.history, 2015)
    if not rows:
        raise SystemExit("no CDB rows")
    state = State("nightly")
    if a.check:
        today = now.date()
        print(json.dumps({"check": "ok", "cdb_rows": len(rows), "accounts": len(names), "provider_calls": 0,
                          "claimed_today": today.isoformat() in state.data.get("days", {}),
                          "gaps": {s: sum(r["tour"] == t and r["group"] == g and r["day"].year >= SINCE and bool(gaps(r))
                                          for r in rows) for s, (t, _, g) in SEGMENTS.items()}}, indent=1))
        return
    have = ()
    if "D" in ash_chosen:
        from apish_player_profiles import archived
        have = archived()
    result = run(state, rows, chosen, ash_accounts=ash_chosen, have=have, run_id=os.environ.get("GITHUB_RUN_ID", "local"))
    print(json.dumps(result, indent=1, sort_keys=True))
    if result["status"] in ("failed", "outside_window"):
        raise SystemExit("nightly collection: " + result["status"])
    if missed(State("tda"), (now.date() - dt.timedelta(days=1)).isoformat(), now.date().isoformat()):
        raise SystemExit("ALERT: yesterday's TDA audit has no finished report")


if __name__ == "__main__":
    main()
