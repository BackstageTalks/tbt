from datetime import datetime, timezone

from scripts.offer_receipt import compare, settings
from scripts.pulse_sk_offer import morning_risk
from scripts.morning_offer_flags import resolve


def test_receipt_allowlist_and_cache():
    marker = []
    data = {"ok": True, "env": {"TBT_TOP_REQUIRE_MARKET_SIDE": "true"}}
    def failed():
        raise TimeoutError
    resolved = resolve(failed, lambda: data, lambda _: None, lambda _: None, marker)
    receipt = settings({**resolved, "SECRET": "sensitive", "TBT_TOP_MIN_PICKS": "sensitive"}, marker[0])
    assert receipt["source"] == "cache"
    assert receipt["settings"]["TOP_REQUIRE_MARKET_SIDE"] == "true"
    assert "sensitive" not in str(receipt)


def test_same_generation_wrong_side_empty_and_stale():
    now = datetime(2027, 1, 15, 8, tzinfo=timezone.utc)
    feed = dict(generated_at=now.isoformat(), top_daily_picks=[dict(event_id=1, winner_id=2)],
                prime_picks=[], value_picks=[])
    assert compare(feed, feed, now)["issues"] == []
    changed = dict(feed, top_daily_picks=[dict(event_id=1, winner_id=3)])
    assert compare(feed, changed, now)["issues"] == ["generation_or_selection_mismatch"]
    assert compare(feed, dict(feed, top_daily_picks=[]), now.replace(day=16))["issues"] == [
        "generation_or_selection_mismatch", "wrong_day_or_future", "empty_top"]


def test_month_boundary():
    for year, month, days in [(2027, 2, 28), (2028, 2, 29), (2027, 4, 30), (2027, 1, 31)]:
        now = datetime(year, month, 1, tzinfo=timezone.utc)
        used = 500 - 15 * (days-1)
        assert not morning_risk(used, now, 15)
        assert morning_risk(used+1, now, 15)
        assert not morning_risk(500, now.replace(day=days), 15)

def test_page_evidence_never_confuses_unknown_with_empty():
    from pulse_sk_offer import page_evidence
    at = datetime(2027,1,1,tzinfo=timezone.utc)
    pages = {"A": [([{"name":"not in evidence"}],at)], "B":[]}
    assert page_evidence(pages, {}, False) == {}
    doc = page_evidence(pages, {"A":"page_cap","B":"ok"}, True)["page_evidence"]
    assert not doc["A"]["complete"] and not doc["B"]["complete"]
    assert "not in evidence" not in str(doc)


def test_calendar_rollover_before_betting_day_and_unapproved_next_day():
    at = datetime(2027, 1, 15, 2, tzinfo=timezone.utc)
    feed = dict(generated_at="2027-01-14T22:30:00Z", top_daily_picks=[dict(event_id=1,winner_id=2)],
                prime_picks=[], value_picks=[])
    assert compare(feed, feed, at)["target_offer_day"] == "2027-01-14"
    assert compare(feed, feed, at.replace(hour=6))["issues"] == ["wrong_day_or_future"]
