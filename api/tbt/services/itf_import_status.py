"""Aggregate-only ITF import backpressure status in existing private Admin storage."""
from datetime import datetime, timedelta, timezone
import json

from .admin_storage import UI_TABLE, AdminStorageUnavailable, _storage_not_found, _table

ROW = 'itf-import-status-v1'


def _timestamp(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError('Missing UTC offset')
    return dt.astimezone(timezone.utc)


def validate(payload, now):
    keys = {'schema', 'status', 'auto_enabled', 'pending_assets', 'oldest_pending_at', 'observed_at'}
    if not isinstance(payload, dict) or set(payload) != keys or payload['schema'] != 1:
        raise ValueError('Invalid status envelope')
    if type(payload['auto_enabled']) is not bool or payload['status'] not in {'clear', 'pending', 'blocked', 'unavailable'}:
        raise ValueError('Invalid status flags')
    observed = _timestamp(payload['observed_at'])
    if observed > now + timedelta(minutes=2):
        raise ValueError('Future observation')
    n, oldest = payload['pending_assets'], payload['oldest_pending_at']
    if payload['status'] == 'unavailable':
        if n is not None or oldest is not None:
            raise ValueError('Unavailable status cannot claim counts')
    elif type(n) is not int or n < 0 or n > 100000:
        raise ValueError('Invalid count')
    elif n == 0:
        if oldest is not None or payload['status'] != 'clear':
            raise ValueError('Inconsistent empty queue')
    else:
        dt = _timestamp(oldest)
        if dt > observed or payload['status'] != ('blocked' if observed - dt >= timedelta(hours=48) else 'pending'):
            raise ValueError('Inconsistent queue age')
    return dict(payload)


def save(payload):
    now = datetime.now(timezone.utc)
    payload = validate(payload, now)
    # Telemetry is not a gate: the stage job always reads the release directly.
    # Reject stale observations rather than presenting them as current status.
    if now - _timestamp(payload['observed_at']) > timedelta(minutes=10):
        raise ValueError('Stale observation')
    try:
        table = _table(UI_TABLE)
        table.upsert_entity({'PartitionKey': 'runtime', 'RowKey': ROW,
                             'payload': json.dumps(payload, sort_keys=True)}, mode='replace')
        saved = json.loads(table.get_entity(partition_key='runtime', row_key=ROW)['payload'])
        if saved != payload:
            raise AdminStorageUnavailable('ITF status readback mismatch')
        return saved
    except Exception as exc:
        raise AdminStorageUnavailable('Unable to persist ITF status') from exc


def load(now=None):
    now = now or datetime.now(timezone.utc)
    try:
        saved = _table(UI_TABLE).get_entity(partition_key='runtime', row_key=ROW)
        payload = validate(json.loads(saved['payload']), now)
    except Exception as exc:
        if _storage_not_found(exc):
            return {'available': False, 'status': 'unavailable'}
        raise AdminStorageUnavailable('Unable to load ITF status') from exc
    if now - _timestamp(payload['observed_at']) > timedelta(hours=26):
        return {**payload, 'available': False, 'status': 'stale'}
    # A pending batch can pass the 48h limit between observations.
    if payload['oldest_pending_at'] and now - _timestamp(payload['oldest_pending_at']) >= timedelta(hours=48):
        payload['status'] = 'blocked'
    return {**payload, 'available': payload['status'] != 'unavailable'}
