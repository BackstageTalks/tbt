from pathlib import Path
"""Pair private Matchstat draws with canonical CDB rows -> matchstat_draws_v1 batch (#2160).

NULL-only: a match is staged only if every overlapping existing value agrees;
conservation-checked counts; unique identity + winner + score. Aggregates only on stdout.
"""
import argparse,json,glob,re,unicodedata,collections,hashlib,sys
import pandas as pd
def norm(n):
    n=unicodedata.normalize('NFKD',n or '').encode('ascii','ignore').decode().lower()
    return [t for t in re.split(r'[^a-z]+',n) if t]
def keys(n):
    t=norm(n); 
    return {' '.join(sorted(t))} | ({t[-1]+'|'+t[0][0], t[0]+'|'+t[-1][0]} if len(t)>=2 else set())
def iter_matches(f):
    """(player1, player2, result, date) with stats attached and player1 = winner."""
    D=json.load(open(f))
    if Path(f).name.startswith('past-'):
        for m in D.get('data') or []:
            st=m.get('stats') or {}; p1=dict(m.get('player1') or {}); p2=dict(m.get('player2') or {})
            p1['stats'],p2['stats']=st.get('player1'),st.get('player2')
            # Provider lists the winner as player1 (same as draws); anything else is skipped.
            if m.get('match_winner') is None or m.get('match_winner')!=p1.get('id'): continue
            res=m.get('result') or ''
            yield p1,p2,res,m.get('date')
    else:
        for sec in ('singles','qualifying'):
            for m in D.get(sec) or []:
                yield m.get('player1') or {},m.get('player2') or {},m.get('result') or '',m.get('date')
ap=argparse.ArgumentParser();ap.add_argument('--raw-dir');ap.add_argument('--history');ap.add_argument('--year');ap.add_argument('--out');ap.add_argument('--report')

def games(res):
    g=[0,0]
    for s in res.split():
        m=re.match(r'(\d+)-(\d+)',s)
        if m: g[0]+=int(m[1]); g[1]+=int(m[2])
    return g
def derive(a,b):
    # a=this player's stats, b=opponent's
    req=['firstServeOf','winningOnFirstServe','winningOnFirstServeOf','winningOnSecondServe','winningOnSecondServeOf','aces','doubleFaults','breakPointsConverted','breakPointsConvertedOf','totalPointsWon','firstServe']
    for s in (a,b):
        if any(not isinstance(s.get(k),int) or s[k]<0 for k in req): return None
        if s['firstServeOf']<=0 or s['winningOnFirstServeOf']+s['winningOnSecondServeOf']!=s['firstServeOf'] or s['firstServe']!=s['winningOnFirstServeOf']: return None
        if s['winningOnFirstServe']>s['winningOnFirstServeOf'] or s['winningOnSecondServe']>s['winningOnSecondServeOf'] or s['breakPointsConverted']>s['breakPointsConvertedOf']: return None
    sw=a['winningOnFirstServe']+a['winningOnSecondServe']; osw=b['winningOnFirstServe']+b['winningOnSecondServe']
    if sw+(b['firstServeOf']-osw)!=a['totalPointsWon']: return None
    o={'service_points_total':a['firstServeOf'],'return_points_total':b['firstServeOf'],'aces':a['aces'],'double_faults':a['doubleFaults'],
       'service_points_won':sw/a['firstServeOf'],'return_points_won':(b['firstServeOf']-osw)/b['firstServeOf']}
    if a['winningOnFirstServeOf']>0: o['first_serve_win']=a['winningOnFirstServe']/a['winningOnFirstServeOf']
    if a['winningOnSecondServeOf']>0: o['second_serve_win']=a['winningOnSecondServe']/a['winningOnSecondServeOf']
    if a['breakPointsConvertedOf']>0: o['break_point_return_win']=a['breakPointsConverted']/a['breakPointsConvertedOf']
    if b['breakPointsConvertedOf']>0: o['break_point_serve_win']=1-b['breakPointsConverted']/b['breakPointsConvertedOf']
    return o
