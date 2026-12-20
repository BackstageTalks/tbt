"""Owner 2026-12-20: at most 3 VALUE a day, also across intraday refreshes."""
from datetime import datetime, timezone

from test_r55_daily_offer_snapshot import publication_for, winner_row
from tbt.services.publication import carry_forward_betting_day_market_rows

NOW = datetime(2026, 9, 21, 7, 0, tzinfo=timezone.utc)


def rows(prefix, n):
    return [winner_row(f"{prefix}{i}", "2026-09-21T15:00:00+00:00", selection="Alpha", odds=1.86)
            for i in range(n)]


def test_new_value_rows_stop_at_the_daily_cap():
    merged, _ = carry_forward_betting_day_market_rows({"value_picks": rows("n", 5)}, {}, [], now=NOW)
    assert len(merged["value_picks"]) == 3


def test_intraday_refresh_keeps_issued_and_adds_none_over_cap(monkeypatch):
    monkeypatch.setenv("TBT_INTRADAY_APPEND", "true")
    issued = rows("i", 3)
    prior = {"value_picks": issued, "confirmed_only": True, "betting_day": "2026-09-21"}
    ledger = [{"event_id": r["event_id"], "market_publications": [publication_for(r, "value")]} for r in issued]
    merged, _ = carry_forward_betting_day_market_rows({"value_picks": rows("n", 3)}, prior, ledger, now=NOW)
    assert [r["event_id"] for r in merged["value_picks"]] == ["i0", "i1", "i2"]


def test_issued_rows_above_cap_stay_visible():
    issued = rows("i", 4)
    ledger = [{"event_id": r["event_id"], "market_publications": [publication_for(r, "value")]} for r in issued]
    merged, _ = carry_forward_betting_day_market_rows({"value_picks": []}, {"value_picks": issued}, ledger, now=NOW)
    assert len(merged["value_picks"]) == 4
