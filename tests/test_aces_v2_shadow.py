from copy import deepcopy
from scripts.aces_v2_shadow import analyze


def row(i, **kw):
    r=dict(match_id=str(i), player_id='p',bookmaker='book',market_id='m',
        tennis_event_id=str(i),source_sha256='a'*64,research_only=True,official_publication=False,
        status='qualified',samples=10,opponent_samples=10,model_probability=.8,
        expected_value=.2,odds=1.5,threshold=4)
    r.update(kw);return r


def test_factorial_shadow_no_public_mutation():
    rows=[row(1),row(2,samples=8,status='insufficient_player_history'),row(3,odds=1.4),row(4,samples=7),row(5,model_probability=.59),row(6,bookmaker=None)]
    original=deepcopy(rows);out=analyze(rows)
    assert rows==original
    assert len(out['control_10_150'])==1
    assert len(out['sample_8_150'])==2
    assert len(out['sample_10_140'])==2
    assert len(out['combined_8_140'])==3
    assert out['provider_requests']==0


def test_one_per_match_and_three_max():
    assert len(analyze([row(1,player_id='a'),row(1,player_id='b')]+[row(i) for i in range(2,8)])['control_10_150'])==3
