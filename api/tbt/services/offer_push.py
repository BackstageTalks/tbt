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
import os
import re
import time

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
          recipients, recheck, send, clock=None) -> dict:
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
    body = "Pribudla nová predikcia." if count == 1 else f"Pribudli nové predikcie ({count})."
    return {"type": "offer", "title": "BlinQ", "body": body,
            "url": "/#predictions", "tag": "blinq-" + str(event.get("RowKey"))[:32]}


def _drain_event(table, event, *, part, day, now, verified_visible_keys,
                 recipients, recheck, send, clock, budget):
    created = _utc(event.get("created_at"))
    if created is None or now < created or now - created > MAX_AGE:
        return {"status": "expired_or_invalid", "attempts": 0}
    initial = _keys(json.loads(event["keys_json"]))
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
        remaining = int((created + MAX_AGE - checked).total_seconds())
        if betting_day(checked) != day or remaining <= 1 or time.monotonic() >= deadline:
            break
        if row.get("PartitionKey") != OFFER_PARTITION:
            continue
        endpoint_id = row.get("RowKey")
        consented = _utc(row.get("updated_at"))
        if not isinstance(endpoint_id, str) or not HEX_DIGEST.fullmatch(endpoint_id) or not consented or consented > created:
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
        remaining = int((created + MAX_AGE - checked).total_seconds())
        if betting_day(checked) != day or remaining <= 1 or time.monotonic() >= deadline:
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
