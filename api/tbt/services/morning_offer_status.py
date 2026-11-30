"""Presentation-only observation of the morning workflow, not issuance authority."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from azure.core import MatchConditions

from .admin_storage import AdminStorageUnavailable, _table
from .feed import _betting_day_key, _parse_utc_timestamp, visible_feed
from .issued_authority import MARKET_KEYS, TABLE, filter_unissued_offers

ZONE = ZoneInfo("Europe/Bratislava")
PARTITION = "morning_refresh"
HEARTBEAT_TTL = timedelta(seconds=90)


def _load(client, day):
    try:
        return client.get_entity(partition_key=PARTITION, row_key=day)
    except Exception as exc:
        if isinstance(exc, KeyError) or getattr(exc, "status_code", None) == 404:
            return None
        raise AdminStorageUnavailable("Morning refresh status unavailable") from exc


def record_refresh(*, child_id, running, now, prior_offer_verified):
    """Use an exact child run id so an older completion cannot close a recovery."""
    day = now.astimezone(ZONE).date().isoformat()
    client = _table(TABLE)
    for _attempt in range(4):
        old = _load(client, day)
        prior_id = old.get("child_id", 0) if old else 0
        if (running and (prior_id > child_id or
                         (prior_id == child_id and old.get("running") is not True))
                or not running and prior_id != child_id):
            return
        old_offer = bool(old and old.get("prior_offer_verified") is True)
        if running and not old_offer:
            old_offer = prior_offer_verified()
        record = {
            "PartitionKey": PARTITION, "RowKey": day, "child_id": child_id,
            "running": running, "prior_offer_verified": old_offer,
            "expires_at": (now + HEARTBEAT_TTL).isoformat(),
        }
        try:
            if old is None:
                client.create_entity(record)
            else:
                etag = getattr(old, "metadata", {}).get("etag")
                if not etag:
                    raise AdminStorageUnavailable("Missing morning refresh status version")
                client.update_entity(record, mode="merge", etag=etag,
                                     match_condition=MatchConditions.IfNotModified)
            return
        except Exception as exc:
            if getattr(exc, "status_code", None) not in (409, 412):
                raise AdminStorageUnavailable("Morning refresh status update failed") from exc
    raise AdminStorageUnavailable("Concurrent morning status updates did not converge")


def prior_offer_was_served(source, now, load_authority):
    """Require exact previous-day daily cards, not a date or an empty old feed."""
    if source.get("ready") is not True or not source.get("generated_at"):
        return False
    stamp = _parse_utc_timestamp(source["generated_at"], "generated_at")
    yesterday = now.astimezone(ZONE).date() - timedelta(days=1)
    prior_day = _betting_day_key(stamp)
    if prior_day != yesterday.isoformat() or stamp > now:
        return False
    prior = filter_unissued_offers(visible_feed(source, now=stamp), load_authority(prior_day))
    return any(prior.get(key) for key in MARKET_KEYS)


def offer_is_preparing(source, current, *, now):
    """Confirmed or unavailable never implies in progress; require live evidence."""
    if (source.get("ready") is not True or source.get("generated_at") is None
            or current.get("publication_authority_status") != "unavailable"
            or any(current.get(key) for key in MARKET_KEYS)):
        return False
    local = now.astimezone(ZONE)
    day = local.date().isoformat()
    if current.get("daily_offer_day") != day or _betting_day_key(now) != day:
        return False
    try:
        stamp = _parse_utc_timestamp(source["generated_at"], "generated_at")
    except (ValueError, TypeError, OverflowError):
        return False
    previous = (local.date() - timedelta(days=1)).isoformat()
    if _betting_day_key(stamp) not in {day, previous} or stamp > now + timedelta(minutes=5):
        return False
    marker = _load(_table(TABLE), day)
    if not marker or marker.get("running") is not True or marker.get("prior_offer_verified") is not True:
        return False
    try:
        expires = datetime.fromisoformat(marker["expires_at"])
        return now < expires <= now + HEARTBEAT_TTL
    except (KeyError, ValueError, TypeError):
        return False
