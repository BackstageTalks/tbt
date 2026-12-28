"""PulseScore tennis results (kept 30 days by the provider) and foreign prices: bounded private collector.

With --sport it also reads table tennis and handball, and with --fast it uses the pace of the PRO plan and the Slovak
bookmakers too (workflow pulse-max.yml, started by hand). Every sport and feed has its own state and folder.

Reads with the paid key PULSE_PRO, one call a minute per bookmaker, and stores the unchanged rows in tbt-data.
The log is public, so it shows only counts and field names. No CDB write, no model input, no publication.
"""
from collections import Counter
from datetime import datetime, timezone
from functools import partial
import argparse
import gzip
import hashlib
import json
import os
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from pulse_sk_offer import GAP, KEY, _clock, repeatable, usage

# Bookmaker: API prefix. An unknown prefix answers 404 and the bookmaker is dropped after one call.
# Niké, Tipsport and Fortuna stay out: the offer and TTBT need their one call a minute.
BOOKS = {"bet365": "v3/bet365", "onexbet": "onexbet", "betclic": "betclic",
         "betathome": "betathome", "tipwin-de": "tipwin-de", "mozzart": "mozzart", "ps3838": "ps3838",
         "betfair-sb": "betfair-sb"}
MORE = {book: book for book in ("nike-sk", "tipsport", "fortuna-sk", "doxxbet-sk", "winamax")}  # only with --fast
SPORTS = ("tennis", "table-tennis", "handball")
FEEDS = {"results": "results?sport={}&", "events": "{}/events?"}
PLAN = 500_000      # calls a month of the whole plan; the owner changes it in the repository variable PULSE_MONTH_PLAN
STATES = {"results": "pulse-results", "events": "pulse-prices"}  # both feeds may run at once, each with its own state
RESERVE = 10_000    # left for the Slovak offer and TTBT (about 2,100 a month in December 2026)
MAX_PAGES = 300     # per bookmaker and run: about five hours at one call a minute
FAST_PAGES = 3000   # with --fast; Fortuna alone keeps about 1,500 pages of table tennis
FAST_GAP = 2.1      # seconds between two calls to one bookmaker on the PRO plan (one a second); a refusal slows it to GAP
CHUNK = 10          # pages in one private file
# Everything created before this is in the archive of run 51163092826. A bookmaker without an entry starts from its end.
ARCHIVED = {"bet365": "2026-12-22T12:00:00+00:00"}
SEEN = 5            # results are newest first: this many matches of the previous run's first page end the reading
DEADLINE = 320 * 60  # seconds; the job ends at 355 minutes and the last pages must still be saved


def label(name, sport):
    return name if sport == "tennis" else f"{name}-{sport}"


def fetch(book, feed, page, key, sport="tennis"):
    request = Request(f"https://api.pulsescore.net/api/{(BOOKS | MORE)[book]}/{FEEDS[feed].format(sport)}limit=30&page={page}",
                      headers={"X-Secret": key, "Accept-Encoding": "gzip", "User-Agent": "BlinQ/1.0",
                               "Accept": "application/json"})
    with urlopen(request, timeout=40) as response:
        raw = response.read()
    return json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)


def month_plan():
    value = os.environ.get("PULSE_MONTH_PLAN", "").strip()
    if value and not (value.isascii() and value.isdigit()):
        raise ValueError("PULSE_MONTH_PLAN must be a whole number")
    return int(value) if value else PLAN


def fingerprint(row):
    """Changes with a price, line, market, status or start, not with the time of reading."""
    def stable(value):
        if isinstance(value, dict):
            return {key: stable(item) for key, item in value.items()
                    if key == "startTime" or not re.search(r"(At|Time|Timestamp|Updated|Clock)$", str(key), re.I)}
        return [stable(item) for item in value] if isinstance(value, list) else value
    return hashlib.sha256(json.dumps(stable(row), sort_keys=True).encode()).hexdigest()[:12]


def rows_of(payload, feed):
    rows = payload.get(feed) if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("Invalid PulseScore page")
    return rows


