"""Verified, presentation-only CLV observations for issued TOP / VALUE match-winner picks.

PropLine research samples never rewrite the original issued quote, selection,
ledger, CDB or model. Provider-native event IDs are matched by BOTH players and
scheduled start; ambiguous matches fail closed.
"""
from __future__ import annotations

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
import hashlib
import json
import re
import unicodedata

from .admin_storage import AdminStorageUnavailable, _table

TABLE = "BlinQClvQuotes"
SECTIONS = ("top_daily_picks", "daily_picks", "value_picks")
MAX_QUOTES_PER_EVENT = 64
MAX_QUOTE_AGE = timedelta(minutes=15)


def _time(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (TypeError, ValueError, OverflowError):
        return None


def _name(value):
    value = unicodedata.normalize("NFKD", str(value or ""))
    return " ".join("".join(ch if ch.isalnum() else " " for ch in
                    value.encode("ascii", "ignore").decode("ascii").lower()).split())


def _pair(first, second):
    a, b = _name(first), _name(second)
    return tuple(sorted((a, b))) if a and b and a != b else None


def _price(value, odds_format=None):
    """Parse documented units; reject ambiguous unlabelled mid-range values."""
    try:
        if isinstance(value, bool):
            return None
        n = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    if odds_format is None:
        # Keep supported legacy format in its non-overlapping ranges.
        odds_format = "american" if abs(n) >= 100 else "decimal" if 1 < n < 10 else ""
    if odds_format == "american" and 100 <= abs(n) < 1_000_000 and n.is_integer():
        decimal = 1 + (n / 100 if n > 0 else 100 / -n)
    elif odds_format == "decimal":
        decimal = n
    else:
        return None
    return round(decimal, 4) if 1.001 <= decimal < 100 else None


def _quote_format(*levels):
    formats = set()
    for node in levels:
        if "odds_format" in node:
            value = node["odds_format"]
            if value not in ("american", "decimal"):
                return ""
            formats.add(value)
    if len(formats) > 1:
        return ""
    return next(iter(formats), None)


def _offer_rows(feed):
    """Deduplicate TOP aliases; never index markets outside the approved scope."""
    indexed = {}
    for key in SECTIONS:
        for row in feed.get(key) or []:
            if not isinstance(row, dict):
                continue
            event_id = str(row.get("event_id") or "").strip()
            first = row.get("player1") or {}
            second = row.get("player2") or {}
            if not isinstance(first, dict) or not isinstance(second, dict):
                continue
            pair = _pair(first.get("name"), second.get("name"))
            kickoff = _time(row.get("scheduled_at"))
            if (not re.fullmatch(r"[A-Za-z0-9_.:-]{1,64}", event_id)
                    or not pair or not kickoff):
                continue
            indexed[(event_id, pair)] = (kickoff, first.get("name"), second.get("name"))
    return indexed


def _available(node):
    """Explicit live, suspended or inactive observations cannot prove a quote."""
    return (
        all(node.get(field) is False for field in ("live", "in_play", "is_live", "isLive", "suspended")
            if field in node)
        and ("active" not in node or node["active"] is True)
        and node.get("suspended_at") is None
    )


def extract_verified_quotes(payload, feed, *, now=None, diagnostics=None):
    """Map raw research observations to uniquely matched issued matches."""
    now = now or datetime.now(timezone.utc)
    if not isinstance(payload, dict) or payload.get("schema") != 1:
        raise ValueError("Invalid CLV research snapshot schema")
    events = payload.get("events")
    if not isinstance(events, list) or len(events) > 40:
        raise ValueError("Invalid CLV events")
    offer = _offer_rows(feed)
    output = {}
    rejected = 0
    clocks = dict.fromkeys(("missing", "invalid", "future", "stale"), 0)
    h2h_total = 0
    for event in events:
        if not isinstance(event, dict) or not _available(event):
            rejected += 1
            continue
        pair = _pair(event.get("home_team"), event.get("away_team"))
        kickoff = _time(event.get("commence_time"))
        observed = _time(event.get("observed_at"))
        requested = _time(event.get("request_started_at", event.get("captured_at")))
        source_id = str(event.get("event_id") or "").strip()
        if (not pair or not kickoff or not observed or not requested
                or not re.fullmatch(r"[0-9]{1,32}", source_id)
                or requested > observed or observed >= kickoff or observed > now + timedelta(minutes=2)
                or now - observed > timedelta(hours=50)):
            rejected += 1
            continue
        matches = [(eid, offer_kickoff, p1, p2) for (eid, offered_pair),
                   (offer_kickoff, p1, p2) in offer.items()
                   if pair == offered_pair and
                   abs((offer_kickoff - kickoff).total_seconds()) <= 2 * 3600]
        # Multiple BlinQ events with identical player pair/time cannot be linked.
        event_ids = {item[0] for item in matches}
        if len(event_ids) != 1:
            rejected += 1
            continue
        event_id, target_start, p1, p2 = matches[0]
        if observed >= target_start:
            rejected += 1
            continue
        books = event.get("bookmakers")
        if not isinstance(books, list):
            rejected += 1
            continue
        for book in books[:12]:
            if not isinstance(book, dict) or not _available(book):
                continue
            book_id = str(book.get("key") or book.get("title") or book.get("name") or "").strip()
            if not book_id or len(book_id) > 96:
                continue
            markets = book.get("markets")
            if not isinstance(markets, list):
                continue
            for market in markets:
                if not isinstance(market, dict) or market.get("key") != "h2h" or not _available(market):
                    continue
                outcomes = market.get("outcomes")
                if (not isinstance(outcomes, list) or len(outcomes) != 2
                        or any(not isinstance(node, dict) or not _available(node) for node in outcomes)):
                    continue
                # The provider clock is distinct from our transport receipt.
                # A present but malformed market value cannot fall back to a
                # fresher bookmaker clock and mask a bad source timestamp.
                h2h_total += 1
                raw_clock = market.get("last_update", book.get("last_update"))
                source_clock = _time(raw_clock)
                if source_clock is None:
                    clocks["missing" if raw_clock is None or raw_clock == "" else "invalid"] += 1
                    continue
                age = observed - source_clock
                if age < timedelta(0):
                    clocks["future"] += 1
                    continue
                if age > MAX_QUOTE_AGE:
                    clocks["stale"] += 1
                    continue
                odds_format = _quote_format(event, book, market, *outcomes)
                if odds_format == "":
                    continue
                parsed = {_name(o.get("name")): _price(o.get("price"), odds_format)
                          for o in outcomes}
                if len(parsed) != 2:
                    continue
                odds1, odds2 = parsed.get(_name(p1)), parsed.get(_name(p2))
                if odds1 is None or odds2 is None:
                    continue
                record = {
                    "event_id": event_id,
                    "source_event_id": source_id,
                    "bookmaker": book_id,
                    "provider": "propline",
                    "market": "h2h",
                    "captured_at": source_clock.isoformat(),
                    "source_updated_at": source_clock.isoformat(),
                    "observed_at": observed.isoformat(),
                    "scheduled_cutoff_at": min(kickoff, target_start).isoformat(),
                    "odds1": odds1,
                    "odds2": odds2,
                }
                digest = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
                output[digest] = record
    if diagnostics is not None:
        diagnostics.update(h2h_total=h2h_total, rejected_by_reason=clocks, accepted=len(output))
    return list(output.values()), rejected


def _entity(record):
    digest = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
    return {
        "PartitionKey": "event-" + record["event_id"],
        "RowKey": digest,
        "payload": json.dumps(record, ensure_ascii=False, sort_keys=True),
    }


def persist_quotes(quotes):
    """Append-only deterministic rows; independently verify every durable write."""
    table = _table(TABLE)
    written = 0
    reused = 0
    for quote in quotes:
        row = _entity(quote)
        try:
            table.create_entity(row)
            written += 1
        except Exception as exc:
            if getattr(exc, "status_code", None) not in (409, 412) and (
                    "already" not in type(exc).__name__.lower()
                    and "conflict" not in type(exc).__name__.lower()
                    and "storagewriteconflict" not in type(exc).__name__.lower()):
                raise AdminStorageUnavailable("CLV observation write failed") from exc
            reused += 1
        try:
            saved = table.get_entity(
                partition_key=row["PartitionKey"], row_key=row["RowKey"])
        except Exception as exc:
            raise AdminStorageUnavailable("CLV read-back unavailable") from exc
        if saved.get("payload") != row["payload"]:
            raise AdminStorageUnavailable("CLV read-back content mismatch")
    return {"written": written, "already_present": reused, "verified": written + reused}


def _valid_stored_record(raw, event_id, *, now):
    if not isinstance(raw, dict) or raw.get("event_id") != event_id:
        return None
    if raw.get("provider") != "propline" or raw.get("market") != "h2h":
        return None
    if (not isinstance(raw.get("bookmaker"), str) or not raw["bookmaker"].strip()
            or not isinstance(raw.get("source_event_id"), str)
            or not re.fullmatch(r"[0-9]{1,32}", raw["source_event_id"])):
        return None
    if any(type(raw.get(key)) not in (int, float) or not 1.001 <= raw[key] < 100
           for key in ("odds1", "odds2")):
        return None
    observed = _time(raw.get("observed_at"))
    recorded = _time(raw.get("captured_at"))
    source_clock = _time(raw.get("source_updated_at"))
    cutoff = _time(raw.get("scheduled_cutoff_at"))
    if not (observed and source_clock and source_clock == recorded and cutoff and observed < cutoff
            and timedelta(0) <= observed - source_clock <= MAX_QUOTE_AGE
            and observed <= now + timedelta(minutes=2)):
        return None
    return raw


def read_event_history(event_id, *, now=None):
    now = now or datetime.now(timezone.utc)
    try:
        rows = _table(TABLE).query_entities(
            query_filter="PartitionKey eq 'event-" + event_id + "'")
    except Exception as exc:
        raise AdminStorageUnavailable("CLV observation read failed") from exc
    groups = defaultdict(list)
    for row in rows:
        try:
            item = json.loads(str(row.get("payload") or "{}"))
        except (ValueError, TypeError):
            continue
        item = _valid_stored_record(item, event_id, now=now)
        if item:
            groups[item["bookmaker"]].append(item)
    clean = {}
    for book, items in groups.items():
        # A book alias or two native event IDs must not form one history.
        native_ids = {item.get("source_event_id") for item in items}
        if len(native_ids) != 1 or None in native_ids:
            continue
        by_stamp = defaultdict(list)
        for item in items:
            by_stamp[_time(item["source_updated_at"])].append(item)
        series = [min(same_time, key=lambda item: _time(item["observed_at"])) for same_time in by_stamp.values()
                  if len({(item["odds1"], item["odds2"]) for item in same_time}) == 1]
        if series:
            clean[book] = series
    if not clean:
        return None
    # One exact bookmaker and one exact provider only. Prefer actual time-series
    # coverage and recency, not an attractive-looking change percentage.
    book, series = max(clean.items(), key=lambda pair: (
        len({item["captured_at"] for item in pair[1]}),
        max(item["captured_at"] for item in pair[1]),
        pair[0],
    ))
    series = sorted(series, key=lambda item: item["captured_at"])[-MAX_QUOTES_PER_EVENT:]
    return {
        "provider": "propline",
        "bookmaker": book,
        "verified": True,
        "exact_event_id_used": True,  # exact BlinQ identity after unique pair+time mapping
        "history": [dict(item) for item in series],
    }


def _has_verified_native_history(row):
    """An existing verified two-point history outranks the PropLine fallback."""
    previous = row.get("market_movement")
    return (
        isinstance(previous, dict)
        and previous.get("verified") is True
        and len(previous.get("history") or []) >= 2
    )


def attach_offer_clv(feed):
    """Enrich authorized TOP/VALUE rows without serial Azure reads.

    Only entitlement-filtered event IDs are queried. Keep the existing
    native-history precedence, per-response deduplication, and storage-error
    contract. Never cache private data between requests or write to storage.
    """
    if not isinstance(feed, dict):
        return feed

    # Scan first: rows with verified native history need no fallback read.
    # A separate row for the same event may still require enrichment.
    pending = []
    seen = set()
    for section in SECTIONS:
        rows = feed.get(section)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict) or _has_verified_native_history(row):
                continue
            eid = str(row.get("event_id") or "").strip()
            if not eid or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,64}", eid):
                continue
            if eid not in seen:
                seen.add(eid)
                pending.append(eid)

    if not pending:
        return feed

    # Azure Tables are independent per event; use a small, bounded pool to
    # avoid N sequential network waits without unbounded storage fan-out.
    with ThreadPoolExecutor(max_workers=min(3, len(pending)),
                            thread_name_prefix="blinq-clv-read") as pool:
        history = dict(zip(pending, pool.map(read_event_history, pending)))

    for section in SECTIONS:
        rows = feed.get(section)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict) or _has_verified_native_history(row):
                continue
            eid = str(row.get("event_id") or "").strip()
            if history.get(eid):
                row["market_movement"] = history[eid]
    return feed
