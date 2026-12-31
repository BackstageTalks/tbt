"""Independent, private prematch odds observations; never mutate canonical CDB."""
from __future__ import annotations

import base64
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from fractions import Fraction
import gzip
import hashlib
import itertools
import json
import math
import os
import re
import time
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.parse import urlencode

from propline_evening_odds import (
    API, DFS, TZ, _events, _fetch_url, _price, _stamp,
)

# Contract: docs/TENNISAPI_PROVIDER_CONTRACT_2026-08-24.md, 2026-10-14
# clarification and later observed market 13. A missing/suspended/failed
# RapidAPI response is NOT evidence that a market is unavailable there.
RAPID_MARKETS = {"1": "h2h", "11": "first_set_winner", "12": "total_games",
                 "13": "tie_break_in_match"}
CATEGORIES = (3, 6, 72, 785, 213, 871, -100)
# Explicit unsupported market families in the provider contract.
# Never add generic totals or h2h here. No speculative markets.
PROP_MARKETS = frozenset(("player_aces", "total_aces", "total_sets",
                          "player_double_faults", "spreads"))
MAX_RAPID_CALLS = 40  # <= 1,960 per any rolling 24h, <= 2,000 cap
MAX_PROP_CALLS = 1    # boards per hour; failover may try up to 7 accounts for it
# 12-28 Dec 2026: 9,310 single-match requests stored one new winner pair and no other market.
SUPPLEMENT_DETAILS = False
MISSING_PROBES = 2    # details for events absent from the bulk board (see detail_order)
PUT_ATTEMPTS = 6
# One create-only PUT and its independent GET per attempt, plus usage
# metadata, shard upload/readback and a spare request. Not a reservation.
READBACK_DELAYS = (0, 1, 2, 4)
CREATE_COST = 2 * PUT_ATTEMPTS + len(READBACK_DELAYS) - 1
ARCHIVE_HEADROOM = CREATE_COST + 4
DATA_REPOSITORY = "BackstageTalks/tbt-data"


def current_time():
    return datetime.now(timezone.utc)


