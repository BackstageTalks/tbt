from copy import deepcopy
import json

import pytest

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


def test_complete_backend_comparison_does_not_claim_a_member_render():
    a,b,w=fixture()
    report=compare(a,b,w,'2026-11-29')
    assert report['counts']=={'compared':1}  # Existing consumer contract.
    assert report['fully_proven_comparisons']==1 and report['status']=='VERIFIED'
    assert report['comparison_scope']=='settled_backend_results_pre_entitlement'
    assert report['member_render_verified'] is False
    assert report['provider_requests']==0


@pytest.mark.parametrize('field', ['event_id','publication_key','section','market','selection_id'])
@pytest.mark.parametrize('empty', [None,'',' \t '])
def test_present_site_row_with_missing_identity_is_unverified_not_an_absent_result(field,empty):
    _,_,w=fixture()
    w[0].update(event_id='PRIVATE_EVENT_SENTINEL',publication_key='PRIVATE_CONTRACT_SENTINEL',
                selection_id='PRIVATE_PLAYER_SENTINEL')
    w[0][field]=empty
    original=deepcopy(w)
    report=compare([],[],w,'2026-11-29')
    assert report['counts']=={'missing_site_identity':1}
    assert report['missing_identity_fields']=={
        'issued':{},'local_result':{},'site_result':{field:1},
    }
    assert report['status']=='UNVERIFIED' and report['fully_proven_comparisons']==0
    assert report['member_render_verified'] is False
    assert w==original
    assert 'PRIVATE_' not in json.dumps(report)


def test_missing_fields_are_counted_per_row_without_multiplying_legacy_row_count():
    _,_,w=fixture()
    w[0].pop('publication_key')
    w[0].pop('selection_id')
    report=compare([],[],w*5,'2026-11-29')
    assert report['counts']=={'missing_site_identity':5}
    assert report['missing_identity_fields']['site_result']=={'publication_key':5,'selection_id':5}


def test_missing_identity_breakdown_distinguishes_sources_and_missing_section():
    a,b,w=fixture()
    a[0]['market_publications'][0].pop('section')
    b[0]['market_publications'][0].pop('publication_key')
    report=compare(a,b,w,'2026-11-29')
    assert report['counts']['missing_identity']==2
    assert report['missing_identity_fields']=={
        'issued':{'section':1},'local_result':{'publication_key':1},'site_result':{},
    }
    assert report['status']=='UNVERIFIED'
    # An explicit non-premium section is not an unknown premium identity.
    a[0]['market_publications'][0]['section']='prime'
    assert compare(a,[],[],'2026-11-29')['missing_identity_fields']['issued']=={}


def test_partial_coverage_is_incomplete_even_when_one_comparison_matches():
    a,b,w=fixture()
    extra=deepcopy(w[0]);extra.pop('publication_key')
    report=compare(a,b,w+[extra],'2026-11-29')
    assert report['counts']=={'compared':1,'missing_site_identity':1}
    assert report['fully_proven_comparisons']==1 and report['status']=='INCOMPLETE'


def test_joined_identity_without_verified_values_is_not_a_proven_comparison():
    a,b,w=fixture();w[0]['odds']=None;w[0].pop('blinq_probability')
    report=compare(a,b,w,'2026-11-29')
    assert report['counts']=={'compared':1,'unverified_odds':1,'unverified_blinq_probability':1}
    assert report['fully_proven_comparisons']==0 and report['status']=='UNVERIFIED'


def test_observed_disagreement_takes_precedence_over_incomplete_evidence():
    a,b,w=fixture();w[0]['odds']=1.80;w[0].pop('blinq_probability')
    report=compare(a,b,w,'2026-11-29')
    assert report['counts']['mismatch_odds']==1
    assert report['status']=='MISMATCH' and report['fully_proven_comparisons']==0


def test_pending_issued_contracts_do_not_expand_the_settled_cohort():
    a,b,w=fixture()
    pending=deepcopy(a[0]);pending['event_id']='pending-event'
    pending['market_publications'][0].pop('result')
    report=compare(a+[pending],b,w,'2026-11-29')
    assert report['counts']=={'compared':1}
    assert report['status']=='VERIFIED' and report['fully_proven_comparisons']==1
    empty=compare([pending],[],[],'2026-11-29')
    assert empty['counts']=={} and empty['status']=='UNVERIFIED'


