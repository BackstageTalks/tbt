import pytest
from tbt.providers.native_winner import winner_markets


def market(ident=1, **kw):
    return dict(marketId=ident, marketPeriod='Extra time', choices=[
        {'name':'1','fractionalValue':'3/5','initialFractionalValue':'1/2','change':1},
        {'name':'2','fractionalValue':'7/5'}], **kw)


def test_contract_shape_without_name():
    # Shape transcribed from docs/TENNISAPI_PROVIDER_CONTRACT_2026-08-24.md;
    # odds values are fixtures, not a captured provider response.
    p={'eventId':42,'markets':[market(11),market(1),market(12)]}
    assert winner_markets(p)==[{'marketName':'Match Winner','choices':[dict(c,choiceName=c['name']) for c in p['markets'][1]['choices']]}]


@pytest.mark.parametrize('p',[{'markets':[market(11)]},{'markets':[market(1,isLive=True)]},
    {'suspended':True,'markets':[market()]},{'markets':[market(1,suspended=True)]},
    {'markets':[dict(marketId=1,choices=[{'name':'1','fractionalValue':'3/5'}])]}])
def test_rejects_unsafe_markets(p):
    assert winner_markets(p)==[]


def test_legacy_envelope_not_rewritten():
    assert winner_markets({'markets':[{'marketName':'Full time'}]}) is None


def test_native_numeric_selector_conflict():
    p={'markets':[market()]}
    p['markets'][0]['choices'][0]['choiceCode']='2'
    assert winner_markets(p)==[]
