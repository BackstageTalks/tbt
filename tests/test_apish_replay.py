from collections import Counter

from apish_cdb_batch import with_totals
from apish_cdb_pilot import derive
from apish_replay import compare, proposal
from test_apish_cdb_pilot import A, B


def copy(a=A, b=B):
    values = {f"p{i}_{k}": v for i, x, y in ((1, a, b), (2, b, a))
              for k, v in with_totals(derive)(x, y).items()}
    return values, (a, b)


def test_partial_union_and_rerun():
    values, raw = copy()
    partial = dict(values)
    partial.pop("p1_aces")
    report = Counter()
    compare([(partial, raw), copy()], partial, report)
    assert report["new_fields"] == 1 and not report["old_fields"]
    assert report["rerun"] == report["overwrite"] == 0


def test_break_dispute_quarantines_both_sides():
    stats = copy()[0]
    stats.pop("p2_break_point_return_win")
    stats.pop("p2_aces")
    stats["p1_break_point_serve_win"] = 0.5
    assert proposal([copy()], stats, set()) == {"p2_aces": B["aces"]}
    assert proposal([copy(), copy(dict(A, break_points_saved=1))], stats, set()) == {"p2_aces": B["aces"]}


def test_core_veto_and_unit_quarantine():
    stats = copy()[0]
    stats.pop("p2_aces")
    for value in (61, float("nan"), "60", True):
        assert proposal([copy()], dict(stats, p1_service_points_total=value), set()) == {}
    assert proposal([copy()], dict(stats, p1_first_serve_win=75), set()) == {}
    assert proposal([copy(), copy(dict(A, first_serves_in=41))], stats, set()) == {}
    assert proposal([copy()], dict(stats, p1_first_serve_win=.75000002), set()) == {}
    assert proposal([copy()], dict(stats, p1_first_serve_win=.75), set()) == {"p2_aces": B["aces"]}


def test_duplicate_ace_disagreement_never_replaces_disputed_field():
    stats = copy()[0]
    stats.pop("p1_aces")
    stats.pop("p2_double_faults")
    assert proposal([copy(), copy(dict(A, aces=6))], stats, set()) == {"p2_double_faults": 2}
    assert not proposal([copy()], {}, set())
