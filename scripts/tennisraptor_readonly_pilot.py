"""One read-only TennisRaptor probe. Aggregate results only, no CDB mutations."""
from collections import Counter, defaultdict
from datetime import date
import argparse
import json
from pathlib import Path
import re
import unicodedata

HOST = 'tennisraptor-data-api.p.rapidapi.com'
LIMIT = 30
FIELDS = ('aces', 'double_faults')
SEGMENTS = [
    ('ITF-M-2025', 'atp', 'itf', '2025-01-01', '2025-12-31'),
    ('ITF-W-2025', 'wta', 'itf', '2025-01-01', '2025-12-31'),
    ('Challenger-2026', 'atp', 'challenger', '2026-06-01', '2026-12-15'),
    ('WTA125-2026', 'wta', 'challenger', '2026-06-01', '2026-12-15'),
    ('ITF-M-2026', 'atp', 'itf', '2026-06-01', '2026-12-15'),
    ('ITF-W-2026', 'wta', 'itf', '2026-06-01', '2026-12-15'),
    ('ATP-2026', 'atp', 'main', '2026-06-01', '2026-12-15'),
    ('WTA-2026', 'wta', 'main', '2026-06-01', '2026-12-15'),
]

def obj(x):
    return x if isinstance(x, dict) else {}

def name(x):
    s = unicodedata.normalize('NFKD', str(x or '')).encode('ascii', 'ignore').decode().lower()
    tokens = re.findall('[a-z]+', s)
    return ' '.join(sorted(tokens)) if len(tokens) >= 2 and min(map(len, tokens)) > 1 else ''

def score(x):
    if not isinstance(x, str) or re.search('[a-zA-Z]', x):
        return None
    sets = re.findall(r'(\d+)-(\d+)(?:\(\d+\))?', x)
    if not sets or not re.fullmatch(r'\s*\d+-\d+(?:\(\d+\))?(?:[ ,;]+\d+-\d+(?:\(\d+\))?)*\s*', x):
        return None
    return tuple(sum(int(pair[i]) for pair in sets) for i in (0, 1))

def counts(stats):
    out = {}
    for side in ('winner', 'loser'):
        data = obj(obj(stats).get(side))
        n, first = data.get('serve_points'), data.get('first_serves_in')
        if type(n) is int and n <= 0:
            continue
        for f in FIELDS:
            v = data.get(f)
            if type(v) is not int or v < 0:
                continue
            if type(n) is int and v > n:
                continue
            if f == 'double_faults' and type(n) is int and type(first) is int and v > n-first:
                continue
            out[side, f] = v
    return out

def cdbindex(rows):
    index = defaultdict(list)
    for r in rows:
        p1, p2 = r['p']
        names = name(p1[1]), name(p2[1])
        if not all(names) or names[0] == names[1]:
            continue
        index[r['tour'], r['day'], *sorted(names)].append(r)
    return index

def pair(row, circuit, level, idx):
    w = name(obj(row.get('winner')).get('name'))
    l = name(obj(row.get('loser')).get('name'))
    if not w or not l or w == l:
        return None
    try:
        day = date.fromisoformat(str(row.get('date'))[:10])
    except ValueError:
        return None
    # Exact day, full player names, winner & score. Intentionally conservative
    # for Sackmann tournament-start dates; unmatched is not a new CDB match.
    candidates = idx.get((circuit, day, *sorted((w, l))), [])
    expected = 'ITF' if level == 'itf' else 'Challenger/WTA125' if level == 'challenger' else 'main tour'
    g = score(row.get('score'))
    if g is None or len(candidates) != 1:
        return None
    r = candidates[0]
    orient = 1 if name(r['p'][0][1]) == w else 2
    if r['group'] != expected or str(r['p'][orient-1][0]) != r['winner']:
        return None
    if (r['st'].get(f'p{orient}_games_won'), r['st'].get(f'p{3-orient}_games_won')) != g:
        return None
    return r, orient

