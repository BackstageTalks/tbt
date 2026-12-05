import importlib
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.setdefault("PROPL", "unit-test-key")
os.environ.setdefault("TBT_DATA_GH_TOKEN", "unit-test-token")
collector = importlib.import_module("propline_clv_collect")


def event(tier):
    return {
        "blinq_section": tier, "event_id": "123",
        "home_team": "A", "away_team": "B",
        "commence_time": "2026-11-02T15:00:00Z",
        "captured_at": "2026-11-02T12:00:00Z",
        "observed_at": "2026-11-02T12:00:07Z",
        "bookmakers": [
            {"key": "Book A", "markets": [
                {"key": "h2h", "outcomes": [
                    {"name": "A", "price": 2}, {"name": "B", "price": 1.5},
                ]},
                {"key": "player_aces", "outcomes": [{"name": "A", "price": 4}]},
            ]}
        ],
    }


def test_publishes_only_top_value_h2h_without_extra_provider_calls(monkeypatch):
    monkeypatch.setenv("BLINQ_LIVE_WORKER_TOKEN", "secret")
    monkeypatch.setenv("BLINQ_PUBLIC_BASE_URL", "https://blinq.example")
    posted = []
    def fake(url, headers, method, payload):
        import json
        posted.append((url, headers, method, json.loads(payload)))
        return {"ok": True, "accepted": 2, "verified": 2,
                "written": 2, "already_present": 0, "rejected_events": 0}

    monkeypatch.setattr(collector, "request_json", fake)
    result = collector.publish_detail_clv({
        "events": [event("top"), event("value"), event("prime")],
    })
    assert result["status"] == "verified"
    assert result["submitted_events"] == 2
    assert len(posted) == 1
    assert posted[0][0] == "https://blinq.example/api/v1/internal/clv-snapshot"
    assert posted[0][1]["X-Blinq-Worker-Token"] == "secret"
    assert len(posted[0][3]["events"]) == 2
    assert {e["captured_at"] for e in posted[0][3]["events"]} == {"2026-11-02T12:00:07+00:00"}
    assert {e["request_started_at"] for e in posted[0][3]["events"]} == {"2026-11-02T12:00:00+00:00"}
    assert all(len(b["markets"]) == 1 and b["markets"][0]["key"] == "h2h"
               for e in posted[0][3]["events"] for b in e["bookmakers"])


def test_rejects_incomplete_persistent_readback(monkeypatch):
    monkeypatch.setenv("BLINQ_LIVE_WORKER_TOKEN", "secret")
    monkeypatch.setenv("BLINQ_PUBLIC_BASE_URL", "https://blinq.example")
    monkeypatch.setattr(collector, "request_json", lambda *a, **k:
                        {"ok": True, "accepted": 2, "verified": 1})
    with pytest.raises(RuntimeError, match="incomplete"):
        collector.publish_detail_clv({"events": [event("top")]})


def test_missing_worker_secret_is_not_claimed_published(monkeypatch):
    monkeypatch.delenv("BLINQ_LIVE_WORKER_TOKEN", raising=False)
    monkeypatch.setenv("BLINQ_PUBLIC_BASE_URL", "https://blinq.example")
    with pytest.raises(RuntimeError, match="not configured"):
        collector.publish_detail_clv({"events": [event("top")]})


def test_never_posts_late_or_unverified_receipt_to_legacy_receiver(monkeypatch):
    monkeypatch.setenv("BLINQ_LIVE_WORKER_TOKEN", "offline-token")
    monkeypatch.setenv("BLINQ_PUBLIC_BASE_URL", "https://blinq.example")
    monkeypatch.setattr(collector, "request_json", lambda *a, **k: pytest.fail("unexpected bridge call"))
    late = event("top")
    late["captured_at"] = "2026-11-02T14:59:58Z"
    late["observed_at"] = "2026-11-02T15:00:07Z"
    missing = event("value")
    del missing["observed_at"]
    assert collector.publish_detail_clv({"events": [late, missing]})["status"] == "no_eligible_h2h"


def test_bridge_preserves_book_source_clock_and_explicit_decimal_format(monkeypatch):
    monkeypatch.setenv("BLINQ_LIVE_WORKER_TOKEN", "offline-token")
    monkeypatch.setenv("BLINQ_PUBLIC_BASE_URL", "https://blinq.example")
    posted = []
    def fake(*_a, **kwargs):
        import json
        posted.extend(json.loads(kwargs["payload"])["events"])
        return {"ok": True, "accepted": 1, "verified": 1}
    monkeypatch.setattr(collector, "request_json", fake)
    row = event("top")
    row["odds_format"] = "decimal"
    row["bookmakers"][0]["last_update"] = "2026-11-02T11:55:00Z"
    row["bookmakers"][0]["markets"][0]["outcomes"][0]["price"] = 11.5
    collector.publish_detail_clv({"events": [row]})
    assert posted[0]["odds_format"] == "decimal"
    assert posted[0]["bookmakers"][0]["last_update"] == "2026-11-02T11:55:00Z"
    assert posted[0]["bookmakers"][0]["markets"][0]["outcomes"][0]["price"] == 11.5
    del row["odds_format"]
    collector.publish_detail_clv({"events": [row]})
    assert posted[1]["odds_format"] == "american"


def test_forwarded_stale_only_market_reports_zero_and_safe_aggregate(monkeypatch):
    from datetime import datetime, timezone
    import json
    from tbt.services.clv_market_history import extract_verified_quotes

    monkeypatch.setenv("BLINQ_LIVE_WORKER_TOKEN", "offline-token")
    monkeypatch.setenv("BLINQ_PUBLIC_BASE_URL", "https://blinq.example")
    row = event("top")
    row["bookmakers"][0]["markets"][0]["last_update"] = "2026-11-02T07:00:07Z"
    issued = {"top_daily_picks": [{
        "event_id": "issued-1", "scheduled_at": row["commence_time"],
        "player1": {"name": "A"}, "player2": {"name": "B"},
    }]}
    def receive(*_a, **kwargs):
        diagnostic = {}
        quotes, rejected = extract_verified_quotes(
            json.loads(kwargs["payload"]), issued,
            now=datetime(2026, 11, 2, 12, 1, tzinfo=timezone.utc),
            diagnostics=diagnostic,
        )
        return {"ok": True, **diagnostic, "verified": len(quotes),
                "rejected_events": rejected}

    monkeypatch.setattr(collector, "request_json", receive)
    result = collector.publish_detail_clv({"events": [row]})
    assert result["status"] == "no_verified_quotes"
    assert result["accepted"] == result["verified"] == result["rejected_events"] == 0
    assert result["h2h_total"] == 1
    assert result["rejected_by_reason"] == {
        "missing": 0, "invalid": 0, "future": 0, "stale": 1,
    }
