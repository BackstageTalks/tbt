"""Non-authentication BlinQ account metadata and append-only audit storage.

Firebase custom claims are reserved for authorization only. User profile fields,
payment references and audit history live in Azure Table Storage so they cannot
race with membership/role claim updates or leak into Firebase ID tokens.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import re
import uuid

from .admin_storage import AdminStorageUnavailable, _table


ACCOUNT_TABLE = "BlinQAccounts"
AUDIT_TABLE = "BlinQAccountAudit"
ACTIVITY_TABLE = "BlinQAccountEvents"
ACTIVITY_SETTINGS_TABLE = "BlinQAccountActivitySettings"
TG_CLEANUP_TABLE = "BlinQTgCleanup"
_TELEGRAM_RE = re.compile(r"^@?[A-Za-z0-9_]{5,32}$")


def _key(user_id: object) -> str:
    text = str(user_id or "").strip()
    if not text or len(text) > 256:
        raise ValueError("Invalid user id")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _not_found(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None)
    name = exc.__class__.__name__.lower()
    return status == 404 or "resourcenotfound" in name or isinstance(exc, KeyError)




def _decode_daily_access_allocations(value: object) -> dict[str, list[str]]:
    if not value:
        return {}
    try:
        raw = json.loads(str(value))
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, list[str]] = {}
    for section, items in raw.items():
        if not isinstance(items, list):
            continue
        clean = []
        for item in items[:20]:
            text = str(item or "").strip()
            if text and len(text) <= 96 and text not in clean:
                clean.append(text)
        name = str(section or "")[:32]
        if name:
            out[name] = clean
    return out


def save_daily_access_allocations(user_id: object, *, day: str, allocations: dict[str, list[str]]) -> dict:
    """Persist the current betting-day random entitlement allocation.

    One compact row per account is enough because only the current BlinQ betting
    day matters. Replacing yesterday's allocation is intentional.
    """
    uid = str(user_id or "").strip()
    key = _key(uid)
    day = str(day or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise ValueError("Invalid daily access day")
    clean = _decode_daily_access_allocations(json.dumps(allocations or {}, ensure_ascii=False))
    now = datetime.now(timezone.utc).isoformat()
    entity = {
        "PartitionKey": "account",
        "RowKey": key,
        "user_id": uid,
        "daily_access_day": day,
        "daily_access_allocations_json": json.dumps(clean, ensure_ascii=False, separators=(",", ":")),
        "daily_access_updated_at": now,
    }
    try:
        _table(ACCOUNT_TABLE).upsert_entity(entity, mode="merge")
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to save daily access allocation") from exc
    return load_account_metadata(uid)


# Presentation preferences only. This registry mirrors the existing real
# header controls; it never grants access to a route or modifies Admin rules.
NAVIGATION_IDS = ("tennis", "results", "bracket", "compare", "projects", "live", "upgrade", "tt", "hb", "info")
_NAV_MAX_REVISION = 2**53 - 1


class NavigationPreferenceConflict(ValueError):
    def __init__(self, current):
        super().__init__("navigation_preference_conflict")
        self.current = current


def _navigation_ids(value):
    if not isinstance(value, list) or len(value) > 32:
        raise ValueError("Invalid navigation preference list")
    if any(type(item) is not str or len(item) > 32 for item in value):
        raise ValueError("Invalid navigation preference identifier")
    # Ignore retired/unknown identifiers, never interpret them as routes.
    return list(dict.fromkeys(item for item in value if item in NAVIGATION_IDS))


def normalize_navigation_update(value):
    if not isinstance(value, dict) or set(value) != {"version", "expected_revision", "reset", "order", "hidden"}:
        raise ValueError("Invalid navigation preference schema")
    revision = value["expected_revision"]
    if type(value["version"]) is not int or value["version"] != 1 or type(revision) is not int or not 0 <= revision < _NAV_MAX_REVISION or type(value["reset"]) is not bool:
        raise ValueError("Invalid navigation preference version or revision")
    order, hidden = _navigation_ids(value["order"]), _navigation_ids(value["hidden"])
    if value["reset"]:
        if value["order"] or value["hidden"]:
            raise ValueError("Navigation reset must not specify icons")
        order, hidden = [], []
    else:
        # Keep user order, append newly supported IDs deterministically.
        order += [item for item in NAVIGATION_IDS if item not in order]
    return {"version": 1, "expected_revision": revision, "reset": value["reset"], "order": order, "hidden": hidden}


def _decode_navigation(value):
    if value in (None, ""):
        return {"version": 1, "revision": 0, "reset": True, "order": [], "hidden": []}
    try:
        raw = json.loads(value)
        if not isinstance(raw, dict) or set(raw) != {"version", "revision", "reset", "order", "hidden"}:
            return None
        revision = raw["revision"]
        if type(revision) is not int or not 1 <= revision <= _NAV_MAX_REVISION:
            return None
        request = normalize_navigation_update({**{k: v for k, v in raw.items() if k != "revision"},
                                               "expected_revision": min(revision, _NAV_MAX_REVISION - 1)})
        return {"version": 1, "revision": revision, "reset": request["reset"], "order": request["order"], "hidden": request["hidden"]}
    except (TypeError, ValueError):
        # A corrupt saved value is not a default and may not be overwritten
        # on a guessed revision. The frontend keeps the last verified cache.
        return None


def _nav_storage_conflict(exc):
    return getattr(exc, "status_code", None) in (409, 412, 404) or any(
        name in type(exc).__name__.lower() for name in ("resourceexists", "precondition", "conditionnotmet")
    )


def save_navigation_preferences(user_id: object, payload: object) -> dict:
    """Conditional nav-only merge on the authenticated account row.

    Retry unrelated metadata ETag conflicts at most three times; a changed
    navigation revision is never overwritten. No Firebase claims or access
    fields are written. Reset retains an incremented revision tombstone.
    """
    from azure.core import MatchConditions

    uid = str(user_id or "").strip()
    key = _key(uid)
    request = normalize_navigation_update(payload)
    client = _table(ACCOUNT_TABLE)
    for _ in range(3):
        try:
            row = client.get_entity(partition_key="account", row_key=key)
        except Exception as exc:
            if _not_found(exc):
                row = None
            else:
                raise AdminStorageUnavailable("Unable to load navigation preference") from exc
        if row is not None and str(row.get("user_id") or "") != uid:
            raise AdminStorageUnavailable("Account metadata integrity check failed")
        current = _decode_navigation(row.get("navigation_preferences_json") if row is not None else None)
        if current is None:
            raise AdminStorageUnavailable("Stored navigation preference is invalid")
        if request["expected_revision"] != current["revision"]:
            raise NavigationPreferenceConflict(current)
        new = {"version": 1, "revision": current["revision"] + 1,
               "reset": request["reset"], "order": request["order"], "hidden": request["hidden"]}
        entity = {"PartitionKey": "account", "RowKey": key, "user_id": uid,
                  "navigation_preferences_json": json.dumps(new, ensure_ascii=False, separators=(",", ":"), sort_keys=True)}
        try:
            if row is None:
                client.create_entity(entity)
            else:
                etag = getattr(row, "metadata", {}).get("etag")
                if not etag:
                    raise AdminStorageUnavailable("Conditional account metadata storage unavailable")
                client.update_entity(entity, mode="merge", etag=etag, match_condition=MatchConditions.IfNotModified)
        except Exception as exc:
            if _nav_storage_conflict(exc):
                continue
            if isinstance(exc, AdminStorageUnavailable):
                raise
            raise AdminStorageUnavailable("Unable to save navigation preference") from exc
        # Read back from the same authorized row. Another concurrent device
        # may have already advanced the revision; return a conflict rather
        # than claim that stale settings are currently synchronized.
        verified = load_account_metadata(uid)
        persisted = verified.get("navigation_preferences")
        if persisted == new:
            return verified
        if persisted is not None and persisted["revision"] > new["revision"]:
            raise NavigationPreferenceConflict(persisted)
        raise AdminStorageUnavailable("Navigation preference readback mismatch")
    latest = load_account_metadata(uid).get("navigation_preferences")
    if latest is not None and latest["revision"] != request["expected_revision"]:
        raise NavigationPreferenceConflict(latest)
    raise AdminStorageUnavailable("Account metadata changed during navigation save")


def _public_entity(entity: dict | None) -> dict:
    row = entity or {}
    return {
        "telegram_nick": str(row.get("telegram_nick") or "")[:33],
        "navigation_preferences": _decode_navigation(row.get("navigation_preferences_json")),
        "payment_reference": str(row.get("payment_reference") or "")[:120],
        # Admin-only operational metadata. These values are intentionally kept
        # outside Firebase custom claims and are never returned by public_account().
        "tg_private_member": bool(row.get("tg_private_member", False)),
        "tg_cleanup_confirmed_event": str(row.get("tg_cleanup_confirmed_event") or "")[:64],
        "tg_cleanup_confirmed_at": row.get("tg_cleanup_confirmed_at"),
        "admin_note": str(row.get("admin_note") or "")[:500],
        "profile_updated_at": row.get("profile_updated_at"),
        "access_metadata_updated_at": row.get("access_metadata_updated_at"),
        "admin_metadata_updated_at": row.get("admin_metadata_updated_at"),
        "admin_metadata_updated_by": str(row.get("admin_metadata_updated_by") or "")[:256],
        "legal_consent_version": str(row.get("legal_consent_version") or "")[:40],
        "legal_consent_locale": str(row.get("legal_consent_locale") or "")[:8],
        "legal_consent_at": row.get("legal_consent_at"),
        "inactivity_warning_sent_at": row.get("inactivity_warning_sent_at"),
        "inactivity_user_warning_sent_at": row.get("inactivity_user_warning_sent_at"),
        "inactivity_deactivation_warning_sent_at": row.get("inactivity_deactivation_warning_sent_at"),
        "inactivity_warning_for": row.get("inactivity_warning_for"),
        "inactivity_warning_status": row.get("inactivity_warning_status"),
        "inactivity_warning_pending_at": row.get("inactivity_warning_pending_at"),
        "inactivity_expired_at": row.get("inactivity_expired_at"),
        "last_activity_at": row.get("last_activity_at"),
        "subscription_expiry_7_for": row.get("subscription_expiry_7_for"),
        "subscription_expiry_7_sent_at": row.get("subscription_expiry_7_sent_at"),
        "subscription_expiry_7_status": row.get("subscription_expiry_7_status"),
        "subscription_expiry_7_pending_at": row.get("subscription_expiry_7_pending_at"),
        "subscription_expiry_3_for": row.get("subscription_expiry_3_for"),
        "subscription_expiry_3_sent_at": row.get("subscription_expiry_3_sent_at"),
        "subscription_expiry_3_status": row.get("subscription_expiry_3_status"),
        "subscription_expiry_3_pending_at": row.get("subscription_expiry_3_pending_at"),
        # Durable per-user/day entitlement allocation. Stored as JSON in Azure
        # Table so refreshes/reorders cannot reveal a different random pick.
        "daily_access_day": str(row.get("daily_access_day") or "")[:16],
        "daily_access_allocations": _decode_daily_access_allocations(row.get("daily_access_allocations_json")),
        "daily_access_updated_at": row.get("daily_access_updated_at"),
    }


def load_account_metadata(user_id: object) -> dict:
    uid = str(user_id or "").strip()
    key = _key(uid)
    client = _table(ACCOUNT_TABLE)
    try:
        entity = client.get_entity(partition_key="account", row_key=key)
    except Exception as exc:
        if _not_found(exc):
            return _public_entity(None)
        raise AdminStorageUnavailable("Unable to load account metadata") from exc
    # A hash collision is astronomically unlikely, but never return metadata for
    # a different uid if storage is corrupted or manually edited.
    if str(entity.get("user_id") or "") != uid:
        raise AdminStorageUnavailable("Account metadata integrity check failed")
    return _public_entity(entity)


def load_account_metadata_many(user_ids: list[object]) -> dict[str, dict]:
    """Load only requested account rows; never scan the full account partition.

    Azure Table queries exact hashed RowKeys in bounded OR chunks. Firestore uses
    point reads because its compatibility adapter intentionally supports only the
    small query subset BlinQ needs. This keeps Admin pagination proportional to
    the current page rather than the total number of accounts.
    """
    wanted = {str(value or "").strip() for value in user_ids if str(value or "").strip()}
    if not wanted:
        return {}
    if len(wanted) > 500:
        raise ValueError("Too many account metadata rows requested")
    client = _table(ACCOUNT_TABLE)
    found: dict[str, dict] = {}
    try:
        if client.__class__.__name__ == "_FirestoreTableAdapter":
            for uid in wanted:
                try:
                    entity = client.get_entity(partition_key="account", row_key=_key(uid))
                except Exception as exc:
                    if _not_found(exc):
                        continue
                    raise
                if str(entity.get("user_id") or "") == uid:
                    found[uid] = _public_entity(entity)
        else:
            keyed = [(_key(uid), uid) for uid in wanted]
            for offset in range(0, len(keyed), 12):
                chunk = keyed[offset:offset + 12]
                row_filter = " or ".join(f"RowKey eq '{row_key}'" for row_key, _ in chunk)
                query = f"PartitionKey eq 'account' and ({row_filter})"
                for entity in client.query_entities(query_filter=query):
                    uid = str(entity.get("user_id") or "")
                    if uid in wanted:
                        found[uid] = _public_entity(entity)
        return {uid: found.get(uid, _public_entity(None)) for uid in wanted}
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to load account metadata") from exc




def delete_account_metadata(user_id: object) -> None:
    """Delete the single mutable profile row for an account.

    This is intentionally small and does not require an audit/payment ledger.
    Missing rows are treated as already deleted.
    """
    uid = str(user_id or "").strip()
    key = _key(uid)
    client = _table(ACCOUNT_TABLE)
    try:
        client.delete_entity(partition_key="account", row_key=key)
    except Exception as exc:
        if _not_found(exc):
            return
        raise AdminStorageUnavailable("Unable to delete account metadata") from exc


def normalize_profile_update(payload: object) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("Invalid profile update")
    if "navigation_preferences" in payload:
        if set(payload) != {"navigation_preferences"}:
            raise ValueError("Navigation preference update must be isolated")
        return {"navigation_preferences": normalize_navigation_update(payload["navigation_preferences"])}
    allowed = {"telegram_nick", "blinq_avatar_variant", "display_name", "legal_consent_version", "legal_consent_locale"}
    unknown = set(payload) - allowed
    if unknown:
        raise ValueError("Unsupported profile field")

    telegram = str(payload.get("telegram_nick") or "").strip()
    if telegram:
        if not _TELEGRAM_RE.fullmatch(telegram):
            raise ValueError("Telegram username must contain 5–32 letters, digits or underscores")
        if not telegram.startswith("@"):
            telegram = "@" + telegram


    display_name = str(payload.get("display_name") or "").strip()
    if len(display_name) > 80:
        raise ValueError("Display name is too long")

    legal_consent_version = str(payload.get("legal_consent_version") or "").strip()
    if len(legal_consent_version) > 40:
        raise ValueError("Legal consent version is too long")
    legal_consent_locale = str(payload.get("legal_consent_locale") or "").strip().lower()
    if legal_consent_locale and legal_consent_locale not in {"sk", "cz", "en"}:
        raise ValueError("Invalid legal consent locale")

    return {
        "telegram_nick": telegram,
        "display_name": display_name,
        "legal_consent_version": legal_consent_version,
        "legal_consent_locale": legal_consent_locale,
    }


def save_profile_metadata(user_id: object, payload: object) -> dict:
    uid = str(user_id or "").strip()
    key = _key(uid)
    values = normalize_profile_update(payload)
    if "navigation_preferences" in values:
        return save_navigation_preferences(uid, payload["navigation_preferences"])
    if set(payload) == {"blinq_avatar_variant"}:
        return load_account_metadata(uid)
    now = datetime.now(timezone.utc).isoformat()
    entity = {
        "PartitionKey": "account",
        "RowKey": key,
        "user_id": uid,
        "profile_updated_at": now,
    }
    # Profile updates are PATCH-like: changing a display name must not silently
    # wipe Telegram metadata.
    if "telegram_nick" in payload:
        entity["telegram_nick"] = values["telegram_nick"]
    if "legal_consent_version" in payload:
        # The timestamp is server-generated so registration records cannot forge
        # when consent was captured. The version identifies the JSON legal copy.
        entity["legal_consent_version"] = values["legal_consent_version"]
        entity["legal_consent_locale"] = values["legal_consent_locale"] or "sk"
        entity["legal_consent_at"] = now
    client = _table(ACCOUNT_TABLE)
    try:
        client.upsert_entity(entity, mode="merge")
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to save account profile") from exc
    merged = load_account_metadata(uid)
    return {**merged, "display_name": values["display_name"]}



def normalize_admin_metadata_update(payload: object) -> dict:
    """Validate admin-only account operations metadata.

    Telegram verification is deliberately out of scope for v1. The user supplies
    a nickname and the operator manually tracks whether the account is currently
    present in the private Telegram group.
    """
    if not isinstance(payload, dict):
        raise ValueError("Invalid admin metadata update")
    allowed = {"tg_private_member", "admin_note"}
    unknown = set(payload) - allowed
    if unknown:
        raise ValueError("Unsupported admin metadata field")

    values = {}
    if "tg_private_member" in payload:
        if not isinstance(payload.get("tg_private_member"), bool):
            raise ValueError("TG Private membership must be true or false")
        values["tg_private_member"] = payload["tg_private_member"]
    if "admin_note" in payload:
        note = str(payload.get("admin_note") or "").strip()
        if len(note) > 500:
            raise ValueError("Admin note is too long")
        values["admin_note"] = note
    return values


def save_admin_metadata(user_id: object, payload: object, *, actor_id: object = "") -> dict:
    uid = str(user_id or "").strip()
    key = _key(uid)
    values = normalize_admin_metadata_update(payload)
    now = datetime.now(timezone.utc).isoformat()
    entity = {
        "PartitionKey": "account",
        "RowKey": key,
        "user_id": uid,
        "admin_metadata_updated_at": now,
        "admin_metadata_updated_by": str(actor_id or "")[:256],
        **values,
    }
    client = _table(ACCOUNT_TABLE)
    try:
        client.upsert_entity(entity, mode="merge")
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to save account admin metadata") from exc
    return load_account_metadata(uid)


def touch_account_activity(user_id: object, *, at: object = None) -> None:
    """Record server-observed account activity without reading the row first."""
    uid = str(user_id or "").strip()
    stamp = str(at or datetime.now(timezone.utc).isoformat())[:64]
    entity = {
        "PartitionKey": "account",
        "RowKey": _key(uid),
        "user_id": uid,
        "last_activity_at": stamp,
    }
    try:
        _table(ACCOUNT_TABLE).upsert_entity(entity, mode="merge")
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to record account activity") from exc


def save_subscription_notice_state(user_id: object, *, days: int, expires_for: object, sent_at: object = None, status: str = "sent", pending_at: object = None) -> dict:
    """Persist the pending/sent state of one paid-expiry notice.

    The state is tied to the exact membership expiry timestamp.  `pending` is
    written before SMTP; `sent` is written immediately after confirmed SMTP
    delivery.  A leftover pending state is deliberately not resent blindly on
    the next worker run because SMTP may already have accepted the message.
    """
    uid = str(user_id or "").strip()
    if int(days) not in {3, 7}:
        raise ValueError("Unsupported subscription notice window")
    expiry = str(expires_for or "").strip()[:64]
    state = str(status or "").strip().lower()
    if state not in {"pending", "sent", "failed"}:
        raise ValueError("Invalid subscription notice status")
    stamp = str(sent_at or "").strip()[:64]
    pending = str(pending_at or "").strip()[:64]
    if not expiry or (state == "sent" and not stamp):
        raise ValueError("Subscription notice state requires expiry and sent_at for sent status")
    entity = {
        "PartitionKey": "account",
        "RowKey": _key(uid),
        "user_id": uid,
        f"subscription_expiry_{int(days)}_for": expiry,
        f"subscription_expiry_{int(days)}_status": state,
    }
    if pending:
        entity[f"subscription_expiry_{int(days)}_pending_at"] = pending
    if stamp:
        entity[f"subscription_expiry_{int(days)}_sent_at"] = stamp
    try:
        table = _table(ACCOUNT_TABLE)
        if state == "pending":
            # The metadata read by the worker can be stale. Claim atomically
            # before SMTP so two workers cannot both send the same notice.
            from azure.core import MatchConditions
            try:
                current = table.get_entity(partition_key="account", row_key=_key(uid))
            except Exception as exc:
                if not _not_found(exc):
                    raise
                current = None
            if current is not None:
                same_expiry = current.get(f"subscription_expiry_{int(days)}_for") == expiry
                prior_status = current.get(f"subscription_expiry_{int(days)}_status")
                if same_expiry and prior_status in (None, "", "pending", "sent"):
                    return {"notice_claimed": False}
                table.update_entity(entity, mode="merge", etag=current.metadata["etag"],
                                    match_condition=MatchConditions.IfNotModified)
            else:
                table.create_entity(entity)
            return {"notice_claimed": True}
        table.upsert_entity(entity, mode="merge")
    except Exception as exc:
        if state == "pending" and getattr(exc, "status_code", None) in (409, 412):
            return {"notice_claimed": False}
        raise AdminStorageUnavailable("Unable to save subscription notice state") from exc
    return load_account_metadata(uid)


def save_inactivity_state(user_id: object, *, warning_sent_at: object = None, user_warning_sent_at: object = None, deactivation_warning_sent_at: object = None, warning_for: object = None, warning_status: object = None, warning_pending_at: object = None, expired_at: object = None) -> dict:
    """Persist worker-only inactivity markers used to de-duplicate e-mail notices."""
    uid = str(user_id or "").strip()
    key = _key(uid)
    entity = {"PartitionKey": "account", "RowKey": key, "user_id": uid}
    if warning_sent_at is not None:
        entity["inactivity_warning_sent_at"] = str(warning_sent_at or "")[:64]
    if user_warning_sent_at is not None:
        entity["inactivity_user_warning_sent_at"] = str(user_warning_sent_at or "")[:64]
    if deactivation_warning_sent_at is not None:
        entity["inactivity_deactivation_warning_sent_at"] = str(deactivation_warning_sent_at or "")[:64]
    if warning_for is not None:
        entity["inactivity_warning_for"] = str(warning_for or "")[:64]
    if warning_status is not None:
        state = str(warning_status or "").strip().lower()
        if state not in {"pending", "sent", "failed"}:
            raise ValueError("Invalid inactivity warning status")
        entity["inactivity_warning_status"] = state
    if warning_pending_at is not None:
        entity["inactivity_warning_pending_at"] = str(warning_pending_at or "")[:64]
    if expired_at is not None:
        entity["inactivity_expired_at"] = str(expired_at or "")[:64]
    if len(entity) == 3:
        return load_account_metadata(uid)
    try:
        _table(ACCOUNT_TABLE).upsert_entity(entity, mode="merge")
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to save account inactivity state") from exc
    return load_account_metadata(uid)


def record_admin_metadata_audit(*, actor_id: object, target_id: object, before: dict, after: dict) -> None:
    actor = str(actor_id or "").strip()[:256]
    target = str(target_id or "").strip()[:256]
    if not actor or not target:
        raise ValueError("Audit actor and target are required")
    now = datetime.now(timezone.utc)
    before_safe = {
        "tg_private_member": bool((before or {}).get("tg_private_member", False)),
        "admin_note": str((before or {}).get("admin_note") or "")[:500],
    }
    after_safe = {
        "tg_private_member": bool((after or {}).get("tg_private_member", False)),
        "admin_note": str((after or {}).get("admin_note") or "")[:500],
    }
    entity = {
        "PartitionKey": now.strftime("%Y%m"),
        "RowKey": f"{int(now.timestamp()*1000):013d}-{uuid.uuid4().hex}",
        "actor_id": actor,
        "target_id": target,
        "action": "account_admin_metadata_update",
        "outcome": "success",
        "before_json": json.dumps(before_safe, ensure_ascii=False, separators=(",", ":")),
        "after_json": json.dumps(after_safe, ensure_ascii=False, separators=(",", ":")),
        "occurred_at": now.isoformat(),
    }
    client = _table(AUDIT_TABLE)
    try:
        client.create_entity(entity)
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to store account audit record") from exc

def save_payment_reference(user_id: object, value: object, *, actor_id: object = "") -> dict:
    uid = str(user_id or "").strip()
    key = _key(uid)
    reference = str(value or "").strip()
    if len(reference) > 120:
        raise ValueError("Payment reference is too long")
    now = datetime.now(timezone.utc).isoformat()
    entity = {
        "PartitionKey": "account",
        "RowKey": key,
        "user_id": uid,
        "payment_reference": reference,
        "access_metadata_updated_at": now,
        "access_metadata_updated_by": str(actor_id or "")[:256],
    }
    client = _table(ACCOUNT_TABLE)
    try:
        client.upsert_entity(entity, mode="merge")
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to save account access metadata") from exc
    return _public_entity(entity)


def record_access_audit(*, actor_id: object, target_id: object, before: dict, after: dict, outcome: str = "success") -> None:
    actor = str(actor_id or "").strip()[:256]
    target = str(target_id or "").strip()[:256]
    if not actor or not target:
        raise ValueError("Audit actor and target are required")
    now = datetime.now(timezone.utc)
    allowed = ("role", "plan", "status", "expires_at")
    before_safe = {key: before.get(key) for key in allowed}
    after_safe = {key: after.get(key) for key in allowed}
    entity = {
        "PartitionKey": now.strftime("%Y%m"),
        "RowKey": f"{int(now.timestamp()*1000):013d}-{uuid.uuid4().hex}",
        "actor_id": actor,
        "target_id": target,
        "action": "account_access_update",
        "outcome": str(outcome or "success")[:24],
        "before_json": json.dumps(before_safe, ensure_ascii=False, separators=(",", ":")),
        "after_json": json.dumps(after_safe, ensure_ascii=False, separators=(",", ":")),
        "occurred_at": now.isoformat(),
    }
    client = _table(AUDIT_TABLE)
    try:
        client.create_entity(entity)
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to store account audit record") from exc


def record_account_event(*, actor_id: object, target_id: object, action: str,
                         outcome: str, before: dict | None = None,
                         after: dict | None = None) -> None:
    """Append one operational account event to the existing admin-only audit."""
    actor = str(actor_id or "").strip()[:256]
    target = str(target_id or "").strip()[:256]
    if not actor or not target:
        raise ValueError("Audit actor and target are required")
    if action not in {
        "account_email_delivery", "paid_membership_downgraded", "account_access_changed",
        "telegram_cleanup_confirmed", "free_membership_reactivated",
    }:
        raise ValueError("Unsupported operational audit action")
    if outcome not in {"success", "sent", "failed", "pending"}:
        raise ValueError("Unsupported operational audit outcome")
    if action == "free_membership_reactivated" and outcome != "success":
        raise ValueError("Unsupported operational audit outcome")
    if outcome == "pending" and action != "account_email_delivery":
        raise ValueError("Unsupported operational audit outcome")
    allowed = {"email", "subject", "from_plan", "to_plan", "expired_at", "error_type", "telegram_nick"}
    def clean(payload: dict | None) -> dict:
        return {
            key: str(value)[:240]
            for key, value in (payload or {}).items()
            if key in allowed and value is not None
        }
    now = datetime.now(timezone.utc)
    entity = {
        "PartitionKey": now.strftime("%Y%m"),
        "RowKey": f"{int(now.timestamp()*1000):013d}-{uuid.uuid4().hex}",
        "actor_id": actor,
        "target_id": target,
        "action": action,
        "outcome": outcome,
        "before_json": json.dumps(clean(before), ensure_ascii=False, separators=(",", ":")),
        "after_json": json.dumps(clean(after), ensure_ascii=False, separators=(",", ":")),
        "occurred_at": now.isoformat(),
    }
    try:
        _table(ACTIVITY_TABLE).create_entity(entity)
        if action == "paid_membership_downgraded" and outcome == "success":
            clean_after = clean(after)
            _table(TG_CLEANUP_TABLE).upsert_entity({
                "PartitionKey": "pending", "RowKey": _key(target),
                "target_id": target, "event_id": entity["RowKey"],
                "email": str(clean_after.get("email") or "")[:240],
                "telegram_nick": str(clean_after.get("telegram_nick") or "")[:40],
                "from_plan": str(clean_after.get("from_plan") or "")[:20],
                "expired_at": str(clean_after.get("expired_at") or "")[:64],
                "occurred_at": now.isoformat(), "status": "pending",
            }, mode="merge")
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to store account activity event") from exc



def _activity_months(now: datetime, months: int = 13):
    year, month = now.year, now.month
    for _ in range(months):
        yield f"{year:04d}{month:02d}"
        month -= 1
        if month == 0:
            month, year = 12, year - 1


def account_activity_settings() -> dict:
    """Admin-only operational log retention; immutable access audit is separate."""
    try:
        row = _table(ACTIVITY_SETTINGS_TABLE).get_entity(
            partition_key="global", row_key="settings"
        )
    except Exception as exc:
        if _not_found(exc):
            return {"retention_days": 90}
        raise AdminStorageUnavailable("Unable to load account activity settings") from exc
    days = int(row.get("retention_days") or 90)
    return {"retention_days": max(7, min(365, days))}


def save_account_activity_settings(days: object) -> dict:
    try:
        days = int(days)
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid retention days") from exc
    if days not in {7, 14, 30, 60, 90, 180, 365}:
        raise ValueError("Unsupported retention period")
    try:
        _table(ACTIVITY_SETTINGS_TABLE).upsert_entity({
            "PartitionKey": "global", "RowKey": "settings", "retention_days": days,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }, mode="merge")
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to save account activity settings") from exc
    return {"retention_days": days}


def _load_activity_rows(*, target_id: str = "", all_history: bool = False) -> list[dict]:
    client = _table(ACTIVITY_TABLE)
    rows = []
    try:
        if all_history:
            batches = [client.query_entities()]
        else:
            batches = [client.query_entities(query_filter=f"PartitionKey eq '{month}'")
                       for month in _activity_months(datetime.now(timezone.utc))]
        for batch in batches:
            for row in batch:
                if target_id and str(row.get("target_id") or "") != target_id:
                    continue
                rows.append(row)
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to load account activity") from exc
    return rows


def list_pending_telegram_cleanup() -> list[dict]:
    """Pending Telegram removals live outside purgeable event history."""
    try:
        rows = _table(TG_CLEANUP_TABLE).query_entities(
            query_filter="PartitionKey eq 'pending'"
        )
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to load pending Telegram cleanup") from exc
    return sorted([
        {
            "target_id": str(row.get("target_id") or ""),
            "event_id": str(row.get("event_id") or ""),
            "email": str(row.get("email") or ""),
            "telegram_nick": str(row.get("telegram_nick") or ""),
            "from_plan": str(row.get("from_plan") or ""),
            "expired_at": str(row.get("expired_at") or ""),
            "occurred_at": str(row.get("occurred_at") or ""),
        }
        for row in rows if row.get("status") == "pending"
    ], key=lambda item: item["occurred_at"], reverse=True)


def list_account_activity(*, limit: int = 500) -> dict:
    limit = max(1, min(1000, int(limit)))
    settings = account_activity_settings()
    cutoff = datetime.now(timezone.utc).timestamp() - settings["retention_days"] * 86400
    rows = _load_activity_rows()
    items = []
    for row in rows:
        occurred = str(row.get("occurred_at") or "")
        try:
            dt = datetime.fromisoformat(occurred.replace("Z", "+00:00"))
            if dt.timestamp() < cutoff:
                continue
        except ValueError:
            continue
        def parse(field):
            try:
                payload = json.loads(str(row.get(field) or "{}"))
                return payload if isinstance(payload, dict) else {}
            except (ValueError, TypeError):
                return {}
        items.append({
            "id": str(row.get("RowKey") or ""),
            "target_id": str(row.get("target_id") or ""),
            "actor_id": str(row.get("actor_id") or ""),
            "action": str(row.get("action") or ""),
            "outcome": str(row.get("outcome") or ""),
            "occurred_at": occurred,
            "before": parse("before_json"),
            "after": parse("after_json"),
        })
    items.sort(key=lambda item: (item["occurred_at"], item["id"]), reverse=True)
    return {"items": items[:limit], "total": len(items), "settings": settings,
            "tg_pending": list_pending_telegram_cleanup()}


def prune_account_activity(*, all_events: bool = False) -> dict:
    """Remove only operational event rows; the immutable account audit is untouched."""
    if not isinstance(all_events, bool):
        raise ValueError("Invalid event removal option")
    days = account_activity_settings()["retention_days"]
    cutoff = datetime.now(timezone.utc).timestamp() - days * 86400
    removed = 0
    client = _table(ACTIVITY_TABLE)
    for row in _load_activity_rows(all_history=True):
        try:
            ts = datetime.fromisoformat(str(row.get("occurred_at") or "").replace("Z", "+00:00")).timestamp()
        except ValueError:
            continue
        if all_events or ts < cutoff:
            try:
                client.delete_entity(partition_key=row["PartitionKey"], row_key=row["RowKey"])
                removed += 1
            except Exception as exc:
                raise AdminStorageUnavailable("Unable to remove account activity") from exc
    return {"deleted": removed}


def confirm_telegram_cleanup(user_id: object, *, event_id: str, actor_id: str, user_exists: bool = True) -> dict:
    """Confirm manual Telegram removal for the latest downgrade of this account."""
    uid = str(user_id or "").strip()
    key = _key(uid)
    event_id = str(event_id or "").strip()
    if not re.fullmatch(r"\d{13}-[a-f0-9]{32}", event_id):
        raise ValueError("Invalid cleanup event ID")
    actor = str(actor_id or "").strip()
    if not actor:
        raise ValueError("Missing cleanup actor")
    client = _table(TG_CLEANUP_TABLE)
    try:
        row = client.get_entity(partition_key="pending", row_key=key)
    except Exception as exc:
        if _not_found(exc):
            raise ValueError("Cleanup request no longer exists") from exc
        raise AdminStorageUnavailable("Unable to verify cleanup request") from exc
    if str(row.get("target_id") or "") != uid or str(row.get("event_id") or "") != event_id:
        raise ValueError("Cleanup event is no longer current")
    if str(row.get("status") or "") == "done":
        return {"target_id": uid, "event_id": event_id, "confirmed_at": row.get("confirmed_at")}
    if str(row.get("status") or "") != "pending":
        raise ValueError("Cleanup request is not pending")
    now = datetime.now(timezone.utc).isoformat()
    try:
        if user_exists:
            _table(ACCOUNT_TABLE).upsert_entity({
                "PartitionKey": "account", "RowKey": key, "user_id": uid,
                "tg_private_member": False, "tg_cleanup_confirmed_event": event_id,
                "tg_cleanup_confirmed_at": now, "tg_cleanup_confirmed_by": actor[:256],
            }, mode="merge")
        client.upsert_entity({
            "PartitionKey": "pending", "RowKey": key,
            "status": "done", "confirmed_at": now,
            "confirmed_by": actor[:256],
        }, mode="merge")
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to save Telegram cleanup confirmation") from exc
    return {"target_id": uid, "event_id": event_id, "confirmed_at": now}


PAYMENTS_TABLE = "BlinQPayments"


def _safe_iso(value: object, *, required: bool = False) -> str:
    text = str(value or "").strip()
    if not text:
        if required:
            raise ValueError("Date is required")
        return ""
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Invalid date") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()


def normalize_manual_payment(payload: object) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("Invalid payment")
    amount_raw = payload.get("amount")
    try:
        amount = round(float(amount_raw), 2)
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid payment amount") from exc
    if amount < 0 or amount > 1_000_000:
        raise ValueError("Invalid payment amount")
    currency = str(payload.get("currency") or "EUR").strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise ValueError("Invalid payment currency")
    plan = str(payload.get("plan") or "").strip().lower()
    if plan not in {"rookie", "pro", "elite", "legend", "goat", "admin", "other"}:
        raise ValueError("Invalid payment plan")
    reference = str(payload.get("reference") or "").strip()[:120]
    note = str(payload.get("note") or "").strip()[:500]
    status = str(payload.get("status") or "confirmed").strip().lower()
    if status not in {"confirmed", "pending", "refunded", "cancelled"}:
        raise ValueError("Invalid payment status")
    return {
        "amount": amount,
        "currency": currency,
        "plan": plan,
        "reference": reference,
        "note": note,
        "status": status,
        "paid_at": _safe_iso(payload.get("paid_at") or datetime.now(timezone.utc).isoformat(), required=True),
        "valid_from": _safe_iso(payload.get("valid_from")),
        "valid_until": _safe_iso(payload.get("valid_until")),
    }


def record_manual_payment(user_id: object, payload: object, *, actor_id: object = "") -> dict:
    uid = str(user_id or "").strip()
    _key(uid)
    actor = str(actor_id or "").strip()[:256]
    if not actor:
        raise ValueError("Payment actor is required")
    values = normalize_manual_payment(payload)
    now = datetime.now(timezone.utc)
    payment_id = f"pay_{now.strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:10]}"
    entity = {
        "PartitionKey": f"user:{_key(uid)}",
        "RowKey": f"{int(now.timestamp()*1000):013d}-{uuid.uuid4().hex}",
        "payment_id": payment_id,
        "user_id": uid,
        "actor_id": actor,
        "created_at": now.isoformat(),
        **values,
    }
    try:
        _table(PAYMENTS_TABLE).create_entity(entity)
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to store manual payment") from exc
    # Keep the most recent reference on the account row for quick filtering.
    if values.get("reference"):
        save_payment_reference(uid, values["reference"], actor_id=actor)
    return {k: v for k, v in entity.items() if k not in {"PartitionKey", "RowKey"}}


def list_manual_payments(user_id: object, *, limit: int = 100) -> list[dict]:
    uid = str(user_id or "").strip()
    key = _key(uid)
    limit = max(1, min(500, int(limit)))
    try:
        rows = list(_table(PAYMENTS_TABLE).query_entities(query_filter=f"PartitionKey eq 'user:{key}'"))
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to load manual payments") from exc
    rows.sort(key=lambda row: str(row.get("created_at") or row.get("paid_at") or ""), reverse=True)
    out = []
    for row in rows[:limit]:
        if str(row.get("user_id") or "") != uid:
            continue
        out.append({
            "payment_id": str(row.get("payment_id") or ""),
            "user_id": uid,
            "actor_id": str(row.get("actor_id") or ""),
            "amount": float(row.get("amount") or 0),
            "currency": str(row.get("currency") or "EUR"),
            "plan": str(row.get("plan") or ""),
            "reference": str(row.get("reference") or ""),
            "note": str(row.get("note") or ""),
            "status": str(row.get("status") or "confirmed"),
            "paid_at": row.get("paid_at"),
            "valid_from": row.get("valid_from"),
            "valid_until": row.get("valid_until"),
            "created_at": row.get("created_at"),
        })
    return out


def list_account_audit(*, target_id: object = "", limit: int = 100, months: int = 12) -> list[dict]:
    """Return recent access/admin audit records for the admin UI."""
    target = str(target_id or "").strip()
    limit = max(1, min(500, int(limit)))
    months = max(1, min(36, int(months)))
    now = datetime.now(timezone.utc)
    month_keys = []
    year, month = now.year, now.month
    for _ in range(months):
        month_keys.append(f"{year:04d}{month:02d}")
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    rows = []
    client = _table(AUDIT_TABLE)
    try:
        for partition in month_keys:
            for row in client.query_entities(query_filter=f"PartitionKey eq '{partition}'"):
                if target and str(row.get("target_id") or "") != target:
                    continue
                rows.append(row)
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to load account audit") from exc
    rows.sort(key=lambda row: str(row.get("occurred_at") or ""), reverse=True)
    result = []
    for row in rows[:limit]:
        def parse_json(field):
            try:
                value = json.loads(str(row.get(field) or "{}"))
                return value if isinstance(value, dict) else {}
            except ValueError:
                return {}
        result.append({
            "event_id": str(row.get("RowKey") or ""),
            "actor_id": str(row.get("actor_id") or ""),
            "target_id": str(row.get("target_id") or ""),
            "action": str(row.get("action") or ""),
            "outcome": str(row.get("outcome") or ""),
            "occurred_at": row.get("occurred_at"),
            "before": parse_json("before_json"),
            "after": parse_json("after_json"),
        })
    return result
