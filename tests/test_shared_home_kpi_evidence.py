"""Synthetic evidence for the same-request Admin KPI candidate in #2422."""
from copy import deepcopy
from statistics import median
from time import perf_counter

from test_dashboard_kpi_request_memo_20261115 import NOW, _row
from tbt.services.dashboard_kpis import selected_dashboard_cards
from tbt.services.match_status import runtime_settled_results
from tbt.services.result_exclusions import apply_result_exclusions, result_bet_id


def test_single_issued_result_correction_and_removal():
    metrics = ["results_success", "results_top_success", "results_roi", "results_avg_odds"]
    config = {"dashboard": {"kpi_cards": [{"metric": m, "period": "all"} for m in metrics]}}

    def displayed(feed):
        return [card["value"] for card in selected_dashboard_cards(feed, config, now=NOW)]

    row = _row("synthetic", 1, "top_daily", False)
    feed = {"results": [row]}
    assert displayed({"results": []}) == [None] * 4
    assert displayed(feed) == [0, 0, -1, 1.9]
    publication = row["market_publications"][0]
    publication["result"].update(correct=True, profit_units=.9)
    assert displayed(feed) == [1, 1, .9, 1.9]
    excluded = apply_result_exclusions(feed, {result_bet_id(row, publication)})
    assert displayed(excluded) == [None] * 4


def test_cost_of_recomputing_admin_cards_for_a_small_member_slice():
    metrics = ["auto_success", "auto_avg_odds", "auto_roi", "auto_yield_units"]
    config = {"dashboard": {"kpi_cards": [{"metric": m, "period": "auto"} for m in metrics]}}
    source = {"results": [_row(str(i), 1+i%90, "top_daily", bool(i%3)) for i in range(1000)]}
    member = {"results": deepcopy(source["results"][:3])}
    baseline = deepcopy(member)
    reference = selected_dashboard_cards(source, config, now=NOW)
    assert all(card["value"] is not None for card in reference)
    timings = {"member": [], "shared": []}
    for i in range(20):
        for path in (("member", "shared") if i%2 else ("shared", "member")):
            start = perf_counter()
            inputs = member if path == "member" else {"results": runtime_settled_results(source, {})}
            cards = selected_dashboard_cards(inputs, config, now=NOW)
            timings[path].append((perf_counter()-start)*1000)
            if path == "shared":
                assert cards == reference
    assert member == baseline
    for path, samples in timings.items():
        print(f"{path}: median={median(samples):.2f}ms p95={sorted(samples)[18]:.2f}ms")
