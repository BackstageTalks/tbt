from datetime import datetime, timezone
from tbt.services.entitlements import _betting_day_window_start, _filter_result_history


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


def test_14d_window_starts_at_0600_bratislava():
    # 13.12.2026 16:00 UTC (17:00 CET) -> betting day 13.12, 14 days back = 30.11 06:00 CET
    assert _betting_day_window_start(utc(2026, 12, 13, 16), 336) == utc(2026, 11, 30, 5)


def test_before_0600_belongs_to_previous_betting_day():
    # 04:59 UTC = 05:59 CET -> still betting day 12.12
    assert _betting_day_window_start(utc(2026, 12, 13, 4, 59), 24) == utc(2026, 12, 12, 5)
    assert _betting_day_window_start(utc(2026, 12, 13, 5, 0), 24) == utc(2026, 12, 13, 5)


def test_dst_boundary():
    # 30.3.2026 08:00 CEST; 7d window starts 24.3 06:00 CET = 05:00 UTC
    assert _betting_day_window_start(utc(2026, 3, 30, 6), 168) == utc(2026, 3, 24, 5)


def test_filter_uses_betting_day_cutoff():
    now = utc(2026, 12, 13, 16)
    pub = {"section": "top_daily", "market": "match_winner"}
    inside = {"scheduled_at": "2026-11-30T05:30:00Z", "market_publications": [pub]}
    outside = {"scheduled_at": "2026-11-30T04:30:00Z", "market_publications": [pub]}
    out = _filter_result_history([inside, outside], 336, now)
    assert [r["scheduled_at"] for r in out] == ["2026-11-30T05:30:00Z"]
