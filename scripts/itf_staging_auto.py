"""Read-only ITF staging inventory/preflight; receipts only after guarded writer proof.

Never calls Tennis API, never writes canonical partitions, never resolves ambiguous
legacy surname-only links. The existing staged-stats workflow owns all CDB writes.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone, date
from decimal import Decimal
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import urllib.request
from urllib.parse import urlsplit, urlunsplit
import unicodedata
from zoneinfo import ZoneInfo

REPO = 'BackstageTalks/tbt-data'
TAG = 'itf-gapfill-staging-v1'
SINCE = datetime(2026, 11, 25, tzinfo=timezone.utc)
ASSET = re.compile(r'itf(?:-auto)?-\d{4}-\d{2}-\d{2}-\d{4}-\d{2}-\d{2}\.jsonl\.gz$')
RECEIPT = re.compile(r'itf-import-receipt-([a-f0-9]{64})\.json$')
DIGEST = re.compile(r'[a-f0-9]{64}$')


def stamp(value):
    result = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('Missing timezone')
    return result.astimezone(timezone.utc)


def allowed_window(now):
    if now.tzinfo is None:
        raise ValueError('Missing timezone')
    local = now.astimezone(ZoneInfo('Europe/Bratislava'))
    utc = now.astimezone(timezone.utc)
    minute = local.hour * 60 + local.minute
    reset = utc.hour * 60 + utc.minute
    return not (240 <= minute < 450 or 1015 <= reset < 1035)


def gh(*args):
    if not os.environ.get('GH_TOKEN'):
        raise RuntimeError('Private data token missing')
    return subprocess.check_output(['gh', *args])


def release_assets():
    rel = json.loads(gh('api', f'repos/{REPO}/releases/tags/{TAG}'))
    # Release list response can truncate; paginate the dedicated endpoint.
    return json.loads(gh('api', '--paginate', '--slurp', f'repos/{REPO}/releases/{int(rel["id"])}/assets?per_page=100'))


def inventory(pages):
    flat = [a for page in pages for a in page]
    by_name = {a['name']: a for a in flat}
    if len(by_name) != len(flat):
        raise ValueError('Duplicate release asset name')
    result = []
    for a in flat:
        name = a['name']
        if not ASSET.fullmatch(name) or stamp(a['updated_at']) < SINCE:
            continue
        report = by_name.get(name.removesuffix('.jsonl.gz') + '.report.json')
        if not report:
            raise ValueError('Missing staging report: ' + name)
        for item in (a, report):
            if item.get('state') != 'uploaded' or not DIGEST.fullmatch(str(item.get('digest','')).removeprefix('sha256:')) or int(item['size']) <= 0:
                raise ValueError('Unverified staging asset metadata')
        result.append({'data': a, 'report': report})
    return sorted(result, key=lambda x: (stamp(x['data']['updated_at']), x['data']['name'])), by_name


def digest(asset):
    return asset['digest'].removeprefix('sha256:')


def key(pair):
    # Includes both assets, so an overwritten report never reuses a receipt.
    return hashlib.sha256((digest(pair['data']) + ':' + digest(pair['report'])).encode()).hexdigest()


def read_asset(asset):
    raw = gh('api', '-H', 'Accept: application/octet-stream', f'repos/{REPO}/releases/assets/{int(asset["id"])}')
    if len(raw) != asset['size'] or hashlib.sha256(raw).hexdigest() != digest(asset):
        raise ValueError('Release asset checksum mismatch: ' + asset['name'])
    return raw


def receipt_valid(pair, receipt):
    unresolved = receipt.get('unresolved_rows') if isinstance(receipt, dict) else None
    # VERIFIED: every row imported. VERIFIED_PARTIAL (#2065): every provable
    # row imported; the rest stays unresolved, recorded and re-checkable via
    # --all when the evidence crosswalk grows. Nothing is deleted.
    return (isinstance(receipt, dict) and receipt.get('schema') == 1
            and receipt.get('key') == key(pair)
            and type(unresolved) is int and unresolved >= 0
            and receipt.get('status') == ('VERIFIED' if unresolved == 0 else 'VERIFIED_PARTIAL')
            and receipt.get('data_sha256') == digest(pair['data'])
            and receipt.get('report_sha256') == digest(pair['report'])
            and DIGEST.fullmatch(str(receipt.get('canonical_manifest_sha256', ''))) is not None
            and str(receipt.get('run_id', '')).isdigit()
            and receipt.get('second_run_new_values') == 0
            and receipt.get('existing_values_overwritten') == 0)


def unreceipted(pages, read=read_asset):
    pairs, by_name = inventory(pages)
    todo = []
    for pair in pairs:
        asset = by_name.get('itf-import-receipt-' + key(pair) + '.json')
        if asset is None:
            todo.append(pair)
        elif not receipt_valid(pair, json.loads(read(asset))):
            raise ValueError('Unverified import receipt')
    return todo


LEGACY_FIELDS = {'match_id', 'provider_event_id', 'week', 'stats',
                 'raw_statistics', 'home_is_player1', 'provider_context'}
IDENTITY_FIELDS = {'canonical_identity', 'source_event'}


def read_batch(pair, read=read_asset):
    """Checksum-verified content and report; never infer a format from timestamps."""
    report = json.loads(read(pair['report']))
    if (not isinstance(report, dict) or type(report.get('schema')) is not int
            or report['schema'] != 1 or type(report.get('cdb_writes')) is not int
            or report['cdb_writes'] != 0):
        raise ValueError('Not a staging-only report')
    batch = [json.loads(line) for line in gzip.decompress(read(pair['data'])).splitlines() if line.strip()]
    if any(not isinstance(row, dict) or not isinstance(row.get('stats'), dict) for row in batch):
        raise ValueError('Invalid staging row')
    if (type(report.get('stats_rows')) is not int
            or sum(bool(row['stats']) for row in batch) != report['stats_rows']):
        raise ValueError('Staging report row count mismatch')
    return report, batch


def legacy_row(row):
    """Recognize the exact old producer envelope, not merely missing evidence."""
    if set(row) != LEGACY_FIELDS or type(row['home_is_player1']) is not bool:
        return False
    eid = str(row['provider_event_id'])
    if (not isinstance(row['match_id'], str) or not row['match_id']
            or not eid.isascii() or not eid.isdigit() or int(eid) <= 0):
        return False
    try:
        date.fromisoformat(row['week'])
        context = row['provider_context']
        stats = context['_tbt_statistics']
        stamp(stats['fetched_at'])
        return (str(context['_tbt_provider_event_id']) == eid
                and str(stats['event_id']) == eid and stats['schema'] == 3
                and stats['source'] == 'tennisapi1'
                and stats['origin'] == 'itf_week_gapfill_stage'
                and stats['status'] == ('ok' if row['stats'] else 'unavailable'))
    except (KeyError, TypeError, ValueError, OverflowError):
        return False


def batch_kind(report, batch):
    if not batch:
        return 'unknown'
    if all(IDENTITY_FIELDS <= row.keys() for row in batch):
        return 'current'
    if not all(legacy_row(row) for row in batch):
        return 'unknown'
    # Linked may include an incomplete final week that was never persisted.
    if (type(report.get('linked')) is not int or report['linked'] < len(batch)
            or type(report.get('stats_with_serve_return')) is not int
            or report['stats_with_serve_return'] != sum('p1_service_points_won' in row['stats'] for row in batch)):
        return 'unknown'
    try:
        last = date.fromisoformat(report['last_complete_week'])
        # A budget stop persisted the rows of one partially collected week
        # after last_complete_week (seen in 4 of the 17 real batches). Allow
        # exactly that week; anything later stays unknown. Quarantine never
        # imports, so this cannot admit unproven data.
        limit = last + timedelta(days=7) if report.get('stopped') == 'budget' else last
        if any(date.fromisoformat(row['week']) > limit for row in batch):
            return 'unknown'
    except (KeyError, TypeError, ValueError):
        return 'unknown'
    return 'legacy_unprovable'


def classify_pending(pages, read=read_asset):
    todo, legacy = [], []
    for pair in unreceipted(pages, read=read):
        try:
            kind = batch_kind(*read_batch(pair, read=read))
        except Exception:
            # Download, digest, gzip, JSON or report uncertainty never clears the gate.
            kind = 'unknown'
        (legacy if kind == 'legacy_unprovable' else todo).append(pair)
    return todo, legacy


def pending(pages, read=read_asset):
    return classify_pending(pages, read=read)[0]


def import_batches(pairs, read=read_asset):
    """Exclude legacy even for --all; never partially import an uncertain batch."""
    active, legacy, rows = [], [], []
    for pair in pairs:
        report, batch = read_batch(pair, read=read)
        kind = batch_kind(report, batch)
        if kind == 'legacy_unprovable':
            legacy.append(pair)
            continue
        if kind != 'current':
            raise ValueError('Uncertain ITF staging format; remains pending')
        active.append(pair)
        rows.extend((key(pair), row) for row in batch)
    return active, legacy, rows


def state(todo, now, *, enabled, legacy=()):
    oldest = min((stamp(p['data']['updated_at']) for p in todo), default=None)
    oldest_legacy = min((stamp(p['data']['updated_at']) for p in legacy), default=None)
    blocked = oldest is not None and now - oldest >= timedelta(hours=48)
    return {'schema': 1, 'status': 'blocked' if blocked else 'pending' if todo else 'clear',
            'auto_enabled': enabled, 'pending_assets': len(todo),
            'oldest_pending_at': oldest.isoformat() if oldest else None,
            'legacy_unprovable_assets': len(legacy),
            'oldest_legacy_unprovable_at': oldest_legacy.isoformat() if oldest_legacy else None,
            'observed_at': now.isoformat()}


def norm(value):
    return ' '.join(re.findall(r'[a-z0-9]+', unicodedata.normalize('NFKD', str(value or '')).encode('ascii', 'ignore').decode().lower()))


def canonical_identity(match):
    return {'match_id': str(match.match_id), 'week': match.scheduled_at.astimezone(timezone.utc).date().isoformat(),
            'player1_id': str(match.player1_id), 'player2_id': str(match.player2_id),
            'player1_name': str(match.player1_name), 'player2_name': str(match.player2_name),
            'winner_id': str(match.winner_id or ''), 'tournament': str(match.tournament or ''),
            'tournament_level': str(match.tournament_level or '')}


def verified_event(identity, raw, crosswalk=None):
    """Verify one provider event against one canonical ITF match.

    Always: unique numeric provider IDs, ITF level, finished with a winner,
    start within the canonical week, matching winner and explicit orientation.
    Identity is then proven EITHER by exact full names and exact tournament
    text, OR (#2065, 4. 12. 2026) by exact equality of BOTH player IDs, in
    which case cosmetic name/tournament text differences ("M25 Rovinj" vs
    "Croatia F2, Singles") are tolerated. Never accept surnames alone.
    """
    try:
        home, away = raw['homeTeam'], raw['awayTeam']
        pid = [str(home['id']), str(away['id'])]
        names = [norm(home['name']), norm(away['name'])]
        c_names = [norm(identity['player1_name']), norm(identity['player2_name'])]
        c_ids = [str(identity['player1_id']), str(identity['player2_id'])]
        if (not str(raw['id']).isdigit() or any(not p.isdigit() for p in pid) or len(set(pid)) != 2
                or any(not p or p == 'None' for p in c_ids) or len(set(c_ids)) != 2
                or 'itf' not in identity['tournament_level'].lower()
                or raw['status']['type'] != 'finished' or type(raw['winnerCode']) is not int
                or raw['winnerCode'] not in (1, 2)):
            return None
        ids_exact = sorted(pid) == sorted(c_ids)
        mapped = [str((crosswalk or {}).get(p, p)) for p in pid]
        names_exact = (all(len(n.split()) >= 2 for n in names + c_names) and len(set(names)) == 2
                       and sorted(names) == sorted(c_names))
        if ids_exact:
            home_p1 = pid[0] == c_ids[0]
        elif crosswalk and names_exact and sorted(mapped) == sorted(c_ids) and len(set(mapped)) == 2:
            # Verified crosswalk (>= 2 independent events, bijective) PLUS
            # exact full names; tournament text may still differ.
            home_p1 = mapped[0] == c_ids[0]
        else:
            if (any(len(n.split()) < 2 for n in names + c_names) or len(set(names)) != 2
                    or sorted(names) != sorted(c_names) or not norm(identity['tournament'])
                    or norm(raw['tournament']['name']) != norm(identity['tournament'])):
                return None
            home_p1 = names[0] == c_names[0]
        week = date.fromisoformat(identity['week'])
        event_day = datetime.fromtimestamp(int(raw['startTimestamp']), timezone.utc).date()
        if not week <= event_day < week + timedelta(days=7):
            return None
        winner = c_ids[(raw['winnerCode'] - 1) if home_p1 else (2 - raw['winnerCode'])]
        if winner != str(identity['winner_id']):
            return None
        # proof() still requires direct player ID equality with the canonical
        # match; a different ID namespace needs a verified crosswalk.
        return home_p1
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return None


def build_crosswalk(rows, *, matches=None, owners=None, min_events=2):
    """Provider player ID -> canonical player ID, proven only by evidence.

    Evidence = one staged row whose source event has exact full names of both
    players, an ITF level, a finished result inside the canonical week and a
    winner consistent with the name orientation. A pair is accepted only with
    >= min_events distinct provider events, a single target in both
    directions, and when the provider ID is never itself a canonical ID in the
    evidence (no ambiguity with direct IDs). Ambiguous IDs stay unresolved.
    """
    evidence = defaultdict(lambda: defaultdict(set))
    canonical_seen = set()
    rows = list(rows)
    event_mids = defaultdict(set)
    for row in rows:
        event_mids[str(row.get('provider_event_id') or '')].add(str(row.get('match_id') or ''))
    for row in rows:
        identity, raw = row.get('canonical_identity') or {}, row.get('source_event') or {}
        mid, eid = str(row.get('match_id') or ''), str(row.get('provider_event_id') or '')
        # Evidence must agree with the authoritative canonical snapshot and
        # own its provider event uniquely (Codex review #2078 P1).
        if matches is not None:
            match = matches.get(mid)
            if match is None or identity != canonical_identity(match):
                continue
            if set((owners or {}).get(eid, ())) - {mid} or len(event_mids[eid]) != 1:
                continue
            if str(raw.get('id')) != eid:
                continue
        try:
            pid = [str(raw['homeTeam']['id']), str(raw['awayTeam']['id'])]
            c_ids = [str(identity['player1_id']), str(identity['player2_id'])]
            canonical_seen.update(c_ids)
            names = [norm(raw['homeTeam']['name']), norm(raw['awayTeam']['name'])]
            c_names = [norm(identity['player1_name']), norm(identity['player2_name'])]
            if (not str(raw['id']).isdigit() or any(not p.isdigit() for p in pid) or len(set(pid)) != 2
                    or len(set(c_ids)) != 2 or any(not c or c == 'None' for c in c_ids)
                    or any(len(n.split()) < 2 for n in names + c_names) or len(set(names)) != 2
                    or sorted(names) != sorted(c_names)
                    or 'itf' not in str(identity.get('tournament_level', '')).lower()
                    or raw['status']['type'] != 'finished' or raw.get('winnerCode') not in (1, 2)):
                continue
            week = date.fromisoformat(identity['week'])
            day = datetime.fromtimestamp(int(raw['startTimestamp']), timezone.utc).date()
            if not week <= day < week + timedelta(days=7):
                continue
            home_p1 = names[0] == c_names[0]
            ordered = c_ids if home_p1 else c_ids[::-1]
            if ordered[raw['winnerCode'] - 1] != str(identity['winner_id']):
                continue
            for provider_id, canonical_id in zip(pid, ordered):
                if provider_id != canonical_id:
                    evidence[provider_id][canonical_id].add(str(raw['id']))
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            continue
    reverse = defaultdict(set)
    for provider_id, targets in evidence.items():
        for canonical_id in targets:
            reverse[canonical_id].add(provider_id)
    crosswalk = {}
    for provider_id, targets in evidence.items():
        if len(targets) != 1 or provider_id in canonical_seen:
            continue
        canonical_id, events = next(iter(targets.items()))
        if len(events) >= min_events and len(reverse[canonical_id]) == 1:
            crosswalk[provider_id] = canonical_id
    return crosswalk


def proof(match, row, crosswalk=None):
    identity = canonical_identity(match)
    eid = str(row.get('provider_event_id') or '')
    if not eid.isdigit() or not getattr(match, 'is_completed', False):
        return None
    context = match.provider_payload or {}
    marker = context.get('_tbt_event_identity') or {}
    existing_ids = {str(v) for v in (context.get(k) for k in
                    ('_tbt_provider_event_id', 'provider_event_id', 'event_id', 'eventId', 'id'))
                    if v is not None and str(v).isascii() and str(v).isdigit() and int(str(v)) > 0}
    marker_id = str(marker.get('event_id', ''))
    # A nonnumeric canonical namespace is not a Tennis API event ID.
    # It provides no provider proof: the full source-event gate still applies.
    if marker_id.isascii() and marker_id.isdigit():
        existing_ids.add(marker_id)
    if existing_ids - {eid} or marker.get('status') == 'mismatch':
        return None
    statistics = context.get('_tbt_statistics') or {}
    score = context.get('_tbt_score') or {}
    if (statistics.get('reason') == 'provider_identity_mismatch'
            or score.get('status') == 'identity_mismatch'):
        return None
    if (str(marker.get('event_id')) == eid and marker.get('status') == 'finished'
            and str(marker.get('home')) != str(marker.get('away'))
            and {str(marker.get('home')), str(marker.get('away'))} == {identity['player1_id'], identity['player2_id']}):
        direction = str(marker['home']) == identity['player1_id']
        return direction if row.get('home_is_player1') is direction else None
    if row.get('canonical_identity') != identity:
        return None
    event = row.get('source_event') or {}
    orientation = verified_event(identity, event, crosswalk)
    if orientation is None or str(event.get('id')) != eid or row.get('home_is_player1') is not orientation:
        return None
    source_ids = [str((crosswalk or {}).get(str(event[side]['id']), event[side]['id']))
                  for side in ('homeTeam', 'awayTeam')]
    expected = [identity['player1_id'], identity['player2_id']]
    # For hist-js aliases with different ID namespaces, a prior verified
    # canonical identity/crosswalk is required, not a name-derived guess.
    if source_ids != (expected if orientation else expected[::-1]):
        return None
    return orientation


def same(field, a, b, rates):
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in (a, b)):
        return False
    return a == b or (field in rates and 0 <= a <= 1 and 0 <= b <= 1
                      and abs(Decimal(str(a)) - Decimal(str(b))) <= Decimal('0.01'))


def select_fields(old, raw, allowed, rates, family):
    values, rejected = {}, set()
    for field, value in raw.items():
        if field not in allowed:
            continue
        if (type(value) not in (int, float) or not math.isfinite(value) or value < 0
                or (field in rates and value > 1) or (field not in rates and value != int(value))):
            rejected.add(field)
        else:
            values[field] = value
    conflicts = {k for k, v in values.items() if old.get(k) is not None and not same(k, old[k], v, rates)}
    excluded = set().union(*(family(k) for k in conflicts | rejected)) if conflicts or rejected else set()
    return {k: v for k, v in values.items() if k not in excluded and old.get(k) is None}, conflicts, rejected


def prepare_rows(rows, matches, allowed, rates, family, parse, owners=None, crosswalk=None):
    """All rows are private. Only aggregate evidence and five opaque samples leave the helper."""
    per = defaultdict(Counter)
    owners = owners or {}
    event_mids, mid_events = defaultdict(set), defaultdict(set)
    for source, row in rows:
        mid, eid = str(row.get('match_id') or ''), str(row.get('provider_event_id') or '')
        if mid and eid:
            event_mids[eid].add(mid)
            mid_events[mid].add(eid)
    candidates = defaultdict(list)
    blocked_families = defaultdict(set)
    for source, row in rows:
        c = per[source]
        c['input'] += 1
        mid = str(row.get('match_id') or '')
        eid = str(row.get('provider_event_id') or '')
        match = matches.get(mid)
        if match is None:
            c['missing_match'] += 1
            c['unresolved_rows'] += 1
            continue
        old = dict(match.stats or {})
        raw = row.get('stats')
        if not isinstance(raw, dict):
            c['invalid'] += 1; c['unresolved_rows'] += 1; continue
        adds, conflicts, invalid = select_fields(old, raw, allowed, rates, family)
        c['conflict_fields'] += len(conflicts)
        c['invalid_fields'] += len(invalid)
        if invalid:
            c['unresolved_rows'] += 1
            continue
        # A zero-delta row is not proof of identity. Nonempty approved
        # observations must pass the same provenance gate even if every
        # value is already present or excluded by a conflict.
        observed = {k: v for k, v in raw.items() if k in allowed}
        if not observed:
            c['nothing_new'] += 1
            continue
        c['candidate_values_before_identity'] += len(adds)
        direction = proof(match, row, crosswalk)
        if (direction is None or len(event_mids[eid]) != 1 or len(mid_events[mid]) != 1
                or set(owners.get(eid, ())) - {mid}):
            c['identity_review'] += 1; c['unresolved_rows'] += 1; continue
        try:
            parsed, _ = parse(row['raw_statistics'], direction)
        except (KeyError, ValueError, RuntimeError, TypeError):
            c['invalid'] += 1; c['unresolved_rows'] += 1; continue
        # Even zero-delta observations must agree with their original payload.
        if any(k not in parsed or parsed[k] != v for k, v in observed.items()):
            c['raw_mismatch'] += 1; c['unresolved_rows'] += 1; continue
        # Include all independently parsed approved observations in conflict check.
        confirmed, parsed_conflicts, parsed_invalid = select_fields(old, parsed, allowed, rates, family)
        if parsed_invalid:
            c['unresolved_rows'] += 1; continue
        c['conflict_fields'] += len(parsed_conflicts - conflicts)
        for field in conflicts | parsed_conflicts:
            blocked_families[mid].update(family(field))
        if not adds:
            c['nothing_new'] += 1
        candidates[mid].append((source, {k: v for k, v in adds.items() if k in confirmed}))
    out = []
    for mid, observations in sorted(candidates.items()):
        by_field = defaultdict(list)
        for source, values in observations:
            for k, v in values.items():
                by_field[k].append((source, v))
        contradictory = {k for k, vs in by_field.items() if any(v != vs[0][1] for _, v in vs)}
        cross_excluded = set().union(*(family(k) for k in contradictory)) if contradictory else set()
        excluded = cross_excluded | blocked_families[mid]
        for k in contradictory:
            for source, _ in by_field[k]:
                per[source]['cross_shard_conflict_fields'] += 1
        # Two contradictory shards have no established precedence. Keep
        # affected shards pending/review; a zero write must not close them.
        for source in {source for k in cross_excluded for source, _ in by_field.get(k, [])}:
            per[source]['unresolved_rows'] += 1
        merged = {k: vs[0][1] for k, vs in sorted(by_field.items()) if k not in excluded}
        if merged:
            out.append({'match_id': mid, 'stats': merged})
    return out, {source: dict(c) for source, c in per.items()}


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + '\n')


def public_preflight(result):
    """Keep private shard metadata, match references and raw observations off Actions."""
    counters = ('input', 'missing_match', 'unresolved_rows', 'invalid',
                'invalid_fields', 'conflict_fields', 'identity_review', 'raw_mismatch',
                'nothing_new', 'candidate_values_before_identity', 'cross_shard_conflict_fields')
    by_asset = list(result['counts_by_asset'].values())
    stage = result['guarded_stage']
    return {
        'schema': 1,
        'provider_requests': 0,
        'production_mutated': False,
        'batch_count': len(by_asset),
        'legacy_unprovable_assets': result.get('legacy_unprovable_assets', 0),
        'crosswalk_pairs': result.get('crosswalk_pairs', 0),
        'batches_ready': sum(1 for b in by_asset if b.get('unresolved_rows') == 0),
        'totals': {k: sum(b.get(k, 0) for b in by_asset) for k in counters},
        'guarded_stage': {k: stage.get(k, 0) for k in (
            'staged_matches', 'new_stat_values', 'invalid', 'missing_match', 'duplicate_input'
        )},
    }


def prepare(root, history, *, include_all=False):
    # Imports are deferred: gate/status require no ML dependencies.
    import import_cdb_staged_stats as importer
    from import_offline_linked_serve_return import RATE_FIELDS, ALLOWED
    from tbt.services.statistics_enrichment import conflict_family, _parse_verified_statistics
    from tbt.errors import ProviderError
    rates = {f'{side}_{k}' for side in ('p1', 'p2') for k in RATE_FIELDS}
    pages = release_assets()
    candidates = inventory(pages)[0] if include_all else unreceipted(pages)
    pairs, legacy, rows = import_batches(candidates)
    # Receipted current-format batches stay read-only crosswalk evidence so a
    # mapping never disappears after its batch is receipted (review #2078 P2).
    candidate_keys = {key(p) for p in pairs}
    evidence_rows = [r for _, r in rows]
    for pair in inventory(pages)[0]:
        if key(pair) in candidate_keys:
            continue
        try:
            report, batch = read_batch(pair)
        except Exception:
            continue
        if batch_kind(report, batch) == 'current':
            evidence_rows.extend(batch)
    wanted = {str(r.get('match_id') or '') for _, r in rows} | {
        str(r.get('match_id') or '') for r in evidence_rows}
    matches = {}
    owners = defaultdict(set)
    wanted_events = {str(r.get('provider_event_id') or '') for r in evidence_rows}
    for year in importer._years(history):
        for m in importer._year(history, year):
            raw = m.provider_payload or {}
            marker = raw.get('_tbt_event_identity') or {}
            ids = {str(raw.get(k)) for k in ('_tbt_provider_event_id', 'provider_event_id', 'event_id', 'eventId', 'id')}
            ids.add(str(marker.get('event_id')))
            for eid in ids & wanted_events:
                owners[eid].add(str(m.match_id))
            if str(m.match_id) in wanted:
                if str(m.match_id) in matches:
                    raise ValueError('Duplicate canonical match identity')
                matches[str(m.match_id)] = m
    def parse(raw, orientation):
        try:
            return _parse_verified_statistics(raw, orientation)
        except ProviderError as exc:
            raise ValueError('Provider statistics invalid') from exc
    crosswalk = build_crosswalk(evidence_rows, matches=matches, owners=owners)
    filtered, counts = prepare_rows(rows, matches, ALLOWED, rates, conflict_family, parse, owners, crosswalk)
    for pair in pairs:
        counters = counts.setdefault(key(pair), {})
        counters.setdefault('input', 0)
        counters.setdefault('unresolved_rows', 0)
    root.mkdir(parents=True, exist_ok=True)
    with (root / 'itf-input.jsonl').open('w') as fp:
        for row in filtered:
            fp.write(json.dumps(row, sort_keys=True, allow_nan=False) + '\n')
    _, exact = importer.stage(history, filtered)
    if exact['missing_match'] or exact['invalid'] or exact['duplicate_input']:
        raise ValueError('Guarded importer disagrees with ITF preflight')
    result = {'schema': 1, 'provider_requests': 0, 'production_mutated': False,
              'pairs': pairs, 'counts_by_asset': counts, 'guarded_stage': exact,
              'legacy_unprovable_assets': len(legacy), 'crosswalk_pairs': len(crosswalk)}
    dump(root / 'itf-preflight.json', result)
    public = public_preflight(result)
    dump(root / 'itf-preflight-summary.json', public)
    print(json.dumps(public, sort_keys=True))
    return result


def receipts(root):
    """Called only after existing writer's full independent persisted readback + replay."""
    from cdb_global_writer_lock import verify
    if (os.getenv('BLINQ_ITF_AUTO_IMPORT') != 'true' or os.getenv('GITHUB_REF') != 'refs/heads/main'
            or os.getenv('GITHUB_EVENT_NAME') not in ('schedule', 'workflow_dispatch')):
        raise ValueError('ITF receipt publication not authorized')
    verify(REPO, Path('.cdb-global-writer-lock.json'))  # workflow also verifies via CLI
    prep = json.loads((root / 'itf-preflight.json').read_text())
    stage = json.loads((root / 'stage/report.json').read_text())['counts']
    replay = json.loads((root / 'idempotence/report.json').read_text())['counts']
    snap = json.loads((root / 'persisted-download.json').read_text())
    if snap.get('status') != 'verified' or not DIGEST.fullmatch(str(snap.get('manifest_sha256',''))):
        raise ValueError('Missing independent canonical download proof')
    if stage != prep.get('guarded_stage'):
        raise ValueError('Guarded stage differs from pinned ITF preflight')
    if any(replay.get(k) != 0 for k in ('staged_matches', 'new_stat_values', 'missing_match', 'invalid', 'duplicate_input')):
        raise ValueError('Replay is not verified zero')
    if stage['new_stat_values']:
        proof_data = json.loads((root / 'persisted-readback/report.json').read_text())
        if (proof_data.get('status') != 'verified' or proof_data.get('existing_values_overwritten') != 0
                or proof_data.get('unverified_identities') != 0 or proof_data.get('new_stat_values') != stage['new_stat_values']
                or proof_data.get('enriched_matches') != stage['staged_matches']):
            raise ValueError('Persisted readback mismatch')
    else:
        initial = json.loads((root / 'source-snapshot.json').read_text())
        if initial.get('manifest_sha256') != snap['manifest_sha256']:
            raise ValueError('Canonical snapshot changed during zero-delta import')
    current = {key(p): p for p in pending(release_assets())}
    for pair in prep['pairs']:
        k = key(pair)
        counts = prep['counts_by_asset'].get(k)
        unresolved = counts.get('unresolved_rows') if isinstance(counts, dict) else None
        if type(unresolved) is not int or unresolved < 0 or k not in current:
            continue
        # Revalidate exact input asset digests/IDs immediately before receipt.
        if any(current[k][part]['id'] != pair[part]['id'] for part in ('data', 'report')):
            raise ValueError('Staging generation changed')
        receipt = {'schema': 1, 'status': 'VERIFIED' if unresolved == 0 else 'VERIFIED_PARTIAL', 'key': k,
                   'data_sha256': digest(pair['data']), 'report_sha256': digest(pair['report']),
                   'canonical_manifest_sha256': snap['manifest_sha256'],
                   'run_id': os.environ['GITHUB_RUN_ID'], 'unresolved_rows': unresolved,
                   'second_run_new_values': 0, 'existing_values_overwritten': 0}
        path = root / ('itf-import-receipt-' + k + '.json')
        dump(path, receipt)
        gh('release', 'upload', TAG, str(path), '-R', REPO)  # no --clobber
        _, assets = inventory(release_assets())
        if not receipt_valid(pair, json.loads(read_asset(assets[path.name]))):
            raise ValueError('Independent receipt readback failed')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def publish_status(result):
    uri = urlsplit(os.environ['BLINQ_SHARED_API_BUDGET_URL'])
    if (uri.scheme != 'https' or not uri.netloc or uri.username or uri.password
            or uri.path != '/api/v1/internal/api-budget/reserve' or uri.query or uri.fragment):
        raise ValueError('Invalid trusted worker origin')
    endpoint = urlunsplit((uri.scheme, uri.netloc, '/api/v1/internal/itf-import-status', '', ''))
    token = os.environ['BLINQ_SHARED_API_BUDGET_TOKEN']
    if not token:
        raise ValueError('Worker credential missing')
    # The deployed private Admin endpoint accepts exactly the v1 envelope.
    # Preserve the full quarantine summary in CLI/status JSON, without breaking
    # telemetry or silently changing the existing backend schema.
    wire = {k: result[k] for k in ('schema', 'status', 'auto_enabled', 'pending_assets',
                                   'oldest_pending_at', 'observed_at')}
    req = urllib.request.Request(endpoint, method='POST', data=json.dumps(wire).encode(),
                                 headers={'X-Blinq-Worker-Token': token, 'Content-Type': 'application/json'})
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=15) as response:
        saved = json.load(response)
    if saved.get('stored') is not True or saved.get('observed_at') != result['observed_at']:
        raise ValueError('Admin status readback not verified')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode', choices=('gate', 'window', 'inventory', 'prepare', 'receipt', 'status'))
    p.add_argument('--root', type=Path, default=Path('.cache/tbt/cdb-staged-stats'))
    p.add_argument('--history-dir', type=Path)
    p.add_argument('--all', action='store_true', help='Read-only census including already receipted assets')
    a = p.parse_args()
    now = datetime.now(timezone.utc)
    if a.mode == 'window':
        if not allowed_window(now):
            raise SystemExit('Protected morning/reset window')
        return
    if a.mode == 'prepare':
        prepare(a.root, a.history_dir, include_all=a.all); return
    if a.mode == 'receipt':
        receipts(a.root); return
    enabled = os.getenv('BLINQ_ITF_AUTO_IMPORT') == 'true'
    try:
        todo, legacy = classify_pending(release_assets())
    except Exception:
        if a.mode == 'status':
            publish_status({'schema': 1, 'status': 'unavailable', 'auto_enabled': enabled,
                            'pending_assets': None, 'oldest_pending_at': None,
                            'legacy_unprovable_assets': None, 'oldest_legacy_unprovable_at': None,
                            'observed_at': now.isoformat()})
        raise
    result = state(todo, now, enabled=enabled, legacy=legacy)
    dump(a.root / 'itf-status.json', result)
    print(json.dumps(result, sort_keys=True))
    if a.mode == 'status':
        publish_status(result); return
    if a.mode == 'inventory':
        print(json.dumps(inventory(release_assets())[0], sort_keys=True)); return
    if not allowed_window(now) or result['status'] == 'blocked':
        raise SystemExit('ITF staging refused: protected window or pending import >=48h')


if __name__ == '__main__':
    main()