def gap(paired):
    return sum(paired[0]['st'].get(f'p{i}_{f}') is None for i in (1, 2) for f in FIELDS) if paired else 0

def compare(paired, vals, used, c):
    if not paired:
        c['unpaired'] += 1
        return
    r, orient = paired
    if r['id'] in used:
        c['duplicate_cdb_match'] += 1
        return
    new, duplicates = [], 0
    for (side, f), v in vals.items():
        pos = orient if side == 'winner' else 3-orient
        old = r['st'].get(f'p{pos}_{f}')
        if old is None:
            new.append(f)
        elif old == v:
            duplicates += 1
        else:
            c['value_conflicts'] += 1
            return
    used.add(r['id'])
    c['paired'] += 1
    c['duplicates'] += duplicates
    for f in new:
        c['new_'+f] += 1
    c['matches_with_new_values'] += bool(new)


def run(client, idx, cdb_available):
    report = {'max_requests': LIMIT, 'segments': {}, 'cdb_comparison_available': cdb_available,
              'cdb_writes': 0, 'stopped': None}
    queues, used, processed = [], set(), set()
    def request(path, params=None):
        return obj(client._get(path, params=params, optional_not_found=True)).get('data')
    def record(label, row, stats, paired):
        if row.get('id') in processed:
            return
        if not stats or obj(stats).get('match_id', row.get('id')) != row.get('id'):
            report['segments'][label]['stats_empty_or_wrong_id'] += 1
            return
        processed.add(row.get('id'))
        c = report['segments'][label]
        v = counts(stats)
        c['stats_matches'] += bool(v)
        c['ace_values'] += sum(k[1] == 'aces' for k in v)
        c['df_values'] += sum(k[1] == 'double_faults' for k in v)
        c['zero_values'] += sum(vv == 0 for vv in v.values())
        c['complete_four'] += len(v) == 4
        c['empty_stats_values'] += not bool(v)
        if v and cdb_available:
            compare(paired, v, used, c)
    try:
        for label, circuit, level, start, end in SEGMENTS:
            c = report['segments'][label] = Counter()
            rows = request('/matches', {'circuit': circuit, 'level': level, 'from': start, 'to': end, 'limit': 100})
            if not isinstance(rows, list):
                c['bad_list'] += 1
                continue
            c['listed'] = len(rows)
            q = []
            for row in rows:
                row = obj(row)
                if type(row.get('id')) is not int or row['id'] <= 0:
                    continue
                if row.get('has_stats') is True:
                    c['has_stats'] += 1
                paired = pair(row, circuit, level, idx)
                c['cdb_gap_candidates'] += gap(paired) > 0
                if counts(row.get('stats')):
                    c['bulk_stats_matches'] += 1
                    record(label, row, row.get('stats'), paired)
                elif row.get('has_stats') is True:
                    q.append((row, paired))
            q.sort(key=lambda item: -gap(item[1]))
            queues.append((label, q))
            if label == 'ITF-M-2025':
                # One exploratory bulk-include call; undocumented parameter may be ignored.
                try:
                    bulk = request('/matches', {'circuit': circuit, 'level': level, 'from': start, 'to': end, 'limit': 100, 'include': 'stats'})
                except Exception as exc:
                    if type(exc).__name__ != 'ProviderError' or 'HTTP 400' not in str(exc):
                        raise
                    c['include_unsupported_http_400'] += 1
                    bulk = None
                c['include_listed'] = len(bulk) if isinstance(bulk, list) else 0
                if isinstance(bulk, list):
                    for row in map(obj, bulk):
                        if type(row.get('id')) is int and counts(row.get('stats')):
                            c['include_stats_matches'] += 1
                            record(label, row, row['stats'], pair(row, circuit, level, idx))
        # Round-robin across segments, prioritize matched gaps within each segment.
        while client.request_count < LIMIT and any(q for _, q in queues):
            for label, q in queues:
                if client.request_count >= LIMIT:
                    break
                while q and q[0][0]['id'] in processed:
                    q.pop(0)
                if not q:
                    continue
                row, paired = q.pop(0)
                report['segments'][label]['detail_requests'] += 1
                data = request('/matches/'+str(row['id'])+'/stats')
                record(label, row, data, paired)
    except Exception as exc:
        # Never print provider bodies, URLs containing parameters, or private credentials.
        report['stopped'] = type(exc).__name__
        match = re.search(r'HTTP (\d{3})', str(exc))
        if match:
            report['stop_http_status'] = int(match.group(1))
    report['requests'] = client.request_count
    report['remaining_header'] = client.rate_limit_remaining
    totals = Counter()
    for c in report['segments'].values():
        totals.update(c)
    report['totals'] = totals
    report['new_values_per_request'] = round((totals['new_aces']+totals['new_double_faults'])/client.request_count, 3) if cdb_available and client.request_count else None
    return report


