"""Real Slovak lines (aces, more aces, double faults, sets, games) from PulseScore: bounded collector and free reader.

The collector (own workflow) is the only code that calls the provider. One key (PULSE_PRO, 500 calls a month since 30 December 2026)
reads every bookmaker; the plan allows one call a minute per bookmaker, so pages are read in rounds. The model process reads the private result and prepares a pick on
an offered line only; nothing here invents a line, a side or a price.
"""
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import gzip
import json
import math
import os
import re
import time
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BOOKS = {"nike-sk": "Niké", "tipsport": "Tipsport", "fortuna-sk": "Fortuna SK", "doxxbet-sk": "DOXXbet"}
READ = ("nike-sk", "tipsport", "fortuna-sk")  # the bookmakers read; BOOKS names old prices too
KEY = "PULSE_PRO"
MARKS = {"nike-sk": "n", "tipsport": "t", "fortuna-sk": "f"}  # public dots, never the names
MONTH_PLAN, PAGES = 500, 5  # calls per UTC month, the only stop; pages per bookmaker in one full scan
MORNING = 12  # calls kept for every remaining morning; full reads took 5 to 11 in December 2026
GAP = 61  # seconds between two calls to one bookmaker (STARTER: 1 request a minute per bookmaker)
SOURCE, PROVIDER_ID = "pulse_sk", 5
MAX_AGE = timedelta(hours=8)  # owner 2026-12-20: a late morning offer still gets the 04:45 collection
MIN_PROBABILITY = 0.60
START_TOLERANCE = timedelta(hours=6)  # bookmaker start against ours for aces; doubles use the same
MOST_ACES_CONTRACT, MOST_ACES_NAME = "most_aces_pulse_3way_v1", "Most aces, draw loses"


def _clock(value):
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp.astimezone(timezone.utc) if stamp.tzinfo else None


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


# One response already holds every market of a match: each part gets its own section, no extra call.
SECTIONS = {
    "esa": {"HOME_ACES", "AWAY_ACES", "TOTAL_ACES", "MOST_ACES"},
    "dvojchyby": {"HOME_DOUBLE_FAULTS", "AWAY_DOUBLE_FAULTS", "TOTAL_DOUBLE_FAULTS", "MOST_DOUBLE_FAULTS"},
    "sety": {"TOTAL_SETS", "SET_HANDICAP", "SET_BETTING", "SET_WINNER"},
    "gemy": {"TOTAL_GAMES", "GAME_HANDICAP", "HOME_OVER_UNDER", "AWAY_OVER_UNDER"},
    "vitaz": {"MATCH_RESULT"},
}
DOUBLES_SECTION = "stvorhra"  # winner prices of pairs, kept apart from the singles sections


def _words(value):
    """Lower-case words without accents."""
    plain = unicodedata.normalize("NFKD", str(value or "").casefold())
    return re.findall(r"[a-z0-9]+", "".join(c for c in plain if not unicodedata.combining(c)))


DF_NAME = re.compile(r"\b(dvojchyb\w*|double ?faults?)\b")
DF_OTHER = re.compile(r"\b(sets?|set[uy]|gemy?|gemov|gam\w*|games?|tie ?break\w*|aces?|esa?|handicap|first|prv\w+|odd|even|(ne)?parny)\b")
DF_MOST = re.compile(r"\b(most|more|viac|vice)\b")


def markets_of(event):
    """The markets of a match. PulseScore files double faults of some bookmakers under OTHER; their name decides.

    A player's total needs exactly one of the two players in the name. Anything unclear becomes a match total,
    which is archived but never priced.
    """
    out = []
    for market in event.get("markets") or []:
        if market.get("canonicalMarket") == "OTHER" and market.get("period") == "FULL_TIME":
            label = _words(f"{market.get('rawName')} {(market.get('moreInfo') or {}).get('subMarket') or ''}")
            text = " ".join(label)
            sides = [{word for word in _words(event.get(side)) if len(word) > 2} for side in ("home", "away")]
            named = [bool((own - other) & set(label)) for own, other in (sides, sides[::-1])]
            rest = " ".join(word for word in label if word not in sides[0] | sides[1])
            if DF_NAME.search(text) and not DF_OTHER.search(rest):
                kind = ("MOST" if DF_MOST.search(rest) else "HOME" if named == [True, False]
                        else "AWAY" if named == [False, True] else "TOTAL")
                market = {**market, "canonicalMarket": f"{kind}_DOUBLE_FAULTS"}
        out.append(market)
    return out


def sections(book, events, captured):
    """{section: [match with its open prices]} of upcoming singles. Research data, not read by the model."""
    out = {name: [] for name in SECTIONS}
    for event in events:
        start = _clock(event.get("startTime"))
        names = [str(event.get(side) or "").strip() for side in ("home", "away")]
        if (not start or start <= captured or event.get("live") is True or not event.get("eventId")
                or not all(names) or any("/" in name for name in names)):
            continue
        for section, keys in SECTIONS.items():
            prices = [[market["canonicalMarket"], market.get("period"), choice.get("canonicalOutcome"),
                       _number(choice.get("line")), choice.get("rawName"), odds]
                      for market in markets_of(event)
                      if market.get("canonicalMarket") in keys and market.get("isActive") is True
                      and market.get("suspended") is not True
                      for choice in market.get("selections") or []
                      if choice.get("isActive") is True and choice.get("suspended") is not True
                      and (odds := _number(choice.get("odds"))) is not None and 1.01 <= odds <= 100]
            if prices:
                out[section].append({"book": book, "event_id": str(event["eventId"]), "players": names,
                                     "league": event.get("league"), "scheduled_at": start.isoformat(),
                                     "updated_at": event.get("updatedAt"), "prices": prices})
    return out