def test_ambiguous_identity_is_never_verified():
    a,b,w=fixture()
    report=compare(a,b,w+w,'2026-11-29')
    assert report['counts']=={'ambiguous_identity':1}
    assert report['status']=='UNVERIFIED' and report['fully_proven_comparisons']==0


@pytest.mark.parametrize('result', [None,{}, {'correct':None,'void':False,'status':'pending'}, {'correct':1}])
def test_malformed_or_pending_site_result_cannot_become_a_verified_comparison(result):
    a,b,w=fixture();w[0]['result']=result
    report=compare(a,b,w,'2026-11-29')
    assert report['counts']['unverified_site_result']==1
    assert report['fully_proven_comparisons']==0 and report['status']=='UNVERIFIED'
    assert report['member_render_verified'] is False


@pytest.mark.parametrize('field', ['odds','blinq_probability'])
def test_missing_third_value_does_not_hide_two_observed_sources_disagreeing(field):
    a,b,w=fixture()
    if field=='odds':
        b[0]['market_publications'][0]['odds']=1.80
        w[0]['odds']=None
    else:
        b[0]['market_publications'][0]['issued_snapshot']['blinq_probability']=.64
        w[0]['blinq_probability']=None
    report=compare(a,b,w,'2026-11-29')
    assert report['counts']['unverified_'+field]==1
    assert report['counts']['mismatch_'+field]==1
    assert report['status']=='MISMATCH' and report['fully_proven_comparisons']==0


def test_unkeyed_pending_issued_row_keeps_diagnostics_without_expanding_settled_scope():
    a,b,w=fixture()
    pending=deepcopy(a[0]);pending['event_id']='pending-event'
    pending['market_publications'][0]['result']={'correct':None,'void':False,'status':'pending'}
    pending['market_publications'][0].pop('publication_key')
    report=compare(a+[pending],b,w,'2026-11-29')
    assert report['counts']=={'compared':1,'missing_identity':1}
    assert report['missing_identity_fields']['issued']=={'publication_key':1}
    assert report['status']=='VERIFIED' and report['fully_proven_comparisons']==1


@pytest.mark.parametrize('result', [None,{'correct':True,'void':False}])
def test_unkeyed_issued_row_is_not_assumed_unrelated_without_pending_evidence(result):
    a,b,w=fixture()
    unresolved=deepcopy(a[0]);unresolved['event_id']='unresolved-event'
    unresolved['market_publications'][0]['result']=result
    unresolved['market_publications'][0].pop('publication_key')
    report=compare(a+[unresolved],b,w,'2026-11-29')
    assert report['counts']=={'compared':1,'missing_identity':1}
    assert report['status']=='INCOMPLETE' and report['fully_proven_comparisons']==1


def test_whitespace_only_identity_is_not_an_exact_three_source_match():
    a,b,w=fixture()
    a[0]['market_publications'][0]['publication_key']=' \t '
    b[0]['market_publications'][0]['publication_key']=' \t '
    w[0]['publication_key']=' \t '
    report=compare(a,b,w,'2026-11-29')
    assert report['status']=='UNVERIFIED' and report['fully_proven_comparisons']==0
    assert report['missing_identity_fields']=={
        source:{'publication_key':1} for source in ('issued','local_result','site_result')}


def test_nonblank_identity_strings_are_never_normalized_into_an_exact_match():
    a,b,w=fixture()
    a[0]['market_publications'][0]['publication_key']=' k '
    b[0]['market_publications'][0]['publication_key']=' k '
    report=compare(a,b,w,'2026-11-29')
    assert report['status']=='UNVERIFIED' and report['fully_proven_comparisons']==0
    assert report['missing_identity_fields']=={source:{} for source in ('issued','local_result','site_result')}


def test_exact_void_result_remains_a_proven_settled_comparison():
    a,b,w=fixture()
    for publication in (a[0]['market_publications'][0],b[0]['market_publications'][0],w[0]):
        publication['result']={'correct':None,'void':True}
    report=compare(a,b,w,'2026-11-29')
    assert report['counts']=={'compared':1}
    assert report['status']=='VERIFIED' and report['fully_proven_comparisons']==1
