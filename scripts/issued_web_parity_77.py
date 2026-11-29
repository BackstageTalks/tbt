"""Aggregate log-only issued/results/site comparison, no writes or provider calls."""
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation


def key(event,pub):
    # Use frozen publication key to distinguish multiple O/U lines.
    fields=(event,pub.get('publication_key'),pub.get('section'),pub.get('market'),pub.get('selection_id'))
    return tuple(map(str,fields)) if all(v not in (None,'') for v in fields) else None


def display_probability(pub):
    # Do not reconstruct a published BlinQ % from model probability or depth.
    evidence=pub.get('issued_snapshot')
    return evidence.get('blinq_probability') if isinstance(evidence,dict) else None


def decimal(v):
    if v is None or isinstance(v,bool): return None
    try:
        d=Decimal(str(v));return d if d.is_finite() else None
    except (InvalidOperation,ValueError,TypeError): return None


def compare(ledger, results, site, day):
    c=Counter(); issued=defaultdict(list); local=defaultdict(list); remote=defaultdict(list)
    for entries,index,require_issued in ((ledger,issued,True),(results,local,False)):
        for r in entries:
            if not isinstance(r,dict): continue
            for p in r.get('market_publications') or []:
                if not isinstance(p,dict) or p.get('section') not in ('top_daily','value','ace'): continue
                if p.get('betting_day')!=day or p.get('publication_status')!='published' or p.get('excluded_reason'): continue
                if require_issued and not p.get('issued_at'): continue
                if not require_issued:
                    result=p.get('result')
                    if not isinstance(result,dict) or (type(result.get('correct')) is not bool and result.get('void') is not True):
                        continue
                k=key(r.get('event_id'),p)
                if k is None: c['missing_identity']+=1;continue
                index[k].append(p)
    for p in site:
        k=key(p.get('event_id'),p)
        if k is None:c['missing_site_identity']+=1;continue
        remote[k].append(p)
    # Pending issued bets are not absent settled results. Only observed settled keys enter comparison.
    for k in local.keys() | remote.keys():
        groups=[issued.get(k,[]),local.get(k,[]),remote.get(k,[])]
        if any(len(g)>1 for g in groups): c['ambiguous_identity']+=1;continue
        if not all(groups):
            for label,g in zip(('issued','local_result','site_result'),groups):
                if not g:c['missing_'+label]+=1
            continue
        a,b,w=(g[0] for g in groups)
        for label,vals in [('odds',[a.get('odds'),b.get('odds'),w.get('odds')]),
                           ('blinq_probability',[display_probability(a),display_probability(b),w.get('blinq_probability')])]:
            nums=[decimal(v) for v in vals]
            if None in nums:c['unverified_'+label]+=1
            elif len(set(nums))!=1:c['mismatch_'+label]+=1
        for field in ('correct','void'):
            lv=(b.get('result') or {}).get(field);rv=(w.get('result') or {}).get(field)
            if lv!=rv:c['mismatch_result_'+field]+=1
        c['compared']+=1
    return {'day':day,'counts':dict(c),'provider_requests':0,'member_render_verified':False}
