"""Opt-in free-key collection for tennis; no provider call without durable reservation."""
from calendar import monthrange
from datetime import timedelta, timezone
from urllib.error import HTTPError, URLError
import os
import time
from zoneinfo import ZoneInfo

FLAG = "BLINQ_PULSE_FREE_KEYS"
LIMIT = 500
PAGES = 4  # a full morning read; 4 + 11 hourly + 1 extra page are 496 calls in 31 days
LOCAL = ZoneInfo("Europe/Bratislava")
# The table tennis rhythm: every hour, each bookmaker in its own window. Tipsport reads the Australian night last.
HOURS = {"nike-sk": range(8, 19), "fortuna-sk": range(10, 21), "tipsport": range(12, 23)}
KEY = "PULSE_PRO"
SLOTS = {
    "tipsport": "PULSE_TENNIS_TIPSPORT",
    "fortuna-sk": "PULSE_TENNIS_FORTUNA",
    "nike-sk": "PULSE_TENNIS_NIKE",
}
POOLS = {
    KEY: "pulseFallback",
    **{slot: "pulseTennis" + suffix for slot, suffix in
       ((SLOTS["tipsport"], "Tipsport"), (SLOTS["fortuna-sk"], "Fortuna"), (SLOTS["nike-sk"], "Nike"))},
}


def enabled(env=None):
    return (os.environ if env is None else env).get(FLAG) == "true"


def settings(env, now=None):
    raw = env.get("PULSE_TENNIS_BOOKS", "").strip() or "tipsport,fortuna-sk,nike-sk"
    books = tuple(v.strip() for v in raw.split(","))
    if not books or len(set(books)) != len(books) or not set(books) <= SLOTS.keys():
        raise ValueError("Invalid configured tennis bookmaker list")
    book = env.get("PULSE_TENNIS_BOOK", "").strip() or "all"
    if book in ("all", "first"):  # the whole morning offer, or the first page of every bookmaker
        return books, PAGES if book == "all" else 1
    if book == "hourly":
        hour = now.astimezone(LOCAL).hour
        return tuple(item for item in books if hour in HOURS[item]), 1
    if book not in books:
        raise ValueError("Requested bookmaker is not configured")
    return (book,), 1


def credentials(env):
    # Check all configured slots, not just this dispatch, to prevent alias accounting.
    values = {slot: (env.get(slot) or "").strip() for slot in POOLS}
    seen = {}
    for slot, value in values.items():
        if value and slot != KEY:  # the former common key is never read in this mode, so one bookmaker may own it
            seen.setdefault(value, []).append(slot)
    # A bad configuration is quarantined: never move a refused/exhausted slot to another key.
    return values, {slot for group in seen.values() if len(group) > 1 for slot in group}


def _used(state, slot, month):
    ledger = state.data.get("free_usage", {})
    if not isinstance(ledger, dict):
        raise ValueError("Invalid free key ledger")
    periods = ledger.get(slot, {})
    if not isinstance(periods, dict):
        raise ValueError("Invalid free key ledger slot")
    count = periods.get(month, 0)
    if type(count) is not int or count < 0:
        raise ValueError("Invalid free key counter")
    if slot == KEY:
        # Legacy paid-mode usage may precede the cutover. Never reset it to make room.
        paid = (state.data.get("usage") or {}).get(KEY, {}).get(month, 0)
        if type(paid) is not int or paid < 0:
            raise ValueError("Invalid legacy Pulse counter")
        count += paid
    return count


