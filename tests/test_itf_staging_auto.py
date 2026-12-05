import gzip
import hashlib
import io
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
    assert itf.pending([[a,b]], read=lambda _: b'unreadable') == [pair]
    body=json.dumps(receipt(pair)).encode()
    r=asset('itf-import-receipt-'+itf.key(pair)+'.json',body,3)
    assert itf.pending([[a],[b,r]],read=lambda _:body)==[]
    assert itf.state([],NOW,enabled=True)['status']=='clear'
    bad=receipt(pair); bad['second_run_new_values']=1
    with pytest.raises(ValueError,match='Unverified import receipt'):
        itf.pending([[a,b,r]],read=lambda _:json.dumps(bad).encode())
    # Changed input digest cannot inherit the old receipt.
    b2=asset(b['name'],b'changed',4)
    assert len(itf.pending([[a,b2,r]], read=lambda _: b'unreadable'))==1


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


def legacy_observation():
    return row({ACE: 4}, week='2022-01-03', provider_context={
        '_tbt_provider_event_id': '123',
        '_tbt_statistics': {'schema': 3, 'event_id': '123', 'source': 'tennisapi1',
                            'fetched_at': '2026-11-25T10:00:00Z', 'status': 'ok',
                            'origin': 'itf_week_gapfill_stage'}})


def current_observation():
    m = match()
    event = {'id': 123, 'homeTeam': {'id': 11, 'name': 'First Player'},
             'awayTeam': {'id': 22, 'name': 'Second Player'},
             'tournament': {'name': 'ITF M15 Test'}, 'status': {'type': 'finished'},
             'winnerCode': 1, 'startTimestamp': int(m.scheduled_at.timestamp())}
    return dict(legacy_observation(), canonical_identity=itf.canonical_identity(m), source_event=event)


def staging_fixture(rows, *, report_changes=None, corrupt=None):
    report = dict(schema=1, cdb_writes=0, stats_rows=sum(bool(r['stats']) for r in rows),
                  linked=len(rows), stats_with_serve_return=sum(RATE in r['stats'] for r in rows),
                  last_complete_week='2022-01-03')
    report.update(report_changes or {})
    body = gzip.compress(b''.join(json.dumps(r).encode() + b'\n' for r in rows))
    if corrupt is not None:
        body = corrupt
    report_body = json.dumps(report).encode()
    a = asset('itf-auto-2022-01-03-2022-01-03.jsonl.gz', body)
    b = asset('itf-auto-2022-01-03-2022-01-03.report.json', report_body, 2)
    return [[a, b]], {'data': a, 'report': b}, lambda item: {1: body, 2: report_body}[item['id']]


def test_legacy_quarantine_clear_after_48h_and_excluded_from_all_import_batches():
    pages, pair, read = staging_fixture([legacy_observation()])
    todo, legacy = itf.classify_pending(pages, read=read)
    assert todo == [] and legacy == [pair]
    status = itf.state(todo, NOW, enabled=False, legacy=legacy)
    assert status['status'] == 'clear' and status['pending_assets'] == 0
    assert status['legacy_unprovable_assets'] == 1
    assert status['oldest_legacy_unprovable_at'] == itf.stamp(pair['data']['updated_at']).isoformat()
    assert itf.pending(pages, read=read) == []
    # Both default and --all prepare paths use import_batches.
    assert itf.import_batches(itf.inventory(pages)[0], read=read) == ([], [pair], [])
    assert itf.import_batches(itf.unreceipted(pages, read=read), read=read) == ([], [pair], [])


def test_current_format_48h_guard_and_import_candidates():
    pages, pair, read = staging_fixture([current_observation()])
    todo, legacy = itf.classify_pending(pages, read=read)
    assert todo == [pair] and legacy == []
    assert itf.state(todo, NOW, enabled=False, legacy=legacy)['status'] == 'blocked'
    active, quarantined, rows = itf.import_batches(todo, read=read)
    assert active == [pair] and quarantined == [] and len(rows) == 1


