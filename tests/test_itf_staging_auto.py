import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

import itf_staging_auto as itf

UTC = timezone.utc
NOW = datetime(2026, 11, 28, 10, tzinfo=UTC)
RATE = 'p1_service_points_won'
ACE = 'p1_aces'
RETURN = 'p2_return_points_won'
ALLOWED = {RATE, ACE, RETURN}
RATES = {RATE, RETURN}


def family(k):
    return {RATE, RETURN} if k in (RATE, RETURN) else {k}


def match(**kw):
    values = dict(match_id='hist-js:1', scheduled_at=datetime(2022, 1, 3, tzinfo=UTC),
                  player1_id='11', player2_id='22', player1_name='First Player',
                  player2_name='Second Player', winner_id='11', tournament='ITF M15 Test',
                  tournament_level='ITF', is_completed=True, stats={RATE: 0.6},
                  provider_payload={'_tbt_event_identity': {'event_id': '123', 'home': '11',
                                                           'away': '22', 'status': 'finished'}})
    values.update(kw)
    return SimpleNamespace(**values)


def row(stats, **kw):
    result = dict(match_id='hist-js:1', provider_event_id=123, home_is_player1=True,
                  stats=stats, raw_statistics=stats)
    result.update(kw)
    return result


def parse(raw, direction):
    assert direction is True
    return raw, set()


def preflight(m, r, owners=None):
    return itf.prepare_rows([('asset', r)], {m.match_id: m}, ALLOWED, RATES, family, parse, owners)


@pytest.mark.parametrize('utc,allowed', [
    ('2026-11-28T02:59:00+00:00', True),
    ('2026-11-28T03:00:00+00:00', False),
    ('2026-11-28T06:29:00+00:00', False),
    ('2026-11-28T06:30:00+00:00', True),
    ('2026-07-01T02:00:00+00:00', False),
    ('2026-07-01T05:30:00+00:00', True),
    ('2026-11-28T16:54:00+00:00', True),
    ('2026-11-28T16:55:00+00:00', False),
    ('2026-11-28T17:14:59+00:00', False),
    ('2026-11-28T17:15:00+00:00', True),
])
def test_windows_dst_and_reset(utc, allowed):
    assert itf.allowed_window(datetime.fromisoformat(utc)) is allowed


@pytest.mark.parametrize('hours,expected', [(47, 'pending'), (48, 'blocked'), (72, 'blocked')])
def test_staging_age(hours, expected):
    assert itf.state([{'data': {'updated_at': (NOW-timedelta(hours=hours)).isoformat()}}],
                     NOW, enabled=False)['status'] == expected


def asset(name, body=b'x', ident=1):
    return dict(name=name, id=ident, state='uploaded', size=len(body),
                digest='sha256:'+hashlib.sha256(body).hexdigest(),
                updated_at='2026-11-25T10:00:00Z')


def pairs():
    a = asset('itf-auto-2022-01-01-2022-02-01.jsonl.gz')
    b = asset('itf-auto-2022-01-01-2022-02-01.report.json', b'report', 2)
    return a,b


def receipt(pair):
    return dict(schema=1, key=itf.key(pair), status='VERIFIED', unresolved_rows=0,
                data_sha256=itf.digest(pair['data']), report_sha256=itf.digest(pair['report']),
                canonical_manifest_sha256='a'*64, run_id='17', second_run_new_values=0,
                existing_values_overwritten=0)


def test_pending_until_verified_receipt():
    a,b=pairs(); pair={'data':a,'report':b}
    assert itf.pending([[a,b]]) == [pair]
    body=json.dumps(receipt(pair)).encode()
    r=asset('itf-import-receipt-'+itf.key(pair)+'.json',body,3)
    assert itf.pending([[a],[b,r]],read=lambda _:body)==[]
    assert itf.state([],NOW,enabled=True)['status']=='clear'
    bad=receipt(pair); bad['second_run_new_values']=1
    with pytest.raises(ValueError,match='Unverified import receipt'):
        itf.pending([[a,b,r]],read=lambda _:json.dumps(bad).encode())
    # Changed input digest cannot inherit the old receipt.
    b2=asset(b['name'],b'changed',4)
    assert len(itf.pending([[a,b2,r]]))==1


def test_missing_report_and_bad_digest_fail_closed():
    a,b=pairs()
    with pytest.raises(ValueError,match='Missing staging report'):
        itf.pending([[a]])
    b['digest']='invalid'
    with pytest.raises(ValueError,match='metadata'):
        itf.pending([[a,b]])