def fields(row, prefix="", depth=0):
    """Field paths of one row without markets. Keys that are not plain words (ids, names) stay out of the log."""
    found = set()
    for name, value in row.items():
        if name == "markets" or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,39}", str(name)) or value in (None, "", [], {}):
            continue
        path = prefix + name
        found.add(path)
        if isinstance(value, dict) and depth < 3:
            found |= fields(value, path + ".", depth + 1)
    return found


def summary(rows):
    starts = sorted(start for row in rows if (start := _clock(row.get("startTime"))))
    names = Counter(path for row in rows for path in fields(row))
    markets = Counter(str(market.get("canonicalMarket")) for row in rows for market in row.get("markets") or []
                      if isinstance(market, dict))
    return {"rows": len(rows), "unique": len({str(row.get("eventId")) for row in rows}),
            "itf": sum("ITF" in f"{row.get('league')} {row.get('country')}".upper() for row in rows),
            "from": starts[0].isoformat() if starts else None, "to": starts[-1].isoformat() if starts else None,
            "fields": dict(names.most_common(120)), "markets": dict(markets.most_common(40))}


def collect(state, now, books, feed, pages, other=0, get=None, pause=time.sleep, key=None,
            tick=time.monotonic, clock=None, sport="tennis", fast=False):
    """`other` = calls the offer collector already took from the same paid plan this month."""
    get = get or partial(fetch, sport=sport)
    clock = clock or (lambda: datetime.now(timezone.utc))
    began = tick()
    key = (os.environ.get(KEY, "") if key is None else key).strip()
    if not key:
        raise ValueError(f"No {KEY} credential configured")
    unknown = set(books) - set(BOOKS) - (set(MORE) if fast else set())
    if unknown or not books or feed not in FEEDS or sport not in SPORTS or not 1 <= pages <= (FAST_PAGES if fast else MAX_PAGES):
        raise ValueError(f"Invalid request {sorted(unknown)} {feed} {pages}")
    month = now.astimezone(timezone.utc).strftime("%Y-%m")
    before = int((state.data.get("usage") or {}).get(month, 0))
    plan = month_plan()
    cap = min(plan - RESERVE - before, plan - other - before, 2 * pages * len(books))
    if cap <= 0:
        return {"status": "month_cap", "calls": 0, "used_this_month": before, "books": {}}

    def charge(calls):
        state.data["usage"] = {month: before + calls}
        state.save()

    charge(cap)  # a crash leaves the whole reservation charged
    calls, last = 0, {}
    gap = dict.fromkeys(books, FAST_GAP if fast else GAP)
    size = 50 if fast and feed == "results" else CHUNK
    rows, chunk = {book: [] for book in books}, {book: [] for book in books}
    status, totals, saved = dict.fromkeys(books, "ok"), {}, Counter()

    def flush(book):
        if chunk[book]:
            state.archive(f"{label('pulse-' + feed, sport)}/{now:%Y-%m-%d-%H%M%S}-{book}-{saved[book]:03d}",
                          {"schema": 1, "sport": sport, "book": book, "feed": feed, "captured_at": now.isoformat(), "pages": chunk[book]})
            saved[book] += 1
            chunk[book] = []

    def read(book, page):
        nonlocal calls
        for _ in range(4 if fast else 2):
            if calls >= cap:
                status[book] = "run_cap"
                return None
            if book in last and (wait := gap[book] - (tick() - last[book])) > 0:
                pause(wait)
            if tick() - began > DEADLINE or clock().astimezone(timezone.utc).strftime("%Y-%m") != month:
                status[book] = "time_cap"
                return None
            calls += 1
            last[book] = tick()
            try:
                payload = get(book, feed, page, key)
                rows_of(payload, feed)
                status[book] = "ok"
                gap[book] = FAST_GAP if fast else GAP
                return payload
            except (URLError, OSError, ValueError, KeyError, TypeError) as error:
                status[book] = f"HTTP_{error.code}" if isinstance(error, HTTPError) else type(error).__name__
                if isinstance(error, HTTPError):
                    error.close()
                if not repeatable(error):
                    return None
                gap[book] = GAP
        return None

    # Prices change, so only finished matches can be skipped.
    seen = dict(state.data.get("seen") or {}) if feed == "results" else {}
    marks = {}
    # A price row is stored when it differs from the last stored one; otherwise only its id is noted.
    known = dict(state.data.get("prices") or {}) if feed == "events" else {}
    prints = {book: {} for book in books}
    waiting = list(books)
    for page in range(1, pages + 1):  # one pause serves every bookmaker
        for book in list(waiting):
            payload = read(book, page)
            if payload is None:
                waiting.remove(book)
                continue
            found = rows_of(payload, feed)
            rows[book] += found
            totals[book] = payload.get("total")
            part = {"page": page, "received_at": datetime.now(timezone.utc).isoformat(), "rows": found}
            if feed == "events":
                now_prints = [(str(row.get("eventId")), fingerprint(row)) for row in found]
                old = known.get(book) or {}
                part["rows"] = [row for row, (i, mark) in zip(found, now_prints) if old.get(i) != mark]
                part["unchanged"] = [i for i, mark in now_prints if old.get(i) == mark]
                prints[book].update(now_prints)
            chunk[book].append(part)
            if len(chunk[book]) >= size:
                flush(book)
            ids = [str(row.get("eventId")) for row in found]
            marks.setdefault(book, ids)
            archived = _clock(ARCHIVED.get(book)) if feed == "results" and sport == "tennis" else None
            if len(set(ids) & set(seen.get(book, ()))) >= SEEN or (archived and found and all(
                    (made := _clock(row.get("createdAt"))) and made < archived for row in found)):
                status[book] = "caught_up"
                waiting.remove(book)
            elif not found or not payload.get("hasNextPage"):
                waiting.remove(book)
            elif page == pages:
                status[book] = "page_cap"
                waiting.remove(book)
        if not waiting:
            break
    for book in books:
        flush(book)
    # Only a run that closed the gap sets or moves the mark, so an interrupted one is read again.
    seen.update({book: ids for book, ids in marks.items()
                 if ids and status[book] in ("ok", "caught_up")})
    if feed == "results":
        state.data["seen"] = seen
    else:
        for book in books:  # a complete reading also forgets matches that left the offer
            known[book] = prints[book] if status[book] == "ok" else {**(known.get(book) or {}), **prints[book]}
        state.data["prices"] = known
    charge(calls)
    return {"status": "ok" if any(rows.values()) else "unavailable", "sport": sport, "feed": feed, "calls": calls,
            "used_this_month": before + calls,
            "books": {book: {"status": status[book], "provider_total": totals.get(book), "files": saved[book],
                             **summary(rows[book])} for book in books}}