def selftest():
    assert counts({'winner': {'aces': 0, 'double_faults': 2}, 'loser': {'aces': None, 'double_faults': True}}) == {('winner','aces'): 0, ('winner','double_faults'): 2}
    assert not counts({'winner': {'serve_points': 0, 'aces': 0, 'double_faults': 0}})
    assert score('6-4 7-6(5)') == (13,10)
    assert score('6-4 RET') is None
    r = {'id': 'r', 'tour': 'atp', 'day': date(2025,1,1), 'p': (('1','Alpha Smith'),('2','Beta Jones')), 'winner': '2', 'group':'ITF', 'st': {'p1_games_won': 8, 'p2_games_won':12,'p1_aces':0}}
    m = {'id': 42,'date':'2025-01-01','winner':{'name':'Jones Beta'},'loser':{'name':'Alpha Smith'},'score':'6-4 6-4','has_stats':True}
    p = pair(m,'atp','itf',cdbindex([r]))
    assert p == (r,2)
    c = Counter(); compare(p,{('winner','aces'):3,('loser','aces'):0,('loser','double_faults'):1},set(),c)
    assert c['new_aces']==1 and c['new_double_faults']==1 and c['duplicates']==1
    c = Counter(); compare(p,{('winner','aces'):3,('loser','aces'):1},set(),c)
    assert c['value_conflicts']==1 and c['new_aces']==0
    class Mock:
        request_count=0; rate_limit_remaining=999
        def _get(self, path, **kwargs):
            self.request_count+=1
            return {'data':[m]} if path=='/matches' else {'data':{'match_id':42,'winner':{'aces':3,'double_faults':1},'loser':{'aces':0,'double_faults':2}}}
    rep=run(Mock(),cdbindex([r]),True)
    assert rep['requests']<=LIMIT and rep['totals']['complete_four']==1 and rep['totals']['new_aces']==1
    print('OFFLINE_SELFTEST_PASSED')


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--selftest',action='store_true'); ap.add_argument('--history',type=Path); a=ap.parse_args()
    if a.selftest:
        selftest(); return
    from dataclasses import replace
    from tbt.config import settings
    from tbt.providers.rapidapi import RapidTennisClient
    idx={}; available=False
    if a.history and a.history.exists():
        from apish_cdb_pilot import load
        rows=load(a.history,2025); idx=cdbindex(rows); available=bool(idx)
    cfg=replace(settings,rapidapi_host=HOST,rapidapi_base_url='https://'+HOST)
    client=RapidTennisClient(cfg); client.request_limit=LIMIT; client.retry_attempts=1
    try:
        rep=run(client,idx,available)
        print('TENNISRAPTOR_PILOT_AGGREGATE',json.dumps(rep,sort_keys=True))
        if not rep['requests'] or rep['stopped']:
            raise SystemExit(1)
    finally:
        client.close()

if __name__=='__main__':
    main()
