"""One read-only TennisRaptor probe. Aggregate results only, no CDB mutations."""
from collections import Counter, defaultdict
from datetime import date
import argparse
import hashlib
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


def focused_index(history, receipt_path, since, load_history):
    """Gate the only read path with the downloader receipt and file digests."""
    if history is None or receipt_path is None:
        raise ValueError("focused mode requires --history and --snapshot-report")
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    manifest_path = history / "_tbt_bundle_manifest.json"
    manifest_bytes = manifest_path.read_bytes()
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
    if (obj(receipt).get("schema") != 1
            or receipt.get("status") != "verified"
            or receipt.get("provider_api_requests") != 0
            or receipt.get("manifest_sha256") != manifest_sha):
        raise ValueError("focused mode requires a verified matching snapshot")
    files = obj(obj(json.loads(manifest_bytes)).get("files"))
    def require_integrity(path):
        expected = obj(files.get(path.name)).get("sha256")
        if not path.is_file() or not re.fullmatch(r"[a-f0-9]{64}", str(expected or "")):
            raise ValueError("focused CDB file is missing or not pinned")
        with path.open("rb") as fp:
            if hashlib.file_digest(fp, "sha256").hexdigest() != expected:
                raise ValueError("focused CDB digest mismatch")
    require_integrity(history / "history_manifest.json")
    inventory = obj(obj(json.loads((history / "history_manifest.json").read_text(
        encoding="utf-8"))).get("years"))
    eligible = {}
    for year, entry in inventory.items():
        if not re.fullmatch(r"[0-9]{4}", str(year)):
            raise ValueError("focused CDB year is invalid")
        if int(year) >= since:
            asset = obj(entry).get("asset") or f"history-{int(year):04d}.parquet"
            if asset != f"history-{int(year):04d}.parquet":
                raise ValueError("focused CDB partition name is invalid")
            eligible[asset] = history / asset
    candidates = {p.name for p in history.glob("history-*.parquet")
                  if re.fullmatch(r"history-[0-9]{4}\.parquet", p.name)
                  and int(p.name[8:12]) >= since}
    if not eligible or candidates != set(eligible):
        raise ValueError("focused CDB inventory and local partitions disagree")
    for path in eligible.values():
        require_integrity(path)
    rows = load_history(history, since)
    if not rows:
        raise ValueError("focused CDB has no usable rows")
    return cdbindex(rows), manifest_sha


