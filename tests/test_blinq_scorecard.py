"""Synthetic, fully offline C-031 scorecard contracts."""
import hashlib
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from scripts import blinq_scorecard as s

NOW = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
DAY = NOW.date()


def artifacts(**values):
    return {k: (values.get(k), {"producer": p}, None if k in values else "artifact not supplied")
            for k, p in s.PRODUCERS.items()}


def metric(report, key):
    return report["criteria"][key - 1]


def ledger(n, wins, section="top_daily", days=30):
    records = []
    for i in range(n):
        d = DAY - timedelta(days=1 + i % days)
        t = datetime.combine(d, datetime.min.time(), timezone.utc) + timedelta(hours=6)
        records.append({"event_id": str(i + 100), "match_id": str(i + 100),
                        "scheduled_at": (t + timedelta(hours=1)).isoformat(),
                        "market_publications": [{"section": section, "market": "match_winner",
                            "publication_status": "published", "selection_id": "11",
                            "betting_day": d.isoformat(), "issued_at": t.isoformat(),
                            "result": {"correct": i < wins, "status": "hit" if i < wins else "miss",
                                       "settled_at": (t + timedelta(hours=3)).isoformat()}}]})
    return records


def test_wilson_75_of_100_fails_unrounded():
    status, value = s.accuracy_state(75, 100, 30)
    assert status == "FAIL"
    assert value["wilson95"] == pytest.approx([.656955, .824548], abs=.00001)
    assert s.accuracy_state(83, 100, 30)[0] == "FAIL"
    assert s.accuracy_state(84, 100, 30)[0] == "PASS"


@pytest.mark.parametrize("wins,n,days", [(0, 0, 0), (99, 99, 30), (100, 100, 29)])
def test_minimum_sample(wins, n, days):
    assert s.accuracy_state(wins, n, days)[0] == "INSUFFICIENT_SAMPLE"


def test_all_14_unknown_without_inputs():
    report = s.build(artifacts(), NOW, DAY)
    assert [r["id"] for r in report["criteria"]] == list(range(1, 15))
    assert {r["status"] for r in report["criteria"]} == {"NOT_MEASURED"}
    assert report["private"] is True


def test_zero_settled_verified_ledger_not_missing_data():
    report = s.build(artifacts(ledger=[]), NOW, DAY)
    assert metric(report, 6)["status"] == "INSUFFICIENT_SAMPLE"
    assert metric(report, 7)["value"]["decided"] == 0
    assert metric(report, 9)["status"] == "NOT_MEASURED"


def test_categories_separate_and_dedup():
    top = ledger(100, 75)
    value = ledger(100, 85, "value")
    report = s.build(artifacts(ledger=top + top + value), NOW, DAY)
    assert metric(report, 6)["status"] == "FAIL"
    assert metric(report, 6)["value"]["decided"] == 100
    assert metric(report, 7)["status"] == "PASS"
    assert metric(report, 7)["value"]["distinct_betting_days"] == 30


def test_conflicting_duplicate_and_future_outcome():
    top = ledger(100, 85)
    conflict = json.loads(json.dumps(top[0]))
    conflict["market_publications"][0]["result"]["correct"] = False
    report = s.build(artifacts(ledger=top + [conflict]), NOW, DAY)
    assert metric(report, 6)["status"] == "NOT_MEASURED"
    top[0]["market_publications"][0]["result"]["settled_at"] = (NOW + timedelta(days=1)).isoformat()
    report = s.build(artifacts(ledger=top), NOW, DAY)
    assert metric(report, 6)["value"]["decided"] == 99
    assert metric(report, 6)["status"] == "INSUFFICIENT_SAMPLE"


def test_itf_pending_age_recomputed_and_quarantine_separate():
    itf = {"schema": 1, "observed_at": (NOW - timedelta(hours=2)).isoformat(),
           "status": "pending", "pending_assets": 1,
           "oldest_pending_at": (NOW - timedelta(hours=49)).isoformat(),
           "legacy_unprovable_assets": 17}
    result = metric(s.build(artifacts(itf=itf), NOW, DAY), 2)
    assert result["status"] == "FAIL" and result["value"]["legacy_unprovable_assets"] == 17
    itf.update(status="clear", pending_assets=0, oldest_pending_at=None)
    assert metric(s.build(artifacts(itf=itf), NOW, DAY), 2)["status"] == "PASS"
    itf["observed_at"] = (NOW - timedelta(hours=27)).isoformat()
    assert metric(s.build(artifacts(itf=itf), NOW, DAY), 2)["status"] == "NOT_MEASURED"


