import apish_priority as proposal
from test_apish_cdb_batch import SCORE, pages
from test_apish_cdb_pilot import A, B, cdb, src


def eligible(mid="m", **kwargs):
    row = cdb(mid, SCORE, **kwargs)
    for i, (a, b) in enumerate(((A, B), (B, A)), 1):
        for key, value in proposal.pilot.derive(a, b).items():
            row["st"][f"p{i}_{key}"] = value
    row["st"].pop("p1_return_points_won")
    return row


def test_opportunities_require_both_players_and_confirmation():
    rows = [eligible(), eligible("other", level="ITF-M"), cdb("few", SCORE),
            eligible("initial", p2=("3", "A Brown"))]
    assert proposal.priority(rows, {"1": [0]}, 1) == ["2"]
    assert proposal.priority(rows, {"1": [0, 1, 1]}, 1) == ["1"]
    assert proposal.priority(rows[1:], {}, 10) == []
    rows[0]["st"].update(dict.fromkeys(proposal.TARGET, 0))
    assert proposal.priority(rows, {}, 10) == []


def test_page_credit_is_marginal_and_conflicts_are_global():
    def continuation(match):
        data = pages(match)[0]["responses"]["history/atp/1/0"]
        return [{"responses": {"history/atp/1/500": data}}]

    row = eligible()
    report = proposal.replay([row], pages(src()) + continuation(src()))
    assert report["atp"]["first"]["values"] == 5
    assert report["atp"]["first"]["completed"] == 1
    assert report["atp"]["continuation"]["zero"] == 1
    assert report["wta"]["first"]["values_per_100_responses"] is None
    conflict = continuation(src(stats=dict(A, aces=8)))
    assert proposal.replay([row], pages(src()) + conflict)["atp"]["first"]["values"] == 0
    row["st"]["p1_service_points_total"] = 101
    assert proposal.replay([row], continuation(src()))["atp"]["continuation"]["values"] == 0


def test_planner_deduplicates_both_sides_and_skips_covered_matches():
    rows = [eligible(), eligible("other", winner="3", p1=("3", "Other Player"), p2=("4", "Next Player"))]
    planner = proposal.Planner(rows)
    pool = [(pid, name, 0) for pid, name in planner.names.items()]
    assert [p for p, _, _ in planner.pick(pool, 10)] == ["1", "3"]
    planner.observe("1", {}, ["m"])
    assert [p for p, _, _ in planner.pick(pool, 10)] == ["3"]


def test_persisted_page_boundary_and_zero_yield():
    rows = [eligible()]
    cursors = {}
    planner = proposal.Planner(rows, cursors)
    planner.observe("1", {"matches": [{"date": "2024-01-01"}], "next_offset": 500}, [])
    resumed = proposal.Planner(rows, cursors)
    assert not resumed.pick([("1", "John Smith", 500)], 1)
    assert cursors["1"]["zeros"] == 1
    assert resumed.pick([("1", "John Smith", 1000)], 1)
    resumed.observe("1", {}, [])
    assert not cursors


def test_live_selection_uses_totals_and_respects_existing_reservations():
    import tennis_collect as tc
    from test_tennis_jobs import fake_state, NOW

    first = eligible()
    second = eligible("second", p2=("3", "Third Player"))
    for r in (first, second):
        r["st"]["p1_return_points_won"] = .5
        r["gap"] = False  # only totals missing
    state, _ = fake_state("nightly")
    state.data["ash_next"] = {"main": {"2": ["Adam Brown", 500]}}
    calls = []

    def get(provider, slot, path, params):
        calls.append(params)
        return {"player": {"name": params["player"]}, "matches": []}, "ok"

    acc = tc.Account(state, "ash", "main", 1, get, lambda: NOW, NOW.date().isoformat(), pause=0)
    tc.ash_history(acc, [first, second], "atp")
    assert len(calls) == 1 and calls[0]["player"] == "John Smith" and "offset" not in calls[0]
    assert acc.c["calls"] == 1 and acc.c["first_pages"] == 1
    assert state.data["ash_next"]["main"]["2"][1] == 500


def test_local_completion_report_retracts_disputed_totals():
    planner = proposal.Planner([eligible()])
    values = {f"p{i}_{key}": v for i, a, b in ((1, A, B), (2, B, A))
              for key, v in proposal.pilot.derive(a, b).items()}
    report = {}
    planner.record("m", values, (A, B))
    planner.record("m", values, (A, B))
    planner.report(report)
    assert report == {"main_tour_proposed_fields": 5, "main_tour_proposed_completions": 1}
    planner.record("m", values, (dict(A, serve_points=61), B))
    planner.report(report)
    assert not any(report.values())