def ace_lines(event):
    return total_lines(event, {"HOME_ACES": 0, "AWAY_ACES": 1})


def most_aces(event):
    """{0: odds, 1: odds} of the open full-match three-way market; a draw loses."""
    found = []
    for market in event.get("markets") or []:
        if (market.get("canonicalMarket") != "MOST_ACES" or market.get("period") != "FULL_TIME"
                or market.get("isActive") is not True or market.get("suspended") is True or not market.get("marketId")):
            continue
        odds = {choice.get("canonicalOutcome"): _number(choice.get("odds")) for choice in market.get("selections") or []
                if choice.get("isActive") is True and choice.get("suspended") is not True}
        if set(odds) == {"HOME", "EQUAL", "AWAY"} and all(v is not None and 1.01 <= v <= 100 for v in odds.values()):
            found.append({"0": odds["HOME"], "1": odds["AWAY"], "market_id": str(market["marketId"])})
    return found[0] if len(found) == 1 else None


def match_winner(event):
    """{0: odds, 1: odds} of the one open full-match two-way winner market."""
    found = []
    for market in event.get("markets") or []:
        if (market.get("canonicalMarket") != "MATCH_RESULT" or market.get("period") != "FULL_TIME"
                or market.get("isActive") is not True or market.get("suspended") is True or not market.get("marketId")):
            continue
        choices = [choice for choice in market.get("selections") or []
                   if choice.get("isActive") is True and choice.get("suspended") is not True]
        odds = {choice.get("canonicalOutcome"): _number(choice.get("odds")) for choice in choices}
        if (len(choices) == 2 and set(odds) == {"HOME", "AWAY"}
                and all(v is not None and 1.01 <= v <= 100 for v in odds.values())):
            found.append({"0": odds["HOME"], "1": odds["AWAY"]})
    return found[0] if len(found) == 1 else None


def total_lines(event, slots):
    """[{player, line, over, under, market_id}] of active full-match totals named in `slots`."""
    found = {}
    for market in event.get("markets") or []:
        slot = slots.get(market.get("canonicalMarket"))
        if (market.get("canonicalMarket") not in slots or market.get("period") != "FULL_TIME" or market.get("isActive") is not True
                or market.get("suspended") is True or not market.get("marketId")):
            continue
        for choice in market.get("selections") or []:
            side = {"OVER": "over", "UNDER": "under"}.get(choice.get("canonicalOutcome"))
            line, odds = _number(choice.get("line")), _number(choice.get("odds"))
            if (side is None or line is None or line % 1 != 0.5 or not 0.5 <= line <= 60.5
                    or odds is None or not 1.01 <= odds <= 100
                    or choice.get("isActive") is not True or choice.get("suspended") is True):
                continue
            row = found.setdefault((slot, line, str(market["marketId"])),
                                   {"player": slot, "line": line, "market_id": str(market["marketId"])})
            if side in row:
                row["conflict"] = True
            row[side] = odds
    return [row for row in found.values() if not row.get("conflict")]


def compact(book, events, captured):
    """Upcoming singles with any line a model can take."""
    kept = []
    for event in events:
        start, updated = _clock(event.get("startTime")), _clock(event.get("updatedAt"))
        names = [str(event.get(side) or "").strip() for side in ("home", "away")]
        if (not start or start <= captured or not updated or captured - updated > timedelta(hours=1)
                or event.get("live") is True or not event.get("eventId") or not all(names)
                or any("/" in name for name in names)):
            continue
        event = {**event, "markets": markets_of(event)}
        offered = {"lines": ace_lines(event), "most": most_aces(event), "winner": match_winner(event),
                   "double_faults": total_lines(event, {"HOME_DOUBLE_FAULTS": 0, "AWAY_DOUBLE_FAULTS": 1}),
                   "games": total_lines(event, {"TOTAL_GAMES": None}), "sets": total_lines(event, {"TOTAL_SETS": None})}
        offered = {name: value for name, value in offered.items() if value}
        if offered:
            kept.append({"book": book, "event_id": str(event["eventId"]), "players": names,
                         "scheduled_at": start.isoformat(), "captured_at": captured.isoformat(),
                         "source_updated_at": updated.isoformat(), **offered})
    return kept


def compact_doubles(book, events, captured):
    """Upcoming doubles with an open winner price; both sides must be a pair."""
    kept = []
    for event in events:
        start, updated = _clock(event.get("startTime")), _clock(event.get("updatedAt"))
        names = [str(event.get(side) or "").strip() for side in ("home", "away")]
        if (not start or start <= captured or not updated or captured - updated > timedelta(hours=1)
                or event.get("live") is True or not event.get("eventId")
                or any(len(_pair(name)) != 2 for name in names) or not (winner := match_winner(event))):
            continue
        kept.append({"book": book, "event_id": str(event["eventId"]), "players": names, "league": event.get("league"),
                     "scheduled_at": start.isoformat(), "captured_at": captured.isoformat(), "winner": winner})
    return kept


def _pair(name):
    """[tokens of one player, tokens of the other] of 'Shao/Shek' or 'Drzewiecki K. / Matuszewski P.'."""
    from propline_evening_quotes import _tokens
    parts = [list(_tokens(part)) for part in str(name or "").split("/")]
    return parts if len(parts) == 2 and all(any(len(token) > 1 for token in part) for part in parts) else []


def _same_member(book, member):
    """Every written name must be the member's, one of them beyond the first name; initials must fit another name."""
    from propline_evening_quotes import _tokens
    full = list(_tokens(member))
    words, initials = [token for token in book if len(token) > 1], [token for token in book if len(token) == 1]
    if len(full) < 2 or not words or not set(words) <= set(full) or not set(words) & set(full[1:]):
        return False
    rest = [token[0] for token in full if token not in words]
    return all(letter in rest for letter in initials)


