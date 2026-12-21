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
