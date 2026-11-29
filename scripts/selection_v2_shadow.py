"""Frozen research-only TOP selection; never feeds publication or KPI."""
from collections import Counter
from datetime import datetime, timezone, time
import math
from zoneinfo import ZoneInfo

FIELD = 'selection_v2_shadow'
ZONE = ZoneInfo('Europe/Bratislava')
EPS = 1e-9


def number(v):
    if isinstance(v, bool):
        return None
    try:
        n = float(v)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError, OverflowError):
        return None


def eligible(c):
    return (c.fair is not None and c.fair >= .55-EPS and c.edge is not None
            and -EPS <= c.edge <= .06+EPS and c.odds >= 1.30-EPS
            and c.depth >= .5 and c.surface is not None and c.surface >= 8
            and c.median is not None and abs(c.odds/c.median-1) <= .15+EPS
            and c.group in {'ATP','WTA','Challenger','WTA 125','BJK Cup','Davis Cup'}
            and c.section != 'value')


def choose(candidates):
    # A conflicting repeated event is not a second bet; do not guess which row wins.
    counts = Counter(c.event for c in candidates)
    return sorted((c for c in candidates if counts[c.event] == 1 and eligible(c)),
                  key=lambda c: (-c.fair, -c.depth, -c.model_p, c.event))[:3]


def capture(snapshot, history, day):
    # Reuse task 74's PIT/price validation rather than relaxing it for the shadow.
    from replay_selection_reliability import dt, prepare, betting_day
    from research.selection_vs_market import candidate
    now = dt(snapshot['generated_at'])
    if now.astimezone(ZONE).time() < time(6) or betting_day(now) != day:
        return None
    if any((s.get(FIELD) or {}).get('betting_day') == day for s in history['snapshots']):
        return None
    diagnostics = Counter()
    candidates, evidence = [], {}
    for row in snapshot['rows']:
        prepared = prepare(row, now, day, {}, diagnostics)
        if prepared is None:
            continue
        c = candidate(row, prepared, now, diagnostics)
        if c is not None:
            candidates.append(c)
            evidence[c.event] = row
    diagnostics.pop('no_canonical_event', None)
    chosen = choose(candidates)
    return {'schema': 1, 'betting_day': day, 'generated_at': now.isoformat(),
            'research_only': True, 'picks': [dict(event_id=c.event, model_version=c.model,
                selection_id=str(evidence[c.event]['winner_id']), odds=c.odds,
                raw_model_probability=c.model_p, blinq_probability=c.public_p,
                fair=c.fair, edge=c.edge, depth=c.depth, surface_matches=c.surface,
                median=c.median) for c in chosen], 'diagnostics': dict(diagnostics)}


def evaluate(snapshots, canonical):
    """Evaluate only frozen shadow captures, never recalculate past selection."""
    from replay_selection_reliability import dt, prepare, canonical_index
    from research.selection_vs_market import candidate, score
    index = canonical_index(canonical)
    diagnostics, outcomes, picks, days = Counter(), {}, [], set()
    for snap in sorted(snapshots, key=lambda s: dt(s['generated_at'])):
        frozen = snap.get(FIELD)
        if not frozen:
            continue
        day = frozen['betting_day']
        if day in days:
            diagnostics['duplicate_capture_day'] += 1
            continue
        if frozen.get('schema') != 1 or frozen.get('research_only') is not True or len(frozen['picks']) > 3:
            raise ValueError('Invalid frozen shadow capture')
        generated = dt(snap['generated_at'])
        if dt(frozen['generated_at']) != generated:
            raise ValueError('Capture clock differs from snapshot')
        days.add(day)
        for pick in frozen['picks']:
            rows = [r for r in snap['rows'] if str(r.get('event_id')) == pick['event_id']
                    and r.get('model_version') == pick['model_version']]
            if len(rows) != 1 or str(rows[0].get('winner_id')) != pick['selection_id']:
                diagnostics['unverified_capture_identity'] += 1
                continue
            prepared = prepare(rows[0], generated, day, index, diagnostics)
            if prepared is None:
                diagnostics['unverified_capture_row'] += 1
                continue
            c = candidate(rows[0], prepared, generated, diagnostics)
            if c is None or c.odds != pick['odds'] or not eligible(c):
                diagnostics['unverified_capture_price'] += 1
                continue
            if (c.model, c.event) in outcomes:
                diagnostics['duplicate_event'] += 1
                continue
            outcomes[c.model, c.event] = prepared['correct']
            picks.append(c)
    result = score(picks, outcomes)
    return {**result, 'days': len(days), 'picks_per_day': len(picks)/len(days) if days else None,
            'diagnostics': dict(diagnostics), 'research_only': True, 'provider_requests': 0}
