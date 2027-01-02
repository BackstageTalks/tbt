from copy import deepcopy
from datetime import datetime, timezone, timedelta
from unittest.mock import patch
import pytest
from scripts import ace_api_price_policy as policy
from scripts import pulse_sk_offer as sk
from tbt.services.projection_odds import _player_ou_probability

NOW=datetime(2027,1,2,8,tzinfo=timezone.utc)
CAPTURE='2027-01-02T07:30:00+00:00'
START='2027-01-02T09:00:00+00:00'

def ace(**updates):
    return dict(dict(market='aces',event_id='test-1',selection_id='p1',
                     player1={'id':'p1','name':'Alice Example'},player2={'id':'p2','name':'Beth Other'},
                     price_contract='player_total_ou',odds_contract_version='ace_df_real_api_v1',
                     odds_source='rapidapi',provider_id=1,captured_at=CAPTURE,scheduled_at=START,
                     price_status='priced_projection',odds=1.87,market_line=7.5,ou_side='over',
                     projection=10.0), **updates)

def sk_ace(**updates):
    return ace(**dict(dict(odds_source='pulse_sk',provider_id=5,odds_bookmaker='Tipsport',
                          odds_provider_event_id='provider-2',odds_market_id='market-2',odds_scheduled_at=START),**updates))

def event(**updates):
    return dict(dict(book='tipsport',players=['Example Alice','Other Beth'],event_id='book-id',
                  captured_at=CAPTURE,scheduled_at=START,
                  lines=[dict(player=0,line=8.5,over=1.81,under=1.95,market_id='new-book-market')]),**updates)

def test_flags_default_off_and_independent():
    assert not policy.enabled({})
    assert policy.minimum_probability({})==.60
    assert policy.minimum_probability({'TBT_ACES_SK_MIN55':'true'})==.60
    assert policy.minimum_probability({'TBT_ACES_SK_ONLY':'true'})==.60
    assert policy.minimum_probability({'TBT_ACES_SK_ONLY':'true','TBT_ACES_SK_MIN55':'true'})==.55

def test_api_only_and_no_quote_wait_without_public_card():
    out,audit=policy.filter_new_aces([ace(),ace(odds=None)],[],NOW)
    assert out==[] and audit['api_only_waiting']==1 and audit['no_verified_sk_price']==1

def test_sk_only_actual_probability():
    r=sk_ace();before=deepcopy(r)
    out,audit=policy.filter_new_aces([r],[],NOW)
    assert audit['sk_qualified']==1
    assert out[0]['model_probability']==round(_player_ou_probability(10,'aces',7.5),4)
    assert r==before

def test_sk_different_line_uses_sk_probability_not_api():
    r=ace()
    out,stats=sk.apply_offer([r],{'test-1':[(event(),{0:0,1:1})]},[r],lambda x:x,NOW)
    assert stats['priced']==1 and out[0]['market_line']==8.5
    cards,_=policy.filter_new_aces(out,[],NOW)
    assert len(cards)==1 and cards[0]['odds']==1.81
    assert cards[0]['model_probability']==round(_player_ou_probability(10,'aces',8.5),4)
    assert cards[0]['model_probability']!=round(_player_ou_probability(10,'aces',7.5),4)

@pytest.mark.parametrize('updates',[{'odds_market_id':''},{'odds_scheduled_at':'2027-01-02T07:50:00+00:00'},
    {'odds_scheduled_at':'2027-01-02T10:00:00+00:00'},{'captured_at':'2027-01-01T23:00:00+00:00'},
    {'scheduled_at':'2027-01-02T07:59:59+00:00'},{'odds':2.0},{'selection_id':'bad'},
    {'market_line':9.5},{'ou_side':'under'},{'odds':1.4}])
def test_bad_sk_evidence_fails_closed(updates):
    assert policy.filter_new_aces([sk_ace(**updates)],[],NOW)[0]==[]

def test_only_55_to_60_line_probability_relaxed(monkeypatch):
    # Force a boundary probability independently from the separate cushion
    # guard, to test the requested gate rather than change the count model.
    with patch('tbt.services.projection_odds._player_ou_probability',return_value=.575):
        old,_=sk.price_card(ace(),[(event(),{0:0,1:1})],NOW)
        new,_=sk.price_card(ace(),[(event(),{0:0,1:1})],NOW,min_probability=.55)
        assert old is None and new['model_probability']==.575
        assert policy.filter_new_aces([new],[],NOW,min_probability=.60)[0]==[]
        out,audit=policy.filter_new_aces([new],[],NOW,min_probability=.55)
        assert len(out)==1 and audit['added_55_to_60']==1
    with patch('tbt.services.projection_odds._player_ou_probability',return_value=.549):
        assert policy.filter_new_aces([sk_ace()],[],NOW,min_probability=.55)[0]==[]

def test_other_markets_and_issued_unchanged():
    old=ace();old_copy=deepcopy(old)
    df={'market':'double_faults','model_probability':.59}
    most={'market':'most_aces','model_probability':.59}
    out,audit=policy.filter_new_aces([old,df,most],['test-1'],NOW,min_probability=.55)
    assert out==[old_copy,df,most] and old==old_copy
    assert audit['prior_issued_retained']==1

def test_late_sk_source_mark_actual_quote_only():
    a=sk_ace();b=ace(event_id='other');feed={'ace_picks':[a,b]}
    policy.mark_issued_sk_sources(feed)
    assert a['sk_books']==['t'] and 'sk_books' not in b

def test_55_projection_admission_only_for_aces():
    from tbt.services import ace_selection as sel
    p1={"estimate":10., "samples":30, "surface_samples":15}
    p2={"estimate":8., "samples":30, "surface_samples":15}
    # Shortlist threshold is independent of the actual SK market probability.
    # Most Aces/DF callers retain .60 default.
    with patch.object(sel,"_predictive_confidence",return_value=(.575,.575,2.,None)), patch.object(sel,"_apply_empirical_calibration",return_value=.575):
        assert sel._card(ace(),"aces",p1,p2) is None
        assert sel._card(ace(),"double_faults",p1,p2,confidence_floor=.55) is None
        assert sel._card(ace(),"aces",p1,p2,confidence_floor=.55)["projection_confidence"]==.575
        assert sel._card(ace(),"aces",p1,p2,confidence_floor=.60) is None