def test_digest_readback(monkeypatch):
    a=asset('x',b'valid')
    monkeypatch.setattr(itf,'gh',lambda *args:b'valid')
    assert itf.read_asset(a)==b'valid'
    monkeypatch.setattr(itf,'gh',lambda *args:b'wrong')
    with pytest.raises(ValueError,match='checksum'):
        itf.read_asset(a)


@pytest.mark.parametrize('delta,conflicts,expected', [(.009,0,{ACE:5,RETURN:.391}),(.010,0,{ACE:5,RETURN:.391}),(.011,1,{ACE:5})])
def test_ratio_tolerance_and_independent_counts(delta,conflicts,expected):
    m=match(); incoming={RATE:round(.6+delta,3),ACE:5,RETURN:.391}
    out, counts=preflight(m,row(incoming))
    assert counts['asset']['conflict_fields']==conflicts
    assert out==[{'match_id':m.match_id,'stats':expected}]
    assert m.stats=={RATE:.6}
    m.stats.update(expected)
    out2,_=preflight(m,row(incoming))
    assert out2==[]


def test_null_only_zero_is_not_null():
    m=match(stats={ACE:0,RATE:None})
    out,counts=preflight(m,row({ACE:5,RATE:.6}))
    assert counts['asset']['conflict_fields']==1
    assert out==[{'match_id':m.match_id,'stats':{RATE:.6}}]
    assert m.stats[ACE]==0


@pytest.mark.parametrize('stats',[{RATE:1.01},{RATE:float('nan')},{ACE:1.2},{ACE:-1},{ACE:True}])
def test_invalid_values_quarantine(stats):
    out,c=preflight(match(),row(stats))
    assert out==[] and c['asset']['unresolved_rows']==1


def test_missing_identity_and_other_canonical_owner_quarantined():
    m=match(provider_payload={})
    out,c=preflight(m,row({ACE:4}))
    assert out==[] and c['asset']['identity_review']==1
    out,c=preflight(match(),row({ACE:4}),{'123':{'hist-js:other'}})
    assert out==[] and c['asset']['identity_review']==1


def test_conflicting_canonical_event_marker_refuses_identity():
    m=match(); m.provider_payload['provider_event_id']='999'
    out,c=preflight(m,row({ACE:4}))
    assert out==[] and c['asset']['identity_review']==1


def test_verified_source_event_and_swapped_orientation():
    m=match(provider_payload={})
    e={'id':123,'homeTeam':{'id':22,'name':'Second Player'},'awayTeam':{'id':11,'name':'First Player'},
       'tournament':{'name':'ITF M15 Test'},'status':{'type':'finished'},'winnerCode':2,
       'startTimestamp':int(m.scheduled_at.timestamp())}
    r=row({ACE:4},canonical_identity=itf.canonical_identity(m),source_event=e,home_is_player1=False)
    assert itf.proof(m,r) is False
    e['awayTeam']['id']=999
    assert itf.proof(m,r) is None


def test_raw_mismatch_and_duplicate_event():
    m=match(); out,c=preflight(m,row({ACE:4},raw_statistics={ACE:3}))
    assert out==[] and c['asset']['raw_mismatch']==1
    other=match(match_id='hist-js:2')
    out,c=itf.prepare_rows([('a',row({ACE:4})),('b',row({ACE:4},match_id=other.match_id))],
                           {m.match_id:m,other.match_id:other},ALLOWED,RATES,family,parse)
    assert out==[] and c['a']['identity_review']==1 and c['b']['identity_review']==1


def test_lock_is_mandatory_for_receipt(monkeypatch,tmp_path):
    monkeypatch.setenv('BLINQ_ITF_AUTO_IMPORT','true')
    monkeypatch.setenv('GITHUB_REF','refs/heads/main')
    monkeypatch.setenv('GITHUB_EVENT_NAME','schedule')
    calls=[]
    def verify(repo,path):
        calls.append((repo,path)); raise RuntimeError('no lock')
    monkeypatch.setitem(sys.modules,'cdb_global_writer_lock',SimpleNamespace(verify=verify))
    monkeypatch.setattr(itf,'gh',lambda *args:pytest.fail('remote mutation attempted'))
    with pytest.raises(RuntimeError,match='no lock'):
        itf.receipts(tmp_path)
    assert calls and calls[0][0]==itf.REPO
    monkeypatch.setenv('BLINQ_ITF_AUTO_IMPORT','false')
    with pytest.raises(ValueError,match='not authorized'):
        itf.receipts(tmp_path)