def _same_pair(name, side):
    members = [str(item.get("name") or "") for item in side.get("members") or [] if isinstance(item, dict)]
    pair = _pair(name)
    if len(pair) != 2 or len(members) != 2:
        return False
    return any(_same_member(pair[0], members[a]) and _same_member(pair[1], members[b]) for a, b in ((0, 1), (1, 0)))


def match_doubles(offer, predictions, tolerance=timedelta(hours=6)):
    """Like match_events for pairs. Doubles start 'to follow', so the hour may move; all four players must agree."""
    linked = defaultdict(list)
    for event in offer:
        start, hits = _clock(event.get("scheduled_at")), []
        for row in predictions:
            other = _clock(row.get("scheduled_at"))
            if not start or not other or abs(start - other) > tolerance:
                continue
            sides = (row.get("player1") or {}, row.get("player2") or {})
            orders = [{0: a, 1: b} for a, b in ((0, 1), (1, 0))
                      if _same_pair(event["players"][0], sides[a]) and _same_pair(event["players"][1], sides[b])]
            if len(orders) == 1:
                hits.append((row, orders[0]))
        if len(hits) == 1:
            linked[str(hits[0][0].get("event_id"))].append((event, hits[0][1]))
    return {key: rows for key, rows in linked.items()
            if key and len({event["book"] for event, _ in rows}) == len(rows)}


def usage(data, month):
    """Calls of the paid key in this UTC month. Counts of the former free keys do not belong to it."""
    return int((data.get("usage") or {}).get(KEY, {}).get(month, 0))


def fetch(book, page, key):
    request = Request(f"https://api.pulsescore.net/api/{book}/tennis/events?limit=30&page={page}",
                      headers={"X-Secret": key, "Accept-Encoding": "gzip",
                               "User-Agent": "BlinQ/1.0", "Accept": "application/json"})
    with urlopen(request, timeout=40) as response:
        raw = response.read()
    return json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)


def repeatable(error):
    """One more try after a full pause: the minute limit, an outage or an unreadable answer. Never a refused key."""
    if isinstance(error, HTTPError):
        return error.code in (429, 500, 502, 503, 504)
    return True


def collect(state, now, get=None, pause=None, key=None, clock=None, pages_cap=None, books=READ):
    """`pages_cap`: 1 reads only the first page of every bookmaker in `books` and keeps the still fresh rows of the others."""
    depth = PAGES if pages_cap is None else pages_cap
    pause = pause or time.sleep
    get = get or fetch
    key = (os.environ.get(KEY, "") if key is None else key).strip()
    if not key:
        raise ValueError(f"No {KEY} credential configured")
    utc = now.astimezone(timezone.utc)
    month = utc.strftime("%Y-%m")
    before = usage(state.data, month)
    cap = max(0, min(MONTH_PLAN - before, 2 * depth * len(books)))
    if cap and depth < PAGES:
        # The daytime read may only take what the remaining mornings of the month do not need.
        mornings = ((utc.replace(day=28) + timedelta(days=4)).replace(day=1) - utc.replace(day=1)).days - utc.day
        cap = min(cap, MONTH_PLAN - before - mornings * MORNING)
        if cap < len(books):
            return {"status": "morning_reserved", "used_this_month": before, "calls": 0}
    if not cap:
        return {"status": "plan_reserved", "used_this_month": before, "calls": 0}

    def charge(calls):
        state.data["usage"] = {KEY: {month: before + calls}}
        for old in ("months", "daily_calls", "runs"):
            state.data.pop(old, None)
        state.save()

    charge(cap)  # A crash leaves the whole reservation charged.
    calls, successful_pages, last, refreshed = 0, 0, {}, set()
    pages, status = {book: [] for book in books}, dict.fromkeys(books, "ok")
    waiting = list(books)

    def read(book, page):
        """The page or None; the status says why."""
        nonlocal calls
        for attempt in (0, 1):
            if calls >= cap:
                status[book] = "run_cap"
                return None
            if book in last and (wait := GAP - (time.monotonic() - last[book])) > 0:
                pause(wait)
            if clock is not None and clock().astimezone(timezone.utc).month != utc.month:
                status[book] = "period_changed"
                return None
            calls += 1
            last[book] = time.monotonic()
            try:
                payload = get(book, page, key)
                # Observe each response after the read, not before a multi-page scan.
                captured = clock().astimezone(timezone.utc) if clock is not None else utc
                if not isinstance(payload["events"], list) or not all(isinstance(row, dict) for row in payload["events"]):
                    raise ValueError("Invalid PulseScore events page")
                status[book] = "ok"
                return payload, captured
            except (URLError, OSError, ValueError, KeyError, TypeError) as error:
                status[book] = f"HTTP_{error.code}" if isinstance(error, HTTPError) else type(error).__name__
                if isinstance(error, HTTPError):
                    error.close()
                if not repeatable(error):
                    return None
        return None

    # Page 1 of every bookmaker, then page 2 and so on: one pause serves all three.
    for page in range(1, depth + 1):
        for book in list(waiting):
            response = read(book, page)
            if response is None:
                waiting.remove(book)
                continue
            payload, captured = response
            pages[book].append((payload["events"], captured))
            successful_pages += 1
            refreshed.add(book)
            if not payload.get("hasNextPage"):
                waiting.remove(book)
            elif page == depth:
                status[book] = "page_cap"
    offer, doubles, report = [], [], {}
    markets = {name: [] for name in (*SECTIONS, DOUBLES_SECTION)}
    for book in books:
        rows = []
        for events, captured in pages[book]:
            rows += compact(book, events, captured)
            pairs = compact_doubles(book, events, captured)
            doubles += pairs
            markets[DOUBLES_SECTION] += pairs
            for name, matches in sections(book, events, captured).items():
                if os.environ.get("BLINQ_SK_LAG_V1_ENABLED") == "true" and name == "vitaz":
                    # Exact per-page response receipt, never the end of the scan.
                    for match in matches:
                        match["captured_at"] = captured.isoformat()
                markets[name] += matches
        offer += rows
        report[book] = {"status": status[book], "events": sum(len(events) for events, _ in pages[book]), "events_with_aces": sum("lines" in row for row in rows),
                        "lines": sum(len(row.get("lines") or []) for row in rows)}
    coverage = {book: row["status"] for book, row in report.items()}
    if successful_pages:
        # A partial scan must not refresh (or claim to have read) unseen bookmakers.
        # Keep still-eligible lines from unseen books under their original row timestamps.
        observed = max([utc] + [captured for book_pages in pages.values() for _, captured in book_pages])
        # A first-page read says nothing about the matches of the other pages, so they stay as well,
        # unless the bookmaker said there is no other page: then a match that is missing was withdrawn.
        seen = {(book, str(event.get("eventId"))) for book in books for events, _ in pages[book] for event in events}
        retained, pairs_kept = ([row for row in load_offer(state, observed, key) if row.get("book") in READ
                                 and (row["book"] not in refreshed
                                      or depth < PAGES and status.get(row["book"]) == "page_cap" and (row["book"], str(row.get("event_id"))) not in seen)]
                                for key in ("events", "doubles"))
        state.data["offer"] = {"captured_at": observed.isoformat(), "events": offer + retained,
                               "doubles": doubles + pairs_kept,
                               "coverage": {**((state.data.get("offer") or {}).get("coverage") or {}), **coverage}}
    charge(calls)
    result = {"status": "partial" if any(status != "ok" for status in coverage.values()) else "ok",
              "calls": calls, "successful_pages": successful_pages,
              "used_this_month": before + calls, "books": report,
              "matches_by_section": {name: len(matches) for name, matches in markets.items()}}
    if not successful_pages:
        result["status"] = "unavailable"
        return result
    archive_name = f"pages/{now:%Y-%m-%d-%H%M%S}-pulse-sk"
    archived_board = {"schema": 1, "captured_at": observed.isoformat(),
                      "coverage": coverage,
                      "price": ["market", "period", "outcome", "line", "name", "odds"], "sections": markets}
    archived_board.update(page_evidence(pages, coverage, os.getenv("TBT_PULSE_PAGE_EVIDENCE") == "true"))
    try:
        state.archive(archive_name, archived_board)
    except Exception as error:  # The aces offer for the model is already saved.
        result["archive"] = type(error).__name__
    else:
        if os.environ.get("BLINQ_SK_LAG_V1_ENABLED") == "true":
            from sk_lag_live import after_archive
            result["sk_lag_shadow"] = after_archive(
                state, archive_name, archived_board,
                clock=clock or (lambda: datetime.now(timezone.utc)))
    return result


