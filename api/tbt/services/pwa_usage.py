"""Private, consented standalone-app observations, never member identity or predictions."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import os
import uuid

from .admin_storage import AdminStorageUnavailable, _storage_not_found, _table

TABLE = "BlinQPwaUsage"
PARTITION = "pwa-v1"
PLATFORMS = ("android", "ios", "desktop", "other")
RETENTION_DAYS = 90
MAX_ROWS = 25_000
MIN_WRITE_INTERVAL = timedelta(seconds=60)
WINDOWS = {"online_5m": timedelta(minutes=5), "active_24h": timedelta(days=1),
           "active_7d": timedelta(days=7), "active_30d": timedelta(days=30)}


def enabled():
    return os.getenv("BLINQ_PWA_STATS_ENABLED") == "true"


def _now(when):
    moment = when or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        raise ValueError("Timezone required")
    return moment.astimezone(timezone.utc)


def _stamp(value):
    moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if moment.tzinfo is None:
        raise ValueError("Missing timezone")
    return moment.astimezone(timezone.utc)


def _key(installation):
    try:
        canonical = str(uuid.UUID(installation, version=4))
        if canonical != installation:
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Invalid app instance") from None
    return sha256(("blinq-pwa-v1:" + canonical).encode()).hexdigest()


def _conflict(exc):
    return getattr(exc, "status_code", None) in (409, 412) or type(exc).__name__ in {
        "ResourceExistsError", "AlreadyExists", "_StorageWriteConflict"
    }


def _row(table, key):
    try:
        return table.get_entity(partition_key=PARTITION, row_key=key)
    except Exception as exc:
        if _storage_not_found(exc):
            return None
        raise


def _etag(row):
    version = getattr(row, "metadata", {}).get("etag")
    if version is None:
        raise AdminStorageUnavailable("App telemetry version unavailable")
    return version


def observe(payload, *, now=None, table=None):
    """First observed authenticated app launch; heartbeat changes only last_seen."""
    if not isinstance(payload, dict) or set(payload) != {"instance", "platform", "consent"} or payload["consent"] is not True:
        raise ValueError("Invalid app observation")
    platform = payload["platform"]
    if platform not in PLATFORMS:
        raise ValueError("Invalid app platform")
    key = _key(payload["instance"])
    moment = _now(now)
    if not enabled():
        return False
    try:
        from azure.core import MatchConditions
        client = table if table is not None else _table(TABLE)
        for _ in range(3):
            old = _row(client, key)
            if old and moment - _stamp(old["last_seen"]) < MIN_WRITE_INTERVAL:
                return False
            if old and old.get("platform") not in PLATFORMS:
                raise AdminStorageUnavailable("App telemetry platform invalid")
            entity = {"PartitionKey": PARTITION, "RowKey": key, "platform": platform,
                      "last_seen": moment.isoformat()}
            try:
                if old is None:
                    client.create_entity({**entity, "first_seen": moment.isoformat()})
                else:
                    # No first_seen refresh, and no backwards movement from a delayed request.
                    client.update_entity(entity, mode="merge", etag=_etag(old),
                                         match_condition=MatchConditions.IfNotModified)
                return True
            except Exception as exc:
                if _conflict(exc):
                    continue
                raise
        raise AdminStorageUnavailable("App telemetry write conflict")
    except AdminStorageUnavailable:
        raise
    except Exception as exc:
        raise AdminStorageUnavailable("App telemetry storage unavailable") from exc


def aggregate(*, now=None, table=None):
    """Read-only aggregate. Never return hashed IDs, accounts or individual rows."""
    if not enabled():
        return {"enabled": False, "counts": None}
    moment = _now(now)
    cutoff = moment - timedelta(days=RETENTION_DAYS)
    counts = {name: 0 for name in WINDOWS}
    counts.update(known_90d=0, new_24h=0, new_7d=0, new_30d=0)
    by_platform = {p: 0 for p in PLATFORMS}
    earliest = None
    try:
        client = table if table is not None else _table(TABLE)
        for index, row in enumerate(client.query_entities(query_filter=f"PartitionKey eq '{PARTITION}'"), 1):
            if index > MAX_ROWS:
                raise AdminStorageUnavailable("App telemetry aggregation exceeds bounded scan")
            first, last = _stamp(row["first_seen"]), _stamp(row["last_seen"])
            platform = row["platform"]
            if first > last or last > moment + timedelta(minutes=1) or platform not in PLATFORMS:
                raise AdminStorageUnavailable("Invalid app telemetry row")
            # A concurrent heartbeat during this read can be a few seconds newer.
            first, last = min(first, moment), min(last, moment)
            if last < cutoff:
                continue
            counts["known_90d"] += 1
            earliest = min(earliest, first) if earliest is not None else first
            for key, window in WINDOWS.items():
                counts[key] += int(last >= moment - window)
            for days in (1, 7, 30):
                counts[f"new_{'24h' if days == 1 else str(days)+'d'}"] += int(first >= moment - timedelta(days=days))
            if last >= moment - timedelta(days=30):
                by_platform[platform] += 1
    except AdminStorageUnavailable:
        raise
    except Exception as exc:
        raise AdminStorageUnavailable("App telemetry statistics unavailable") from exc
    return {"enabled": True, "counts": counts, "platform_30d": by_platform,
            "first_observed": earliest.isoformat() if earliest else None,
            "as_of": moment.isoformat(), "retention_days": RETENTION_DAYS}


def prune(*, now=None, table=None):
    """Existing daily account worker only. Delete stale telemetry with exact CAS."""
    if not enabled():
        return {"deleted": 0, "enabled": False}
    cutoff = _now(now) - timedelta(days=RETENTION_DAYS)
    deleted = 0
    try:
        from azure.core import MatchConditions
        client = table if table is not None else _table(TABLE)
        for index, row in enumerate(client.query_entities(query_filter=f"PartitionKey eq '{PARTITION}'"), 1):
            if index > MAX_ROWS:
                return {"deleted": deleted, "complete": False}
            if _stamp(row["last_seen"]) >= cutoff:
                continue
            key = row["RowKey"]
            current = _row(client, key)
            if current is None or _stamp(current["last_seen"]) >= cutoff:
                continue
            try:
                client.delete_entity(partition_key=PARTITION, row_key=key,
                                     etag=_etag(current), match_condition=MatchConditions.IfNotModified)
                deleted += 1
            except Exception as exc:
                if not (_conflict(exc) or _storage_not_found(exc)):
                    raise
        return {"deleted": deleted, "complete": True}
    except AdminStorageUnavailable:
        raise
    except Exception as exc:
        raise AdminStorageUnavailable("App telemetry retention unavailable") from exc