def focused_run(client, idx, manifest_sha, segment, detail_cap):
    """One bounded list page; only matched, demonstrable NULL gaps get details."""
    if type(detail_cap) is not int or not 1 <= detail_cap <= 6:
        raise ValueError("focused detail cap out of range")
    if not idx or not re.fullmatch(r"[a-f0-9]{64}", manifest_sha):
        raise ValueError("focused CDB index and snapshot digest required")
    label, circuit, level, start, end = segment
    start_day, end_day = date.fromisoformat(start), date.fromisoformat(end)
    group = "ITF" if level == "itf" else "Challenger/WTA125"
    c = Counter()
    rep = {"mode": "focused", "cohort": label, "manifest_sha256": manifest_sha,
           "max_requests": 1 + detail_cap, "cdb_writes": 0, "totals": c,
           "stopped": None}

    def request(path, params=None):
        return obj(client._get(path, params=params, optional_not_found=True)).get("data")

    try:
        # Don't spend even a discovery call if this snapshot has no eligible gaps.
        if not any(tour == circuit and start_day <= day <= end_day
                   and any(row["group"] == group and gap((row, 1)) for row in rows)
                   for (tour, day, *_), rows in idx.items()):
            c["no_cohort_gaps"] += 1
            return rep
        raw = request("/matches", {"circuit": circuit, "level": level, "from": start,
                                   "to": end, "limit": 30})
        if not isinstance(raw, list) or len(raw) > 30:
            rep["stopped"] = "UnexpectedDiscoveryPayload"
            return rep
        c["listed"] = len(raw)
        by_cdb = defaultdict(list)
        references = Counter()
        for row in map(obj, raw):
            source_id = row.get("id")
            if type(source_id) is not int or source_id <= 0:
                c["bad_listing_id"] += 1
                continue
            references[source_id] += 1
            try:
                listed_day = date.fromisoformat(str(row.get("date"))[:10])
            except ValueError:
                c["excluded_date"] += 1
                continue
            if not start_day <= listed_day <= end_day:
                c["excluded_date"] += 1
                continue
            paired = pair(row, circuit, level, idx)
            if not paired:
                c["unpaired_listing"] += 1
                continue
            if not gap(paired):
                c["matched_without_gaps"] += 1
                continue
            if row.get("has_stats") is False:
                c["explicitly_no_stats"] += 1
                continue
            by_cdb[paired[0]["id"]].append((source_id, paired, row.get("has_stats") is True))
        work = []
        for same_match in by_cdb.values():
            if len(same_match) != 1 or references[same_match[0][0]] != 1:
                c["ambiguous_listing"] += 1
                continue
            work.append(same_match[0])
        c["cdb_gap_candidates"] = len(work)
        used = set()
        for source_id, paired, stats_flag in sorted(
                work, key=lambda x: (-x[2], -gap(x[1]), x[0]))[:detail_cap]:
            if client.request_count >= 1 + detail_cap:
                break
            c["detail_requests"] += 1
            if not stats_flag:
                c["detail_unknown_has_stats"] += 1
            data = obj(request(f"/matches/{source_id}/stats"))
            if type(data.get("match_id")) is not int or data["match_id"] != source_id:
                c["stats_empty_or_wrong_id"] += 1
                continue
            values = counts(data)
            if len(values) != 4:
                c["incomplete_bilateral_counts"] += 1
                continue
            c["complete_four"] += 1
            compare(paired, values, used, c)
    except Exception as exc:
        # Preserve the existing aggregate-only failure classification.
        rep["stopped"] = type(exc).__name__
        match = re.search(r"HTTP (\d{3})", str(exc))
        if match:
            rep["stop_http_status"] = int(match.group(1))
    finally:
        rep["requests"] = client.request_count
        rep["remaining_header"] = client.rate_limit_remaining
        rep["new_values_per_request"] = round(
            (c["new_aces"] + c["new_double_faults"]) / client.request_count, 3
        ) if client.request_count else None
    return rep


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
    ap = argparse.ArgumentParser()
    ap.add_argument('--selftest', action='store_true')
    ap.add_argument('--history', type=Path)
    focused_segments = {s[0]: s for s in SEGMENTS
                        if s[0] in ('Challenger-2026', 'ITF-M-2026', 'ITF-W-2026')}
    ap.add_argument('--focused', choices=focused_segments)
    ap.add_argument('--snapshot-report', type=Path)
    ap.add_argument('--focused-details', type=int, default=4, choices=range(1, 7))
    a = ap.parse_args()
    if a.selftest:
        selftest(); return
    idx = {}; available = False; manifest_sha = None
    if a.focused:
        try:
            from apish_cdb_pilot import load
            # Run before creating the provider client; false receipts or corrupt
            # partitions must never turn a yield run into an unpaired API probe.
            idx, manifest_sha = focused_index(a.history, a.snapshot_report, 2026, load)
        except (ImportError, ValueError, OSError, TypeError):
            raise SystemExit('Focused CDB snapshot unavailable or unverified; 0 provider calls') from None
    elif a.history and a.history.exists():
        from apish_cdb_pilot import load
        rows = load(a.history, 2025); idx = cdbindex(rows); available = bool(idx)
    from dataclasses import replace
    from tbt.config import settings
    from tbt.providers.rapidapi import RapidTennisClient
    cfg = replace(settings, rapidapi_host=HOST, rapidapi_base_url='https://' + HOST)
    client = RapidTennisClient(cfg)
    if a.focused and client.request_budget is None:
        client.close()
        raise SystemExit("Focused run requires shared reservation; 0 provider calls")
    client.request_limit = 1 + a.focused_details if a.focused else LIMIT
    client.retry_attempts = 1
    try:
        rep = (focused_run(client, idx, manifest_sha, focused_segments[a.focused], a.focused_details)
               if a.focused else run(client, idx, available))
        print('TENNISRAPTOR_PILOT_AGGREGATE', json.dumps(rep, sort_keys=True))
        if rep['stopped'] or (not a.focused and not rep['requests']):
            raise SystemExit(1)
    finally:
        client.close()

if __name__=='__main__':
    main()