def load_offer(state, now, part="events"):
    """Fresh upcoming singles (or part="doubles"), or [] when the collector has nothing current."""
    offer = state.data.get("offer") or {}
    captured = _clock(offer.get("captured_at"))
    if not captured or not timedelta(0) <= now - captured <= MAX_AGE:
        return []
    return [event for event in offer.get(part) or []
            if (event_captured := _clock(event.get("captured_at"))) is not None
            and timedelta(0) <= now - event_captured <= MAX_AGE
            and (_clock(event.get("scheduled_at")) or now) > now]


def _given(name, player):
    """Given names left after the whole family name of `player`; [] when the family name is not there."""
    from propline_evening_quotes import _tokens
    book, model, found = _tokens(name), _tokens(player), []
    for size in range(1, len(model)):
        family, given = model[-size:], model[:-size]
        # "Dedura-Palomero Diego" is Diego Dedura: only a written hyphen may lengthen the family name.
        longer = re.match(r"\s*([^\s-]+)-[^\s-]+\s+(.+)", str(name))
        for rest in (book[size:] if book[:size] == family else [], book[:-size] if book[-size:] == family else [],
                     _tokens(longer[2]) if longer and _tokens(longer[1]) == family else []):
            if rest:
                found.append((rest, given))
    return found


def _named(name, player):
    """2 = the same written name or its initials, 1 = the same family name and first letter only, 0 = someone else."""
    from propline_evening_quotes import _same_person, _tokens
    if _same_person(name, player) or len(_tokens(player)) > 1 and sorted(_tokens(name)) == sorted(_tokens(player)):
        return 2
    short = {token for part in re.findall(r"(\w+)\.", str(name)) for token in _tokens(part)}
    best = 0
    for rest, given in _given(name, player):
        first, own = rest[0], given[0]
        if first == own or (len(first) == 1 or first in short) and own.startswith(first):
            return 2
        if first[0] == own[0]:
            best = 1
    return best


def fixture_order(event, row, tolerance):
    """{book slot: model slot} of the same two players within `tolerance`, or None.

    Tipsport lists a whole round at one hour and writes Cori Gauff or Alexander Shevchenko. Nobody meets
    two namesakes within hours, so one player may differ in the given name when the opponent is certain.
    """
    start, other = _clock(event.get("scheduled_at")), _clock(row.get("scheduled_at"))
    players, sides = event.get("players"), [row.get(side) or {} for side in ("player1", "player2")]
    if (not start or not other or abs(start - other) > tolerance or not isinstance(players, list) or len(players) != 2
            or not all(str(side.get("id") or "").strip() and str(side.get("name") or "").strip() for side in sides)):
        return None
    orders = []
    for a, b in ((0, 1), (1, 0)):
        scores = _named(players[0], sides[a]["name"]), _named(players[1], sides[b]["name"])
        if min(scores) >= 1 and max(scores) == 2:
            orders.append({0: a, 1: b})
    return orders[0] if len(orders) == 1 else None


