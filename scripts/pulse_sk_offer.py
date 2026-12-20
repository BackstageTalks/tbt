"""Real Slovak player-aces lines from PulseScore: bounded collector and free reader.

The collector (own workflow) is the only code that calls the provider, with ordered credentials and
an unchanged shared collection ceiling. The model process reads the private result and prepares a pick on
an offered line only; nothing here invents a line, a side or a price.
"""
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import calendar
import gzip
import json
import math
import os
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BOOKS = {"nike-sk": "Niké", "tipsport": "Tipsport", "fortuna-sk": "Fortuna SK", "doxxbet-sk": "DOXXbet"}
MONTH_PLAN, RUN_CAP, PAGES = 480, 12, 5  # unchanged local collection ceiling
KEY_ORDER = ("PULSE", "PULSE_BT", "PULSE_K")
SOURCE, PROVIDER_ID = "pulse_sk", 5
MAX_AGE = timedelta(hours=3)
MIN_PROBABILITY = 0.60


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
                      for market in event.get("markets") or []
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
    """[{player, line, over, under, market_id}] of active full-match player totals."""
    found = {}
    for market in event.get("markets") or []:
        slot = {"HOME_ACES": 0, "AWAY_ACES": 1}.get(market.get("canonicalMarket"))
        if (slot is None or market.get("period") != "FULL_TIME" or market.get("isActive") is not True
                or market.get("suspended") is True or not market.get("marketId")):
            continue
        for choice in market.get("selections") or []:
            side = {"OVER": "over", "UNDER": "under"}.get(choice.get("canonicalOutcome"))
            line, odds = _number(choice.get("line")), _number(choice.get("odds"))
            if (side is None or line is None or line % 1 != 0.5 or not 0.5 <= line <= 40.5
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
    """Only upcoming singles with a usable aces line."""
    kept = []
    for event in events:
        start, updated = _clock(event.get("startTime")), _clock(event.get("updatedAt"))
        names = [str(event.get(side) or "").strip() for side in ("home", "away")]
        if (not start or start <= captured or not updated or captured - updated > timedelta(hours=1)
                or event.get("live") is True or not event.get("eventId") or not all(names)
                or any("/" in name for name in names)):
            continue
        lines = ace_lines(event)
        if lines:
            kept.append({"book": book, "event_id": str(event["eventId"]), "players": names,
                         "scheduled_at": start.isoformat(), "captured_at": captured.isoformat(), "lines": lines})
    return kept


def may_run(used, runs_today, now):
    """One run a day is always reserved; another only if the month can afford it."""
    if used + RUN_CAP > MONTH_PLAN:
        return False
    days_after = calendar.monthrange(now.year, now.month)[1] - now.day
    return runs_today == 0 or used + RUN_CAP * (1 + days_after) <= MONTH_PLAN


def fetch(book, page, key):
    request = Request(f"https://api.pulsescore.net/api/{book}/tennis/events?limit=30&page={page}",
                      headers={"X-Secret": key, "Accept-Encoding": "gzip",
                               "User-Agent": "BlinQ/1.0", "Accept": "application/json"})
    with urlopen(request, timeout=40) as response:
        raw = response.read()
    return json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)


def configured_keys(env):
    keys = {}
    for alias in KEY_ORDER:
        value = env.get(alias, "").strip()
        if value and value not in keys.values():
            keys[alias] = value
    return keys


def can_switch(error):
    if not isinstance(error, HTTPError):
        return isinstance(error, (URLError, TimeoutError, ConnectionError))
    if error.code == 429:
        if error.headers and error.headers.get("Retry-After"):
            return False
        # The provider also uses 429 for short rate limits. Only an explicit
        # monthly quota message identifies an exhausted individual account.
        try:
            body = error.read(2048).decode("utf-8", errors="replace").casefold() if error.fp else ""
        except (OSError, ValueError):
            return False
        finally:
            error.close()
        return any(marker in body for marker in ("monthly quota exceeded", "monthly quota exhausted"))
    return error.code in (401, 403, 500, 502, 503, 504)


