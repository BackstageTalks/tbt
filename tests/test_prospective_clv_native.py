from copy import deepcopy
from datetime import datetime, timedelta, timezone
from tbt.services.actual_start_receipts import (native_identity_for_prediction, row_identity,
    update, verified_for_row, compatible_row)
from tbt.services.publication import prepare_market_publication_evidence, confirm_market_publications
from pulse_sk_clv import contract

T=datetime(2026,12,24,12,tzinfo=timezone.utc)

def source():
    row={'id':'deterministic-app-id','event_id':'native-event','player1':{'id':'a','name':'A'},'player2':{'id':'b','name':'B'},'tournament_id':'t9','scheduled_at':T.isoformat()}
    raw={'id':'native-event','homeTeam':{'id':'a'},'awayTeam':{'id':'b'},'tournament':{'id':'t9'},'season':{'id':'s26'},'startTimestamp':T.timestamp()}
    return row,raw

def test_native_witness_and_explicit_start_no_legacy_alias():
    row,raw=source()
    w=native_identity_for_prediction(raw,row);assert w and w['season_id']=='s26'
    full={**row,'season_id':w['season_id'],'clv_native_identity':w}
    assert row_identity(full)==w
    assert row_identity(row) is None
    ev={**raw,'actualStartTimestamp':T.timestamp()+60,'status':{'type':'inprogress'}}
    now=T+timedelta(minutes=2);receipts={}
    update(receipts,full,ev,now)
    assert verified_for_row(receipts,full,now)
    for k,v in (('season',{}),('seasonId','wrong'),('tournamentId','wrong'),('startTimestamp',T.timestamp()+60),('id','wrong'),('homeTeam',{'id':'wrong'})):
        assert native_identity_for_prediction({**raw,k:v},row) is None
    for k,v in (('event_id','wrong'),('season_id','wrong'),('scheduled_at',(T+timedelta(minutes=10)).isoformat()),('tournament_id','wrong')):
        assert not compatible_row({**full,k:v},receipts['native-event'])
    assert row_identity({**full,'clv_native_identity':{}}) is None

def test_prospective_native_identity_and_actual_sg_quote_prepared_confirmed():
    row,raw=source()
    w=native_identity_for_prediction(raw,row);row.update(season_id=w['season_id'],clv_native_identity=w)
    quote={'odds_source':'pulse_sk','odds_bookmaker':'Niké','odds_provider_event_id':'1','odds_scheduled_at':T.isoformat(),'odds_market_id':'total-sets','captured_at':(T-timedelta(hours=3)).isoformat(),'price_status':'priced_projection','provider_id':99,'market_line':2.5,'selection_id':'sets:over:2.5','odds':2.2}
    pub={'section':'sets','market':'sets','publication_key':'x','publication_status':'pending','model_version':'v',**quote}
    card={**row,'market':'sets','model_version':'v',**quote}
    row['market_publications']=[pub]
    feed={'generated_at':(T-timedelta(hours=3)).isoformat(),'sg_picks':[card]}
    for bad in (None,'missing','conflict','name','book','time','line','winner','schedule'):
        r=deepcopy(row);f=deepcopy(feed)
        c=f['sg_picks'][0]
        if bad=='missing':c.pop('clv_native_identity');c.pop('season_id')
        if bad=='conflict':c['season_id']='other'
        if bad=='name':c['player1']['name']='Different'
        if bad=='book':c['odds_bookmaker']='Tipsport'
        if bad=='time':c['captured_at']=(T-timedelta(hours=4)).isoformat()
        if bad=='line':c['market_line']=3.5
        if bad=='winner':c['match_winner_market']={'odds':2.0}
        if bad=='schedule':c['odds_scheduled_at']=(T+timedelta(minutes=1)).isoformat()
        prepared,n=prepare_market_publication_evidence([r],f,T-timedelta(hours=2,minutes=1))
        confirmed,nc=confirm_market_publications(prepared,f,T-timedelta(hours=2),require_prepared=True)
        assert n==nc==1
        bp=confirmed[0]['market_publications'][0]
        proof=bp['issued_snapshot']
        con=contract(confirmed[0],bp,proof)
        if bad is None:
            assert proof['season_id']=='s26' and proof['tournament_id']=='t9' and proof['players']['player1']['name']=='A'
            assert con['side']=='OVER' and con['line']==2.5 and con['bookmaker']=='Niké'
            assert proof['betting'] is None and proof['captured_at']==quote['captured_at']
        else:
            assert con is None
        assert bp['odds']==2.2


