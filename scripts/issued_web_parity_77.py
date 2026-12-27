"""Aggregate log-only issued/results/site comparison, no writes or provider calls.

Existing counts retain their meaning: ``compared`` counts joined identities,
not proven agreement; missing-result counts mean unmatched comparable evidence,
not proof that a row is absent from a member's screen. Additive status, fully
proven count and missing-field aggregates describe this settled backend scope.
Explicitly pending issued-only records do not expand the settled comparison
cohort; a missing identity without settlement evidence remains unresolved.
The supplementary membership census covers eligible exact identities in all
three indexes, including issued-only keys; it is not settlement coverage.
The site runtime-source buckets describe observed provenance labels, not proof
that an archived or overlaid row was the origin of a settlement.
"""
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation


def identity_fields(event,pub):
    return {'event_id':event,'publication_key':pub.get('publication_key'),
            'section':pub.get('section'),'market':pub.get('market'),
            'selection_id':pub.get('selection_id')}


def _missing_identity_value(value):
    return value is None or (isinstance(value,str) and not value.strip())


def missing_fields(event,pub):
    return [name for name,value in identity_fields(event,pub).items() if _missing_identity_value(value)]


def key(event,pub):
    # Use frozen publication key to distinguish multiple O/U lines.
    fields=tuple(identity_fields(event,pub).values())
    return tuple(map(str,fields)) if not any(_missing_identity_value(v) for v in fields) else None


def display_probability(pub):
    # Do not reconstruct a published BlinQ % from model probability or depth.
    evidence=pub.get('issued_snapshot')
    return evidence.get('blinq_probability') if isinstance(evidence,dict) else None


def decimal(v):
    if v is None or isinstance(v,bool): return None
    try:
        d=Decimal(str(v));return d if d.is_finite() else None
    except (InvalidOperation,ValueError,TypeError): return None


_MEMBERSHIP_MASKS = {
    1: 'issued_only', 2: 'local_result_only', 3: 'issued_and_local_result',
    4: 'site_result_only', 5: 'issued_and_site_result',
    6: 'local_and_site_result', 7: 'all_three',
}
_RUNTIME_BUCKETS = ('match_status_snapshot', 'missing', 'other', 'ambiguous_multiple_rows')


def _membership_diagnostics(issued, local, remote):
    """Count keys, never output a key, source value or record.

    This is independent of the legacy settled comparison; in particular,
    issued-only keys and ambiguous duplicate keys count once here, but do not
    acquire a settled comparison or change its status.
    """
    membership = dict.fromkeys(_MEMBERSHIP_MASKS.values(), 0)
    runtime = {_MEMBERSHIP_MASKS[mask]: dict.fromkeys(_RUNTIME_BUCKETS, 0)
               for mask in (4, 5, 6, 7)}
    for k in issued.keys() | local.keys() | remote.keys():
        mask = (int(k in issued) | (int(k in local) << 1)
                | (int(k in remote) << 2))
        label = _MEMBERSHIP_MASKS[mask]
        membership[label] += 1
        if mask & 4:
            rows = remote[k]
            if len(rows) != 1:
                bucket = 'ambiguous_multiple_rows'
            else:
                value = rows[0]['result'].get('runtime_source')
                if value == 'match_status_snapshot':
                    bucket = 'match_status_snapshot'
                elif _missing_identity_value(value):
                    bucket = 'missing'
                else:
                    bucket = 'other'
            runtime[label][bucket] += 1
    return membership, runtime


def compare(ledger, results, site, day):
    c=Counter(); issued=defaultdict(list); local=defaultdict(list); remote=defaultdict(list)
    missing={source:Counter() for source in ('issued','local_result','site_result')}
    fully_proven=0
    unresolved_issued_identity=0
    for entries,index,require_issued,source in ((ledger,issued,True,'issued'),(results,local,False,'local_result')):
        for r in entries:
            if not isinstance(r,dict): continue
            for p in r.get('market_publications') or []:
                if not isinstance(p,dict): continue
                # A missing section is an identity gap; an explicit other
                # section is outside this diagnostic's premium scope.
                if p.get('section') not in ('top_daily','value','ace') and not _missing_identity_value(p.get('section')): continue
                if p.get('betting_day')!=day or p.get('publication_status')!='published' or p.get('excluded_reason'): continue
                if require_issued and not p.get('issued_at'): continue
                if not require_issued:
                    result=p.get('result')
                    if not isinstance(result,dict) or (type(result.get('correct')) is not bool and result.get('void') is not True):
                        continue
                k=key(r.get('event_id'),p)
                if k is None:
                    c['missing_identity']+=1
                    missing[source].update(missing_fields(r.get('event_id'),p))
                    result=p.get('result')
                    explicitly_pending=(isinstance(result,dict) and result.get('status')=='pending'
                                        and result.get('correct') is None
                                        and (result.get('void') is None or result.get('void') is False))
                    if require_issued and not explicitly_pending:unresolved_issued_identity+=1
                    continue
                index[k].append(p)
    for p in site:
        if not isinstance(p,dict):c['invalid_site_row']+=1;continue
        k=key(p.get('event_id'),p)
        if k is None:
            c['missing_site_identity']+=1
            missing['site_result'].update(missing_fields(p.get('event_id'),p))
            continue
        result=p.get('result')
        if not isinstance(result,dict) or (type(result.get('correct')) is not bool and result.get('void') is not True):
            c['unverified_site_result']+=1;continue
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
        proven=True
        for label,vals in [('odds',[a.get('odds'),b.get('odds'),w.get('odds')]),
                           ('blinq_probability',[display_probability(a),display_probability(b),w.get('blinq_probability')])]:
            nums=[decimal(v) for v in vals]
            if None in nums:c['unverified_'+label]+=1;proven=False
            # A missing third value cannot erase a disagreement already
            # observed between the other two independent sources.
            if len({value for value in nums if value is not None})>1:c['mismatch_'+label]+=1;proven=False
        for field in ('correct','void'):
            lv=(b.get('result') or {}).get(field);rv=(w.get('result') or {}).get(field)
            if lv!=rv:c['mismatch_result_'+field]+=1;proven=False
        c['compared']+=1
        if proven:fully_proven+=1
    if any(name.startswith('mismatch_') and count for name,count in c.items()):status='MISMATCH'
    elif not fully_proven:status='UNVERIFIED'
    # Only explicit pending evidence can put an unkeyed issued row outside
    # settled coverage. Unknown/settled rows remain incomplete; a required
    # missing counterpart also increments missing_issued in the settled join.
    elif unresolved_issued_identity or missing['local_result'] or any(name not in ('compared','missing_identity') and count for name,count in c.items()):status='INCOMPLETE'
    else:status='VERIFIED'
    membership, runtime = _membership_diagnostics(issued, local, remote)
    return {'identity_membership':membership, 'site_result_runtime_source_by_membership':runtime,
            'day':day,'counts':dict(c),'provider_requests':0,'member_render_verified':False,
            'status':status,'comparison_scope':'settled_backend_results_pre_entitlement',
            'fully_proven_comparisons':fully_proven,
            'missing_identity_fields':{source:dict(sorted(fields.items())) for source,fields in missing.items()}}
