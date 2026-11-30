"""Synthetic tests of exact-time 7.2.1 TOP market evidence; no real ledger upload."""
from copy import deepcopy

import pytest

from audit_721_top_market import evaluate_721


ISSUED = "2026-10-21T09:00:00Z"
START = "2026-10-21T11:00:00Z"
SNAP = "2026-10-21T08:00:00Z"
PREPARED = "2026-10-21T08:30:00Z"


def frozen_evidence():
    return {"status": "EVALUATED_NOT_DEPLOYED",
            "candidate_remote_readback_verified": True,
            "backup_readback_verified": True,
            "champion_restore_verified": True,
            "champion_version": "v201", "candidate_version": "v7.2.1-v201",
            "candidate_release_tag": "blinq-candidate-frozen-1-1",
            "candidate_sha256": "a"*64}


def issued_row():
    prepared = {"schema": 2, "source": "pre_deploy_feed",
                "prepared_at": PREPARED, "market_captured_at": SNAP,
                "model_probability": .72, "event_id": "e1", "section": "top_daily",
                "market": "match_winner", "selection_id": "p1", "odds": 1.8,
                "players": {"player1": {"id": "p1"}, "player2": {"id": "p2"}},
                "two_way_match_winner": {"player1_odds": 1.8, "player2_odds": 2.1}}
    confirmed = {**prepared, "source": "pre_deploy_feed_confirmed",
                 "confirmed_at": ISSUED}
    return {"event_id": "e1", "match_id": "m1", "tour": "ATP",
            "scheduled_at": START,
            "player1": {"id": "p1"}, "player2": {"id": "p2"},
            "market_publications": [{
                "section": "top_daily", "market": "match_winner",
                "selection_id": "p1", "odds": 1.8, "issued_at": ISSUED,
                "model_probability": .72, "prepared_snapshot": prepared,
                "issued_snapshot": confirmed, "publication_status": "published",
                "result": {"status": "settled", "scheduled_at": START, "correct": True}}]}


def shadow():
    return {"event_id": "e1", "match_id": "m1", "tour": "ATP",
            "scheduled_at": START, "captured_at": SNAP,
            "player1_id": "p1", "player2_id": "p2", "status": "settled",
            "target_player1_win": 1, "production_model_version": "v201",
            "challenger_model_version": "v7.2.1-v201",
            "production_player1_probability": .66,
            "challenger_player1_probability": .74}


def test_exact_issued_721_pair_observational_not_promotion():
    from datetime import datetime, timezone
    report = evaluate_721([issued_row()], [shadow()], frozen_evidence(),
                          now=datetime(2026, 10, 22, tzinfo=timezone.utc))
    assert report["matched_unique"] == 1
    assert report["status"] == "INSUFFICIENT_MATCHED_PUBLISHED_PICKS"
    assert report["groups"]["all"]["probability"]["candidate"]["mean_expected_value"] == pytest.approx(.74 * 1.8 - 1)
    assert report["groups"]["all"]["baseline_same_fixed_picks"]["roi"] == pytest.approx(.8)
    assert report["review_gate"]["ready_for_independent_market_review"] is False
    assert report["production_mutated"] is False and report["provider_requests"] == 0


def test_missing_forward_shadow_yields_no_invented_performance():
    from datetime import datetime, timezone
    result = evaluate_721([issued_row()], [], frozen_evidence(),
                          now=datetime(2026, 10, 22, tzinfo=timezone.utc))
    assert result["matched_unique"] == 0
    assert result["groups"]["all"]["baseline_same_fixed_picks"]["roi"] is None


def test_wrong_quote_or_late_or_unverified_snapshot_excluded():
    from datetime import datetime, timezone
    now = datetime(2026, 10, 22, tzinfo=timezone.utc)
    row = issued_row()
    row["market_publications"][0]["odds"] = 2.50
    result = evaluate_721([row], [shadow()], frozen_evidence(), now=now)
    assert result["source_issued"] == 0
    assert result["quote_provenance_exclusions"]["unverified_selected_price"] == 1
    row = issued_row()
    row["market_publications"][0].pop("prepared_snapshot")
    result = evaluate_721([row], [shadow()], frozen_evidence(), now=now)
    assert result["source_issued"] == 0
    row = issued_row()
    row["market_publications"][0]["issued_at"] = "2026-10-21T12:00:00Z"
    result = evaluate_721([row], [shadow()], frozen_evidence(), now=now)
    assert result["matched_unique"] == 0


def test_unverified_candidate_never_counted():
    e = frozen_evidence()
    e["candidate_remote_readback_verified"] = False
    with pytest.raises(ValueError, match="immutable"):
        evaluate_721([issued_row()], [shadow()], e)


def test_active_pair_is_selected_even_when_latest_experiment_is_different():
    from audit_721_top_market import active_candidate_evidence
    report = {"promotion_decision": {"candidate_version": "v7.2.1-v201", "production_version": "v201"}}
    active = {"production_model_version": "v201", "challenger_model_version": "v7.2.1-v201"}
    evidence = active_candidate_evidence(report, "v201", active, "a"*64)
    assert evidence["candidate_release_tag"] == "tbt-model-candidate-v1"
    result = evaluate_721([issued_row()], [shadow()], evidence)
    assert result["model_pair"]["candidate"] == "v7.2.1-v201"
    with pytest.raises(ValueError, match="disagree"):
        active_candidate_evidence(report, "v201", dict(active, challenger_model_version="v7.2.1-new"), "a"*64)
    with pytest.raises(ValueError, match="disagree"):
        active_candidate_evidence(report, "other-champion", active, "a"*64)


