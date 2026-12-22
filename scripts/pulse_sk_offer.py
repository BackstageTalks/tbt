"""Real Slovak lines (aces, more aces, double faults, sets, games) from PulseScore: bounded collector and free reader.

The collector (own workflow) is the only code that calls the provider, with ordered credentials and
shared daily and monthly budgets. The model process reads the private result and prepares a pick on
an offered line only; nothing here invents a line, a side or a price.
"""
from collections import defaultdict
from copy import deepcopy
from zoneinfo import ZoneInfo
from datetime import date, datetime, timedelta, timezone
import calendar
import gzip
import json
import math
import os
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BOOKS = {"nike-sk": "Niké", "tipsport": "Tipsport", "fortuna-sk": "Fortuna SK", "doxxbet-sk": "DOXXbet"}
MONTH_PLAN, DAY_CAP, MORNING, PAGES = 500, 30, 12, 5
LOCAL = ZoneInfo("Europe/Bratislava")
BT_DAY = date(2026, 12, 20)
KEY_ORDER = ("PULSE", "PULSE_BT", "PULSE_K")
SOURCE, PROVIDER_ID = "pulse_sk", 5
MAX_AGE = timedelta(hours=8)  # owner 2026-12-20: a late morning offer still gets the 04:45 collection
MIN_PROBABILITY = 0.60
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
        offered = {"lines": ace_lines(event), "most": most_aces(event), "winner": match_winner(event),
                   "double_faults": total_lines(event, {"HOME_DOUBLE_FAULTS": 0, "AWAY_DOUBLE_FAULTS": 1}),
                   "games": total_lines(event, {"TOTAL_GAMES": None}), "sets": total_lines(event, {"TOTAL_SETS": None})}
        offered = {name: value for name, value in offered.items() if value}
        if offered:
            kept.append({"book": book, "event_id": str(event["eventId"]), "players": names,
                         "scheduled_at": start.isoformat(), "captured_at": captured.isoformat(), **offered})
    return kept


def daily_usage(data, local_day):
    if "daily_calls" in data:
        return int(data["daily_calls"].get(local_day.isoformat(), 0))
    # Legacy runs kept only the last UTC date. Either overlapping UTC date
    # could contain local-day calls, including a lost pre-UTC-midnight run.
    # On first migration only, bound ambiguous usage by the monthly totals.
    dates = (local_day - timedelta(days=1), local_day)
    if any(data.get("runs", {}).get(d.isoformat()) for d in dates):
        months = {d.strftime("%Y-%m") for d in dates}
        return min(DAY_CAP, sum(int(data["months"][m]) for m in months if m in data["months"]))
    return 0


def allowance(used, today, utc):
    local = utc.astimezone(LOCAL)
    # Reserve the former full scan budget per future morning. A local
    # midnight before UTC rollover must not spend tomorrow's daily reserve.
    before_scan = (local.hour, local.minute) < (4, 45)
    remaining = calendar.monthrange(utc.year, utc.month)[1] - utc.day
    if local.date() == utc.date() and before_scan:
        remaining += 1
    return min(DAY_CAP - today - (MORNING if before_scan else 0),
               MONTH_PLAN - used - MORNING * remaining,
               len(BOOKS) * PAGES + len(KEY_ORDER) - 1)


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