def test_budget_separates_reservation_from_daily_gain():
    reset = datetime(2026, 12, 4, 22, 9, tzinfo=timezone.utc)
    slot = int(NOW.timestamp() - 240) // 300
    start = int((reset - timedelta(days=1)).timestamp() - 240) // 300
    budget = {"schema": 2, "window": "provider_day_22_09_utc",
              "updated_slot": slot, "provider_day_start_slot": start,
              "next_reset_utc": reset.isoformat(), "global_spent": 14400,
              "provider_plan_limit": 15000, "global_limit": 14500, "global_remaining": 100}
    result = metric(s.build(artifacts(budget=budget), NOW, DAY), 3)
    assert result["status"] == "NOT_MEASURED"
    assert result["value"]["utilization"]["reserved_over_provider_limit"] == .96
    assert result["value"]["efficiency"]["status"] == "NOT_MEASURED"
    old = {**budget, "window": "provider_day_17_09_utc"}
    assert metric(s.build(artifacts(budget=old), NOW, DAY), 3)["value"]["utilization"] == {
        "status": "NOT_MEASURED"
    }
    budget["global_spent"] = 14501
    assert metric(s.build(artifacts(budget=budget), NOW, DAY), 3)["status"] == "FAIL"


def today_row(hour=4, minute=44):
    issued = datetime(2026, 12, 4, hour, minute, tzinfo=timezone.utc)
    scheduled = issued + timedelta(hours=2)
    return {"event_id": "123", "match_id": "canonical", "scheduled_at": scheduled.isoformat(),
            "player1": {"id": "11"}, "player2": {"id": "22"},
            "market_publications": [{"section": "top_daily", "market": "match_winner",
                "selection_id": "11", "publication_status": "published", "betting_day": DAY.isoformat(),
                "issued_at": issued.isoformat(), "odds": 1.6,
                "issued_snapshot": {"schema": 2, "source": "pre_deploy_feed_confirmed",
                    "confirmed_at": issued.isoformat(), "event_id": "123", "section": "top_daily",
                    "market": "match_winner", "selection_id": "11", "odds": 1.6,
                    "scheduled_at": scheduled.isoformat()}}]}


def test_morning_early_issuance_and_readback_required():
    morning = {"betting_day": DAY.isoformat(), "stale": False, "generated_at": NOW.isoformat(),
               "visible_counts": {"top_daily_picks": 1}, "offer_authority_keys": {"top": ["key"]}}
    assert metric(s.build(artifacts(ledger=[today_row()], morning=morning), NOW, DAY), 4)["status"] == "PASS"
    assert metric(s.build(artifacts(ledger=[today_row(minute=46)], morning=morning), NOW, DAY), 4)["status"] == "FAIL"
    assert metric(s.build(artifacts(ledger=[today_row()]), NOW, DAY), 4)["status"] == "NOT_MEASURED"


def test_actual_start_never_inferred_from_schedule():
    row = today_row()
    assert metric(s.build(artifacts(ledger=[row]), NOW, DAY), 9)["status"] == "NOT_MEASURED"
    snapshot = {"schema": 1, "updated_at": NOW.isoformat(), "statuses": {
        "123": {"provider_home_id": "11", "provider_away_id": "22",
                "checked_at": NOW.isoformat(), "actual_started_at": "2026-12-04T04:43:00Z"}}}
    report = s.build(artifacts(ledger=[row], starts=snapshot), NOW, DAY)
    assert metric(report, 9)["status"] == "FAIL"
    snapshot["statuses"]["123"]["actual_started_at"] = "2026-12-04T06:00:00Z"
    assert metric(s.build(artifacts(ledger=[row], starts=snapshot), NOW, DAY), 9)["status"] == "PASS"
    snapshot["statuses"]["123"]["provider_home_id"] = "99"
    assert metric(s.build(artifacts(ledger=[row], starts=snapshot), NOW, DAY), 9)["status"] == "NOT_MEASURED"


def test_quality_requires_actual_filter_evidence():
    report = s.build(artifacts(ledger=[today_row()]), NOW, DAY)
    assert metric(report, 5)["status"] == "NOT_MEASURED"
    assert metric(report, 5)["value"]["qualified"] is None


