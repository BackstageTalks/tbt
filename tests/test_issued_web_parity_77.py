from copy import deepcopy
from scripts.issued_web_parity_77 import compare


def fixture():
    p=dict(publication_key='k',section='top_daily',market='match_winner',selection_id='p1',
        betting_day='2026-11-29',publication_status='published',issued_at='date',odds=1.75,
        issued_snapshot={'blinq_probability':.63},result={'correct':True,'void':False})
    a=[{'event_id':'e','market_publications':[p]}];b=deepcopy(a)
    w=[dict(p,event_id='e',blinq_probability=.63)]
    return a,b,w


def test_exact_and_mismatched():
    a,b,w=fixture();day='2026-11-29'
    assert compare(a,b,w,day)['counts']=={'compared':1}
    w[0]['odds']=1.8;w[0]['blinq_probability']=.64
    assert compare(a,b,w,day)['counts']=={'compared':1,'mismatch_odds':1,'mismatch_blinq_probability':1}
    w[0]['selection_id']='other'
    assert compare(a,b,w,day)['counts']['missing_issued']==1


def test_no_false_pending_mismatch_or_fabricated_probability():
    a,b,w=fixture();day='2026-11-29'
    assert compare(a,[],[],day)['counts']=={}
    w[0].pop('blinq_probability')
    assert compare(a,b,w,day)['counts']['unverified_blinq_probability']==1


def test_pending_result_record_is_not_a_missing_settlement():
    a,b,w=fixture(); b[0]['market_publications'][0]['result']={'correct':None,'status':'pending'}
    assert compare(a,b,[],'2026-11-29')['counts']=={}