def collect(state, now, get=None, pause=time.sleep, keys=None):
    if get is None:
        get = fetch
        keys = configured_keys(os.environ) if keys is None else keys
    aliases = list(keys) if keys is not None else [None]
    if not aliases:
        raise ValueError("No PulseScore credential configured")
    active = 0
    switches = []
    successful_pages = 0
    month, day = now.strftime("%Y-%m"), now.strftime("%Y-%m-%d")
    months, days = state.data.setdefault("months", {}), state.data.get("runs", {})
    used, runs = int(months.get(month, 0)), int(days.get(day, 0))
    if not may_run(used, runs, now):
        return {"status": "plan_reserved", "used_this_month": used, "calls": 0}
    months[month], state.data["runs"] = used + RUN_CAP, {day: runs + 1}
    state.save()  # the whole cap is booked before the first call
    calls, offer, report = 0, [], {}
    markets = {name: [] for name in SECTIONS}
    refreshed = set()
    rate_limited = False
    for book in BOOKS:
        if rate_limited:
            report[book] = {"status": "skipped_rate_limit", "events": 0, "events_with_aces": 0, "lines": 0}
            continue
        events, status = [], "ok"
        for page in range(1, PAGES + 1):
            if calls >= RUN_CAP:
                status = "run_cap"
                break
            payload = None
            while calls < RUN_CAP:
                calls += 1
                alias = aliases[active]
                try:
                    candidate = get(book, page) if alias is None else get(book, page, keys[alias])
                    page_events = candidate["events"]
                    if not isinstance(page_events, list) or not all(isinstance(row, dict) for row in page_events):
                        raise ValueError("Invalid PulseScore events page")
                    events += page_events
                    successful_pages += 1
                    refreshed.add(book)
                    payload = candidate
                    pause(1.3)
                    break
                except (URLError, OSError, ValueError, KeyError, TypeError) as error:
                    status = f"HTTP_{error.code}" if isinstance(error, HTTPError) else type(error).__name__
                    switchable = can_switch(error)
                    if not switchable or active + 1 == len(aliases):
                        rate_limited = status == "HTTP_429"
                        if isinstance(error, HTTPError):
                            error.close()
                        break
                    if isinstance(error, HTTPError):
                        error.close()
                    active += 1
                    switches.append({"from": alias, "to": aliases[active], "reason": status})
                    status = "ok"
                    pause(1.3)
            if payload is None:
                if status == "ok":
                    status = "run_cap"
                break
            if not payload.get("hasNextPage"):
                break
        else:
            status = "page_cap"
        rows = compact(book, events, now)
        offer += rows
        for name, matches in sections(book, events, now).items():
            markets[name] += matches
        report[book] = {"status": status, "events": len(events), "events_with_aces": len(rows),
                        "lines": sum(len(row["lines"]) for row in rows)}
    months[month] = used + calls
    coverage = {book: row["status"] for book, row in report.items()}
    if successful_pages:
        # A partial scan must not refresh (or claim to have read) unseen bookmakers.
        # Keep still-eligible lines from unseen books under their original row timestamps.
        retained = [row for row in load_offer(state, now) if row.get("book") in BOOKS
                    and row["book"] not in refreshed]
        state.data["offer"] = {"captured_at": now.isoformat(), "events": offer + retained,
                               "coverage": coverage}
    state.save()
    result = {"status": "partial" if any(status != "ok" for status in coverage.values()) else "ok",
              "calls": calls, "successful_pages": successful_pages, "used_this_month": used + calls, "books": report,
              "matches_by_section": {name: len(matches) for name, matches in markets.items()},
              "key_switches": switches}
    if not successful_pages:
        result["status"] = "unavailable"
        return result
    try:
        state.archive(f"pages/{now:%Y-%m-%d-%H%M%S}-pulse-sk",
                      {"schema": 1, "captured_at": now.isoformat(),
                       "coverage": coverage,
                       "price": ["market", "period", "outcome", "line", "name", "odds"], "sections": markets})
    except Exception as error:  # The aces offer for the model is already saved.
        result["archive"] = type(error).__name__
    return result


def load_offer(state, now):
    """Fresh upcoming events, or [] when the collector has nothing current."""
    offer = state.data.get("offer") or {}
    captured = _clock(offer.get("captured_at"))
    if not captured or not timedelta(0) <= now - captured <= MAX_AGE:
        return []
    return [event for event in offer.get("events") or []
            if (event_captured := _clock(event.get("captured_at"))) is not None
            and timedelta(0) <= now - event_captured <= MAX_AGE
            and (_clock(event.get("scheduled_at")) or now) > now]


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