def collect(state, now, get=None, pause=None, keys=None, clock=None):
    if pause is None:
        pause = time.sleep
    if get is None:
        get = fetch
        keys = configured_keys(os.environ) if keys is None else keys
    utc = now.astimezone(timezone.utc)
    local_day = utc.astimezone(LOCAL).date()
    order = KEY_ORDER
    if (local_day - BT_DAY).days % 2 == 0:
        order = ("PULSE_BT", "PULSE", "PULSE_K")
    aliases = [alias for alias in order if alias in keys] if keys is not None else [None]
    if not aliases or aliases == ["PULSE_K"]:
        raise ValueError("No primary PulseScore credential configured")
    active = 0
    switches = []
    successful_pages = 0
    month, day = utc.strftime("%Y-%m"), local_day.isoformat()
    months = state.data.setdefault("months", {})
    used, today = int(months.get(month, 0)), daily_usage(state.data, local_day)
    cap = allowance(used, today, utc)
    if cap <= 0:
        if "runs" in state.data and "daily_calls" not in state.data:
            state.data["daily_calls"] = {day: today}
            del state.data["runs"]
            state.save()
        return {"status": "plan_reserved", "used_this_month": used, "calls": 0}
    months[month] = used + cap
    state.data["daily_calls"] = {day: today + cap}
    state.data.pop("runs", None)
    state.save()  # A crash leaves both reservations charged.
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
            if calls >= cap:
                status = "run_cap"
                break
            payload = None
            while calls < cap:
                if clock is not None:
                    current = clock()
                    if current.astimezone(LOCAL).date() != local_day or current.astimezone(timezone.utc).month != utc.month:
                        status = "period_changed"
                        break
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
        report[book] = {"status": status, "events": len(events), "events_with_aces": sum("lines" in row for row in rows),
                        "lines": sum(len(row.get("lines") or []) for row in rows)}
    months[month] = used + calls
    state.data["daily_calls"][day] = today + calls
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
    options = [dict(line, event=event) for event, order in linked for line in event.get("lines") or []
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
        out, ok, _ = _attach_ace(card, _payload(f"{name} Total Double Faults", lines), event["captured_at"], PROVIDER_ID)
        if ok and out["odds"] >= 1.5:
            market = _market_id(lines, {**out, "side": out["ou_side"]})
            found.append(_quote(out, event, odds_market_id=market))
    return (max(found, key=lambda row: row["odds"]) if found else None), offered


def apply_offer(ace_picks, links, predictions, select, now):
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
        rule = price_double_faults if card.get("market") == "double_faults" else price_card
        out, offered = rule(card, links[str(card.get("event_id"))], now)
        if out:
            priced.append(out)
        elif offered:
            stats["line_not_qualified"] += 1
    stats["priced"] = len(priced)
    taken = {(card["market"], str(card["event_id"])) for card in priced}
    return priced + [row for row in ace_picks
                     if (row.get("market"), str(row.get("event_id"))) not in taken], stats


def attach_winners(predictions, offer, day, now):
    """Slovak winner price for today's matches no other provider priced: best book for the model's pick, its own pair."""
    from tbt.services.market_selection import (_belongs_to_public_offer_day, attach_match_winner_market,
                                               extract_match_winner_odds)
    links, rows, attached = match_events(offer, predictions), [], 0
    for row in predictions:
        slots = [i for i, side in enumerate(("player1", "player2"))
                 if str((row.get(side) or {}).get("id") or "") == str(row.get("winner_id") or "-")]
        found = []
        if (not (row.get("betting") or {}).get("odds") and len(slots) == 1 and _open(row, now)
                and day and _belongs_to_public_offer_day(row, day)):
            for event, order in links.get(str(row.get("event_id")), ()):
                if event.get("winner"):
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
    """The model's player on the real three-way market instead of BlinQ's own price."""
    rows, priced, low = [], 0, 0
    for card in cards:
        slot, found = _slot(card), []
        if card.get("market") == "most_aces" and card.get("odds") is None and slot is not None and _open(card, now):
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


def main():
    from tennis_state import State
    keys = configured_keys(os.environ)
    if not keys:
        raise SystemExit("No PulseScore secret is configured")
    now = datetime.now(timezone.utc)
    result = collect(State("pulse-sk"), now, keys=keys, clock=lambda: datetime.now(timezone.utc))
    if result["calls"] and os.getenv("RUNNER_TEMP"):
        from tbt.providers.quota_sample import _stage
        _stage("pulse", quota_sample(result, now))
    print(json.dumps(result, ensure_ascii=False, indent=1))  # counts only
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
            out.write("### Slovenské kurzy a hranice\n```json\n" + json.dumps(result, ensure_ascii=False, indent=1) + "\n```\n")
    if result["status"] == "unavailable":
        raise SystemExit("No Slovak bookmaker could be read")


if __name__ == "__main__":
    main()