@pytest.mark.parametrize('case', ['mixed', 'partial', 'bad-report', 'bad-gzip', 'empty', 'wrong-legacy-shape'])
def test_uncertain_batches_stay_pending_and_cannot_import(case):
    rows = [legacy_observation()]
    changes, corrupt = {}, None
    if case == 'mixed':
        rows.append(current_observation())
    elif case == 'partial':
        rows[0]['source_event'] = {}
    elif case == 'bad-report':
        changes['stats_rows'] = 999
    elif case == 'bad-gzip':
        corrupt = b'not gzip'
    elif case == 'empty':
        rows = []
    else:
        rows[0]['provider_context'] = {}
    pages, pair, read = staging_fixture(rows, report_changes=changes, corrupt=corrupt)
    todo, legacy = itf.classify_pending(pages, read=read)
    assert todo == [pair] and legacy == []
    assert itf.state(todo, NOW, enabled=False, legacy=legacy)['status'] == 'blocked'
    with pytest.raises((ValueError, OSError, EOFError)):
        itf.import_batches(todo, read=read)


def test_unreadable_report_and_digest_failure_stay_pending():
    pages, pair, read = staging_fixture([legacy_observation()])
    def bad_report(item):
        return b'not json' if item == pair['report'] else read(item)
    def failed_read(item):
        raise ValueError('checksum mismatch')
    for reader in (bad_report, failed_read):
        assert itf.classify_pending(pages, read=reader) == ([pair], [])


@pytest.mark.parametrize('marker_id,change,expected', [
    ('hist-js:atp:event', None, True),
    ('hist-js:atp:event', 'missing-event', None),
    ('hist-js:atp:event', 'wrong-player', None),
    ('hist-js:atp:event', 'wrong-winner', None),
    ('hist-js:atp:event', 'mismatch-marker', None),
    ('999', None, None),
])
def test_hist_js_marker_requires_full_event_proof_and_rejects_numeric_conflicts(marker_id, change, expected):
    m = match(provider_payload={'_tbt_event_identity': {'event_id': marker_id, 'status': 'finished'}})
    r = current_observation()
    if change == 'missing-event':
        del r['source_event']
    elif change == 'wrong-player':
        r['source_event']['homeTeam']['id'] = 999
    elif change == 'wrong-winner':
        r['source_event']['winnerCode'] = 2
    elif change == 'mismatch-marker':
        m.provider_payload['_tbt_event_identity']['status'] = 'mismatch'
    assert itf.proof(m, r) is expected


def test_quarantine_status_preserves_deployed_admin_wire_contract(monkeypatch):
    pages, pair, read = staging_fixture([legacy_observation()])
    todo, legacy = itf.classify_pending(pages, read=read)
    result = itf.state(todo, NOW, enabled=False, legacy=legacy)
    assert result['legacy_unprovable_assets'] == 1
    assert result['oldest_legacy_unprovable_at'] is not None
    monkeypatch.setenv('BLINQ_SHARED_API_BUDGET_URL', 'https://example.invalid/api/v1/internal/api-budget/reserve')
    monkeypatch.setenv('BLINQ_SHARED_API_BUDGET_TOKEN', 'synthetic-only')
    captured = []
    def open_status(req, timeout):
        captured.append(json.loads(req.data))
        return io.BytesIO(json.dumps({'stored': True, 'observed_at': result['observed_at']}).encode())
    monkeypatch.setattr(itf.urllib.request, 'build_opener', lambda *args: SimpleNamespace(open=open_status))
    itf.publish_status(result)
    assert captured == [{k: result[k] for k in ('schema', 'status', 'auto_enabled',
                         'pending_assets', 'oldest_pending_at', 'observed_at')}]
    assert captured[0]['status'] == 'clear'
    assert result['legacy_unprovable_assets'] == 1


