"""DF funnel diagnostics are aggregate-only and never change selection."""
from datetime import datetime, timezone
from unittest.mock import patch
from tbt.services import ace_selection as sel

NOW = datetime(2026, 12, 26, 4, tzinfo=timezone.utc)

def prediction(event, kind="normal", *, competition="ITF M15", missing=False):
    return {"event_id": event, "tour": "ATP", "competition": competition,
            "tournament": competition, "surface": "hard",
            "player1": {"id": None if missing else f"{kind}:A", "name": "First", "rank": 50},
            "player2": {"id": f"{kind}:B", "name": "Second", "rank": 60}}

def projection(player_id, _opp, market, *args, **kwargs):
    if market == "aces":
        return None
    kind, side = player_id.split(":")
    if kind == "missing":
        return None
    estimate = 1.0 if side == "A" else (1.1 if kind == "gap" else 4.0)
    return {"estimate": estimate, "samples": 9 if kind == "low" else 20,
            "surface_samples": 10}

def card(row, market, p1, p2, **_kwargs):
    kind = row["player1"]["id"].split(":")[0]
    if kind in {"gap", "confidence"}:
        return None
    return {"market": market, "event_id": row["event_id"], "projection_gap": 3.0,
            "projection_confidence": .83 if kind == "high" else .62,
            "projection_score": .85 if kind == "high" else .70}

def run(predictions, **kwargs):
    baselines = {"aces": 4.0, "double_faults": 2.5}
    stats = {"aces": 10, "double_faults": 12}
    with patch.dict("os.environ", {"TBT_ACE_MIN_STAT_MATCHES":"10","TBT_DF_ATP_WTA_ENABLED":"false"}):
        with patch.object(sel, "_history_index", return_value=({}, baselines, stats)), \
             patch.object(sel, "build_ace_market_calibration", return_value={}), \
             patch.object(sel, "_projection", side_effect=projection), \
             patch.object(sel, "_card", side_effect=card):
            return sel.select_ace_picks([], predictions, now=NOW, **kwargs)

def test_df_counts_all_first_rejection_gates():
    predictions = [prediction("noid", missing=True), prediction("nomarket"),
                   prediction("missing", "missing"), prediction("low", "low"),
                   prediction("main", competition="ATP 250"), prediction("gap","gap"),
                   prediction("conf","confidence"), prediction("ok","high")]
    available = {r["event_id"]: {"double_faults"} for r in predictions
                 if r["event_id"] not in {"nomarket"}}
    picks, report = run(predictions, available_markets_by_event=available)
    assert [r["event_id"] for r in picks] == ["ok"]
    counts = report["df_gate_counts"]
    assert counts == {"missing_player_identity":1,"eligible_identity":7,"missing_market":1,
                      "missing_projection":1,"sample_floor":1,"main_draw_paused":1,
                      "gap":1,"confidence_or_card":1,"candidate_before_limit":1,
                      "per_market_limit":0,"adaptive_floor":0,"combined_limit":0,"selected":1}
    assert report["df_gate_policy"] == {"main_draw_enabled":False,"minimum_stat_matches":10,
                                      "market_gate_active":True,"shadow":False}
    assert "event_id" not in repr(counts) and "ok" not in repr(counts)

def test_df_shadow_gate_status_and_pre_market_detection():
    picks, report = run([prediction("main","high",competition="ATP 250")], shadow=True)
    assert len(picks) == 1
    assert report["df_gate_counts"]["main_draw_paused"] == 0
    assert report["df_gate_policy"]["shadow"] is True
    assert report["df_gate_policy"]["market_gate_active"] is False
    picks, report = run([prediction("main","high",competition="ATP 250")])
    assert not picks and report["df_gate_counts"]["main_draw_paused"] == 1

def test_df_cap_and_adaptive_losses_are_not_counted_as_no_market():
    predictions = [prediction("top","high"), prediction("second","normal"), prediction("third","normal")]
    picks, report = run(predictions, per_market_limit=2, target_count=1,total_limit=0)
    counts = report["df_gate_counts"]
    assert not picks and counts["candidate_before_limit"] == 3
    assert counts["per_market_limit"] == 1 and counts["adaptive_floor"] == 1
    assert counts["combined_limit"] == 1 and counts["selected"] == 0
    assert counts["missing_market"] == 0


def test_pipeline_df_log_uses_aggregate_counts_after_pricing():
    import ast
    from pathlib import Path
    source = (Path(__file__).resolve().parents[1] / "scripts" / "pipeline.py").read_text(encoding="utf-8")
    ast.parse(source)
    before = source.index('df_pre_price = sum(')
    gate = source.index('if projection_odds_cap:', before)
    after = source.index('ace_picks = priced_first_ten(ace_picks)', gate)
    log = source.index('print("BLINQ_DF_SELECTION "', after)
    assert before < gate < after < log
    assert source.count('print("BLINQ_DF_SELECTION "') == 1
    block = source[log:source.index('sg_counts["before_limit"]', log)]
    for key in ("gate_policy", "gates", "before_final_price_gate", "final_priced_cards"):
        assert '"' + key + '"' in block
    assert 'event_id' not in block and 'player1' not in block
