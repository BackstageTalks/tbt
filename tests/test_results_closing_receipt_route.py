"""Existing Results entry point: actual authorization, page and off-switch tests."""
from types import SimpleNamespace
import pytest
import function_app as api
from tbt.services import closing_receipt_projection as p
from test_closing_receipt_projection import fixture,index
from test_feed_lazy_authorized_kpis_20261111 import _stub_authenticated_feed

def req(**params):return SimpleNamespace(params=params,headers={})

def setup(monkeypatch,flag="true"):
    _stub_authenticated_feed(monkeypatch)
    monkeypatch.setenv("BLINQ_CLOSING_RECEIPT_PROJECTION_ENABLED",flag)
    row,pub,receipt=fixture()
    # Existing verified Results filters yield exact entitled publication.
    monkeypatch.setattr(api,"runtime_settled_results",lambda *_a,**_k:[row])
    monkeypatch.setattr(api,"match_detail_entitlements",lambda *_:{"allowed":True,"sections":{"history":True}})
    monkeypatch.setattr(api,"is_suspended",lambda *_:False)
    calls=[]
    def load():
        calls.append(True)
        return index(row,pub,receipt)
    monkeypatch.setattr(p,"load_configured_projection",load)
    return row,calls

def test_real_route_adds_only_minimized_receipt_after_final_filter(monkeypatch):
    row,calls=setup(monkeypatch)
    result=api.results_page(req())
    assert result["total"]==1 and calls==[True]
    attach=result["results"][0]["market_publications"][0]["tennis_receipt"]
    assert attach["strict_true_clv"] is True and set(attach)<=p.FIELDS
    assert "_closing_receipt_detail_grant" not in result
    assert "tennis_receipt" not in row["market_publications"][0]
    assert "tennis_receipt" not in api.feed(req())["results"][0]["market_publications"][0]

@pytest.mark.parametrize("flag",["","false","TRUE"])
def test_real_route_flag_off_identical_results_no_read(monkeypatch,flag):
    row,calls=setup(monkeypatch,flag)
    result=api.results_page(req())
    assert result["results"]==[api._results_page_row(row)] and not calls

def test_real_route_never_reads_when_locked_or_page_empty(monkeypatch):
    row,calls=setup(monkeypatch)
    monkeypatch.setattr(api,"match_detail_entitlements",lambda *_:{"allowed":True,"sections":{"history":False}})
    assert "tennis_receipt" not in api.results_page(req())["results"][0]["market_publications"][0]
    assert not calls
    monkeypatch.setattr(api,"match_detail_entitlements",lambda *_:{"allowed":True,"sections":{"history":True}})
    assert api.results_page(req(page="1",limit="1"))["results"]==[] and not calls
    assert api.results_page(req(window_days="7"))["results"]==[] and not calls

def test_real_route_unauthenticated_or_unverified_never_reads(monkeypatch):
    row,calls=setup(monkeypatch)
    monkeypatch.setattr(api,"_verified_user",lambda _:None)
    assert api.results_page(req())=={"error":"unauthorized"}
    monkeypatch.setattr(api,"_verified_user",lambda _:{"id":"u","email_verified":False})
    assert api.results_page(req())=={"error":"email_not_verified"} and not calls

def test_real_route_missing_index_preserves_baseline(monkeypatch):
    row,calls=setup(monkeypatch)
    monkeypatch.setattr(p,"load_configured_projection",lambda:None)
    result=api.results_page(req())
    assert result["results"]==[api._results_page_row(row)]
