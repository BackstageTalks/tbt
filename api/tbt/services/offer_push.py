"""One private daily outbox for an independently confirmed offer notification.

Nothing here subscribes a device, sends on page load, or reads provider data.
A transport attempt is claimed durably before I/O. An interrupted or ambiguous
attempt is deliberately terminal; Web Push does not offer a safe retry key.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
import logging
import math
import os
import re
import time
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit

from .admin_storage import AdminStorageUnavailable
from .feed import _betting_day_key

TABLE = "BlinQOfferPushOutbox"
EVENT_ROW = "offer-v1"
OFFER_PARTITION = "offer"
MAX_KEYS = 256
MAX_ATTEMPTS = 25
MAX_TICK_SECONDS = 20
MAX_AGE = timedelta(hours=4)
HEX_DIGEST = re.compile(r"[0-9a-f]{64}")


def enabled() -> bool:
    # Feature activation is separate from deployment and explicit consent.
    return os.getenv("BLINQ_OFFER_PUSH_ENABLED") == "true"


def visible_keys(feed, *, now):
    """Eligible market cards only (not the general upcoming schedule)."""
    from .issued_authority import MARKET_KEYS, row_authority_key

    if not isinstance(feed, dict) or feed.get("stale") or feed.get("daily_offer_day") != betting_day(now):
        return set()
    keys = set()
    for section in MARKET_KEYS:
        for row in feed.get(section) or []:
            if not isinstance(row, dict) or row.get("locked") is True:
                continue
            start = _utc(row.get("scheduled_at"))
            if start is None or start <= now:
                continue
            try:
                keys.add(row_authority_key(row, section))
            except (TypeError, ValueError):
                continue
    return keys


def betting_day(now: datetime) -> str:
    return _betting_day_key(now)


def _utc(value):
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except ValueError:
        return None


def _partition(day: str) -> str:
    if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
        raise ValueError("Invalid offer notification betting day")
    return "daily-" + day


def _keys(values) -> tuple[str, ...]:
    keys = tuple(values)
    if len(keys) > MAX_KEYS or any(not isinstance(key, str) or not HEX_DIGEST.fullmatch(key) for key in keys):
        raise ValueError("Invalid offer notification key inventory")
    return tuple(sorted(set(keys)))


def _get(table, part, key):
    try:
        return table.get_entity(partition_key=part, row_key=key)
    except Exception as exc:
        if isinstance(exc, KeyError) or getattr(exc, "status_code", None) == 404:
            return None
        raise


def _try_create(table, row) -> bool:
    try:
        table.create_entity(row)
        return True
    except Exception as exc:
        # create_entity only, never unconditional upsert. Firestore adapter
        # reports its atomic create conflict as 412.
        if getattr(exc, "status_code", None) in (409, 412):
            return False
        raise


def stage(table, *, day: str, keys, now: datetime, newly_confirmed: bool) -> bool:
    """Stage before the serving authority write, never send from this function."""
    part = _partition(day)
    if newly_confirmed is not True:
        return False
    proof = _keys(keys)
    if not proof:
        return False
    # The first eligible event for this betting day wins even if a repair later
    # finds more issued rows. Store only opaque authority digests, no selections.
    return _try_create(table, {
        "PartitionKey": part, "RowKey": EVENT_ROW,
        "created_at": now.astimezone(timezone.utc).isoformat(),
        "keys_json": json.dumps(proof, separators=(",", ":")),
    })


INTRADAY_PREFIX = "intraday-"


def intraday_enabled() -> bool:
    raw = str(os.getenv("TBT_INTRADAY_APPEND", "true")).strip().lower()
    return raw not in ("0", "false", "no", "off")


def stage_intraday(table, *, day: str, keys, now: datetime) -> bool:
    """Stage one notice for picks APPENDED after the confirmed morning offer.

    The event row key is derived from the exact new key set, so a replayed sync
    of the same generation cannot create a second notice.
    """
    part = _partition(day)
    proof = _keys(keys)
    if not proof:
        return False
    digest = sha256("\0".join(proof).encode()).hexdigest()[:40]
    return _try_create(table, {
        "PartitionKey": part, "RowKey": INTRADAY_PREFIX + digest,
        "created_at": now.astimezone(timezone.utc).isoformat(),
        "keys_json": json.dumps(proof, separators=(",", ":")),
    })


ACE_PREFIX = INTRADAY_PREFIX + "ace-"
ACE_FIXTURES = "ace-intraday-fixtures"
ACE_MIN_LEAD = timedelta(minutes=2)
ACE_SK_BOOKS = {"Niké", "Tipsport", "Fortuna SK"}
_LOCAL = ZoneInfo("Europe/Bratislava")


def ace_intraday_enabled() -> bool:
    """Opt in separately from the existing generic TEN offer channel."""
    return os.getenv("BLINQ_ACES_INTRADAY_PUSH_ENABLED") == "true"


def _ace_intraday_row(row):
    return (isinstance(row, dict) and row.get("market") == "aces"
            and row.get("publication_source") == "intraday")


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _ace_details(row, *, now):
    """Only the exact locally-priced player O/U issue, never an API-only quote."""
    if not _ace_intraday_row(row) or row.get("locked") is True:
        return None
    start = _utc(row.get("scheduled_at"))
    observed = _utc(row.get("intraday_published_at"))
    captured = _utc(row.get("captured_at"))
    provider_start = _utc(row.get("odds_scheduled_at"))
    line, odds = _number(row.get("market_line")), _number(row.get("odds"))
    source, book = row.get("odds_source"), row.get("odds_bookmaker")
    if (not start or not observed or not captured or not provider_start
            or not captured <= observed <= now < min(start, provider_start)
            or now - observed > MAX_AGE
            or min(start, provider_start) <= now + ACE_MIN_LEAD
            # Tipsport lists a whole round at one hour, see START_TOLERANCE in scripts/pulse_sk_offer.py.
            or abs(start - provider_start) > (timedelta(hours=6) if source == "pulse_sk" else timedelta(minutes=30))
            or betting_day(observed) != betting_day(now)
            or betting_day(start) != betting_day(now)
            or row.get("price_status") != "priced_projection"
            or row.get("price_contract") != "player_total_ou"
            or row.get("odds_contract_version") != "ace_df_real_api_v1"
            or row.get("ou_side") not in {"over", "under"}
            or line is None or not 0.5 <= line <= 99.5 or line % 1 != 0.5
            or odds is None or not 1.50 <= odds <= 100 or odds == 2
            or not row.get("odds_provider_event_id") or not row.get("odds_market_id")):
        return None
    if source == "pulse_sk":
        if (row.get("provider_id") != 5 or book not in ACE_SK_BOOKS or line > 40.5
                or observed - captured > timedelta(hours=8)):
            return None
    elif source == "fortuna_sk":
        pair = row.get("odds_pair")
        digest = row.get("odds_source_sha256")
        over_id, under_id = row.get("odds_over_option_id"), row.get("odds_under_option_id")
        try:
            url = urlsplit(str(row.get("odds_source_url") or ""))
            parts = url.path.strip("/").split("/")
        except ValueError:
            return None
        if (row.get("provider_id") != 4 or book != "Fortuna SK"
                or observed - captured > timedelta(hours=24)
                or not re.fullmatch(r"ufo:mtch:[A-Za-z0-9-]+", str(row.get("odds_provider_event_id") or ""))
                or not re.fullmatch(r"ufo:mkt:[A-Za-z0-9-]+", str(row.get("odds_market_id") or ""))
                or not isinstance(pair, dict) or set(pair) != {"over", "under"}
                or not isinstance(digest, str) or not HEX_DIGEST.fullmatch(digest)
                or not isinstance(over_id, str) or not over_id.strip()
                or not isinstance(under_id, str) or not under_id.strip() or over_id == under_id
                or url.scheme != "https" or url.netloc != "www.ifortuna.sk"
                or url.query or url.fragment or "%" in url.path or ".." in url.path
                or len(parts) < 5 or parts[:2] != ["stavkovanie", "tenis"]
                or _number(pair.get(row["ou_side"])) != odds
                or any(not 1.01 <= (_number(pair.get(side)) or 0) <= 100 for side in ("over", "under"))):
            return None
    else:
        return None

    event_id = str(row.get("event_id") or "").strip()
    ids, names = [], []
    for slot in ("player1", "player2"):
        player = row.get(slot)
        if not isinstance(player, dict):
            return None
        player_id = str(player.get("id") or "").strip()
        name = player.get("name")
        if not player_id or not isinstance(name, str) or not name.strip() or len(name) > 120:
            return None
        ids.append(player_id)
        names.append(" ".join(name.split()))
    if not event_id or ids[0] == ids[1] or str(row.get("selection_id") or "") not in ids:
        return None
    # Ignore price, line, selection and scheduled time for durable once-per-match
    # dedup. A later same-fixture revision must not produce a second alert.
    fixture = sha256("\0".join((event_id, *sorted(ids), "aces")).encode()).hexdigest()
    return {"fixture": fixture, "observed": observed.isoformat(),
            "start": start.isoformat(), "expires_at": min(start, provider_start).isoformat(), "players": names}


def stage_intraday_aces(table, *, day, feed, visible_keys, prior, now):
    """Route new individual ACE additions away from generic notices.

    As with the existing offer outbox, stage before authority persist; actual
    dispatch requires independent authority read-back and recipient visibility.
    Prior proof and the exact key delta prevent historical/backfill notifications
    if this feature is newly enabled. Other market notifications are unchanged.
    """
    from .issued_authority import row_authority_key

    remaining = set(visible_keys)
    if not ace_intraday_enabled() or not intraday_enabled():
        return remaining
    candidates = []
    for row in feed.get("ace_picks") or []:
        if not _ace_intraday_row(row):
            continue
        try:
            key = row_authority_key(row, "ace_picks")
        except (TypeError, ValueError):
            continue
        if key in remaining:
            remaining.remove(key)
            candidates.append((key, row))
    if (not candidates or day != betting_day(now) or feed.get("daily_offer_day") != day
            or feed.get("stale") or not isinstance(prior, dict)
            or prior.get("confirmed_only") is not True or prior.get("betting_day") != day
            or not isinstance(prior.get("keys"), list)):
        return remaining

    previous = set(prior["keys"])
    part = _partition(day)
    # A generic notice staged before flag activation already owns its keys.
    # Do not create a second dedicated notice even after that older notice expires.
    old = set()
    try:
        for event in table.query_entities(query_filter=f"PartitionKey eq '{part}'"):
            event_key = str(event.get("RowKey") or "")
            if event_key == EVENT_ROW or (event_key.startswith(INTRADAY_PREFIX)
                                         and not event_key.startswith(ACE_PREFIX)):
                old.update(_keys(json.loads(event["keys_json"])))
    except Exception:
        # Without previous notice receipts do not gamble on a duplicate, but
        # preserve the ordinary outbox for unrelated new markets.
        logging.warning("ACE notification prior outbox unavailable", exc_info=False)
        return remaining
    by_fixture = {}
    for key, row in candidates:
        if key in previous or key in old:
            continue
        detail = _ace_details(row, now=now)
        if detail is not None:
            by_fixture.setdefault(detail["fixture"], []).append((key, detail))
    for fixture, matches in by_fixture.items():
        # Ambiguous rows for the same fixture fail closed, not list-order selection.
        if len(matches) != 1:
            continue
        key, detail = matches[0]
        try:
            # The match marker is global, not keyed by the betting day. Only an
            # interrupted creation of the exact same day/key may be recovered.
            marker = {"PartitionKey": ACE_FIXTURES, "RowKey": fixture,
                      "day": day, "key": key}
            if not _try_create(table, marker):
                existing = _get(table, ACE_FIXTURES, fixture)
                if not existing or existing.get("day") != day or existing.get("key") != key:
                    continue
            _try_create(table, {
                "PartitionKey": part, "RowKey": ACE_PREFIX + fixture,
                "created_at": now.astimezone(timezone.utc).isoformat(),
                "keys_json": json.dumps(_keys([key])),
                "observed_at": detail["observed"], "start": detail["start"], "expires_at": detail["expires_at"],
                "players_json": json.dumps(detail["players"], ensure_ascii=False),
            })
        except Exception:
            logging.warning("ACE notification stage unavailable", exc_info=False)
    return remaining


def current_ace_keys(feed, *, now):
    from .issued_authority import row_authority_key

    if (not ace_intraday_enabled() or not intraday_enabled()
            or feed.get("stale") or feed.get("daily_offer_day") != betting_day(now)):
        return set()
    keys = set()
    for row in feed.get("ace_picks") or []:
        if _ace_details(row, now=now) is None:
            continue
        try:
            keys.add(row_authority_key(row, "ace_picks"))
        except (TypeError, ValueError):
            continue
    return keys


def morning_staged(table, day: str) -> bool:
    return _get(table, _partition(day), EVENT_ROW) is not None


def _pending_events(table, part):
    events = []
    morning = _get(table, part, EVENT_ROW)
    if morning is not None:
        events.append(morning)
    try:
        rows = table.query_entities(query_filter=f"PartitionKey eq '{part}'")
    except Exception:
        rows = []
    for row in rows or []:
        key = str(row.get("RowKey") or "")
        if key.startswith(INTRADAY_PREFIX) and "keys_json" in row:
            if key.startswith(ACE_PREFIX) and not (ace_intraday_enabled() and intraday_enabled()):
                continue
            events.append(row)
    return events


def _record_result(table, row, state):
    try:
        table.update_entity({**row, "state": state}, mode="merge")
    except Exception:
        # Losing telemetry must never remove the original durable claim or make
        # the attempt eligible again.
        return False
    return True


def drain(table, *, now: datetime, serving_day: str, verified_visible_keys,
          recipients, recheck, send, clock=None, verified_ace_keys=None) -> dict:
    """Drain only a staged event proven current by a fresh serving read-back.

    recipients() supplies explicit offer-channel subscribers. recheck() returns
    a validated subscription only if current consent and projected membership
    still permit this event. Both are lazy so a cold/zero-delta tick does no I/O
    with subscription credentials. send() is injectable for offline validation.
    """
    day = betting_day(now)
    if serving_day != day:
        return {"status": "not_current", "attempts": 0}
    clock = clock or (lambda: now)
    part = _partition(day)
    events = _pending_events(table, part)
    if not events:
        return {"status": "no_pending_offer", "attempts": 0}
    total = Counter(attempts=0, accepted=0, ambiguous=0, ineligible=0, duplicates=0)
    statuses = []
    # Morning event first (keeps the original single-event statuses), then
    # intraday appends in creation order.
    covered = set()
    for event in sorted(events, key=lambda e: (e.get("RowKey") != EVENT_ROW, str(e.get("created_at") or ""))):
        # An earlier staged set (e.g. after a failed authority persist) already
        # announces its picks; a later overlapping set notifies only the rest.
        event_keys = set(_keys(json.loads(event["keys_json"])))
        visible = set(verified_visible_keys) - (covered if event.get("RowKey") != EVENT_ROW else set())
        if str(event.get("RowKey") or "").startswith(ACE_PREFIX):
            visible &= set(verified_ace_keys or ())
        created_at = _utc(event.get("created_at"))
        if created_at is not None and created_at <= now and now - created_at <= MAX_AGE:
            covered |= event_keys   # only a still-deliverable event announces its picks
        result = _drain_event(table, event, part=part, day=day, now=now,
                              verified_visible_keys=visible,
                              recipients=recipients, recheck=recheck, send=send,
                              clock=clock, budget=MAX_ATTEMPTS - total["attempts"])
        statuses.append(result.pop("status"))
        total.update({k: v for k, v in result.items() if isinstance(v, int)})
        if total["attempts"] >= MAX_ATTEMPTS:
            break
    if "ok" not in statuses:
        return {"status": statuses[0], "attempts": 0}
    return {"status": "ok", **total}


def _payload(event, day, count):
    if event.get("RowKey") == EVENT_ROW:
        return {"type": "offer", "title": "BlinQ", "body": "Nová ponuka je dostupná.",
                "url": "/#predictions", "tag": "blinq-offer-" + day}
    if str(event.get("RowKey") or "").startswith(ACE_PREFIX):
        start = _utc(event["start"])
        players = json.loads(event["players_json"])
        return {"type": "ace_added", "title": "Tenis · doplnené ESÁ",
                "body": f"{start.astimezone(_LOCAL):%H:%M} · {players[0]} – {players[1]}",
                "url": "/#predictions", "tag": "blinq-ace-" + event["RowKey"][len(ACE_PREFIX):len(ACE_PREFIX)+24],
                "expires_at": event["expires_at"]}
    body = "Pribudla nová predikcia." if count == 1 else f"Pribudli nové predikcie ({count})."
    return {"type": "offer", "title": "BlinQ", "body": body,
            "url": "/#predictions", "tag": "blinq-" + str(event.get("RowKey"))[:32]}


def _drain_event(table, event, *, part, day, now, verified_visible_keys,
                 recipients, recheck, send, clock, budget):
    created = _utc(event.get("created_at"))
    if created is None or now < created or now - created > MAX_AGE:
        return {"status": "expired_or_invalid", "attempts": 0}
    initial = _keys(json.loads(event["keys_json"]))
    is_ace = str(event.get("RowKey") or "").startswith(ACE_PREFIX)
    expiry, consent_boundary = created + MAX_AGE, created
    if is_ace:
        start, observed = _utc(event.get("start")), _utc(event.get("observed_at"))
        cutoff = _utc(event.get("expires_at"))
        if (not ace_intraday_enabled() or not intraday_enabled() or not start or not observed or not cutoff
                or cutoff > start or observed > created or now >= cutoff or len(initial) != 1):
            return {"status": "expired_or_invalid", "attempts": 0}
        expiry = min(expiry, cutoff)
        consent_boundary = observed
    # The board can only add to an immutable offer. If some original picks
    # started, do not claim a notice for an empty or wholly replaced board.
    active = set(verified_visible_keys).intersection(initial)
    if not active:
        return {"status": "not_confirmed_visible", "attempts": 0}
    counts = Counter(attempts=0, accepted=0, ambiguous=0, ineligible=0, duplicates=0)
    deadline = time.monotonic() + MAX_TICK_SECONDS
    for row in recipients():
        if counts["attempts"] >= budget or time.monotonic() >= deadline:
            break
        checked = clock()
        remaining = int((expiry - checked).total_seconds())
        if betting_day(checked) != day or remaining <= (60 if is_ace else 1) or time.monotonic() >= deadline:
            break
        if row.get("PartitionKey") != OFFER_PARTITION:
            continue
        endpoint_id = row.get("RowKey")
        consented = _utc(row.get("updated_at"))
        if not isinstance(endpoint_id, str) or not HEX_DIGEST.fullmatch(endpoint_id) or not consented or consented > consent_boundary:
            continue
        delivery_key = "recipient-" + sha256((day + "\0" + endpoint_id).encode()).hexdigest()
        if event.get("RowKey") != EVENT_ROW:
            delivery_key = "recipient-" + sha256(
                (day + "\0" + str(event["RowKey"]) + "\0" + endpoint_id).encode()).hexdigest()
        if _get(table, part, delivery_key) is not None:
            counts["duplicates"] += 1
            continue
        try:
            token = recheck(row, active)
        except AdminStorageUnavailable:
            counts["ineligible"] += 1  # no claim: can safely recover availability
            continue
        if not token:
            counts["ineligible"] += 1
            continue
        checked = clock()
        remaining = int((expiry - checked).total_seconds())
        if betting_day(checked) != day or remaining <= (60 if is_ace else 1) or time.monotonic() >= deadline:
            break
        claim = {"PartitionKey": part, "RowKey": delivery_key, "state": "dispatching",
                 "claimed_at": checked.astimezone(timezone.utc).isoformat()}
        if not _try_create(table, claim):
            counts["duplicates"] += 1
            continue
        counts["attempts"] += 1
        try:
            send(token, _payload(event, day, len(active)), min(600, remaining - 1))
        except Exception:
            counts["ambiguous"] += 1
            _record_result(table, claim, "ambiguous")
        else:
            counts["accepted"] += 1
            _record_result(table, claim, "accepted")
    return {"status": "ok", **counts}


def transport(subscription, payload, ttl):
    from pywebpush import webpush

    webpush(
        subscription_info=subscription, data=json.dumps(payload, ensure_ascii=False),
        vapid_private_key=str(os.getenv("BLINQ_WEBPUSH_PRIVATE_KEY") or "").strip(),
        vapid_claims={"sub": str(os.getenv("BLINQ_WEBPUSH_SUBJECT") or "").strip()},
        ttl=ttl, timeout=2.5,
    )