def test_reverify_clv_at_confirmation():
    from issued_identity_sidecar import freeze_at_confirmation
    from issued_replay_evidence import frozen_snapshot
    row,raw=source();w=native_identity_for_prediction(raw,row);row.update(season_id=w['season_id'],clv_native_identity=w)
    quote={'odds_source':'pulse_sk','odds_bookmaker':'Niké','odds_provider_event_id':'1','odds_scheduled_at':T.isoformat(),'odds_market_id':'total-sets','captured_at':(T-timedelta(hours=3)).isoformat(),'price_status':'priced_projection','provider_id':99,'market_line':2.5,'selection_id':'sets:over:2.5','odds':2.2}
    pub={'section':'sets','market':'sets','publication_key':'x','publication_status':'pending','model_version':'v',**quote}
    card={**row,'market':'sets','model_version':'v',**quote}; row['market_publications']=[pub]
    feed={'generated_at':(T-timedelta(hours=3)).isoformat(),'sg_picks':[card]}
    cases=[{}, {'odds_bookmaker':'Tipsport'}, {'odds_provider_event_id':'2'}, {'captured_at':(T-timedelta(hours=2,minutes=10)).isoformat()}, {'odds_market_id':'other'}, {'odds_market_id':None}, {'market_line':3.5}, {'scheduled_at':(T+timedelta(minutes=1)).isoformat()}, {'season_id':'wrong'}, {'player1':{'id':'a','name':'Different'}}, {'clv_native_identity':None}]
    for i,changes in enumerate(cases):
        p,n=prepare_market_publication_evidence([deepcopy(row)],deepcopy(feed),T-timedelta(hours=2,minutes=1));assert n==1
        f=deepcopy(feed);f['sg_picks'][0].update(changes)
        c,nc=confirm_market_publications(p,f,T-timedelta(hours=2),require_prepared=True);assert nc==1
        bp=c[0]['market_publications'][0];assert bp['publication_status']=='published' and bp['odds']==2.2
        assert frozen_snapshot(c[0],bp) is not None
        try: rc=freeze_at_confirmation(c[0],bp,confirmed_at=T-timedelta(hours=2),source_manifest_sha256='a'*64)
        except ValueError:rc=None
        assert bool(rc)==(i==0),changes
        if i==0:
            bp.pop('clv_confirmation_witness')
            try:freeze_at_confirmation(c[0],bp,confirmed_at=T-timedelta(hours=2),source_manifest_sha256='a'*64);assert False
            except ValueError:pass


def test_match_winner_reverify_clv_at_confirmation():
    from issued_identity_sidecar import freeze_at_confirmation
    from issued_replay_evidence import frozen_snapshot
    row,raw=source();w=native_identity_for_prediction(raw,row);row.update(season_id=w['season_id'],clv_native_identity=w)
    qtime=(T-timedelta(hours=3)).isoformat()
    bet={'market':'match_winner','selection_id':'a','selection':'A','odds':1.72,'model_probability':.7,'blinq_probability':.64,'fair_implied_probability':.57,'edge':.13,'expected_value':.204,'provider_id':5,'captured_at':qtime,'betting_day':'2026-12-24','odds_source':'pulse_sk','odds_bookmaker':'Niké','odds_provider_event_id':'1','odds_bookmaker_count':1,'odds_price_basis':'single_classical_book'}
    market={'player1_odds':1.72,'player2_odds':2.2,'player1_implied_probability':.57,'player2_implied_probability':.43,'captured_at':qtime,'provider_id':5,'odds_source':'pulse_sk','odds_bookmaker':'Niké','odds_provider_event_id':'1','odds_bookmaker_count':1,'odds_price_basis':'single_classical_book'}
    pub={'section':'top_daily','market':'match_winner','publication_key':'x','publication_status':'pending','model_version':'v',**bet}
    card={**row,'market':'match_winner','betting':bet,'match_winner_market':market,'model_version':'v'}
    row['market_publications']=[pub];feed={'generated_at':qtime,'top_daily_picks':[card]}
    for name in ('valid','book','time','eventid','name','no_marker'):
        p,n=prepare_market_publication_evidence([deepcopy(row)],deepcopy(feed),T-timedelta(hours=2,minutes=1));assert n==1
        f=deepcopy(feed);c=f['top_daily_picks'][0]
        if name=='book':c['betting']['odds_bookmaker']='Tipsport';c['match_winner_market']['odds_bookmaker']='Tipsport'
        if name=='eventid':c['betting']['odds_provider_event_id']='2';c['match_winner_market']['odds_provider_event_id']='2'
        if name=='time':c['betting']['captured_at']=(T-timedelta(hours=2,minutes=10)).isoformat();c['match_winner_market']['captured_at']=c['betting']['captured_at']
        if name=='name':c['player1']['name']='Different'
        if name=='no_marker':c.pop('clv_native_identity')
        confirmed,nc=confirm_market_publications(p,f,T-timedelta(hours=2),require_prepared=True);assert nc==1
        bp=confirmed[0]['market_publications'][0];assert frozen_snapshot(confirmed[0],bp) is not None
        try: rc=freeze_at_confirmation(confirmed[0],bp,confirmed_at=T-timedelta(hours=2),source_manifest_sha256='a'*64)
        except ValueError:rc=None
        assert bool(rc)==(name=='valid'),name
