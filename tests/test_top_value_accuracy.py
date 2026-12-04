from datetime import datetime, timedelta, timezone

import pytest

from accuracy_overlap import overlap_complete
from top_value_accuracy import report


def test_bands_frozen_inputs_and_case_row():
    pubs = []
    for i, odds in enumerate([1.39, 1.4, 1.499, 1.5, 1.699, 1.7]):
        pub = dict(section="top_daily", market="match_winner", issued_at="2026-12-02T05:00:00Z",
                   betting_day="2026-12-02", publication_status="published", selection_id=str(i),
                   model_probability=.75, odds=odds, result={"correct": i%2 == 0})
        pubs.append(pub)
    pubs += [dict(pubs[0], selection_id="void", result={"status":"void"}),
             dict(pubs[0], selection_id="pending", result=None), pubs[0].copy()]
    ledger = [{"event_id":"e", "market_publications":pubs, "model_probability":.1}]
    result = report(ledger, "pinned")
    rows = {r["cohort"]:r for r in result["rows"] if r["category"] == "TOP"}
    assert [r["n"] for r in list(rows.values())[:4]] == [6,2,2,1]
    case = rows["#2029"]
    assert (case["wins"], case["void"], case["ungraded"], case["hit_rate"], case["brier"]) == (3,1,1,.5,.3125)
    assert case["hit_ci95"] == pytest.approx([.1876163,.8123837])
    assert result["counts"]["duplicate"] == 1
    assert all(r["brier"] is None and r["hit_ci95"] is None for r in result["rows"] if r["category"] == "VALUE")
    pubs[0]["issued_snapshot"] = {"odds":9}
    with pytest.raises(ValueError, match="disagree"):
        report(ledger, "pinned")


def test_two_completed_scheduled_days_and_48h_required():
    first = datetime(2026,12,4,8,tzinfo=timezone.utc)
    def run(hours, event="schedule", conclusion="success"):
        return dict(updatedAt=(first+timedelta(hours=hours)).isoformat(), headBranch="main",
                    event=event, conclusion=conclusion)
    later = first + timedelta(days=2)
    assert not overlap_complete([run(0), run(1), run(24, "workflow_dispatch"), run(24, conclusion="failure")], later)
    assert not overlap_complete([run(0), run(24)], later-timedelta(seconds=1))
    assert overlap_complete([run(0), run(24)], later)
