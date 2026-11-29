"""Research-only comparison of already validated real PropLine milestone quotes."""
from collections import Counter
import math


def valid_num(v):
    return type(v) in (int,float) and math.isfinite(v)


def analyze(rows):
    diagnostics = Counter()
    valid=[]
    for r in rows:
        diagnostics['raw_verified_quote_rows'] += 1
        if not all(r.get(k) for k in ('match_id','player_id','bookmaker','market_id','source_sha256','tennis_event_id')):
            diagnostics['missing_exact_identity'] += 1; continue
        if r.get('research_only') is not True or r.get('official_publication') is not False:
            diagnostics['not_research'] += 1; continue
        if r.get('status') not in {'shadow_pick','qualified_not_selected','qualified','insufficient_player_history'}:
            diagnostics['probability_or_ev_or_other_gate'] += 1; continue
        n,m,p,ev,odds=(r.get(k) for k in ('samples','opponent_samples','model_probability','expected_value','odds'))
        if not all(valid_num(v) for v in (n,m,p,ev,odds)) or not (0.60 <= p <= 1 and ev >= 0 and odds>1):
            diagnostics['probability_or_ev_or_other_gate'] += 1; continue
        if min(n,m)<10: diagnostics['below_10_samples'] += 1
        if odds<1.50: diagnostics['below_1_50_odds'] += 1
        valid.append(r)
    def select(samples,minimum):
        best={}
        for r in valid:
            if min(r['samples'],r['opponent_samples']) < samples or r['odds']<minimum:
                continue
            key=r['match_id']
            rank=(-r['model_probability'],-r['expected_value'],-r['odds'],str(r['player_id']),str(r['market_id']),str(r.get('threshold')),str(r['bookmaker']))
            if key not in best or rank<best[key][0]: best[key]=(rank,r)
        picks=[r for _,r in sorted(best.values(), key=lambda x:x[0])[:3]]
        return [dict(tennis_event_id=r['tennis_event_id'],match_id=r['match_id'],player_id=r['player_id'],
                     market_id=r['market_id'],threshold=r['threshold'],odds=r['odds'],
                     model_probability=r['model_probability'],bookmaker=r['bookmaker'],
                     source_sha256=r['source_sha256']) for r in picks]
    return {'schema':1,'research_only':True,'official_publication':False,'provider_requests':0,
            'funnel':dict(diagnostics),'control_10_150':select(10,1.50),
            'sample_8_150':select(8,1.50),'sample_10_140':select(10,1.40),
            'combined_8_140':select(8,1.40)}