def price_card(card, linked, now):
    """Owner rule: a real line at least 1.5 aces from the projection, best Slovak price on that side."""
    from tbt.services.projection_odds import _player_ou_probability, choose_cushion_ace_line
    start, mean = _clock(card.get("scheduled_at")), _number(card.get("projection"))
    slots = [i for i, side in enumerate(("player1", "player2"))
             if str((card.get(side) or {}).get("id") or "") == str(card.get("selection_id") or "-")]
    if (card.get("market") != "aces" or card.get("issued_at") or card.get("publication_status") == "published"
            or start is None or start <= now or mean is None or len(slots) != 1):
        return None, False
    options = [dict(line, event=event) for event, order in linked for line in event["lines"]
               if order[line["player"]] == slots[0]]
    picked = choose_cushion_ace_line(mean, options)
    if picked is None:
        return None, bool(options)
    side, option, odds = picked
    line, event = option["line"], option["event"]
    over = _player_ou_probability(mean, "aces", line)
    probability = over if side == "over" else 1 - over
    if probability < MIN_PROBABILITY:
        return None, True
    name = card[("player1", "player2")[slots[0]]]["name"]
    label = f"{name} {side.title()} {line:.1f} Aces"
    out = deepcopy(card)
    out.update({
        "selection": label, "pick": label, "market_type": "Player Aces Over/Under",
        "projection_label": "Hráč · Aces O/U", "price_contract": "player_total_ou", "ou_side": side,
        "market_line": line, "ace_cushion": round(abs(mean - line), 2), "selection_rule": "blinq_cushion_v1",
        "model_probability": round(probability, 4), "expected_value": round(probability * odds - 1, 4),
        "odds": round(odds, 3), "price_status": "priced_projection", "provider_id": PROVIDER_ID,
        "captured_at": event["captured_at"], "odds_source": SOURCE, "odds_bookmaker": BOOKS[event["book"]],
        "odds_provider_event_id": event["event_id"], "odds_market_id": option["market_id"],
        "odds_market_name": "Player aces", "odds_scheduled_at": event["scheduled_at"],
        "odds_contract_version": "ace_df_real_api_v1",
    })
    return out, True


def apply_offer(ace_picks, offer, predictions, select, now):
    """Cards on real Slovak lines first, then the untouched rest without the same match.

    `select(rows)` is the normal model selection, run only for matches the offer prices.
    """
    stats = {"offer_events": len(offer), "matched_events": 0, "priced": 0, "line_not_qualified": 0}
    links = match_events(offer, predictions) if offer else {}
    stats["matched_events"] = len(links)
    if not links:
        return list(ace_picks), stats
    priced = []
    for card in select([row for row in predictions if str(row.get("event_id")) in links]):
        out, offered = price_card(card, links[str(card.get("event_id"))], now)
        if out:
            priced.append(out)
        elif offered:
            stats["line_not_qualified"] += 1
    stats["priced"] = len(priced)
    taken = {str(card["event_id"]) for card in priced}
    return priced + [row for row in ace_picks
                     if row.get("market") != "aces" or str(row.get("event_id")) not in taken], stats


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
    failed = sum(row["status"] not in ("ok", "run_cap") for row in books.values())
    codes = [int(row["status"][5:]) for row in books.values() if row["status"].startswith("HTTP_")]
    status = 200
    if result.get("status") == "unavailable" or (books and failed == len(books)):
        status = codes[0] if codes else 503
    return {"at": int(now.timestamp()), "status": status,
            "limit": 500, "left": max(0, 500 - result["used_this_month"]), "reset": int(reset.timestamp()),
            "quality": [result["calls"], result.get("successful_pages", max(0, result["calls"] - failed))]}


def main():
    from tennis_state import State
    keys = configured_keys(os.environ)
    if not keys:
        raise SystemExit("No PulseScore secret is configured")
    now = datetime.now(timezone.utc)
    result = collect(State("pulse-sk"), now, keys=keys)
    if result["calls"] and os.getenv("RUNNER_TEMP"):
        from tbt.providers.quota_sample import _stage
        _stage("pulse", quota_sample(result, now))
    print(json.dumps(result, ensure_ascii=False, indent=1))  # counts only
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
            out.write("### Slovenské hranice na esá\n```json\n" + json.dumps(result, ensure_ascii=False, indent=1) + "\n```\n")
    if result["status"] == "unavailable" or (
        result["status"] == "ok" and all(row["status"] != "ok" for row in result["books"].values())
    ):
        raise SystemExit("No Slovak bookmaker could be read")


if __name__ == "__main__":
    main()
