"""New internal CLV witness fields must not leave the authorized consumer boundary."""
import ast
from copy import deepcopy
from pathlib import Path
from tbt.services.entitlements import scrub_clv_internal_fields, redact_match_intelligence


def test_clv_scrub_preserves_consumer_data_and_source():
    clean_pub={'market':'sets','issued_snapshot':{'odds':1.76,'bookmaker':'Nike'},'prepared_snapshot':{'market_captured_at':'receipt'},'betting':{'odds':1.76}}
    pub={**clean_pub,'clv_confirmation_witness':{'prepared_sha256':'test'}}
    identity={'event_id':'123','player1_id':'7','player2_id':'8'}
    row={'event_id':'123','clv_native_identity':identity,'market_publications':[pub]}
    clean_row={'event_id':'123','market_publications':[clean_pub]}
    clean_metadata={'plan':'elite','dashboard_kpi_cards':[{'count':9,'roi':3.5}]}
    feed={'upcoming':[row],'results':[row],'sg_picks':[row],'board_results':[row],'metadata':clean_metadata}
    before=deepcopy(feed)
    clean=scrub_clv_internal_fields(feed)
    assert clean=={**feed,**{k:[clean_row] for k in ('upcoming','results','sg_picks','board_results')}}
    assert feed==before and pub['clv_confirmation_witness'] and row['clv_native_identity'] is identity
    assert clean['metadata'] is clean_metadata
    assert scrub_clv_internal_fields(clean) is clean
    assert scrub_clv_internal_fields({'clv_native_identity':None,'clv_confirmation_witness':False})=={}
    assert redact_match_intelligence(row, {'sections':{'statistics':True,'history':True}})==clean_row


def test_clv_scrub_is_at_authorized_feed_boundary():
    source=(Path(__file__).resolve().parents[1]/'api/function_app.py').read_text()
    func=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name=='_build_authorized_feed_payload')
    scrubbed=[r for r in ast.walk(func) if isinstance(r,ast.Return) and isinstance(r.value,ast.Call)
              and isinstance(r.value.func,ast.Name) and r.value.func.id=='scrub_clv_internal_fields']
    assert len(scrubbed)==2
    assert all(len(r.value.args)==1 and isinstance(r.value.args[0],ast.Name) and r.value.args[0].id=='data' for r in scrubbed)
    assert not any(isinstance(r,ast.Return) and isinstance(r.value,ast.Name) and r.value.id=='data' for r in ast.walk(func))