def match_ace_events(offer, predictions):
    """match_events for the ace markets: written names and round start times of the bookmakers, still one to one."""
    linked = defaultdict(list)
    for event in offer:
        hits = [(row, order) for row in predictions
                if (order := fixture_order(event, row, START_TOLERANCE)) is not None]
        if len(hits) == 1:
            linked[str(hits[0][0].get("event_id"))].append((event, hits[0][1]))
    return {key: rows for key, rows in linked.items()
            if key and len({event["book"] for event, _ in rows}) == len(rows)}


def match_events(offer, predictions):
    """{event_id: [(book event, {book slot: model slot})]}: both names, start within 30 minutes, one to one."""
    from propline_evening_quotes import _event_identity
    linked = defaultdict(list)
    for event in offer:
        hits = [(row, order) for row in predictions if (order := _event_identity(event, row)) is not None]
        if len(hits) == 1:
            linked[str(hits[0][0].get("event_id"))].append((event, hits[0][1]))
    return {key: rows for key, rows in linked.items()
            if key and len({event["book"] for event, _ in rows}) == len(rows)}


def price_card(card, linked, now, *, min_probability=MIN_PROBABILITY, min_cushion=1.5):
    """Owner rule: a real line 1.5 aces from the projection, or (min_cushion 0) the surest OVER line of TBT_ACES_SK_RULE."""
    from tbt.services.projection_odds import _player_ou_probability, choose_cushion_ace_line
    start, mean = _clock(card.get("scheduled_at")), _number(card.get("projection"))
    slots = [i for i, side in enumerate(("player1", "player2"))
             if str((card.get(side) or {}).get("id") or "") == str(card.get("selection_id") or "-")]
    if (card.get("market") != "aces" or card.get("issued_at") or card.get("publication_status") == "published"
            or start is None or start <= now or mean is None or len(slots) != 1):
        return None, False
    options = [dict(line, event=event) for event, order in linked for line in event.get("lines") or []
               if order[line["player"]] == slots[0]]
    if min_cushion not in (0.0, 1.5):
        raise ValueError("unsupported Aces cushion")
    if min_probability not in (0.55, MIN_PROBABILITY):
        raise ValueError("unsupported Aces probability floor")
    if min_cushion == 0.0:
        # OVER only: the model underestimates the aces of the stronger server, so its UNDER
        # fails (5 sets: 8.5 projected, 15.2 real). Surest line first, best book on that line.
        eligible = []
        for option in options:
            line = _number(option.get("line"))
            if line is None or line % 1 != .5 or not .5 <= line <= 40.5:
                continue
            over = _player_ou_probability(mean, "aces", line)
            odds = _number(option.get("over"))
            if odds is not None and 1.5 <= odds <= 100 and odds != 2.0 and over >= min_probability:
                eligible.append(("over", option, odds))
        picked = min(eligible, key=lambda item: (item[1]["line"], -item[2])) if eligible else None
    else:
        picked = choose_cushion_ace_line(mean, options)
    if picked is None:
        return None, bool(options)
    side, option, odds = picked
    line, event = option["line"], option["event"]
    over = _player_ou_probability(mean, "aces", line)
    probability = over if side == "over" else 1 - over
    if probability < min_probability:
        return None, True
    name = card[("player1", "player2")[slots[0]]]["name"]
    label = f"{name} {side.title()} {line:.1f} Aces"
    out = deepcopy(card)
    out.update({
        "selection": label, "pick": label, "market_type": "Player Aces Over/Under",
        "projection_label": "Hráč · Aces O/U", "price_contract": "player_total_ou", "ou_side": side,
        "market_line": line, "ace_cushion": round(abs(mean - line), 2), "selection_rule": "blinq_sk_over_v1" if min_cushion == 0.0 else "blinq_cushion_v1",
        "model_probability": round(probability, 4), "expected_value": round(probability * odds - 1, 4),
        "odds": round(odds, 3), "price_status": "priced_projection", "provider_id": PROVIDER_ID,
        "captured_at": event["captured_at"], "odds_source": SOURCE, "odds_bookmaker": BOOKS[event["book"]],
        "odds_provider_event_id": event["event_id"], "odds_market_id": option["market_id"],
        "odds_market_name": "Player aces", "odds_scheduled_at": event["scheduled_at"],
        "odds_contract_version": "ace_df_real_api_v1",
    })
    return out, True


def _quote(card, event, **extra):
    """Provenance of one Slovak price."""
    return {**card, "odds_source": SOURCE, "odds_bookmaker": BOOKS[event["book"]], "provider_id": PROVIDER_ID,
            "captured_at": event["captured_at"], "odds_provider_event_id": event["event_id"],
            "odds_scheduled_at": event["scheduled_at"], "price_status": "priced_projection", **extra}


def _open(card, now):
    start = _clock(card.get("scheduled_at"))
    return not (card.get("issued_at") or card.get("publication_status") == "published" or start is None or start <= now)


def _slot(card):
    slots = [i for i, side in enumerate(("player1", "player2"))
             if str((card.get(side) or {}).get("id") or "") == str(card.get("selection_id") or "-")]
    return slots[0] if len(slots) == 1 else None