def slot_start(now):
    return now.astimezone(timezone.utc).replace(
        minute=30 * (now.minute // 30), second=0, microsecond=0)


def allowed(now):
    local = now.astimezone(TZ)
    minute = local.hour * 60 + local.minute
    # Keep the existing 05:30-06:15 Bratislava protection with a timeout margin.
    return minute < 329 or minute >= 376


def slot_open(slot, now):
    return (allowed(now) and allowed(now + timedelta(seconds=30))
            and slot_start(now) == slot
            and slot_start(now + timedelta(seconds=30)) == slot)


def prop_slot(slot, now):
    local = now.astimezone(TZ)
    # Once per UTC hour, no overlap with the 23:00 closeout; stop by 22:00.
    return (slot.minute == 0 and slot_open(slot, now)
            and 7 <= local.hour < 22)


def native_id(value):
    value = str(value or "")
    return value if value.isascii() and value.isdecimal() and int(value) > 0 else None


def rapid_identity(raw):
    if not isinstance(raw, dict):
        return None
    event = raw.get("event", raw)
    if not isinstance(event, dict):
        return None
    eid = native_id(event.get("id"))
    status = event.get("status")
    if (not eid or not isinstance(status, dict)
            or status.get("type") != "notstarted"
            or event.get("actual_started_at") or event.get("actualStartTimestamp")):
        return None
    ts = event.get("startTimestamp")
    if type(ts) is not int or ts <= 0:
        return None
    try:
        start = datetime.fromtimestamp(ts, timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None
    h, a = event.get("homeTeam"), event.get("awayTeam")
    if not isinstance(h, dict) or not isinstance(a, dict):
        return None
    hid, aid = native_id(h.get("id")), native_id(a.get("id"))
    home, away = str(h.get("name") or "").strip(), str(a.get("name") or "").strip()
    if not hid or not aid or hid == aid or not home or not away:
        return None
    return (eid, start, hid, aid, home, away)


def tier_label(category, event):
    """Aggregate label only: ITF prize tier from the event name, else category."""
    tournament = event.get("tournament")
    name = str(tournament.get("name") or "") if isinstance(tournament, dict) else ""
    match = re.search(r"\b([MW])(15|25|35|50|75|100)\b", name)
    return match[0] if match else "category_" + str(category)


def window_hours(slot):
    """The far board every six hours, otherwise the dates of the coming matches."""
    return 48 if slot.minute == 0 and slot.hour % 6 == 0 else 12


def days_in_window(slot, hours=48):
    # Cover all dates touched in both UTC and the operating timezone.
    days = set()
    for zone in (timezone.utc, TZ):
        start = slot.astimezone(zone).date()
        end = (slot + timedelta(hours=hours)).astimezone(zone).date()
        while start <= end:
            days.add(start)
            start += timedelta(days=1)
    return sorted(days)


def available(node):
    return (isinstance(node, dict)
            and node.get("suspended", False) is False
            and node.get("isLive", False) is False)


def fractional(value):
    # Native fractionalValue is not decimal odds or an opening quote.
    if not isinstance(value, str) or "/" not in value:
        return None
    try:
        odds = 1 + float(Fraction(value))
    except (ValueError, ZeroDivisionError, OverflowError):
        return None
    return round(odds, 6) if math.isfinite(odds) and 1 < odds <= 1000 else None


def total_line(value):
    if isinstance(value, bool):
        return None
    try:
        line = float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError, OverflowError):
        return None
    return line if math.isfinite(line) and line > 0 else None


def prop_families_seen(market):
    """Positive capability evidence overrides the static unsupported allowlist."""
    name = str(market.get("marketName") or "").casefold().replace("_", " ")
    result = set()
    if "ace" in name:
        result.update(("player_aces", "total_aces"))
    if "double fault" in name:
        result.add("player_double_faults")
    if "total sets" in name or "number of sets" in name or "sets over/under" in name:
        result.add("total_sets")
    if "handicap" in name or "spread" in name:
        result.add("spreads")
    return result


def rapid_rows(market, identity, captured, route):
    eid, start, hid, aid, home, away = identity
    if not available(market) or not captured < start <= captured + timedelta(hours=48):
        return []
    key = RAPID_MARKETS.get(str(market.get("marketId")))
    choices = market.get("choices")
    if not key or not isinstance(choices, list):
        return []
    groups = defaultdict(list)
    for choice in choices:
        if not available(choice):
            continue
        name = str(choice.get("name") or "").strip()
        price = fractional(choice.get("fractionalValue"))
        if price is None:
            continue
        line = None
        if key == "total_games":
            line = total_line(choice.get("choiceGroup"))
            if line is None or name.casefold() not in ("over", "under"):
                continue
            selection = name.casefold()
        elif key == "tie_break_in_match":
            selection = name.casefold()
            if selection not in ("yes", "no"):
                continue
        else:
            if name not in ("1", "2") or any(
                str(choice.get(field) or "").strip() in ("1", "2")
                and str(choice[field]).strip() != name
                for field in ("choiceName", "choiceCode", "outcomeCode")
            ):
                continue
            selection = name
        groups[line].append((selection, price, choice))
    expected = ({"over", "under"} if key == "total_games" else
                {"yes", "no"} if key == "tie_break_in_match" else {"1", "2"})
    rows = []
    for line, items in groups.items():
        # Never construct a pair across containers or duplicate sides.
        if len(items) != 2 or {item[0] for item in items} != expected:
            continue
        for side, price, choice in items:
            rows.append(dict(
                provider="rapidapi", provider_id=1, event_id=eid,
                match_id="rapidapi:" + eid, scheduled_at=start.isoformat(),
                home=home, away=away, home_id=hid, away_id=aid,
                market=key, native_market_id=str(market["marketId"]),
                native_market_name=market.get("marketName"),
                native_market_source_id=market.get("sourceId") or market.get("fid"),
                selection_id=hid if side == "1" else aid if side == "2" else None,
                selection=home if side == "1" else away if side == "2" else side,
                subject=None, line=line, source="rapidapi:provider1",
                bookmaker=None, odds=price, captured_at=captured.isoformat(),
                source_updated_at=None, route=route,
                native_selection=side, native_selection_id=choice.get("sourceId"),
            ))
    return rows


def detail_order(identities, winners, slot, probes=MISSING_PROBES):
    """Covered events first (rotating), after a few probes of missing ones.

    On 13-15 Dec 2026 about 1,300 details for events absent from the bulk board
    recovered one winner pair: the provider simply had no market yet. Covered
    events are where first-set, total-games and tie-break prices exist.
    """
    def rotated(group, step):
        ids = sorted(group, key=int)
        offset = int(slot.timestamp() // 1800) * max(1, step) % len(ids) if ids else 0
        return ids[offset:] + ids[:offset]

    missing = rotated(set(identities) - winners, probes)
    yield from missing[:probes]
    yield from rotated(winners, MAX_RAPID_CALLS // 3)
    yield from missing[probes:]


def resolve_schedule(records, slot, diagnostics):
    identities = {}
    reasons = defaultdict(set)
    candidates = defaultdict(set)
    for event in records:
        eid = native_id(event.get("id"))
        if not eid:
            diagnostics["invalid_event_id_rows"] += 1
            continue
        status = event.get("status")
        if not isinstance(status, dict) or not status.get("type"):
            reasons["incomplete"].add(eid)
        elif (status["type"] != "notstarted" or event.get("actual_started_at")
              or event.get("actualStartTimestamp")):
            reasons["non_prematch"].add(eid)
        else:
            identity = rapid_identity(event)
            if identity:
                candidates[eid].add(identity)
            else:
                reasons["incomplete"].add(eid)
    conflicts = set()
    for eid, variants in candidates.items():
        if len({item[2:4] for item in variants}) > 1:
            reasons["side_conflicts"].add(eid)
            conflicts.add(eid)
        if len({item[1] for item in variants}) > 1:
            reasons["start_conflicts"].add(eid)
            conflicts.add(eid)
        if eid in conflicts:
            continue
        if len(variants) > 1:
            reasons["name_only"].add(eid)
        if eid in reasons["incomplete"] or eid in reasons["non_prematch"]:
            continue
        identity = min(variants)
        if slot < identity[1] <= slot + timedelta(hours=48):
            identities[eid] = identity
    diagnostics.update({key: len(ids) for key, ids in reasons.items()})
    diagnostics["identity_conflicts"] = len(conflicts)
    diagnostics["scheduled_events"] = len(identities)
    return identities


def detail_request(request, client, eid, diagnostics, can_retry):
    """Retry one transient failure using an existing detail allocation."""
    for attempt in range(2):
        try:
            return request(client.event_odds, eid, 1)
        except Exception as exc:
            if type(exc).__name__ != "ProviderError":
                raise
            match = re.match(r"RapidAPI HTTP (\d{3}) for ", str(exc))
            status = int(match[1]) if match else None
            if status in (404, 410):
                diagnostics["detail_not_found"] += 1
                return None, None
            transient = status in (500, 502, 503, 504) or str(exc).startswith("RapidAPI request failed:")
            if not transient or attempt or not can_retry():
                diagnostics["detail_failure_" + (str(status) if status else "transport")] += 1
                raise
            diagnostics["detail_retries"] += 1
            time.sleep(1)
            if not can_retry():
                raise


def schedule_request(request, client, category, day, diagnostics):
    """One retry: a single transient failure must not discard the whole capture."""
    for attempt in range(2):
        try:
            return request(client.category_events, category, day)
        except Exception as exc:
            text = str(exc)
            if (attempt or type(exc).__name__ != "ProviderError"
                    or not (re.match(r"RapidAPI HTTP (500|502|503|504) for ", text)
                            or text.startswith("RapidAPI request failed:"))):
                raise
            diagnostics["schedule_retries"] += 1
            time.sleep(1)


def budget_reason(exc):
    message = str(exc).lower()
    if "http 429" in message:
        return "provider_http_429"
    if "http 402" in message:
        return "provider_http_402"
    if "header" in message:
        return "unknown_provider_quota"
    if "reserve" in message:
        return "planned_reserve"
    return "budget_stop_unknown"


def collect_rapid(slot, client, clock=current_time, *, offer=(), pending=None):
    """Use only the existing guarded client; bulk winners before bounded details."""
    rows, records, blocked_prop = [], [], set()
    tiers = {}
    diagnostics = Counter()
    client.request_limit = MAX_RAPID_CALLS
    client.retry_attempts = 1
    error = None

    def request(method, *args):
        if client.request_count >= MAX_RAPID_CALLS or not slot_open(slot, clock()):
            raise RuntimeError("slot_or_budget_closed")
        payload = method(*args)
        if not slot_open(slot, clock()):
            raise RuntimeError("slot_or_budget_closed")
        return payload, clock()

    try:
        days = days_in_window(slot, window_hours(slot))
        # Native schedule is required: bulk odds alone contain no reliable
        # start time/players. Enumerate the documented stable categories.
        for day in days:
            for category in CATEGORIES:
                events, observed = schedule_request(request, client, category, day, diagnostics)
                for raw in events:
                    if not isinstance(raw, dict):
                        continue
                    event = raw.get("event", raw)
                    if not isinstance(event, dict):
                        continue
                    records.append(event)
                    eid = native_id(event.get("id"))
                    if eid:
                        tiers[eid] = tier_label(category, event)
        identities = resolve_schedule(records, slot, diagnostics)
        bulk_seen = set()
        bulk_down = set()
        winners = set()
        for day in days:
            payload, captured = request(client.events_with_odds_for_status_day, day)
            if not isinstance(payload, dict) or not available(payload):
                bulk_down.add(day.isoformat())
                diagnostics["bulk_unavailable"] += 1
                continue
            board = payload.get("odds")
            if not isinstance(board, dict):
                bulk_down.add(day.isoformat())
                diagnostics["bulk_unavailable"] += 1
                continue
            for eid, market in board.items():
                eid = str(eid)
                if eid not in identities or eid in winners or not isinstance(market, dict):
                    continue
                blocked_prop.update(prop_families_seen(market))
                if str(market.get("marketId")) != "1":
                    continue
                bulk_seen.add(eid)
                found = rapid_rows(market, identities[eid], captured, "daily_bulk")
                if found:
                    rows.extend(found)
                    winners.add(eid)
        coverage = {}
        for eid, identity in identities.items():
            hours = (identity[1] - slot).total_seconds() / 3600
            band = "0_6h" if hours <= 6 else "6_24h" if hours <= 24 else "24_48h"
            diagnostics["scheduled_" + band] += 1
            diagnostics["bulk_pairs_" + band] += int(eid in winners)
            tier = coverage.setdefault(tiers.get(eid, "other"), [0, 0])
            tier[0] += 1
            tier[1] += int(eid in winners)
        diagnostics["coverage_by_tier"] = coverage  # [scheduled, with winner pair]
        diagnostics["bulk_winner_events"] = len(winners)
        diagnostics["bulk_unavailable_dates"] = sorted(bulk_down)
        diagnostics["bulk_unusable_pair"] = len(bulk_seen - winners)
        diagnostics["bulk_no_h2h"] = len(set(identities) - bulk_seen)
        room = max(0, MAX_RAPID_CALLS - client.request_count)
        detail_limit = min(MAX_RAPID_CALLS, client.request_count + len(identities))
        requested = set()
        recovered = set()
        diagnostics["coverage_denominator"] = len(identities)
        diagnostics["bulk_winner_events"] = len(winners)
        order = detail_order(identities, winners, slot) if SUPPLEMENT_DETAILS else iter(())
        if pending is not None and offer:
            from timed_odds import targets
            capacity = min(room, len(identities))
            pending.extend(targets(offer, identities, slot, clock())[:capacity])
            detail_limit -= len(pending)
            order = itertools.islice(order, capacity - len(pending))
            diagnostics["timed_reserved"] = len(pending)
        for eid in order:
            if client.request_count >= detail_limit or not slot_open(slot, clock()):
                break
            if identities[eid][1] <= clock():
                continue
            purpose = "supplement" if eid in winners else "coverage"
            diagnostics[purpose + "_detail_selected"] += 1
            payload, captured = detail_request(
                request, client, eid, diagnostics,
                lambda: client.request_count < detail_limit and clock() < identities[eid][1]
                and slot_open(slot, clock()) and len(identities) > len(requested) + 1,
            )
            requested.add(eid)
            diagnostics["detail_events"] += 1
            if not isinstance(payload, dict) or not available(payload) or not isinstance(payload.get("markets"), list):
                if not payload:
                    diagnostics["detail_empty_response"] += 1
                elif not isinstance(payload, dict):
                    diagnostics["detail_unexpected_shape"] += 1
                elif not available(payload):
                    diagnostics["detail_suspended_or_live"] += 1
                elif payload.get("error") or payload.get("success") is False:
                    diagnostics["detail_provider_error_body"] += 1
                else:
                    diagnostics["detail_missing_markets"] += 1
                diagnostics["detail_unavailable"] += 1
                continue
            if native_id(payload.get("eventId")) != eid:
                diagnostics["detail_identity_mismatch"] += 1
                continue
            if not any(isinstance(m, dict) and str(m.get("marketId")) == "1"
                       for m in payload["markets"]):
                diagnostics["detail_no_winner_market"] += 1
            for market in payload["markets"]:
                if not isinstance(market, dict):
                    continue
                blocked_prop.update(prop_families_seen(market))
                if str(market.get("marketId")) == "1" and eid in winners:
                    continue
                found = rapid_rows(market, identities[eid], captured, "event_detail")
                if not found and str(market.get("marketId")) == "1":
                    diagnostics["detail_invalid_winner_market"] += 1
                if found and found[0]["market"] == "h2h":
                    recovered.add(eid)
                rows.extend(found)
        diagnostics["missing_pair_detail_unrequested"] = len(set(identities) - winners - requested)
        diagnostics["detail_new_winners"] = len(recovered)
        diagnostics["winner_events"] = len(winners | recovered)
        diagnostics["coverage_target_met"] = bool(identities) and 5 * len(winners | recovered) >= 4 * len(identities)
    except Exception as exc:
        # Keep already received observations, but fail closed on further work.
        # Log only the exception type, never URLs, credentials or provider data.
        error = type(exc).__name__
        if error == "RequestBudgetExceeded" or re.search(r"HTTP (402|429)\b", str(exc)):
            diagnostics["stop_reason"] = budget_reason(exc)

    return dict(rows=rows, requests=client.request_count, error=error,
                diagnostics=dict(diagnostics), blocked_prop=sorted(blocked_prop))


def prop_identity(event):
    if not isinstance(event, dict):
        return None
    eid = native_id(event.get("id"))
    start = _stamp(event.get("commence_time") or event.get("start_time"))
    home, away = str(event.get("home_team") or "").strip(), str(event.get("away_team") or "").strip()
    if not eid or not start or not home or not away or home.casefold() == away.casefold():
        return None
    return (eid, start, home, away)


def prop_rows(event, captured, markets):
    identity = prop_identity(event)
    if identity is None or not available(event):
        return []
    eid, start, home, away = identity
    if not captured < start <= captured + timedelta(hours=24):
        return []
    rows = []
    for book in event.get("bookmakers") or []:
        if not isinstance(book, dict):
            continue
        source = str(book.get("key") or book.get("title") or "").strip()
        if not source or source.casefold() in DFS:
            continue
        for market in book.get("markets") or []:
            if not available(market) or market.get("key") not in markets:
                continue
            for outcome in market.get("outcomes") or []:
                if not available(outcome):
                    continue
                price = _price(outcome.get("price"))
                if price is None or not outcome.get("name"):
                    continue
                rows.append(dict(
                    provider="propline", provider_id=None, event_id=eid,
                    match_id="propline:" + eid, scheduled_at=start.isoformat(),
                    home=home, away=away, market=market["key"],
                    selection=outcome["name"], subject=outcome.get("description"),
                    line=outcome.get("point"), source="propline:" + source,
                    bookmaker=source, odds=price, captured_at=captured.isoformat(),
                    source_updated_at=market.get("last_update") or book.get("last_update"),
                ))
    return rows


# Owner 2026-12-15: RapidAPI prices only ~60 % of scheduled matches with a
# complete H2H pair (lower tiers absent even in detail calls). PropLine H2H is
# captured as a separately-tagged secondary source (provider="propline"); it
# never overwrites or relabels a RapidAPI row.
SECONDARY_MARKETS = frozenset(("h2h",))


ACCOUNT_STOPS = re.compile(
    r"prop_line_(http_(401|403|429)|daily_reserve_reached)")


def hourly_supplemental_keys(env, now):
    """Same hourly starting account for both board collectors. Never includes PROPL."""
    api = str(Path(__file__).resolve().parents[1] / "api")
    if api not in sys.path:
        sys.path.insert(0, api)
    from tbt.services.propline_live import supplemental_keys
    pool = supplemental_keys(env)
    turn = int(now.timestamp() // 3600) % len(pool) if pool else 0
    return pool[turn:] + pool[:turn]


def pooled_fetch(env=None, fetch=_fetch_url, clock=current_time):
    """Spread hourly boards over the supplemental accounts; PROPL only as last resort."""
    env = os.environ if env is None else env

    def call(url):
        pool = hourly_supplemental_keys(env, clock()) + [("", (env.get("PROPL") or "").strip())]
        from tbt.providers.quota_sample import observe
        stop = RuntimeError("existing_prop_line_secret_unavailable")
        for suffix, key in pool:
            if not key:
                continue
            call.attempts += 1
            try:
                return fetch(url, key=key, observe=lambda r, s=suffix: observe("prop" + s, r))
            except RuntimeError as exc:
                if not ACCOUNT_STOPS.fullmatch(str(exc)):
                    raise
                stop = exc
        raise stop
    call.attempts = 0
    return call


def collect_prop(slot, blocked=(), fetch=_fetch_url, clock=current_time):
    markets = PROP_MARKETS.difference(blocked) | SECONDARY_MARKETS
    result = dict(rows=[], requests=0, error=None, diagnostics={},
                  markets=sorted(markets), remaining=None)
    if not markets or not prop_slot(slot, clock()):
        result["diagnostics"]["skipped"] = "market_or_hour"
        return result
    query = "?" + urlencode({"markets": ",".join(sorted(markets))})
    rows = result["rows"]

    def request(url):
        if result["requests"] >= MAX_PROP_CALLS or not prop_slot(slot, clock()):
            raise RuntimeError("prop_slot_or_budget_closed")
        result["requests"] += 1  # includes all failed billable attempts
        try:
            payload, left = fetch(url)
        finally:
            # One board may need several accounts; report every real request.
            result["requests"] = max(result["requests"], getattr(fetch, "attempts", 0))
        if type(left) is not int or left < 0:
            raise RuntimeError("prop_invalid_quota")
        result["remaining"] = left
        if not prop_slot(slot, clock()):
            raise RuntimeError("prop_slot_closed")
        return payload, clock()

    try:
        board, captured = request(API + "/sports/tennis/odds" + query)
        # No event details: in 8 compared captures of 13-15 Dec 2026 they added
        # 0 quotes to what this single board call already contained.
        unique, conflicts = {}, set()
        for event in _events(board):
            identity = prop_identity(event)
            if identity is None:
                continue
            eid, start, _, _ = identity
            if not captured < start <= captured + timedelta(hours=24):
                continue
            if eid in unique and prop_identity(unique[eid]) != identity:
                conflicts.add(eid)
            unique.setdefault(eid, event)
        for eid in conflicts:
            unique.pop(eid, None)
        result["diagnostics"]["board_events"] = len(unique)
        result["diagnostics"]["identity_conflicts"] = len(conflicts)
        for event in unique.values():
            rows.extend(prop_rows(event, captured, markets))
    except Exception as exc:
        result["error"] = type(exc).__name__
    return result


def collect(slot, client, prop_fetch=_fetch_url, clock=current_time, *, offer=(), pending=None):
    rapid = collect_rapid(slot, client, clock, offer=offer, pending=pending)
    # A RapidAPI failure no longer discards the PropLine capture: rows stay
    # provider-tagged, so nothing is relabelled as primary evidence.
    prop = collect_prop(slot, rapid["blocked_prop"] if not rapid["error"] else (),
                        prop_fetch, clock)
    if rapid["error"]:
        prop["diagnostics"]["primary_error"] = rapid["error"]
    rows = {json.dumps(row, sort_keys=True, allow_nan=False)
            for report in (rapid, prop) for row in report.pop("rows")}
    return dict(schema=1, slot=slot.isoformat(), rapidapi=rapid, propline=prop,
                provider_requests=rapid["requests"] + prop["requests"],
                rows=[json.loads(row) for row in sorted(rows)])


def require_archive_capacity(*, before_reservation=False):
    """Check the same gh credential as put_new. Never fall back to anonymous quota."""
    if not os.getenv("GH_TOKEN", "").strip():
        raise RuntimeError("Private archive credential missing; no provider capture")
    try:
        result = subprocess.run(["gh", "api", "rate_limit", "--jq", ".resources.core"],
                                capture_output=True, text=True, timeout=10, check=True)
        core = json.loads(result.stdout)
        remaining, limit, reset = core["remaining"], core["limit"], core["reset"]
        now = int(time.time())
        if (any(type(n) is not int for n in (remaining, limit, reset))
                or not 0 <= remaining <= limit or not now < reset <= now + 3660):
            raise ValueError
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError):
        raise RuntimeError("Private archive quota unavailable; no provider capture") from None
    # Allow for create/readback of the reservation plus offer metadata and downloads.
    needed = ARCHIVE_HEADROOM + (CREATE_COST + 6 if before_reservation else 0)
    if remaining < needed:
        raise RuntimeError(f"GitHub core remaining={remaining} reset_epoch={reset}; "
                           "insufficient private archive capacity")


def remote_sha(repo, path):
    return subprocess.run(["gh", "api", "repos/" + repo + "/contents/" + path,
                           "--jq", ".sha"], capture_output=True, text=True, timeout=40)


def put_new(repo, path, data):
    if repo != DATA_REPOSITORY or not path.startswith("data/odds-snapshot/v1/"):
        raise ValueError("Private append-only archive target required")
    endpoint = "repos/" + repo + "/contents/" + path
    body = json.dumps(dict(message="Append odds snapshot " + path,
                           content=base64.b64encode(data).decode()))
    expected = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
    for attempt in range(PUT_ATTEMPTS):
        # No "sha" in the body: GitHub itself refuses to replace an existing path.
        result = subprocess.run(["gh", "api", "--method", "PUT", endpoint, "--input", "-"],
                                input=body, text=True, capture_output=True, timeout=40)
        if not result.returncode:
            if json.loads(result.stdout)["content"]["sha"] != expected:
                raise RuntimeError("Private archive create SHA mismatch")
            # A reservation is exclusive. Never repeat a successful PUT or
            # resume another run's reservation, even when its bytes match.
            for delay in READBACK_DELAYS:
                if delay:
                    time.sleep(delay)
                try:
                    existing = remote_sha(repo, path)
                except subprocess.TimeoutExpired:
                    continue
                if not existing.returncode and existing.stdout.strip() == expected:
                    return True
                if existing.returncode and re.search(r"HTTP (401|403|429)\b", existing.stderr or ""):
                    break
            raise RuntimeError("Private archive independent readback mismatch")
        existing = remote_sha(repo, path)
        # A confirmed immutable existing file prevents another paid attempt.
        if existing.returncode == 0 and existing.stdout.strip():
            return False
        # Another commit moved main, or a transient GitHub failure. Nothing was
        # stored, so repeating the create-only request is safe.
        if (not re.search(r"HTTP (409|500|502|503|504)\b", result.stderr or "")
                or attempt == PUT_ATTEMPTS - 1):
            raise RuntimeError("Private archive create failed")
        time.sleep(2 ** attempt)


def main():
    if os.environ.get("GITHUB_REF") != "refs/heads/main":
        raise RuntimeError("Production collection is main-only")
    repo = os.environ["DATA_REPO"]
    if repo != DATA_REPOSITORY:
        raise RuntimeError("Unexpected data repository")
    now = current_time()
    slot = slot_start(now)
    if not slot_open(slot, now):
        print("Morning/slot protection active")
        return
    root = "data/odds-snapshot/v1/" + slot.strftime("%Y/%m/%d/%H%M")
    # Avoid acquiring the global lock for already completed/reserved slots.
    reservation = remote_sha(repo, root + ".reserved")
    if reservation.returncode == 0:
        if remote_sha(repo, root + ".json.gz").returncode == 0:
            print("Already captured")
            return
        raise RuntimeError("Previously reserved slot is incomplete; no paid retry")
    if not re.search(r"\bHTTP 404\b", reservation.stderr or ""):
        raise RuntimeError("Private reservation lookup failed; no paid retry")
    require_archive_capacity(before_reservation=True)
    if not put_new(repo, root + ".reserved", slot.isoformat().encode()):
        raise RuntimeError("Slot already reserved; no paid retry")
    if not slot_open(slot, current_time()):
        raise RuntimeError("Slot closed after reservation; no provider requests")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
    from tbt.providers.rapidapi import RapidTennisClient
    client = RapidTennisClient()
    try:
        if (client.cfg.rapidapi_host != "tennisapi1.p.rapidapi.com"
                or client.cfg.rapidapi_base_url != "https://tennisapi1.p.rapidapi.com"):
            raise RuntimeError("Unexpected RapidAPI PRO provider")
        if getattr(client, "_shared_reservation", None) is None:
            raise RuntimeError("Shared RapidAPI budget required")
        client.configure_runtime_fast_fail(timeout_seconds=12, attempts=1)
        from closing_receipts import confirmed_offer
        from timed_odds import serve
        pending = []
        try:
            offer = confirmed_offer()
        except Exception as exc:
            offer = []
            print("::warning::CLV offer unavailable: " + type(exc).__name__)
        # Reading the offer also spends shared GitHub quota. Recheck immediately
        # before provider work, including slot expiry while fetching metadata.
        require_archive_capacity()
        if not slot_open(slot, current_time()):
            raise RuntimeError("Slot closed before capture; no provider requests")
        report = collect(slot, client, pooled_fetch(), offer=offer, pending=pending)
        spool = os.environ.get("BLINQ_API_USAGE_SPOOL")
        if spool and Path(spool).is_file():
            from tbt.providers.api_usage_ledger import read_usage
            try:
                outcomes = Counter(
                    f"{row['status']}_{row['outcome']}" for row in read_usage(spool)
                    if row["endpoint"] == "/api/tennis/event/{event}/odds/{id}/all"
                )
                report["rapidapi"]["diagnostics"]["detail_http"] = dict(outcomes)
            except Exception as exc:
                print("::warning::Incomplete HTTP diagnostics: " + type(exc).__name__)
        payload = gzip.compress(json.dumps(report, separators=(",", ":"), allow_nan=False).encode(), mtime=0)
        if not put_new(repo, root + ".json.gz", payload):
            raise RuntimeError("Unexpected existing capture")
        if pending and not report["rapidapi"]["error"]:
            serve(slot, pending, client, root, repo)
    finally:
        client.close()
    counts = Counter(row["provider"] for row in report["rows"])
    print(json.dumps(dict(rows=dict(counts), rapidapi=report["rapidapi"],
                          propline=report["propline"]), sort_keys=True))
    if report["rapidapi"]["error"] or report["propline"]["error"]:
        if not sum(counts.values()):
            raise RuntimeError("No capture persisted; inspect provider diagnostics")
        # Partial capture is already persisted and provider-tagged: surface it
        # without turning every transient RapidAPI error into a red run.
        print("::warning::Partial capture persisted (rapidapi=%s, propline=%s)"
              % (report["rapidapi"]["error"], report["propline"]["error"]))


if __name__ == "__main__":
    main()
