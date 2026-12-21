from scripts.top_fixed_volume_replay import (
    bootstrap,
    eligible,
    ledger_index,
    metrics,
    publication_audit,
    ranking,
    selections,
    timestamp,
)


def candidate(odds=1.50, captured="2026-12-01T04:00:00Z"):
    return {
        "event_id": "match",
        "player1": {"id": "a"},
        "player2": {"id": "b"},
        "winner_id": "a",
        "competition": "ATP 250",
        "tour": "ATP",
        "raw_model_probability": .7,
        "created_at": "2026-12-01T04:00:00Z",
        "scheduled_at": "2026-12-01T08:00:00Z",
        "top_rejection_reasons": [],
        "betting": {"selection_id": "a", "betting_day": "2026-12-01",
                    "odds": odds, "fair_implied_probability": .6, "captured_at": captured},
    }


def test_eligibility_checks_odds_timing_and_reserved_sections():
    decision = timestamp("2026-12-01T04:30:00Z")
    day = "2026-12-01"
    assert eligible(candidate(), decision, day, {})
    assert not eligible(candidate(1.499), decision, day, {})
    assert not eligible(candidate(captured="2026-12-01T04:31:00Z"), decision, day, {})
    assert not eligible({**candidate(), "selected_section": "value"}, decision, day, {})
    assert not eligible({**candidate(), "top_rejection_reasons": None}, decision, day, {})
    earlier = {("match", frozenset({"a", "b"})): decision}
    assert not eligible(candidate(), decision, day, earlier)
    assert not eligible(candidate(), decision, "2026-12-02", {})


def test_rank_rules_change_order_and_preserve_pick_count():
    players = frozenset({"a", "b"})
    pool = [((str(i), players), "a", 1.55, 0, .9, .55) for i in range(5)]
    lower_tier = (("other", players), "a", 1.50, 1, .6, .65)
    pool.append(lower_tier)
    assert ranking(pool[0], "baseline") < ranking(lower_tier, "baseline")
    assert lower_tier not in selections(pool, "market_within_tier")
    assert lower_tier in selections(pool, "market_across_tiers")
    assert all(len(selections(pool, rule)) == 5 for rule in
               ("baseline", "market_within_tier", "market_across_tiers"))
    assert len(selections(pool[:2], "market_across_tiers")) == 2


def test_day_bootstrap_and_flat_stake_ignore_unsettled_outcomes():
    baseline = [[(False, 1.6)], [(True, 1.6)], [], [(None, 1.7)]]
    variant = [[(True, 1.7)], [(True, 1.6)], [], [(None, 1.7)]]
    assert abs(metrics(baseline[0] + baseline[1] + baseline[-1])["roi"] + .2) < 1e-12
    assert bootstrap(baseline, baseline) is None
    baseline.append([(True, 1.6)])
    variant.append([(True, 1.6)])
    assert bootstrap(baseline, baseline) == [0, 0]
    assert bootstrap(baseline, variant)[0] == 0


def test_result_join_keys_on_both_players_and_settlement_cutoff():
    row = candidate()
    result = {"winner_id": "b", "correct": False, "settled_at": "2026-12-02T03:00:00Z"}
    rows = [{**row, "result": result},
            {**row, "player2": {"id": "c"}, "result": {**result, "winner_id": "c"}}]
    early, _ = ledger_index(rows, "2026-12-01")
    assert not early
    winners, _ = ledger_index(rows, "2026-12-02")
    assert winners["match", frozenset({"a", "b"})] == {"b"}
    assert winners["match", frozenset({"a", "c"})] == {"c"}


def test_audit_uses_publication_outcome_and_deduplicates_publications():
    row = candidate()
    pub = {**row["betting"], "section": "top_daily", "market": "match_winner",
           "publication_key": "pub", "model_probability": .7, "publication_status": "published",
           "result": {"correct": False, "settled_at": "2026-12-02T00:00:00Z"}}
    row.update(market_publications=[pub, pub, {**pub, "publication_key": "pending",
                                             "publication_status": "pending"}], result={"correct": True})
    audit = publication_audit([row], "2026-12-20", "2026-12-21")
    assert audit["all"]["all"]["selected"] == 1
    assert audit["all"]["all"]["losses"] == 1
    assert audit["all"]["all"]["vs_market"] == -.6