def _payload(name, lines):
    return {"rows": [{"marketName": name, "choiceName": side.title(), "line": row["line"], "decimalOdds": row[side]}
                     for row in lines for side in ("over", "under") if side in row]}


def _market_id(lines, card):
    return next((row["market_id"] for row in lines
                 if row["line"] == card.get("market_line") and row.get(card["side"]) == card["odds"]), None)


def price_double_faults(card, linked, now):
    """The existing double-fault rule (probability and value) on each book, best price wins."""
    from tbt.services.projection_odds import _attach_ace
    slot = _slot(card)
    if card.get("market") != "double_faults" or slot is None or not _open(card, now):
        return None, False
    found, offered = [], False
    name = str(card[("player1", "player2")[slot]].get("name") or "")
    for event, order in linked:
        lines = [row for row in event.get("double_faults") or [] if order[row["player"]] == slot]
        offered = offered or bool(lines)
        # Each linked event is already one exact Slovak book. Keep complete
        # native market pairs and carry their identity through the strict DF parser.
        lines = [line for line in lines if line.get("market_id") and "over" in line and "under" in line]
        payload = {"rows": [{"marketName": f"{name} Total Double Faults", "choiceName": side.title(),
                             "line": line["line"], "decimalOdds": line[side], "marketId": line["market_id"]}
                            for line in lines for side in ("over", "under")]}
        out, ok, _ = _attach_ace(card, payload, event["captured_at"], PROVIDER_ID,
                                 certified_book=BOOKS[event["book"]])
        if ok and out["odds"] >= 1.5:
            market = _market_id(lines, {**out, "side": out["ou_side"]})
            found.append(_quote(out, event, odds_market_id=market))
    return (max(found, key=lambda row: row["odds"]) if found else None), offered


def apply_offer(ace_picks, links, predictions, select, now, *, ace_min_probability=MIN_PROBABILITY, ace_min_cushion=1.5):
    """Cards on real Slovak lines first, then the untouched rest without the same match and market.

    `select(rows)` is the normal model selection, run only for matches the offer prices.
    """
    wanted = {key for key, linked in links.items()
              if any(event.get("lines") or event.get("double_faults") for event, _ in linked)}
    stats = {"matched_events": len(wanted), "priced": 0, "line_not_qualified": 0}
    if not wanted:
        return list(ace_picks), stats
    priced = []
    for card in select([row for row in predictions if str(row.get("event_id")) in wanted]):
        if card.get("market") == "double_faults":
            out, offered = price_double_faults(card, links[str(card.get("event_id"))], now)
        else:
            out, offered = price_card(card, links[str(card.get("event_id"))], now, min_probability=ace_min_probability, min_cushion=ace_min_cushion)
        if out:
            priced.append(out)
        elif offered:
            stats["line_not_qualified"] += 1
    stats["priced"] = len(priced)
    taken = {(card["market"], str(card["event_id"])) for card in priced}
    return priced + [row for row in ace_picks
                     if (row.get("market"), str(row.get("event_id"))) not in taken], stats


def attach_winners(predictions, offer, day, now, match=match_events, *, skip_counts=None):
    """Slovak winner price for today's matches no other provider priced: best book for the model's pick, its own pair."""
    from tbt.services.market_selection import (_belongs_to_public_offer_day, attach_match_winner_market,
                                               extract_match_winner_odds)
    links, rows, attached = match(offer, predictions), [], 0
    for row in predictions:
        slots = [i for i, side in enumerate(("player1", "player2"))
                 if str((row.get(side) or {}).get("id") or "") == str(row.get("winner_id") or "-")]
        linked = [(event, order) for event, order in links.get(str(row.get("event_id")), ())
                  if event.get("winner")]
        if not linked:
            rows.append(row)
            continue
        reason = None
        if (row.get("betting") or {}).get("odds"):
            reason = "already_priced"
        elif len(slots) != 1:
            reason = "ambiguous_winner"
        elif not _open(row, now):
            reason = "not_open"
        elif not day or not _belongs_to_public_offer_day(row, day):
            reason = "outside_offer_day"
        found = []
        if reason is None:
            for event, order in linked:
                found.append(({order[int(slot)]: odds for slot, odds in event["winner"].items()}, event))
        market = None
        if found:
            pair, event = max(found, key=lambda item: item[0][slots[0]])
            names = [str(row[side]["name"]) for side in ("player1", "player2")]
            market = extract_match_winner_odds({"markets": [{"name": "Match Winner", "choices": [
                {"choiceName": name, "decimalOdds": pair[i]} for i, name in enumerate(names)]}]}, *names)
        if market:
            market.update(odds_bookmaker=BOOKS[event["book"]], odds_bookmakers=[BOOKS[event["book"]]],
                          odds_bookmaker_count=1, odds_price_basis="single_classical_book",
                          odds_price_at=event["captured_at"], odds_price_latest_at=event["captured_at"],
                          odds_provider_event_id=event["event_id"])
            row = attach_match_winner_market(row, market, captured_at=_clock(event["captured_at"]),
                                             provider_id=PROVIDER_ID, betting_day=day)
            attached += 1
        elif skip_counts is not None:
            key = reason or "invalid_market"
            skip_counts[key] = skip_counts.get(key, 0) + 1
        rows.append(row)
    return rows, {"matched_events": sum(any(event.get("winner") for event, _ in linked) for linked in links.values()),
                  "attached": attached}


def offer_totals(links, available, lines_by_event):
    """The normal sets/games selection judges the Slovak lines of a match when there are any."""
    for event_id, linked in links.items():
        for metric in ("games", "sets"):
            lines = {row["line"] for event, _ in linked for row in event.get(metric) or [] if "over" in row and "under" in row}
            if lines:
                available.setdefault(event_id, set()).add(metric)
                lines_by_event.setdefault(event_id, {})[metric] = sorted(lines)