@pytest.mark.parametrize('stopped,next_weeks,expected', [
    ('budget', 7, 'legacy'),     # real shape: one partial week persisted after a budget stop
    ('budget', 14, 'pending'),   # more than one extra week is not explained
    (None, 7, 'pending'),        # without a budget stop, no extra week is allowed
])
def test_budget_stop_partial_week_is_quarantined_only_within_one_week(stopped, next_weeks, expected):
    from datetime import date, timedelta
    late = legacy_observation()
    late['week'] = (date(2022, 1, 3) + timedelta(days=next_weeks)).isoformat()
    changes = {'stopped': stopped} if stopped else {}
    pages, pair, read = staging_fixture([legacy_observation(), late], report_changes=changes)
    todo, legacy = itf.classify_pending(pages, read=read)
    assert (legacy == [pair] and todo == []) if expected == 'legacy' else (todo == [pair] and legacy == [])


def _identity_event(*, home=("11", "First Player"), away=("22", "Second Player"),
                    tournament="Croatia F2, Singles", winner_code=1):
    m = match()
    identity = itf.canonical_identity(m)
    identity.update(tournament="M25 Rovinj", tournament_level="itf futures")
    event = {"id": 123, "homeTeam": {"id": int(home[0]), "name": home[1]},
             "awayTeam": {"id": int(away[0]), "name": away[1]},
             "tournament": {"name": tournament}, "status": {"type": "finished"},
             "winnerCode": winner_code, "startTimestamp": int(m.scheduled_at.timestamp())}
    return identity, event


def test_exact_player_ids_tolerate_tournament_and_name_text():
    identity, event = _identity_event()
    identity["player1_id"], identity["player2_id"] = "11", "22"
    identity["winner_id"] = "11"
    assert itf.verified_event(identity, event) is True
    # Same IDs, swapped sides: orientation comes from IDs, not names.
    swapped = {**event, "homeTeam": event["awayTeam"], "awayTeam": event["homeTeam"], "winnerCode": 2}
    assert itf.verified_event(identity, swapped) is False
    # Different spelling of a name is tolerated only because both IDs match.
    renamed = {**event, "homeTeam": {"id": 11, "name": "F. Player-Jr"}}
    assert itf.verified_event(identity, renamed) is True


def test_exact_ids_still_require_winner_week_level_and_finished():
    identity, event = _identity_event()
    identity["player1_id"], identity["player2_id"] = "11", "22"
    identity["winner_id"] = "11"
    assert itf.verified_event(identity, {**event, "winnerCode": 2}) is None
    assert itf.verified_event(identity, {**event, "startTimestamp": event["startTimestamp"] + 8 * 86400}) is None
    assert itf.verified_event({**identity, "tournament_level": "atp challenger"}, event) is None
    assert itf.verified_event(identity, {**event, "status": {"type": "inprogress"}}) is None


def test_without_exact_ids_text_must_match_exactly():
    identity, event = _identity_event()
    identity["player1_id"], identity["player2_id"] = "hist-a", "hist-b"
    identity["winner_id"] = "hist-a"
    identity["player1_name"], identity["player2_name"] = "First Player", "Second Player"
    # Tournament text differs and IDs are from another namespace -> rejected.
    assert itf.verified_event(identity, event) is None
    # Only one ID matching is not "exact": still needs exact text.
    identity2 = {**identity, "player1_id": "11", "winner_id": "11"}
    assert itf.verified_event(identity2, event) is None


def _xw_row(event_id, provider, canonical, names=("Alpha One", "Beta Two"), winner=0, level="itf futures"):
    """provider/canonical: [home_id, away_id]; names in home/away order."""
    m = match()
    identity = itf.canonical_identity(m)
    identity.update(player1_id=canonical[0], player2_id=canonical[1],
                    player1_name=names[0], player2_name=names[1],
                    winner_id=canonical[winner], tournament_level=level)
    raw = {"id": event_id, "homeTeam": {"id": int(provider[0]), "name": names[0]},
           "awayTeam": {"id": int(provider[1]), "name": names[1]},
           "status": {"type": "finished"}, "winnerCode": winner + 1,
           "startTimestamp": int(m.scheduled_at.timestamp()), "tournament": {"name": "Croatia F2"}}
    return {"canonical_identity": identity, "source_event": raw}


