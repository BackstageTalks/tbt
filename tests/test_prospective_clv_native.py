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
