"""Background reminders for authorized fixtures, delivered through existing Web Push.

No provider calls or publication, CDB, or Results writes. A trusted HTTP timer
invokes this module. Claims are create-only and are never retried after an
ambiguous transport outcome.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os
import time
from urllib.parse import quote

from .admin_storage import AdminStorageUnavailable, _StorageWriteConflict, _table
from .match_status import _fresh_verified_schedule
from .push_notifications import (
    PUSH_TABLE, REMINDER_DEFAULT, REMINDER_LEADS, _clean_subscription,
    _get_subscription_row, _subscription_from_row, reminder_account_key, webpush_config,
)

REMINDER_TABLE = "BlinQMatchReminderWorker"
TICK_FRESH_SECONDS = 75
DUE_WINDOW_SECONDS = 300
ZERO_START_WINDOW_SECONDS = 60
MAX_ENDPOINTS = 300
MAX_ATTEMPTS = 80
MAX_CANDIDATE_CHECKS = 4 * MAX_ATTEMPTS
MAX_SEND_WORKERS = 8
MAX_WORK_SECONDS = 25
MAX_MATCH_STATUS_AGE = timedelta(minutes=45)
SECTIONS = {"top_daily_picks": "TOP", "value_picks": "VALUE",
            "ace_picks": "ACES", "prime_picks": "LOCKS"}
COPY = {
    "sk": ("Blíži sa plánovaný štart zápasu.", "Esá", "Test upozornenia BlinQ"),
    "cz": ("Blíží se plánovaný začátek zápasu.", "Esa", "Test upozornění BlinQ"),
    "en": ("The scheduled match start is approaching.", "Aces", "BlinQ test notification"),
    "de": ("Der geplante Spielbeginn steht bevor.", "Asse", "BlinQ-Testbenachrichtigung"),
    "pl": ("Zbliża się planowany początek meczu.", "Asy", "Powiadomienie testowe BlinQ"),
    "hu": ("Közeleg a mérkőzés tervezett kezdése.", "Ászok", "BlinQ-tesztértesítés"),
}
MINUTE_COPY = {
    "sk": "Zápas približne o {} min.", "cz": "Zápas přibližně za {} min.",
    "en": "Match starts in about {} min.", "de": "Spielbeginn in etwa {} Min.",
    "pl": "Mecz zacznie się za około {} min.", "hu": "Kezdés körülbelül {} perc múlva.",
}
_SCHEDULED = {"", "scheduled", "notstarted", "not_started", "upcoming", "pending"}


def enabled():
    return os.getenv("BLINQ_MATCH_REMINDERS_ENABLED", "").lower() == "true" and webpush_config()["enabled"]


def _time(value):
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return result.astimezone(timezone.utc) if result.tzinfo else None
    except (ValueError, TypeError, OverflowError):
        return None


def _heartbeat(table):
    return _get_subscription_row(table, "meta", "heartbeat") or {}


def readiness(*, now=None):
    ready = False
    if enabled():
        try:
            row = _heartbeat(_table(REMINDER_TABLE))
            stamp = _time(row.get("checked_at"))
            now = now or datetime.now(timezone.utc)
            ready = (
                stamp is not None and 0 <= (now - stamp).total_seconds() <= TICK_FRESH_SECONDS
                and row.get("consecutive_ticks", 0) >= 3 and row.get("healthy") is True
            )
        except Exception:
            pass
    return {"ready": ready, "default_lead": REMINDER_DEFAULT, "lead_options": list(REMINDER_LEADS)}


def record_tick(table, now, healthy):
    previous = _heartbeat(table)
    prior = _time(previous.get("checked_at"))
    elapsed = (now - prior).total_seconds() if prior else None
    if elapsed is not None and elapsed < 0:
        return
    if healthy and previous.get("healthy") and elapsed is not None and elapsed < 15:
        return  # concurrent repeats are not proof of scheduler cadence
    count = (min(3, previous.get("consecutive_ticks", 0) + 1)
             if healthy and previous.get("healthy") and elapsed is not None and elapsed <= TICK_FRESH_SECONDS
             else int(bool(healthy)))
    fields = {"PartitionKey": "meta", "RowKey": "heartbeat", "checked_at": now.isoformat(),
              "healthy": healthy, "consecutive_ticks": count}
    table.upsert_entity(fields, mode="replace")
    if _heartbeat(table).get("checked_at") != fields["checked_at"]:
        raise AdminStorageUnavailable("Reminder worker heartbeat readback mismatch")


def status_fresh(snapshot, now):
    if not isinstance(snapshot, dict) or snapshot.get("degraded") or snapshot.get("budget_paused"):
        return False
    stamp = _time(snapshot.get("updated_at"))
    return (stamp is not None and timedelta(0) <= now - stamp <= MAX_MATCH_STATUS_AGE
            and isinstance(snapshot.get("statuses"), dict)
            and isinstance(snapshot.get("schedule_updates"), dict))


def _event_status(row):
    return str(row.get("status") or row.get("match_status") or "").lower().strip().replace(" ", "")


def _when(row):
    return _time(row.get("scheduled_at") or row.get("start_at") or row.get("start_time") or row.get("date"))


def authorized_fixtures(feed, snapshot, now):
    """Deduplicate authorized fixture identities, preferring verified reschedules.

    If two authorized copies disagree on start, prefer independently verified
    schedule only. Never include a known live/terminal/started event.
    """
    raw_statuses = snapshot["statuses"]
    updates = snapshot["schedule_updates"]
    grouped = {}
    for key, category in SECTIONS.items():
        for row in feed.get(key) or []:
            if isinstance(row, dict) and (key != "ace_picks" or row.get("market") == "aces"):
                event = str(row.get("event_id") or "").strip()
                if 0 < len(event) <= 128:
                    grouped.setdefault(event, []).append((category, row))
    for event, items in grouped.items():
        categories, rows = zip(*items)
        status = raw_statuses.get(event) or {}
        update = updates.get(event) or {}
        if not isinstance(status, dict) or not isinstance(update, dict):
            continue
        if (_event_status(status) not in _SCHEDULED or _event_status(update) not in _SCHEDULED
                or status.get("actual_start_at") or status.get("actual_start")
                or any(row.get("runtime_match_started") or row.get("actual_start_at")
                       or _event_status(row) not in _SCHEDULED for row in rows)):
            continue
        verified = _fresh_verified_schedule(update, now=now)
        clocks = {_when(row) for row in rows} - {None}
        start = _time(verified["scheduled_at"]) if verified else next(iter(clocks)) if len(clocks) == 1 else None
        if start is None or start <= now:
            continue
        names = [str((rows[0].get(p) or {}).get("name") or "").strip()
                 if isinstance(rows[0].get(p), dict) else "" for p in ("player1", "player2")]
        yield event, start, " – ".join(n[:65] for n in names) if all(names) else "", tuple(dict.fromkeys(categories))


def due(start, lead, now):
    if type(lead) is not int or lead not in REMINDER_LEADS or now >= start:
        return False
    seconds = (start - now).total_seconds()
    if lead == 0:
        return seconds <= ZERO_START_WINDOW_SECONDS  # near planned start, never after it
    return 0 <= lead * 60 - seconds < DUE_WINDOW_SECONDS


def _sender(subscription, payload, ttl):
    from pywebpush import webpush

    webpush(
        subscription_info=subscription, data=json.dumps(payload, ensure_ascii=False),
        vapid_private_key=str(os.getenv("BLINQ_WEBPUSH_PRIVATE_KEY") or "").strip(),
        vapid_claims={"sub": str(os.getenv("BLINQ_WEBPUSH_SUBJECT") or "").strip()},
        ttl=ttl, timeout=2.5,
    )


def _delivery_key(uid, event, lead):
    return hashlib.sha256(f"{uid}\0{event}\0{lead}".encode()).hexdigest()


def dispatch(*, now, load_source, authorize, snapshot, prefs, receipts, send=_sender,
             clock=lambda: datetime.now(timezone.utc)):
    counts = {"due": 0, "delivered_to_push_service": 0, "duplicates": 0, "blocked": 0,
              "failed": 0, "retired": 0, "capacity_limited": 0, "provider_requests": 0}
    candidates = []
    deadline = time.monotonic() + MAX_WORK_SECONDS
    if not status_fresh(snapshot, now):
        return {**counts, "status": "match_status_unavailable"}
    source = load_source()
    if not source or source.get("stale") is not False:
        return {**counts, "status": "fixture_feed_stale"}
    if not any(due(start, lead, now) for _, start, _, _ in authorized_fixtures(source, snapshot, now)
               for lead in REMINDER_LEADS):
        return {**counts, "status": "ok"}
    rows = prefs.query_entities(query_filter="PartitionKey eq 'reminder' and enabled eq true")
    cache = {}
    for i, row in enumerate(rows):
        if i >= MAX_ENDPOINTS or time.monotonic() >= deadline:
            counts["capacity_limited"] += 1
            break
        uid, endpoint_key, lead = row.get("user_id"), row.get("RowKey"), row.get("lead_minutes")
        if (row.get("enabled") is not True or not isinstance(uid, str) or not uid
                or endpoint_key != reminder_account_key(uid)
                or type(lead) is not int or lead not in REMINDER_LEADS):
            continue
        if uid not in cache:
            try:
                view = authorize(uid, source)
            except AdminStorageUnavailable:
                counts["blocked"] += 1
                continue
            cache[uid] = list(authorized_fixtures(view, snapshot, now)) if view is not None else []
        for event, start, names, categories in cache[uid]:
            if due(start, lead, now):
                candidates.append((start, endpoint_key, uid, event, names, lead, categories))
    candidates.sort()
    counts["due"] = len(candidates)

    def send_one(item):
        start, endpoint_key, uid, event, names, lead, categories = item
        instant = clock()
        if time.monotonic() >= deadline or not due(start, lead, instant):
            return "capacity_limited", False
        try:
            current = _get_subscription_row(prefs, "reminder", endpoint_key)
            if (not current or current.get("enabled") is not True or current.get("user_id") != uid
                    or current.get("lead_minutes") != lead):
                return "blocked", False
            token = _clean_subscription(_subscription_from_row(current))
            key = _delivery_key(uid, event, lead)
            receipts.create_entity({
                "PartitionKey": "receipt", "RowKey": key, "claimed_at": instant.isoformat(),
            })
        except _StorageWriteConflict:
            return "duplicates", False
        except Exception as exc:
            if getattr(exc, "status_code", None) == 409:
                return "duplicates", False
            return "failed", False
        instant = clock()
        if time.monotonic() >= deadline or not due(start, lead, instant):
            return "blocked", False
        ttl = max(0, min(45, int((start - instant).total_seconds()) - 1))
        if ttl <= 0:
            return "blocked", False
        language = current.get("locale") or "sk"
        body, ace_label, _ = COPY.get(language) or COPY["sk"]
        minutes = math.ceil((start - instant).total_seconds() / 60)
        if lead != 0:
            body = MINUTE_COPY.get(language, MINUTE_COPY["sk"]).format(minutes)
        labels = " / ".join(ace_label if label == "ACES" else label for label in categories)
        try:
            send(token, {
                "type": "match_reminder", "title": f"{names or 'BlinQ'} · {labels}",
                "body": body, "url": "/?blinq_match=" + quote(event, safe="") + "#predictions",
                "tag": "blinq-match-" + key[:32], "expires_at": start.isoformat(),
            }, ttl)
            return "delivered_to_push_service", True
        except Exception as exc:
            if _retire_expired(prefs, current, exc):
                return "retired", True
            return "failed", True  # ambiguous: retain the claim, never send twice

    # Reserve room for at most one actual push per in-flight item. After a
    # create conflict (or disabled account), that slot is available to later
    # candidates on this tick. The check cap and deadline bound such skips.
    inspected = attempted = 0
    check_limit = min(len(candidates), MAX_CANDIDATE_CHECKS)
    with ThreadPoolExecutor(max_workers=MAX_SEND_WORKERS, thread_name_prefix="blinq-reminder") as pool:
        while inspected < check_limit and attempted < MAX_ATTEMPTS and time.monotonic() < deadline:
            batch = min(MAX_SEND_WORKERS, check_limit - inspected, MAX_ATTEMPTS - attempted)
            window = candidates[inspected:inspected + batch]
            inspected += len(window)
            for outcome, sent in pool.map(send_one, window):
                counts[outcome] += 1
                attempted += int(sent)
    counts["capacity_limited"] += len(candidates) - inspected
    return {**counts, "status": "capacity_limited" if counts["capacity_limited"] else "ok"}


def _retire_expired(prefs, current, exc):
    if getattr(getattr(exc, "response", None), "status_code", None) not in {404, 410}:
        return False
    key = current["RowKey"]
    try:
        # A concurrently re-registered or transferred browser endpoint is
        # not the consent record on which this push was attempted.
        if _get_subscription_row(prefs, "reminder", key) == current:
            replacement = {"PartitionKey": "reminder", "RowKey": key, "user_id": current["user_id"],
                           "enabled": False, "lead_minutes": current["lead_minutes"]}
            etag = (getattr(current, "metadata", None) or {}).get("etag")
            if etag is None:  # simple local/fake stores only
                prefs.upsert_entity(replacement, mode="replace")
            else:
                from azure.core import MatchConditions
                prefs.update_entity({**replacement, "endpoint": "", "keys_json": ""},
                                    mode="merge", etag=etag, match_condition=MatchConditions.IfNotModified)
    except Exception:
        return False
    return True


def send_test(*, user_id, endpoint, now=None, send=_sender):
    now = now or datetime.now(timezone.utc)
    key = reminder_account_key(user_id)
    prefs, receipts = _table(PUSH_TABLE), _table(REMINDER_TABLE)
    row = _get_subscription_row(prefs, "reminder", key)
    if not row or row.get("enabled") is not True or row.get("user_id") != user_id or row.get("endpoint") != endpoint:
        return "not_enabled"
    scope = hashlib.sha256(f"{key}:{int(now.timestamp()) // 60}".encode()).hexdigest()
    try:
        receipts.create_entity({"PartitionKey": "test", "RowKey": scope, "claimed_at": now.isoformat()})
    except Exception as exc:
        if isinstance(exc, _StorageWriteConflict) or getattr(exc, "status_code", None) == 409:
            return "try_next_minute"
        raise
    _, _, title = COPY.get(row.get("locale")) or COPY["sk"]
    try:
        send(_clean_subscription(_subscription_from_row(row)), {
            "type": "match_reminder_test", "title": title, "url": "/#predictions",
            "tag": "blinq-match-reminder-test", "expires_at": (now + timedelta(seconds=45)).isoformat(),
        }, 45)
        return "accepted_by_push_service"
    except Exception as exc:
        return "subscription_expired" if _retire_expired(prefs, row, exc) else "not_sent"