def build(raw_dir,history,year,out):
    d=pd.read_parquet(history)
    d=d[d.status.isin(['finished','completed','ended'])|d.winner_id.notna()]
    d['day']=pd.to_datetime(d.scheduled_at,utc=True).dt.date
    idx=collections.defaultdict(list)
    for r in d.itertuples():
        for k1 in keys(r.player1_name):
            for k2 in keys(r.player2_name):
                idx[(r.tour,)+tuple(sorted((k1,k2)))].append(r)
    c=collections.Counter(); rows=[]; used=set(); fields=collections.Counter()
    files=sorted(glob.glob(raw_dir+'/draws-*-'+year+'.json'))+sorted(glob.glob(raw_dir+'/past-*-'+year+'.json'))
    for f in files:
        tour=Path(f).name.split('-')[1]
        for p1,p2,res,mdate in iter_matches(f):
            if True:
                if not (p1.get('stats') and p2.get('stats')): continue
                c['ms_with_stats']+=1
                if not res or re.search(r'[a-zA-Z]',res.replace('(','').replace(')','')): c['skip_ret_wo']+=1; continue
                day=pd.Timestamp(mdate).date()
                cands={}
                for k1 in keys(p1.get('name')):
                    for k2 in keys(p2.get('name')):
                        for r in idx.get((tour,)+tuple(sorted((k1,k2))),[]):
                            if abs((r.day-day).days)<=3: cands[r.match_id]=r
                if len(cands)!=1: c['nomatch' if not cands else 'ambiguous']+=1; continue
                r=next(iter(cands.values()))
                if r.match_id in used: c['dup']+=1; continue
                k1p=keys(p1['name']); same=bool(keys(r.player1_name)&k1p); cross=bool(keys(r.player2_name)&k1p)
                if same==cross: c['orient_unclear']+=1; continue
                # winner-first check: MS player1 is winner
                g=games(res); st=json.loads(r.stats_json) if r.stats_json else {}
                wid=r.player1_id if same else r.player2_id
                if str(r.winner_id)!=str(wid): c['winner_conflict']+=1; continue
                gw = (st.get('p1_games_won'),st.get('p2_games_won')) if same else (st.get('p2_games_won'),st.get('p1_games_won'))
                if gw[0] is not None and (gw[0],gw[1])!=(g[0],g[1]): c['score_conflict']+=1; continue
                A,B=(p1['stats'],p2['stats']) if same else (p2['stats'],p1['stats'])
                dA,dB=derive(A,B),derive(B,A)
                if not dA or not dB: c['invalid_stats']+=1; continue
                # conflict check vs existing
                new={}; conflict=False
                for side,dd in (('p1',dA),('p2',dB)):
                    for k,v in dd.items():
                        key=f'{side}_{k}'; old=st.get(key)
                        if old is None: new[key]=v
                        elif abs(float(old)-v)>(2.5 if isinstance(v,int) else 0.12): conflict=True  # gross disagreement => wrong identity/orientation; small source rounding is tolerated, existing values are never overwritten
                if conflict: c['value_conflict']+=1; continue
                used.add(r.match_id); c['paired']+=1
                if new:
                    rows.append({'match_id':r.match_id,'stats':new}); fields.update(k[3:] for k in new)
    sha=hashlib.sha256(open(history,'rb').read()).hexdigest()
    with open(out,'w') as fh:
        json.dump({'source':'matchstat_draws_v1','year_digests':{year:sha},'rows':rows},fh,sort_keys=True)
    rep={'counts':dict(c),'staged_matches':len(rows),'new_values':sum(len(r['stats']) for r in rows),'fields':dict(fields)}
    print(json.dumps(rep,sort_keys=True))
    return rep

if __name__=='__main__':
    A=ap.parse_args()
    r=build(A.raw_dir,A.history,A.year,A.out)
    json.dump(r,open(A.report,'w'),sort_keys=True)
