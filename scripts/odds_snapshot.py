"""Archive timestamped tennis prices in create-only private CDB partitions."""
import base64
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import json
import os
import subprocess
from urllib.parse import urlencode

from propline_evening_odds import (
    API, DFS, EVENT_DETAIL_MIN_REMAINING, TZ, _events, _fetch_url, _price, _stamp,
)

MARKETS = ('h2h', 'totals', 'total_games', 'total_sets', 'player_aces',
           'total_aces', 'player_double_faults', 'spreads')
QUERY = '?' + urlencode({'markets': ','.join(MARKETS)})
MAX_CALLS = 40  # 48 half-hour slots per UTC day => at most 1,920 calls.


def current_time():
    return datetime.now(timezone.utc)


def slot_start(now):
    return now.replace(minute=30 * (now.minute // 30), second=0, microsecond=0)


def allowed(now):
    local = now.astimezone(TZ)
    minute = local.hour * 60 + local.minute
    # Leave room for the provider's 30-second HTTP timeout.
    return minute < 329 or minute >= 376


def quote_rows(event, captured):
    event_id = str(event.get('id') or '')
    start = _stamp(event.get('commence_time') or event.get('start_time'))
    if not event_id.isdecimal() or not start or not captured < start <= captured + timedelta(hours=48):
        return
    for book in event.get('bookmakers') or []:
        source = book.get('key') or book.get('title')
        if not source or source.lower() in DFS:
            continue
        for market in book.get('markets') or []:
            if market.get('key') not in MARKETS:
                continue
            for outcome in market.get('outcomes') or []:
                price = _price(outcome.get('price'))
                if price is None or not outcome.get('name'):
                    continue
                yield dict(match_id='propline:' + event_id, scheduled_at=start.isoformat(),
                           home=event.get('home_team'), away=event.get('away_team'),
                           market=market['key'], selection=outcome['name'],
                           subject=outcome.get('description'), line=outcome.get('point'),
                           source='propline:' + source, odds=price, captured_at=captured.isoformat(),
                           source_updated_at=market.get('last_update') or book.get('last_update'))


def collect(slot, fetch=_fetch_url, clock=current_time):
    now = clock()
    if not allowed(now) or slot_start(now) != slot:
        raise RuntimeError('Capture window closed')
    board, remaining = fetch(API + '/sports/tennis/odds' + QUERY)
    captured = clock()
    if not allowed(captured):
        raise RuntimeError('Capture window closed')
    events = {}
    rows = set()

    def record(event, instant):
        rows.update(json.dumps(row, sort_keys=True) for row in quote_rows(event, instant))

    for event in _events(board):
        event_id = str(event.get('id') or '')
        start = _stamp(event.get('commence_time') or event.get('start_time'))
        if event_id.isdecimal() and start and captured < start <= captured + timedelta(hours=48):
            events[event_id] = event
            record(event, captured)
    detail_errors = 0
    calls = 1
    # Rotate first detail event across slots when the board exceeds the budget.
    ids = sorted(events)
    offset = int(slot.timestamp() // 1800) * (MAX_CALLS - 1) % max(len(ids), 1)
    for event_id in ids[offset:] + ids[:offset]:
        now = clock()
        if calls >= MAX_CALLS or remaining <= EVENT_DETAIL_MIN_REMAINING or not allowed(now) or slot_start(now) != slot:
            break
        calls += 1
        try:
            detail, remaining = fetch(API + '/sports/tennis/events/' + event_id + '/odds' + QUERY)
        except RuntimeError:
            detail_errors += 1
            break
        detail = detail.get('data', detail) if isinstance(detail, dict) else {}
        if str(detail.get('id')) != event_id:
            raise ValueError('Provider event identity mismatch')
        record(detail, clock())
    return dict(schema=1, slot=slot.isoformat(), provider_requests=calls,
                detail_errors=detail_errors, board_events=len(events), rows=[json.loads(row) for row in sorted(rows)])


def put_new(repo, path, data):
    endpoint = 'repos/' + repo + '/contents/' + path
    payload = dict(message='Append odds snapshot ' + path, content=base64.b64encode(data).decode())
    result = subprocess.run(['gh', 'api', '--method', 'PUT', endpoint, '--input', '-'],
                            input=json.dumps(payload), text=True, capture_output=True)
    if result.returncode:
        # Only an independently confirmed existing path is an idempotent retry.
        existing = subprocess.run(['gh', 'api', endpoint, '--jq', '.sha'], capture_output=True, text=True)
        if existing.returncode == 0:
            return False
        raise RuntimeError('Private CDB create failed')
    expected = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
    if json.loads(result.stdout)['content']['sha'] != expected:
        raise RuntimeError('Private CDB blob mismatch')
    return True


def main():
    now = current_time()
    if not allowed(now):
        print('Morning protection active')
        return
    slot = slot_start(now)
    root = 'data/odds-snapshot/v1/' + slot.strftime('%Y/%m/%d/%H%M')
    repo = os.environ['DATA_REPO']
    if not put_new(repo, root + '.reserved', slot.isoformat().encode()):
        # A failed slot stays reserved to bound requests even across reruns.
        subprocess.run(['gh', 'api', 'repos/' + repo + '/contents/' + root + '.json.gz',
                        '--jq', '.sha'], check=True)
        return
    report = collect(slot)
    payload = gzip.compress(json.dumps(report, separators=(',', ':')).encode(), mtime=0)
    if not put_new(repo, root + '.json.gz', payload):
        raise RuntimeError('Unexpected existing capture')
    print(f"Captured {len(report['rows'])} quotes from {report['board_events']} events in {report['provider_requests']} requests")


if __name__ == '__main__':
    main()

