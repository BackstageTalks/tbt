"""Offline fixture contracts for the zero-call CH alias candidate census."""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import copy
import sys
import unittest

sys.path[:0] = ["api", "scripts"]
import audit_cdb_native_total_alias_candidates as m


def fixture():
    # The native marker alone cannot prove per-field provenance; exact rate
    # controls and reciprocal integer count closure are also required.
    st = {}
    for side, metric, total, won in ((1,"service",80,48),(2,"return",80,32),
                                    (2,"service",70,42),(1,"return",70,28)):
        prefix = f"p{side}_{metric}_points"
        st[prefix+"_total_n"] = total
        st[prefix+"_won_n"] = won
        st[prefix+"_won"] = won/total
    st["p1_service_points_total"] = 80
    return {"stats_json": st, "scheduled_at": datetime(2023,1,1,tzinfo=timezone.utc),
            "player1_id":"11","player2_id":"22","winner_id":"11","status":"finished",
            "provider_context_json":{"_tbt_provider_event_id":"123",
                "_tbt_event_identity":{"event_id":"123","home":"11","away":"22","status":"finished"},
                "_tbt_statistics":{"event_id":"123","source":"tennisapi1","status":"available",
                                   "schema":5,"fetched_at":"2023-01-02T00:00:00Z"}}}


def test_exact_native_count_aliases_and_no_mutation():
    row = fixture()
    before = copy.deepcopy(row)
    assert m.corroborate(row) is None
    assert row == before
    assert len([k for k in m.LEGACY if row["stats_json"].get(k) is None]) == 3


def test_native_marker_and_identity_provenance_holds():
    for mutation, why in (
        (lambda r:r["provider_context_json"].pop("_tbt_statistics"), "missing_native_marker"),
        (lambda r:r["provider_context_json"]["_tbt_statistics"].update(source="unknown"), "native_marker_or_identity_mismatch"),
        (lambda r:r["provider_context_json"]["_tbt_event_identity"].update(away="33"), "native_marker_or_identity_mismatch"),
        (lambda r:r["provider_context_json"]["_tbt_statistics"].update(fetched_at="2022-01-01T00:00:00Z"), "native_marker_time_unverified"),
        (lambda r:r["provider_context_json"].update(event_id="124"), "missing_native_event_claim"),
        (lambda r:r.update(provider_context_json=None), "missing_native_event_claim"),
    ):
        row=fixture(); mutation(row); assert m.corroborate(row)==why


def test_no_guessed_totals_or_invalid_nonnull_repairs():
    for mutation, why in (
        (lambda s:s.pop("p1_return_points_total_n"), "missing_or_invalid_native_count_pair"),
        (lambda s:s.update(p1_return_points_total_n=0), "missing_or_invalid_native_count_pair"),
        (lambda s:s.update(p1_return_points_won_n=71), "native_count_pair_conflict"),
        (lambda s:s.update(p1_return_points_won=.2), "existing_rate_control_missing_or_conflict"),
        (lambda s:s.update(p1_service_points_total=79), "legacy_total_conflict"),
        (lambda s:s.update(p1_service_points_total=0), "legacy_total_conflict"),
        (lambda s:s.update(p1_service_points_total_n=81,p1_service_points_won_n=48,
                           p1_service_points_total=81,p1_service_points_won=48/81),
         "opposing_service_return_conservation_conflict"),
    ):
        row=fixture(); mutation(row["stats_json"]); assert m.corroborate(row)==why


def test_aggregate_denominator_and_hold_accounting(monkeypatch):
    monkeypatch.setattr(m,"dimensions",lambda r:("atp","Challenger","singles","hard","unknown"))
    monkeypatch.setattr(m,"reason",lambda r,d:("eligible","finished_singles"))
    c=Counter(); a=fixture(); m.add(c,a)
    b=fixture(); b["stats_json"]["p1_service_points_total"]=-1; m.add(c,b)
    assert c["eligible_ch_finished_singles"] == 2
    assert c["eligible_legacy_total_cells"] == 8
    assert c["valid_legacy_total_cells"] == 1
    assert c["invalid_nonnull_legacy_total_cells"] == 1
    assert c["missing_legacy_total_cells"] == 6
    assert c["corroborated_candidate_cells"] == 3
    assert c["held_gap_cells_legacy_total_conflict"] == 3
    monkeypatch.setattr(m,"dimensions",lambda r:("atp","unclassified","unknown","hard","unknown"))
    m.add(c,a)
    assert c["unclassified_rows"] == 1
    assert c["eligible_ch_finished_singles"] == 2


def test_no_default_execution(monkeypatch):
    monkeypatch.setattr(sys,"argv",["audit","--history-dir","unused","--snapshot-report","unused"])
    monkeypatch.setattr(m,"audit",lambda *a:unittest.TestCase().fail("audit must be explicitly opted in"))
    with unittest.TestCase().assertRaises(SystemExit):
        m.main()


def test_audit_checks_complete_identity_inventory_and_snapshot_pin(monkeypatch):
    entries={y:{"asset":f"history-{y}.parquet","rows":1} for y in ("2021","2022","2023")}
    checks=[]
    def snapshot(*_):
        checks.append(True)
        return ("a"*64,"2027-01-01T00:00:00+00:00",entries)
    class Batch:
        def to_pylist(self):
            return [fixture()]
    class Parquet:
        def __init__(self,_):
            self.metadata=type("Meta",(),{"num_rows":1})()
        def iter_batches(self,**kwargs):
            yield Batch()
    seen=[]
    monkeypatch.setattr(m,"checked_snapshot",snapshot)
    monkeypatch.setattr(m.pq,"ParquetFile",Parquet)
    monkeypatch.setattr(m,"decode",lambda obj:obj)
    monkeypatch.setattr(m,"register_identity",lambda row,y,store:seen.append(y))
    monkeypatch.setattr(m,"dimensions",lambda r:("atp","Challenger","singles","hard","unknown"))
    monkeypatch.setattr(m,"reason",lambda r,d:("eligible","finished_singles"))
    r=m.audit(Path("/synthetic"),Path("/synthetic/receipt"))
    assert seen == ["2021","2022","2023"] and len(checks)==2
    assert r["provider_calls"]==r["canonical_writes"]==0 and r["import_ready"] is False
    assert r["year_counts"]["2022"]["corroborated_candidate_cells"]==3
    assert r["year_counts"]["2023"]["corroborated_candidate_cells"]==3
    def changed(*_):
        checks.append(True)
        return (("b" if len(checks)%2==0 else "a")*64,"2027-01-01T00:00:00+00:00",entries)
    monkeypatch.setattr(m,"checked_snapshot",changed)
    with unittest.TestCase().assertRaisesRegex(ValueError,"Snapshot changed"):
        m.audit(Path("/synthetic"),Path("/synthetic/receipt"))