def price_totals(sg_picks, links, now):
    """Sets and games: the exact line and side the model judged, best Slovak price."""
    from tbt.services.projection_odds import _attach_sg
    from tbt.services.sg_selection import slovak_only
    rows, priced = [], 0
    for card in sg_picks:
        metric, found = card.get("market"), []
        if metric in ("games", "sets") and _open(card, now):
            for event, _ in links.get(str(card.get("event_id")), ()):
                lines = [row for row in event.get(metric) or [] if row["line"] == _number(card.get("reference_projection"))]
                out, ok, _ = _attach_sg(card, _payload(f"Total {metric.title()}", lines), event["captured_at"], PROVIDER_ID)
                if ok and out["odds"] >= 1.5:
                    side = out["selection_id"].split(":")[1]
                    found.append(_quote(out, event, odds_market_id=_market_id(lines, {**out, "side": side})))
        priced += bool(found)
        best = max(found, key=lambda row: row["odds"]) if found else card
        if found and best.get("shadow_only") and slovak_only(metric):
            best.pop("shadow_only")
        rows.append(best)
    return rows, {"priced": priced}


def shadow_totals(fresh, links, alternatives):
    """Pass only a unique compact market from the already matched private offer."""
    out = dict(alternatives)
    for row in fresh:
        if row.get("odds_source") != SOURCE or row.get("market") not in ("games", "sets"):
            continue
        eid, metric = str(row.get("event_id")), row["market"]
        matches = [(event, line) for event, _ in links.get(eid, ())
                   if BOOKS.get(event.get("book")) == row.get("odds_bookmaker")
                   and event.get("event_id") == row.get("odds_provider_event_id")
                   and event.get("captured_at") == row.get("captured_at")
                   and event.get("scheduled_at") == row.get("odds_scheduled_at")
                   for line in event.get(metric) or []
                   if line.get("line") == row.get("market_line")
                   and line.get("market_id") == row.get("odds_market_id")]
        if len(matches) != 1:
            continue
        event, line = matches[0]
        if event.get("book") not in BOOKS or line.get("player") is not None or line.get("conflict"):
            continue
        proof = dict(event_id=eid, market=metric, bookmaker=BOOKS[event["book"]],
                     provider_event=event["event_id"], captured_at=event["captured_at"],
                     scheduled_at=event["scheduled_at"], quote=dict(line))
        markets = dict(out.get(eid) or {})
        markets[metric] = dict(markets.get(metric) or {}, pulse_sk=proof)
        out[eid] = markets
    return out


def price_most_aces(cards, links, now):
    """The model's player on the real three-way market; a Slovak price replaces any other one."""
    rows, priced, low = [], 0, 0
    for card in cards:
        slot, found = _slot(card), []
        if card.get("market") == "most_aces" and slot is not None and _open(card, now):
            for event, order in links.get(str(card.get("event_id")), ()):
                if event.get("most"):
                    book_slot = next(book for book, model in order.items() if model == slot)
                    found.append(_quote(card, event, odds=event["most"][str(book_slot)],
                                        odds_market_id=event["most"]["market_id"], odds_market_name=MOST_ACES_NAME,
                                        odds_contract_version=MOST_ACES_CONTRACT, price_basis=None))
        best = max(found, key=lambda row: row["odds"]) if found else None
        if best and best["odds"] < 1.5:
            low += 1  # the real price is under the owner's minimum, so BlinQ's own price would mislead
            continue
        priced += bool(best)
        rows.append(best or card)
    return rows, {"priced": priced, "below_minimum_odds": low}


def _offers(event, order, row):
    """True when this bookmaker's event has exactly the shown pick: market, player, line and side."""
    market, bet = str(row.get("market") or "").lower(), row.get("betting") or {}
    if market in ("aces", "double_faults"):
        slot, line, side = _slot(row), _number(row.get("market_line")), str(row.get("ou_side") or "").lower()
        return slot is not None and any(order[item["player"]] == slot and item["line"] == line and item.get(side)
                                        for item in event.get("lines" if market == "aces" else "double_faults") or [])
    if market == "most_aces":
        return _slot(row) is not None and bool(event.get("most"))
    if market in ("games", "sets"):
        parts = str(row.get("selection_id") or "").split(":")
        return (len(parts) == 3 and parts[0] == market
                and any(item["line"] == _number(parts[2]) and item.get(parts[1]) for item in event.get(market) or []))
    return bet.get("market") == "match_winner" and bool(event.get("winner"))


def _mark_links(events, rows):
    """{event_id: [(event, order)]}. Bookmakers move start times, so here the same two players within 12 hours are enough."""
    linked = defaultdict(list)
    for event in events:
        hits = [(row, order) for row in rows if (order := fixture_order(event, row, timedelta(hours=12))) is not None]
        if len(hits) == 1:
            linked[str(hits[0][0].get("event_id"))].append((event, hits[0][1]))
    return linked


MARKED = ("top_daily_picks", "prime_picks", "value_picks", "ace_picks", "sg_picks")


def _mark_key(row):
    bet = row.get("betting") or {}
    return (str(row.get("event_id")), str(row.get("market") or bet.get("market")), row.get("market_line"), row.get("ou_side"),
            str(row.get("selection_id") or bet.get("selection_id") or row.get("winner_id")))