def collect(state, now, get, pause=time.sleep, clock=None, env=None):
    # Isolated from legacy collector: disabled behavior and output remain identical.
    import pulse_sk_offer as sk

    env = os.environ if env is None else env
    books, page_cap = settings(env, now)
    if not books:
        return {"status": "outside_hours", "calls": 0, "books": {}, "accounts": {}}
    values, aliases = credentials(env)
    utc = now.astimezone(timezone.utc)
    month = utc.strftime("%Y-%m")
    clock = clock or (lambda: utc)
    report = {book: {"status": "ok", "events": 0, "events_with_aces": 0, "lines": 0}
              for book in books}
    observed = utc
    pages = {book: [] for book in books}
    slot_for = {}
    calls, successful, last = {}, {}, {}
    refused_slots = set()
    for book in books:
        slot = SLOTS[book]  # owner: one key per bookmaker, never another key instead
        slot_for[book] = slot
        calls.setdefault(slot, 0)
        successful.setdefault(slot, 0)
        if slot in aliases:
            report[book]["status"] = "duplicate_key"
        elif not values[slot]:
            report[book]["status"] = "missing_key"
    waiting = [book for book in books if report[book]["status"] == "ok"]
    for slot in calls:
        if values[slot] and values[slot] == values[KEY]:
            # The owner gave the former common key to this bookmaker: its calls of this month count.
            state.data.setdefault("free_usage", {}).setdefault(slot, {}).setdefault(month, _used(state, KEY, month))
    # Validate selected ledgers before any provider request.
    for slot in calls:
        _used(state, slot, month)

    def read(book, page):
        slot = slot_for[book]
        for attempt in range(2):
            if slot in refused_slots:
                report[book]["status"] = "key_refused"
                return None
            if _used(state, slot, month) >= LIMIT:
                report[book]["status"] = "month_cap"
                return None
            if page_cap == 1 and LIMIT - _used(state, slot, month) <= PAGES * (monthrange(utc.year, utc.month)[1] - utc.day):
                report[book]["status"] = "morning_reserved"  # the coming mornings go first
                return None
            if book in last and (delay := sk.GAP - (time.monotonic() - last[book])) > 0:
                pause(delay)
            current = clock().astimezone(timezone.utc)
            if current.strftime("%Y-%m") != month:
                report[book]["status"] = "period_changed"
                return None
            counter = state.data.setdefault("free_usage", {}).setdefault(slot, {})
            counter[month] = counter.get(month, 0) + 1
            state.save()  # CAS before each HTTP attempt; a crash keeps the reservation spent.
            # Do not transmit a request charged against a different UTC month after a slow CAS.
            if clock().astimezone(timezone.utc).strftime("%Y-%m") != month:
                report[book]["status"] = "period_changed"
                return None
            calls[slot] += 1
            last[book] = time.monotonic()
            try:
                payload = get(book, page, values[slot])
                captured = clock().astimezone(timezone.utc)
                if (not isinstance(payload, dict) or not isinstance(payload.get("events"), list)
                        or not all(isinstance(row, dict) for row in payload["events"])):
                    raise ValueError("Invalid PulseScore page")
                successful[slot] += 1
                report[book]["status"] = "ok"
                return payload, captured
            except (URLError, OSError, ValueError, KeyError, TypeError) as error:
                report[book]["status"] = f"HTTP_{error.code}" if isinstance(error, HTTPError) else type(error).__name__
                if isinstance(error, HTTPError):
                    if error.code in (401, 402, 403):
                        refused_slots.add(slot)
                    error.close()
                if not sk.repeatable(error):
                    return None
        return None

    for page in range(1, page_cap + 1):
        for book in list(waiting):
            response = read(book, page)
            if response is None:
                waiting.remove(book)
                continue
            payload, captured = response
            observed = max(observed, captured)
            pages[book].append((payload["events"], captured))
            if not payload.get("hasNextPage"):
                waiting.remove(book)
            elif page == page_cap:
                report[book]["status"] = "page_cap"

    markets = {name: [] for name in (*sk.SECTIONS, sk.DOUBLES_SECTION)}
    coverage = dict((state.data.get("offer") or {}).get("coverage") or {})
    coverage.update({book: row["status"] for book, row in report.items()})
    if sum(successful.values()):
        # Page 1 (and incomplete morning pages) replace observed event IDs only.
        # A returned event without a valid line removes that event's old line.
        # Unseen future rows stay under their original timestamps, never refreshed.
        prior = {}
        for part in ("events", "doubles"):
            prior[part] = {(row["book"], str(row["event_id"])): row for row in
                           sk.load_offer(state, observed, part)
                           if row.get("book") in sk.BOOKS and row.get("event_id")}
        for book, responses in pages.items():
            if responses and report[book]["status"] == "ok":
                # The whole offer of this bookmaker was read: a match that is missing was withdrawn.
                for part in prior:
                    prior[part] = {key: row for key, row in prior[part].items() if key[0] != book}
            identities = {}
            for events, _ in responses:
                for event in events:
                    if event.get("eventId"):
                        identity = str(event["eventId"])
                        pair = tuple(sorted(str(event.get(side) or "").strip() for side in ("home", "away")))
                        identities.setdefault(identity, set()).add(pair)
            conflicting = {identity for identity, pairs in identities.items() if len(pairs) > 1}
            for events, captured in responses:
                report[book]["events"] += len(events)
                seen = {(book, str(event["eventId"])) for event in events if event.get("eventId")}
                for part in prior:
                    for identity in seen:
                        prior[part].pop(identity, None)
                events = [event for event in events if str(event.get("eventId")) not in conflicting]
                singles, doubles = sk.compact(book, events, captured), sk.compact_doubles(book, events, captured)
                for part, rows in (("events", singles), ("doubles", doubles)):
                    for row in rows:
                        prior[part][(book, str(row["event_id"]))] = row
                report[book]["events_with_aces"] += sum("lines" in row for row in singles)
                report[book]["lines"] += sum(len(row.get("lines") or []) for row in singles)
                markets[sk.DOUBLES_SECTION] += doubles
                for name, rows in sk.sections(book, events, captured).items():
                    if env.get("BLINQ_SK_LAG_V1_ENABLED") == "true" and name == "vitaz":
                        for row in rows:
                            row["captured_at"] = captured.isoformat()
                    markets[name] += rows
        state.data["offer"] = {"captured_at": observed.isoformat(),
                               **{part: list(rows.values()) for part, rows in prior.items()},
                               "coverage": coverage}
        state.save()
    result = {"status": ("unavailable" if not sum(successful.values()) else
                         "partial" if any(r["status"] != "ok" for r in report.values()) else "ok"),
              "calls": sum(calls.values()), "successful_pages": sum(successful.values()),
              "books": report, "accounts": {
                  POOLS[slot]: {"used_this_month": _used(state, slot, month),
                                "calls": calls[slot], "successful_pages": successful[slot]}
                  for slot in calls if values[slot] and slot not in aliases},
              "matches_by_section": {name: len(rows) for name, rows in markets.items()}}
    if sum(successful.values()):
        name = f"pages/{now:%Y-%m-%d-%H%M%S}-pulse-sk"
        board = {"schema": 1, "captured_at": observed.isoformat(),
                 **sk.page_evidence(pages, coverage, env.get("TBT_PULSE_PAGE_EVIDENCE") == "true"),
                 "coverage": {book: report[book]["status"] for book in books},
                 "price": ["market", "period", "outcome", "line", "name", "odds"], "sections": markets}
        try:
            state.archive(name, board)
        except Exception as error:
            result["archive"] = type(error).__name__
        else:
            if env.get("BLINQ_SK_LAG_V1_ENABLED") == "true":
                from sk_lag_live import after_archive
                result["sk_lag_shadow"] = after_archive(state, name, board, clock=clock)
    return result


def quota_samples(result, now):
    """The reserved count is local evidence, not a provider quota response."""
    utc = now.astimezone(timezone.utc)
    reset = (utc.replace(day=1, hour=0, minute=0, second=0, microsecond=0) + timedelta(days=32)).replace(day=1)
    return {pool: {"at": int(utc.timestamp()), "status": 200, "limit": LIMIT,
                   "left": max(0, LIMIT - row["used_this_month"]), "reset": int(reset.timestamp()),
                   "quality": [row["calls"], row["successful_pages"]]}
            for pool, row in result["accounts"].items()}
