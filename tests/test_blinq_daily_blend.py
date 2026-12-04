"""Offline synthetic settlement-window and paired shadow metrics."""
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math

import pytest

from scripts import blinq_blend_shadow as s
from scripts import blinq_daily_blend as d

NOW = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
DAY = date(2026, 12, 1)


def config():
    return s.read(s.CONFIG)[0]


def example():
    cap = "2026-12-01T04:30:00Z"
    issued = "2026-12-01T04:45:00Z"
    start = "2026-12-01T08:00:00Z"
    p1, p2 = {"id": "11"}, {"id": "22"}
    fair = (1/1.6)/(1/1.6+1/2.5)
    pub = {"publication_key": "synthetic-publication", "section": "top_daily",
           "market": "match_winner", "selection_id": "11", "betting_day": DAY.isoformat(),
           "publication_status": "published", "issued_at": issued, "model_probability": .7,
           "odds": 1.6, "provider_id": 1, "fair_implied_probability": fair,
           "result": {"correct": True, "status": "hit", "settled_at": "2026-12-01T10:00:00Z"},
           "issued_snapshot": {"schema": 2, "source": "pre_deploy_feed_confirmed",
              "event_id": "123", "section": "top_daily", "market": "match_winner",
              "selection_id": "11", "confirmed_at": issued, "scheduled_at": start,
              "provider_id": 1, "odds": 1.6, "model_probability": .7,
              "model_version": "synthetic-champion", "market_captured_at": cap,
              "players": {"player1": p1, "player2": p2},
              "two_way_match_winner": {"player1_odds": 1.6, "player2_odds": 2.5,
                                        "provider_id": 1, "captured_at": cap}}}
    return {"event_id": "123", "match_id": "m123", "competition": "challenger",
            "player1": p1, "player2": p2, "model_version": "synthetic-champion",
            "scheduled_at": start, "market_publications": [pub]}



def test_paired_metrics_and_bootstrap():
    rows = [
        {"champion": .8, "market": .6, "blend": .7, "y": 1, "match_cluster": "a"},
        {"champion": .7, "market": .6, "blend": .5, "y": 0, "match_cluster": "b"},
    ]
    report = d.aggregate(rows, config(), replicates=100)
    assert report == d.aggregate(rows, config(), replicates=100)
    assert report["n"] == 2 and report["match_clusters"] == 2
    assert report["metrics"]["model"]["brier"] == pytest.approx((.04 + .49) / 2)
    assert report["metrics"]["market"]["brier"] == pytest.approx((.16 + .36) / 2)
    assert report["metrics"]["blend"]["brier"] == pytest.approx((.09 + .25) / 2)
    assert report["metrics"]["blend"]["logloss"] == pytest.approx(-math.log(.7 * .5) / 2)
    assert report["blend_minus_market"]["brier"]["difference"] == pytest.approx(-.09)
    assert report["blend_minus_market"]["brier"]["bootstrap95"] == pytest.approx([-.11, -.07])
    assert report["blend_minus_market"]["logloss"]["bootstrap95"] is not None
    assert report["status"] == "INSUFFICIENT_SAMPLE"
    assert d.aggregate([], config())["status"] == "NOT_MEASURED"
    rows[1]["match_cluster"] = "a"
    assert d.aggregate(rows, config())["blend_minus_market"]["brier"]["bootstrap95"] is None


def move_fixture(row, days):
    pub = row["market_publications"][0]
    snap = pub["issued_snapshot"]
    def earlier(v):
        return (s.stamp(v) - timedelta(days=days)).isoformat()
    row["scheduled_at"] = earlier(row["scheduled_at"])
    pub["betting_day"] = (date.fromisoformat(pub["betting_day"]) - timedelta(days=days)).isoformat()
    pub["issued_at"] = earlier(pub["issued_at"])
    for k in ("confirmed_at", "scheduled_at", "market_captured_at"):
        snap[k] = earlier(snap[k])
    snap["two_way_match_winner"]["captured_at"] = earlier(snap["two_way_match_winner"]["captured_at"])
    return row


def test_settlement_window_not_issue_day_and_dedup():
    # Issued >30 days ago but settled exactly at the inclusive boundary.
    old = move_fixture(example(), 40)
    old["market_publications"][0]["result"]["settled_at"] = (NOW - timedelta(days=30)).isoformat()
    report = d.build_monitor([old, deepcopy(old)], config(), NOW, replicates=50)
    assert report["n"] == 1
    assert report["timing_basis"]["frozen_scheduled_start_only"] == 1
    assert report["blend_minus_market"]["brier"]["bootstrap95"] is None
    old["market_publications"][0]["result"]["settled_at"] = (NOW - timedelta(days=30, seconds=1)).isoformat()
    assert d.build_monitor([old], config(), NOW)["n"] == 0
    future = example()
    future["market_publications"][0]["result"]["settled_at"] = (NOW + timedelta(seconds=1)).isoformat()
    assert d.build_monitor([future], config(), NOW)["n"] == 0
    missing_market = example()
    del missing_market["market_publications"][0]["issued_snapshot"]["two_way_match_winner"]
    assert d.build_monitor([missing_market], config(), NOW)["n"] == 0


def test_manifest_cli_exports_no_observations(tmp_path):
    ledger, manifest = tmp_path / "ledger.json", tmp_path / "manifest.json"
    raw = json.dumps([example()]).encode()
    ledger.write_bytes(raw)
    manifest.write_text(json.dumps({"files": {"ledger.json": {"sha256": hashlib.sha256(raw).hexdigest(),
                                                             "bytes": len(raw)}}}))
    out = tmp_path / "out"
    args = ["--ledger", str(ledger), "--manifest", str(manifest), "--as-of", NOW.isoformat(), "--out-dir", str(out)]
    assert d.main(args) == 0
    data = (out / f"blend-monitor-{NOW.date().isoformat()}.json").read_text()
    assert json.loads(data)["n"] == 1
    assert "synthetic-publication" not in data and '"observations"' not in data
    ledger.write_text("[]")
    with pytest.raises(SystemExit) as exc:
        d.main(args)
    assert exc.value.code == 2


@pytest.mark.parametrize("field,value", [
    ("match_id", None), ("match_id", ""), ("event_id", None), ("event_id", " "),
])
def test_missing_match_or_event_identity_excluded_and_counted(field, value):
    bad = example()
    bad[field] = value
    report = d.build_monitor([example(), bad], config(), NOW, replicates=50)
    assert report["n"] == 1
    assert report["match_clusters"] == 1
    assert report["admission_counts_all_available_issued_history"]["missing_match_or_event_id"] == 1
    assert report["blend_minus_market"]["brier"]["bootstrap95"] is None


def test_aggregate_never_builds_missing_identity_cluster():
    good = {"champion": .8, "market": .6, "blend": .7, "y": 1, "match_cluster": "a"}
    bad = {**good, "match_cluster": ""}
    missing = {k: v for k, v in good.items() if k != "match_cluster"}
    result = d.aggregate([good, bad, missing], config(), replicates=50)
    assert result["n"] == 1 and result["match_clusters"] == 1
    assert result["excluded_missing_cluster"] == 2
    assert result["blend_minus_market"]["brier"]["bootstrap95"] is None