def mark_books(feed, prior, offer, now):
    """`sk_books` of every shown pick: which of the three bookmakers list it, whoever set the price. Display only."""
    seen = {}
    for section in (*MARKED, "doubles_picks"):
        for row in (prior or {}).get(section) or []:
            seen.setdefault(_mark_key(row), set()).update(row.get("sk_books") or [])
    events = [event for event in offer.get("events") or [] if event.get("book") in MARKS
              and (captured := _clock(event.get("captured_at"))) and timedelta(0) <= now - captured <= timedelta(hours=24)]
    unique = {str(row.get("event_id")): row for section in MARKED for row in feed.get(section) or []}
    links, counts = _mark_links(events, list(unique.values())), dict.fromkeys(MARKS.values(), 0)
    pairs = [event for event in offer.get("doubles") or [] if event.get("book") in MARKS
             and (captured := _clock(event.get("captured_at"))) and timedelta(0) <= now - captured <= timedelta(hours=24)]
    links.update(match_doubles(pairs, feed.get("doubles_picks") or []))
    for section in (*MARKED, "doubles_picks"):
        for row in feed.get(section) or []:
            found = seen.get(_mark_key(row), set()) | {MARKS[event["book"]] for event, order in links.get(str(row.get("event_id")), ())
                                                       if _offers(event, order, row)}
            row["sk_books"] = [mark for mark in MARKS.values() if mark in found]
            for mark in row["sk_books"]:
                counts[mark] += 1
    return counts


def verified_contract(row):
    captured, start = _clock(row.get("captured_at")), _clock(row.get("odds_scheduled_at"))
    line = _number(row.get("market_line"))
    return bool(row.get("price_contract") == "player_total_ou" and row.get("odds_bookmaker") in BOOKS.values()
                and row.get("odds_provider_event_id") and row.get("odds_market_id")
                and row.get("ou_side") in ("over", "under")
                and line is not None and 0.5 <= line <= 40.5 and line % 1 == 0.5
                and captured and start and captured < start)


def quota_sample(result, now):
    """Own monthly count for the Admin card; the provider only reports its per-second limit."""
    month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    reset = (month + timedelta(days=32)).replace(day=1)
    books = result.get("books") or {}
    failed = sum(row["status"] not in ("ok", "run_cap", "page_cap") for row in books.values())
    codes = [int(row["status"][5:]) for row in books.values() if row["status"].startswith("HTTP_")]
    status = 200
    if result.get("status") == "unavailable" or (books and failed == len(books)):
        status = codes[0] if codes else 503
    return {"at": int(now.timestamp()), "status": status,
            "limit": MONTH_PLAN, "left": max(0, MONTH_PLAN - result["used_this_month"]), "reset": int(reset.timestamp()),
            "quality": [result["calls"], result.get("successful_pages", max(0, result["calls"] - failed))]}


def page_evidence(pages, coverage, enabled):
    """Private acquisition clocks. Never infer absence from a partial response."""
    if not enabled:
        return {}
    return {"page_evidence": {
        book: {"complete": coverage.get(book) == "ok" and bool(responses),
               "pages": [{"index": n, "captured_at": at.isoformat(), "rows": len(events)}
                         for n, (events, at) in enumerate(responses, 1)]}
        for book, responses in pages.items()}}


def morning_risk(used, now, pages):
    """Lower bound on remaining full scans, excluding today and retries."""
    from calendar import monthrange
    utc = now.astimezone(timezone.utc)
    remaining = monthrange(utc.year, utc.month)[1] - utc.day
    return used + remaining * pages > MONTH_PLAN


def main():
    from tennis_state import State
    import pulse_free_keys as free
    if not free.enabled() and not os.environ.get(KEY, "").strip():
        raise SystemExit(f"Secret {KEY} is not configured")
    now = datetime.now(timezone.utc)
    if free.enabled():
        result = free.collect(State("pulse-sk"), now, fetch, pause=time.sleep,
                              clock=lambda: datetime.now(timezone.utc))
        if os.getenv("RUNNER_TEMP"):
            from tbt.providers.quota_sample import _stage
            for pool, sample in free.quota_samples(result, now).items():
                _stage(pool, sample)
    else:
        asked = os.environ.get("PULSE_TENNIS_BOOK", "").strip()
        result = collect(State("pulse-sk"), now, clock=lambda: datetime.now(timezone.utc),
                         pages_cap=1 if asked in ("first", "hourly", *READ) else None,
                         books=(asked,) if asked in READ else READ)
        if result["calls"] and os.getenv("RUNNER_TEMP"):
            from tbt.providers.quota_sample import _stage
            _stage("pulse", quota_sample(result, now))
    accounts = result.get("accounts", {"default": result})
    for pool, account in accounts.items():
        # A fallback pool can cover both boards. Never mix balances across pools.
        pages = PAGES * len(READ)
        if "accounts" in result:
            pages = free.PAGES
        if morning_risk(account["used_this_month"], now, pages):
            print("::warning::Pulse: remaining balance cannot cover every future full morning without retries")
    print(json.dumps(result, ensure_ascii=False, indent=1))  # counts only
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
            out.write("### Slovenské kurzy a hranice\n```json\n" + json.dumps(result, ensure_ascii=False, indent=1) + "\n```\n")
    for book, row in (result.get("books") or {}).items():
        if row["status"] in ("missing_key", "duplicate_key", "key_refused", "HTTP_401", "HTTP_402", "HTTP_403"):
            print(f"::warning::Pulse: {BOOKS[book]} {row['status']}")
    if result["status"] == "unavailable":
        raise SystemExit("No Slovak bookmaker could be read")
    if result["status"] == "morning_reserved":
        print("::warning::Pulse: daytime read skipped, the rest of the month is kept for the mornings")
    if result["status"] == "plan_reserved" and not free.enabled():
        raise SystemExit(f"The {MONTH_PLAN} Pulse calls of this month are used, nothing was read")


if __name__ == "__main__":
    main()