def main():
    from tennis_state import State
    from pulse_free_keys import enabled
    if enabled():
        # The legacy bulk archive has a separate paid-plan budget. In free mode it
        # must not draw from the common fallback key or retry refusals every hour.
        print(json.dumps({"status": "free_key_archive_paused", "calls": 0}))
        return
    args = argparse.ArgumentParser()
    args.add_argument("--books", default="")
    args.add_argument("--sport", choices=SPORTS, default="tennis")
    args.add_argument("--fast", action="store_true")
    args.add_argument("--feed", choices=sorted(FEEDS), default="results")
    args.add_argument("--pages", type=int, default=1)
    args = args.parse_args()
    names = args.books.split(",") if args.books.strip() else [*(MORE if args.fast else ()), *BOOKS]
    books = list(dict.fromkeys(book.strip() for book in names if book.strip()))
    now = datetime.now(timezone.utc)
    month = now.strftime("%Y-%m")
    # The offer counts per key and month, this collector per month only. All sports share one plan.
    mine = label(STATES[args.feed], args.sport)
    others = {label(name, sport) for name in STATES.values() for sport in SPORTS} - {mine}
    other = usage(State("pulse-sk").data, month) + sum(int((State(name).data.get("usage") or {}).get(month, 0)) for name in sorted(others))
    result = collect(State(mine), now, books, args.feed, args.pages, other=other, sport=args.sport, fast=args.fast)
    if args.fast:  # the public log of the large reading needs no field names
        for book in result["books"].values():
            book.pop("fields", None)
    print(json.dumps(result, ensure_ascii=False, indent=1))  # counts and field names only
    if result["status"] == "unavailable":
        raise SystemExit("No bookmaker could be read")


if __name__ == "__main__":
    main()