def test_zero_delta_still_requires_identity_and_raw_proof():
    unlinked = match(provider_payload={}, stats={ACE:5})
    out, c = preflight(unlinked, row({ACE:5}))
    assert out == [] and c['asset']['unresolved_rows'] == 1
    assert c['asset']['identity_review'] == 1
    linked = match(stats={ACE:5})
    out, c = preflight(linked, row({ACE:5}, raw_statistics={ACE:6}))
    assert out == [] and c['asset']['raw_mismatch'] == 1
    assert c['asset']['unresolved_rows'] == 1
    out, c = preflight(linked, row({ACE:5}))
    assert out == [] and c['asset'].get('unresolved_rows', 0) == 0


def test_conflicting_shards_are_not_receipted_as_processed():
    m = match()
    out, counts = itf.prepare_rows([('a', row({ACE:4})), ('b', row({ACE:5}))],
        {m.match_id:m}, ALLOWED, RATES, family, parse)
    assert out == []
    for source in ('a', 'b'):
        assert counts[source]['cross_shard_conflict_fields'] == 1
        assert counts[source]['unresolved_rows'] == 1


def test_canonical_conflict_family_cannot_leak_via_another_shard():
    m = match()
    out, counts = itf.prepare_rows([('a', row({RATE:.611})), ('b', row({RETURN:.4, ACE:4}))],
        {m.match_id:m}, ALLOWED, RATES, family, parse)
    assert out == [{'match_id':m.match_id, 'stats':{ACE:4}}]
    assert counts['a']['conflict_fields'] == 1


def test_receipt_refuses_incomplete_zero_replay(monkeypatch, tmp_path):
    monkeypatch.setenv('BLINQ_ITF_AUTO_IMPORT','true')
    monkeypatch.setenv('GITHUB_REF','refs/heads/main')
    monkeypatch.setenv('GITHUB_EVENT_NAME','schedule')
    monkeypatch.setitem(sys.modules,'cdb_global_writer_lock',SimpleNamespace(verify=lambda *args:None))
    monkeypatch.setattr(itf,'gh',lambda *args:pytest.fail('remote mutation attempted'))
    counts = dict(staged_matches=0, new_stat_values=0, missing_match=0, invalid=0, duplicate_input=0)
    itf.dump(tmp_path/'itf-preflight.json', {'guarded_stage':counts})
    itf.dump(tmp_path/'stage/report.json', {'counts':counts})
    itf.dump(tmp_path/'idempotence/report.json', {'counts':{}})
    itf.dump(tmp_path/'persisted-download.json', {'status':'verified','manifest_sha256':'a'*64})
    with pytest.raises(ValueError,match='Replay is not verified zero'):
        itf.receipts(tmp_path)


def test_public_itf_summary_only_aggregates():
    result = {
        'pairs': [{'url': 'private-asset', 'name': 'private-object'}],
        'sample': [{'match_id': 'private-match', 'additions': {'p1_aces': 123}}],
        'counts_by_asset': {'private-digest-a': {'input': 3, 'unresolved_rows': 0},
                            'private-digest-b': {'input': 5, 'unresolved_rows': 2}},
        'guarded_stage': {'staged_matches': 4, 'new_stat_values': 10, 'unknown': 'private-value'},
    }
    public = itf.public_preflight(result)
    assert public['batch_count'] == 2 and public['batches_ready'] == 1
    assert public['totals']['input'] == 8 and public['totals']['unresolved_rows'] == 2
    assert public['guarded_stage']['new_stat_values'] == 10
    assert 'private-' not in json.dumps(public) and not public['production_mutated']


def test_public_workflow_artifact_excludes_itf_private_preflight():
    root = Path(__file__).resolve().parents[1]
    workflow = (root / '.github/workflows/cdb-staged-stats-import.yml').read_text()
    artifact = workflow.split('Retain provenance and independent readback evidence', 1)[1]
    assert '/itf-preflight.json' not in artifact
    assert '/itf-import-receipt-' not in artifact
    assert '/itf-preflight-summary.json' in artifact
    assert 'test "$BLINQ_ITF_AUTO_IMPORT" = true' in workflow
