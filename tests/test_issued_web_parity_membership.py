"""Aggregate-only census of exact input identities; no settlement semantics change."""
from copy import deepcopy
import json

from scripts.issued_web_parity_77 import compare

DAY = '2026-12-26'
MASKS = ('issued_only', 'local_result_only', 'issued_and_local_result',
         'site_result_only', 'issued_and_site_result', 'local_and_site_result',
         'all_three')
BUCKETS = ('match_status_snapshot', 'missing', 'other', 'ambiguous_multiple_rows')


def _publication(n, runtime=None):
    pub = dict(publication_key=f'PRIVATE_CONTRACT_{n}', section='top_daily',
               market='match_winner', selection_id=f'PRIVATE_PLAYER_{n}',
               betting_day=DAY, publication_status='published', issued_at='date',
               odds=1.75, issued_snapshot={'blinq_probability': .63},
               result={'correct':True, 'void':False})
    if runtime is not None:
        pub['result']['runtime_source'] = runtime
    return pub


def _inputs(masks, runtimes=None):
    ledger, local, site = [], [], []
    runtimes = runtimes or {}
    for n, mask in enumerate(masks):
        event = f'PRIVATE_EVENT_{n}'
        pub = _publication(n, runtimes.get(n))
        for bit, dest in ((1, ledger), (2, local)):
            if mask & bit:
                dest.append({'event_id': event, 'market_publications': [deepcopy(pub)]})
        if mask & 4:
            site.append(dict(deepcopy(pub), event_id=event, blinq_probability=.63))
    return ledger, local, site


def test_all_seven_membership_masks_and_fixed_runtime_buckets():
    inputs = _inputs(range(1,8), {3:'match_status_snapshot',4:'PRIVATE_UNKNOWN_SOURCE',5: {'private':'PRIVATE_UNKNOWN_OBJECT'}})
    original = deepcopy(inputs)
    report = compare(*inputs, DAY)
    assert report['identity_membership'] == dict.fromkeys(MASKS, 1)
    runtime = report['site_result_runtime_source_by_membership']
    assert set(runtime) == set(MASKS[3:])
    for name in runtime:
        assert set(runtime[name]) == set(BUCKETS)
        assert sum(runtime[name].values()) == 1
    assert runtime['site_result_only']['match_status_snapshot'] == 1
    assert runtime['issued_and_site_result']['other'] == 1
    assert runtime['local_and_site_result']['other'] == 1
    assert runtime['all_three']['missing'] == 1
    assert 'PRIVATE_' not in json.dumps(report)
    assert inputs == original


def test_same_and_disjoint_missing_sets_have_same_legacy_counts():
    same = compare(*_inputs([4,4]), DAY)
    disjoint = compare(*_inputs([5,5,6,6]), DAY)
    assert same['counts'] == disjoint['counts'] == {'missing_issued':2, 'missing_local_result':2}
    assert same['status'] == disjoint['status'] == 'UNVERIFIED'
    assert same['fully_proven_comparisons'] == disjoint['fully_proven_comparisons'] == 0
    assert same['identity_membership']['site_result_only'] == 2
    assert disjoint['identity_membership']['site_result_only'] == 0
    assert disjoint['identity_membership']['issued_and_site_result'] == 2
    assert disjoint['identity_membership']['local_and_site_result'] == 2


def test_duplicate_eligible_identity_counts_once_without_false_proof():
    ledger, local, site = _inputs([7], {0:'match_status_snapshot'})
    another = deepcopy(site[0])
    another['result']['runtime_source'] = 'PRIVATE_UNKNOWN_SOURCE'
    report = compare(ledger, local, site + [another], DAY)
    assert report['counts'] == {'ambiguous_identity':1}
    assert report['identity_membership']['all_three'] == 1
    assert report['site_result_runtime_source_by_membership']['all_three'] == {
        'match_status_snapshot':0,'missing':0,'other':0,'ambiguous_multiple_rows':1}
    assert report['status'] == 'UNVERIFIED'
    assert 'PRIVATE_' not in json.dumps(report)


def test_issued_only_pending_remains_outside_legacy_settled_cohort():
    ledger, local, site = _inputs([1,7])
    ledger[0]['market_publications'][0]['result'] = {'status':'pending', 'correct':None}
    report = compare(ledger, local, site, DAY)
    assert report['counts'] == {'compared':1}
    assert report['status'] == 'VERIFIED'
    assert report['identity_membership']['issued_only'] == 1
    assert report['identity_membership']['all_three'] == 1


def test_only_legacy_eligible_exact_keys_count_and_no_missing_identity_guess():
    ledger, local, site = _inputs([1,2,4,4,1,1,1,4,2])
    ledger[0]['market_publications'][0]['issued_at'] = None
    local[0]['market_publications'][0]['result'] = {'status':'pending'}
    site[0]['publication_key'] = ' '
    site[1]['result'] = {'correct':1}
    ledger[1]['market_publications'][0]['publication_status'] = 'hidden'
    ledger[2]['market_publications'][0]['betting_day'] = '2026-12-25'
    ledger[3]['market_publications'][0]['section'] = 'prime'
    site[2]['result']['runtime_source'] = '   '
    local[1]['market_publications'][0]['excluded_reason'] = 'excluded'
    report = compare(ledger, local, site, DAY)
    assert report['identity_membership'] == {mask:int(mask=='site_result_only') for mask in MASKS}
    assert report['site_result_runtime_source_by_membership']['site_result_only']['missing'] == 1
    assert report['counts'] == {'missing_site_identity':1, 'unverified_site_result':1,
                                'missing_issued':1, 'missing_local_result':1}


def test_empty_census_has_stable_fixed_schema_without_claiming_verified():
    report = compare([],[],[],DAY)
    assert report['identity_membership'] == dict.fromkeys(MASKS,0)
    assert report['site_result_runtime_source_by_membership'] == {
        mask:dict.fromkeys(BUCKETS,0) for mask in MASKS[3:]}
    assert report['counts'] == {} and report['status']=='UNVERIFIED'