def test_telegram_pre_entitlement_is_not_full_parity():
    telegram = {"schema": 1, "reports": [{"day": DAY.isoformat(), "parity": "verified_same_contract"}],
                "complete_member_render_verification": False}
    assert metric(s.build(artifacts(telegram=telegram), NOW, DAY), 10)["status"] == "NOT_MEASURED"
    telegram["reports"][0]["parity"] = "mismatch"
    assert metric(s.build(artifacts(telegram=telegram), NOW, DAY), 10)["status"] == "FAIL"


def test_manifest_verification_and_private_outputs(tmp_path, capsys):
    p, m = tmp_path / "ledger.json", tmp_path / "_tbt_bundle_manifest.json"
    p.write_text(json.dumps(ledger(1, 1)))
    data = p.read_bytes()
    m.write_text(json.dumps({"files": {"ledger.json": {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}}}))
    out, summary = tmp_path / "scorecard.json", tmp_path / "summary.txt"
    assert s.main(["--ledger", str(p), "--manifest", str(m), "--as-of", NOW.isoformat(),
                   "--out", str(out), "--summary", str(summary)]) == 0
    r = json.loads(out.read_bytes())
    assert metric(r, 6)["value"]["decided"] == 1
    assert "selection_id" not in out.read_text() and "event_id" not in out.read_text()
    assert capsys.readouterr().out == ""
    with pytest.raises(FileExistsError):
        s.private_write(out, "overwrite")
    p.write_text("[]")
    assert s.load_artifacts({"ledger": p, "manifest": m})["ledger"][0] is None


def ace_row(event):
    row = today_row()
    row["event_id"] = str(event)
    row["match_id"] = "canonical-" + str(event)
    pub = row["market_publications"][0]
    capture = "2026-12-04T04:30:00Z"
    pub.update(section="ace", market="aces", price_contract="player_total_ou",
               odds_contract_version="ace_df_real_api_v1", price_status="priced_projection",
               ou_side="over", market_line=5.5, provider_id=4, odds_source="fortuna_sk",
               captured_at=capture)
    snap = pub["issued_snapshot"]
    snap.update(event_id=str(event), section="ace", market="aces",
                ace_ou_probability_evidence={"schema": 1, "basis": "player-aces-discretized-normal-v1",
                    "event_id": str(event), "selection_id": "11", "player_ids": ["11", "22"],
                    "side": "over", "line": 5.5, "scheduled_at": row["scheduled_at"],
                    "quote": {"source": "fortuna_sk", "decimal_odds": 1.6, "captured_at": capture}})
    return row


def test_priced_aces_unique_market_and_missing_evidence():
    rows = [ace_row(i) for i in range(3)]
    result = metric(s.build(artifacts(ledger=rows + rows), NOW, DAY), 8)
    assert result["status"] == "PASS" and result["value"]["verified_priced_match_markets"] == 3
    rows[0]["market_publications"][0]["issued_snapshot"]["ace_ou_probability_evidence"]["player_ids"] = 12
    result = metric(s.build(artifacts(ledger=rows), NOW, DAY), 8)
    assert result["status"] == "NOT_MEASURED" and result["value"]["verified_priced_match_markets"] == 2


def test_empty_historical_day_without_coverage_is_unknown():
    report = s.build(artifacts(ledger=[]), NOW, DAY - timedelta(days=1))
    assert metric(report, 8)["status"] == "NOT_MEASURED"


def test_full_telegram_proof_can_pass():
    report = {"schema": 1, "complete_member_render_verification": True,
              "reports": [{"day": DAY.isoformat(), "parity": "verified_same_contract",
                           "member_account_render_verified": True}]}
    assert metric(s.build(artifacts(telegram=report), NOW, DAY), 10)["status"] == "PASS"


@pytest.mark.parametrize("changed", [False, True])
def test_multiday_evidence_diagnostics_preserve_block(changed):
    rows = ledger(1, 1)
    original = rows[0]["market_publications"][0]
    for days in (2, 3):
        pub = dict(original, betting_day=(DAY - timedelta(days=days)).isoformat())
        if changed and days == 3:
            pub["selection_id"] = "22"
        rows[0]["market_publications"].append(pub)
    for _ in range(2):
        result = metric(s.build(artifacts(ledger=rows), NOW, DAY), 6)
        assert result["status"] == "NOT_MEASURED"
        assert result["value"]["different_day_only"] == int(not changed)
        assert result["value"]["different_selection_or_result"] == int(changed)
        assert result["value"]["decided"] == 1
        rows[0]["market_publications"].reverse()