def test_excluded_repeat_does_not_hide_real_first_prematch_pick():
    from datetime import datetime, timezone
    original = shadow()
    repeat = {**original, "match_id": "later", "captured_at": PREPARED,
              "status": "pending", "target_player1_win": None}
    result = evaluate_721([issued_row()], [original, repeat], frozen_evidence(),
                          now=datetime(2026, 10, 22, tzinfo=timezone.utc))
    assert result["matched_unique"] == 1
    assert result["excluded_repeated_shadow_snapshots"] == 1
    assert repeat["status"] == "pending"  # read-only audit


def test_active_722_uses_only_exact_pair_and_keeps_market_guards():
    from datetime import datetime, timezone
    from audit_721_top_market import active_candidate_evidence
    now = datetime(2026, 10, 22, tzinfo=timezone.utc)
    version = "v7.2.2-research"
    report = {"promotion_decision": {"candidate_version": version, "production_version": "v201"}}
    active = {"production_model_version": "v201", "challenger_model_version": version}
    evidence = active_candidate_evidence(report, "v201", active, "b" * 64)
    current = {**shadow(), "challenger_model_version": version}
    rows = [shadow(), current]
    result = evaluate_721([issued_row()], rows, evidence, now=now)
    assert result["matched_unique"] == 1
    assert result["model_pair"]["candidate"] == version
    assert result["review_gate"]["ready_for_independent_market_review"] is False
    assert result["model_promoted"] is False
    assert result["production_mutated"] is False
    assert evaluate_721([issued_row()], [shadow()], evidence, now=now)["matched_unique"] == 0
    late = {**current, "captured_at": "2026-10-21T12:00:00Z"}
    assert evaluate_721([issued_row()], [late], evidence, now=now)["matched_unique"] == 0
    unpriced = issued_row()
    unpriced["market_publications"][0]["issued_snapshot"]["two_way_match_winner"].pop("player2_odds")
    assert evaluate_721([unpriced], [current], evidence, now=now)["matched_unique"] == 0


def test_unsupported_candidate_family_still_rejected():
    evidence = frozen_evidence()
    evidence["candidate_version"] = "v7.2.3-unverified"
    with pytest.raises(ValueError, match="model versions"):
        evaluate_721([issued_row()], [shadow()], evidence)


@pytest.mark.parametrize("invalid_opposite", [None, 0, 1, -1, float("nan"), "not-a-price"])
def test_exact_top_needs_real_valid_opposite_quote(invalid_opposite):
    from audit_721_top_market import exact_issued_top
    item = issued_row()
    item["market_publications"][0]["issued_snapshot"]["two_way_match_winner"]["player2_odds"] = invalid_opposite
    kept, reasons = exact_issued_top([item])
    assert kept == []
    # The signed prepared/confirmed snapshot can reject a tampered opposite
    # side before the later explicit two-sided price check is even reached.
    assert sum(reasons.values()) == 1
    assert set(reasons).issubset({
        "no_exact_prematch_issuance", "unverified_selected_price"
    })



@pytest.mark.parametrize("field,value", [
    ("event_id", "another-event"),
    ("section", "value"),
    ("market", "aces"),
    ("selection_id", "p2"),
    ("players", {"player1": {"id": "p2"}, "player2": {"id": "p1"}}),
    ("players", None),
    ("odds", 2.1),
])
def test_exact_top_rejects_jointly_frozen_wrong_quote_binding(field, value):
    from audit_721_top_market import exact_issued_top
    row = issued_row()
    pub = row["market_publications"][0]
    for key in ("prepared_snapshot", "issued_snapshot"):
        pub[key][field] = value
    kept, reasons = exact_issued_top([row])
    assert kept == []
    assert reasons == {"unverified_offer_identity" if field != "odds" else "unverified_selected_price": 1}



def test_shared_winner_quote_accepts_exact_value_only_in_the_requested_section():
    from audit_711_top_value_shadow import exact_issued_winner_quotes
    row = issued_row()
    pub = row["market_publications"][0]
    pub["section"] = "value"
    for key in ("prepared_snapshot", "issued_snapshot"):
        pub[key]["section"] = "value"
    assert exact_issued_winner_quotes([row], sections={"value"}) == ([row], {})
    assert exact_issued_winner_quotes([row], sections={"top_daily"}) == ([], {})


def test_exact_offer_rejects_a_prepared_but_not_issued_card():
    from audit_721_top_market import exact_issued_top
    row = issued_row()
    row["market_publications"][0]["publication_status"] = "pending"
    assert exact_issued_top([row]) == ([], {"not_confirmed_issued": 1})


def test_exact_offer_checks_earlier_settlement_schedule_safely():
    from audit_721_top_market import exact_issued_top
    row = issued_row()
    row["market_publications"][0]["result"]["scheduled_at"] = "2026-10-21T08:55:00Z"
    assert exact_issued_top([row]) == ([], {"missing_quote_time_or_late": 1})