def test_crosswalk_requires_two_independent_events_and_bijection():
    one = [_xw_row(1, ["11", "500"], ["11", "hist-a"])]
    assert itf.build_crosswalk(one) == {}  # a single event is never enough
    two = one + [_xw_row(2, ["12", "500"], ["12", "hist-a"], names=("Gamma Three", "Beta Two"))]
    assert itf.build_crosswalk(two) == {"500": "hist-a"}
    # Same provider ID pointing at two canonical IDs -> ambiguous, unresolved.
    conflict = two + [_xw_row(3, ["13", "500"], ["13", "hist-b"], names=("Delta Four", "Beta Two"))]
    assert "500" not in itf.build_crosswalk(conflict)
    # Two provider IDs onto one canonical ID -> not bijective, unresolved.
    split = two + [_xw_row(4, ["14", "501"], ["14", "hist-a"], names=("Eps Five", "Beta Two")),
                   _xw_row(5, ["15", "501"], ["15", "hist-a"], names=("Zeta Six", "Beta Two"))]
    assert itf.build_crosswalk(split) == {}


def test_crosswalk_rejects_name_week_winner_or_level_mismatch():
    base = [_xw_row(1, ["11", "500"], ["11", "hist-a"]),
            _xw_row(2, ["12", "500"], ["12", "hist-a"], names=("Gamma Three", "Beta Two"))]
    bad_name = _xw_row(2, ["12", "500"], ["12", "hist-a"], names=("Gamma Three", "Beta Twoo"))
    bad_name["canonical_identity"]["player2_name"] = "Beta Two"
    assert itf.build_crosswalk([base[0], bad_name]) == {}
    wrong_winner = _xw_row(2, ["12", "500"], ["12", "hist-a"], names=("Gamma Three", "Beta Two"))
    wrong_winner["canonical_identity"]["winner_id"] = "hist-a"
    assert itf.build_crosswalk([base[0], wrong_winner]) == {}
    atp = _xw_row(2, ["12", "500"], ["12", "hist-a"], names=("Gamma Three", "Beta Two"), level="atp challenger")
    assert itf.build_crosswalk([base[0], atp]) == {}


def test_verified_event_uses_crosswalk_only_with_exact_full_names():
    row = _xw_row(9, ["11", "500"], ["11", "hist-a"])
    xw = {"500": "hist-a"}
    assert itf.verified_event(row["canonical_identity"], row["source_event"], xw) is True
    assert itf.verified_event(row["canonical_identity"], row["source_event"]) is None
    renamed = dict(row["source_event"], awayTeam={"id": 500, "name": "B. Two"})
    assert itf.verified_event(row["canonical_identity"], renamed, xw) is None


def test_partial_receipt_is_valid_only_with_matching_status():
    a, b = pairs(); pair = {"data": a, "report": b}
    partial = dict(receipt(pair), status="VERIFIED_PARTIAL", unresolved_rows=355)
    assert itf.receipt_valid(pair, partial)
    assert not itf.receipt_valid(pair, dict(partial, status="VERIFIED"))
    assert not itf.receipt_valid(pair, dict(receipt(pair), status="VERIFIED_PARTIAL"))
    assert not itf.receipt_valid(pair, dict(partial, unresolved_rows=-1))
    body = json.dumps(partial).encode()
    r = asset("itf-import-receipt-" + itf.key(pair) + ".json", body, 3)
    assert itf.pending([[a], [b, r]], read=lambda _: body) == []


def test_crosswalk_ignores_evidence_rejected_by_canonical_snapshot():
    # Codex review #2078 P1: missing/stale canonical matches or contested
    # events must not authorize a mapping.
    rows = [_xw_row(1, ["11", "500"], ["11", "hist-a"]),
            _xw_row(2, ["12", "500"], ["12", "hist-a"], names=("Gamma Three", "Beta Two"))]
    for i, row in enumerate(rows):
        row["match_id"] = f"m{i}"; row["provider_event_id"] = row["source_event"]["id"]
    assert itf.build_crosswalk(rows) == {"500": "hist-a"}  # no snapshot given
    assert itf.build_crosswalk(rows, matches={}, owners={}) == {}  # matches missing
    real = match()
    stale = {"m0": real, "m1": real}  # canonical identity differs from staged rows
    assert itf.build_crosswalk(rows, matches=stale, owners={}) == {}
