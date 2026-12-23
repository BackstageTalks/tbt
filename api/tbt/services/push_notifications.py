"""Browser Web Push subscriptions with per-message membership audiences."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import ipaddress
import json
import logging
import os
from urllib.parse import urlparse

from .admin_storage import AdminStorageUnavailable, _table

PUSH_TABLE = "BlinQPushSubscriptions"
PUSH_CHANNELS = {"insights": "push", "match_reminders": "reminder", "offers": "offer", "tt": "tt", "hb": "hb"}
REMINDER_LEADS = (0, 15, 30, 60)
REMINDER_DEFAULT = 15


def _channel_partition(channel: str) -> str:
    if not isinstance(channel, str) or channel not in PUSH_CHANNELS:
        raise ValueError("Invalid push channel")
    return PUSH_CHANNELS[channel]


def reminder_account_key(user_id: str) -> str:
    return hashlib.sha256(user_id.encode("utf-8")).hexdigest()


def _endpoint_key(endpoint: str) -> str:
    if not endpoint or len(endpoint) > 4096:
        raise ValueError("Invalid push endpoint")
    return _subscription_row_key(endpoint)
_MEMBERSHIP_LEVELS = {"rookie", "pro", "elite", "legend", "goat"}
_DEFAULT_PUSH_EXACT_HOSTS = {
    "fcm.googleapis.com",
    "updates.push.services.mozilla.com",
    "push.services.mozilla.com",
    "web.push.apple.com",
}
_DEFAULT_PUSH_SUFFIXES = {"notify.windows.com"}


def webpush_config() -> dict:
    public_key = str(os.getenv("BLINQ_WEBPUSH_PUBLIC_KEY") or "").strip()
    private_key = str(os.getenv("BLINQ_WEBPUSH_PRIVATE_KEY") or "").strip()
    subject = str(os.getenv("BLINQ_WEBPUSH_SUBJECT") or "").strip()
    enabled = bool(public_key and private_key and subject and (subject.startswith("mailto:") or subject.startswith("https://")))
    return {
        "enabled": enabled,
        "public_key": public_key if enabled else "",
        "subject_configured": bool(subject),
        "keys_configured": bool(public_key and private_key),
    }


def _subscription_row_key(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode("utf-8")).hexdigest()



def _push_host_allowed(host: str) -> bool:
    host = str(host or "").strip().lower().rstrip(".")
    exact = set(_DEFAULT_PUSH_EXACT_HOSTS)
    suffixes = set(_DEFAULT_PUSH_SUFFIXES)
    for raw in str(os.getenv("BLINQ_WEBPUSH_ALLOWED_HOSTS") or "").split(","):
        item = raw.strip().lower().rstrip(".")
        if not item:
            continue
        if item.startswith("*."):
            suffixes.add(item[2:])
        else:
            exact.add(item)
    if host in exact:
        return True
    return any(host.endswith("." + suffix) for suffix in suffixes)

def _clean_subscription(payload: object) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("Invalid push subscription")
    endpoint = str(payload.get("endpoint") or "").strip()
    parsed = urlparse(endpoint)
    host = str(parsed.hostname or "").strip().lower().rstrip(".")
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password or not host or len(endpoint) > 4096:
        raise ValueError("Invalid push endpoint")
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Invalid push endpoint")
    try:
        address = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        address = None
    if address is not None and (
        address.is_private or address.is_loopback or address.is_link_local
        or address.is_multicast or address.is_reserved or address.is_unspecified
    ):
        raise ValueError("Invalid push endpoint")
    if not _push_host_allowed(host):
        raise ValueError("Unsupported push endpoint host")
    keys = payload.get("keys") or {}
    if not isinstance(keys, dict):
        raise ValueError("Invalid push encryption keys")
    p256dh = str(keys.get("p256dh") or "").strip()
    auth = str(keys.get("auth") or "").strip()
    if not (20 <= len(p256dh) <= 512 and 8 <= len(auth) <= 256):
        raise ValueError("Invalid push encryption keys")
    return {"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}}


def save_subscription(*, user_id: str, subscription: object, plan: str, status: str,
                      expires_at: object = None, channel: str = "insights", lead_minutes=None, locale="sk") -> dict:
    partition = _channel_partition(channel)
    if channel == "match_reminders" and (type(lead_minutes) is not int or lead_minutes not in REMINDER_LEADS):
        raise ValueError("Invalid match reminder lead")
    clean = _clean_subscription(subscription)
    user_id = str(user_id or "").strip()
    if not user_id:
        raise ValueError("Invalid push user")
    plan = str(plan or "").strip().lower()
    status = str(status or "").strip().lower()
    if plan not in _MEMBERSHIP_LEVELS:
        raise ValueError("Browser push requires an active BlinQ membership")
    if status not in {"active", "lifetime"}:
        raise ValueError("Active BlinQ membership is required for browser push")
    now = datetime.now(timezone.utc).isoformat()
    row = {
        "PartitionKey": partition,
        "RowKey": reminder_account_key(user_id) if channel == "match_reminders" else _subscription_row_key(clean["endpoint"]),
        "user_id": user_id[:256],
        "endpoint": clean["endpoint"],
        "keys_json": json.dumps(clean["keys"], separators=(",", ":")),
        "plan": plan,
        "status": status,
        "expires_at": str(expires_at or "")[:64],
        "updated_at": now,
    }
    if channel == "match_reminders":
        row.update(enabled=True, lead_minutes=lead_minutes, locale=locale if isinstance(locale, str) and locale in {"sk","cz","en","de","pl","hu"} else "sk")
    try:
        _table(PUSH_TABLE).upsert_entity(row, mode="replace")
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to save push subscription") from exc
    return {"ok": True, "subscribed": True, "endpoint_id": row["RowKey"][:16], "updated_at": now}


def _get_subscription_row(client, partition, key):
    try:
        return client.get_entity(partition_key=partition, row_key=key)
    except Exception as exc:
        if isinstance(exc, KeyError) or getattr(exc, "status_code", None) == 404:
            return None
        raise


def subscription_preferences(*, user_id: str, endpoint: str) -> dict:
    key = _endpoint_key(endpoint) if endpoint else None
    default = {"insights": False, "match_reminders": False, "reminder_this_device": False,
               "lead_minutes": REMINDER_DEFAULT}
    try:
        client = _table(PUSH_TABLE)
        if key:
            insight = _get_subscription_row(client, "push", key)
            default["insights"] = bool(insight and insight.get("user_id") == user_id)
            offers = _get_subscription_row(client, "offer", key)
            if offers and offers.get("user_id") == user_id:
                default["offers"] = True
            table_tennis = _get_subscription_row(client, "tt", key)
            if table_tennis and table_tennis.get("user_id") == user_id:
                default["tt"] = True
            handball = _get_subscription_row(client, "hb", key)
            if handball and handball.get("user_id") == user_id:
                default["hb"] = True
        row = _get_subscription_row(client, "reminder", reminder_account_key(user_id))
        lead = row.get("lead_minutes") if row else None
        if row and row.get("user_id") == user_id and type(lead) is int and lead in REMINDER_LEADS:
            default.update(match_reminders=row.get("enabled") is True, lead_minutes=lead,
                           reminder_this_device=bool(endpoint and endpoint == row.get("endpoint")))
        return default
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to load push preferences") from exc


def delete_subscription(*, user_id: str, endpoint: str = "", channel: str | None = None) -> dict:
    user_id = str(user_id or "").strip()
    if not user_id:
        raise ValueError("Invalid push user")
    endpoint = str(endpoint or "").strip()
    partitions = [_channel_partition(channel)] if channel is not None else list(PUSH_CHANNELS.values())
    key = _endpoint_key(endpoint) if endpoint else None
    try:
        client = _table(PUSH_TABLE)
        deleted = 0
        for partition in partitions:
            if partition == "reminder":
                row = _get_subscription_row(client, partition, reminder_account_key(user_id))
                if row and row.get("user_id") == user_id and (channel or not endpoint or row.get("endpoint") == endpoint):
                    client.upsert_entity({
                        "PartitionKey": partition, "RowKey": row["RowKey"], "user_id": user_id,
                        "enabled": False, "lead_minutes": row["lead_minutes"],
                    }, mode="replace")
                    deleted += 1
                continue
            rows = [_get_subscription_row(client, partition, key)] if key else client.query_entities(
                query_filter=f"PartitionKey eq '{partition}'",
            )
            for row in rows:
                if not row or row.get("user_id") != user_id:
                    continue
                client.delete_entity(partition_key=partition, row_key=row["RowKey"])
                deleted += 1
        return {"ok": True, "subscribed": False, "deleted": deleted}
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to delete push subscription") from exc


def sync_push_access(*, user_id: str, plan: str, status: str, expires_at: object = None) -> None:
    """Synchronize the cached push audience after an account access change.

    Revoked/expired/suspended users lose subscriptions immediately. Active users
    keep the endpoint but its cached tier is updated; dispatch still re-checks
    Firebase before sending.
    """
    user_id = str(user_id or "").strip()
    if not user_id:
        return
    next_plan = str(plan or "").strip().lower()
    next_status = str(status or "").strip().lower()
    if next_status == "trial":
        next_plan, next_status = "rookie", "active"
    try:
        client = _table(PUSH_TABLE)
        rows = list(client.query_entities(query_filter="PartitionKey eq 'push'"))
        for row in rows:
            if str(row.get("user_id") or "") != user_id:
                continue
            row_key = str(row.get("RowKey") or "")
            if next_plan not in _MEMBERSHIP_LEVELS or next_status not in {"active", "lifetime"}:
                client.delete_entity(partition_key="push", row_key=row_key)
                continue
            row = dict(row)
            row["plan"] = next_plan
            row["status"] = next_status
            row["expires_at"] = str(expires_at or "")[:64]
            row["updated_at"] = datetime.now(timezone.utc).isoformat()
            client.upsert_entity(row, mode="replace")
    except Exception:
        logging.exception("Unable to sync browser-push access for user %s", user_id)


def _current_push_access(user_id: str) -> tuple[dict | None, bool]:
    """Resolve live Firebase access. Returns (access, identity_missing)."""
    try:
        from ..config import settings
        from .auth import AuthUnavailable, firebase_get_user, public_account
        user = firebase_get_user(settings, user_id)
        if user is None or user.get("firebase_disabled"):
            return None, True
        account = public_account(user, cfg=settings, profile={})
        if account.get("is_admin") or str(account.get("role") or "").lower() == "admin":
            return {"plan": "goat", "status": "lifetime", "expires_at": None}, False
        status = str(account.get("status") or "").lower()
        plan = "rookie" if status == "trial" else str(account.get("plan") or "").lower()
        return {"plan": plan, "status": "active" if status == "trial" else status, "expires_at": account.get("expires_at")}, False
    except AuthUnavailable:
        # Identity outage is fail-closed for delivery, but not a reason to delete
        # a potentially valid endpoint.
        return None, False
    except Exception:
        logging.exception("Unable to resolve current push access for user %s", user_id)
        return None, False

def _row_entitled(row: dict, levels: set[str]) -> bool:
    plan = str(row.get("plan") or "").lower()
    status = str(row.get("status") or "").lower()
    if plan not in levels or plan not in _MEMBERSHIP_LEVELS or status not in {"active", "lifetime"}:
        return False
    expires_at = str(row.get("expires_at") or "").strip()
    if status == "lifetime" or not expires_at:
        return True
    try:
        expiry = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        return expiry > datetime.now(timezone.utc)
    except ValueError:
        return False


def _subscription_from_row(row: dict) -> dict | None:
    try:
        keys = json.loads(str(row.get("keys_json") or "{}"))
    except ValueError:
        return None
    endpoint = str(row.get("endpoint") or "")
    if not endpoint or not isinstance(keys, dict):
        return None
    return {"endpoint": endpoint, "keys": {"p256dh": str(keys.get("p256dh") or ""), "auth": str(keys.get("auth") or "")}}



def _insight_active_now(insight: dict) -> bool:
    if not insight.get("active", True):
        return False
    now = datetime.now(timezone.utc)
    for field, future_blocks in (("active_from", True), ("active_until", False)):
        raw = str(insight.get(field) or "").strip()
        if not raw:
            continue
        try:
            moment = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=timezone.utc)
            moment = moment.astimezone(timezone.utc)
        except ValueError:
            return False
        if future_blocks and moment > now:
            return False
        if not future_blocks and moment <= now:
            return False
    return True

def dispatch_insight_push(insight: dict) -> dict:
    """Best-effort push after durable insight persistence; never blocks INFO/LIVE."""
    config = webpush_config()
    if not config["enabled"] or not isinstance(insight, dict) or not _insight_active_now(insight):
        return {"enabled": bool(config["enabled"]), "sent": 0, "failed": 0, "removed": 0}
    levels = {str(v).lower() for v in (insight.get("levels") or []) if str(v).lower() in _MEMBERSHIP_LEVELS}
    if not levels:
        return {"enabled": True, "sent": 0, "failed": 0, "removed": 0}
    try:
        from pywebpush import webpush, WebPushException
    except ImportError:
        logging.error("pywebpush is not installed; browser push disabled")
        return {"enabled": False, "sent": 0, "failed": 0, "removed": 0}

    try:
        client = _table(PUSH_TABLE)
        rows = list(client.query_entities(query_filter="PartitionKey eq 'push'"))
    except Exception as exc:
        logging.warning("Browser push subscription storage unavailable: %s", exc.__class__.__name__)
        return {"enabled": True, "sent": 0, "failed": 0, "removed": 0, "storage_unavailable": True}

    payload = json.dumps({
        "title": str(insight.get("title") or "BlinQ")[:140],
        "body": str(insight.get("body") or "")[:420],
        "url": str(insight.get("link") or "/#predictions")[:1000],
        "tag": str(insight.get("id") or "blinq-info")[:120],
        "type": str(insight.get("type") or "info")[:40],
        "priority": str(insight.get("priority") or "normal")[:20],
    }, ensure_ascii=False, separators=(",", ":"))
    ttl = 600 if str(insight.get("type") or "") in {"live_watch", "alert", "set2"} else 6 * 3600
    sent = failed = removed = 0
    access_cache = {}
    for row in rows:
        user_id = str(row.get("user_id") or "").strip()
        if not user_id:
            continue
        if user_id not in access_cache:
            access_cache[user_id] = _current_push_access(user_id)
        current_access, identity_missing = access_cache[user_id]
        if identity_missing:
            try:
                client.delete_entity(partition_key="push", row_key=str(row.get("RowKey") or ""))
                removed += 1
            except Exception:
                pass
            continue
        if not current_access or not _row_entitled(current_access, levels):
            continue
        subscription = _subscription_from_row(row)
        if not subscription:
            continue
        try:
            webpush(
                subscription_info=subscription,
                data=payload,
                vapid_private_key=str(os.getenv("BLINQ_WEBPUSH_PRIVATE_KEY") or "").strip(),
                vapid_claims={"sub": str(os.getenv("BLINQ_WEBPUSH_SUBJECT") or "").strip()},
                ttl=ttl,
            )
            sent += 1
        except WebPushException as exc:
            failed += 1
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status in {404, 410}:
                try:
                    client.delete_entity(partition_key="push", row_key=str(row.get("RowKey") or ""))
                    removed += 1
                except Exception:
                    pass
        except Exception:
            failed += 1
    return {"enabled": True, "sent": sent, "failed": failed, "removed": removed}


def push_storage_diagnostics() -> dict:
    config = webpush_config()
    count = None
    storage_available = False
    try:
        rows = list(_table(PUSH_TABLE).query_entities(query_filter="PartitionKey eq 'push'"))
        count = len(rows)
        storage_available = True
    except Exception:
        pass
    return {**config, "storage_available": storage_available, "subscriptions": count}
