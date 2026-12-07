"""Regression tests for the owner-approved, date-bound serving exception."""
from copy import deepcopy
from datetime import datetime, timezone

import pytest

from scripts.prepare_feed import _validate_serving_morning_offer
from test_r55_daily_offer_snapshot import winner_row, publication_for

DAY = "2026-12-07"
NOW = datetime(2026, 12, 7, 20, tzinfo=timezone.utc)


def case(day=DAY):
    start = day + "T12:00:00+00:00"
    top = [winner_row(str(i), start, selection="Alpha", odds=1.70, day=day)
           for i in range(4)]
    aces = [winner_row(str(i + 10), start, selection="Alpha", odds=1.70, day=day)
            for i in range(28)]
    for row in aces:
        row["market"] = row["betting"]["market"] = "most_aces"
    ledger = [
        {"event_id": row["event_id"], "scheduled_at": start,
         "market_publications": [publication_for(row, "top_daily", issued=i < 3)]}
        for i, row in enumerate(top)
    ] + [
        {"event_id": row["event_id"], "scheduled_at": start,
         "market_publications": [publication_for(row, "ace_winner")]}
        for row in aces
    ]
    return {"top_daily_picks": top, "ace_picks": aces, "value_picks": []}, ledger


def test_approved_december_7_candidate_is_accepted_without_mutation():
    feed, ledger = case()
    original = deepcopy((feed, ledger))
    report = _validate_serving_morning_offer(feed, ledger, now=NOW, offer_now=NOW)
    assert report["exception"] == "owner_approved_2026-12-07_started_top"
    assert (report["issued_top"], report["issued_aces"]) == (3, 28)
    assert (feed, ledger) == original


@pytest.mark.parametrize("day", [6, 8])
def test_other_days_keep_original_freeze(day):
    now = datetime(2026, 12, day, 20, tzinfo=timezone.utc)
    feed, ledger = case(now.date().isoformat())
    with pytest.raises(RuntimeError, match="top_daily_picks=1"):
        _validate_serving_morning_offer(feed, ledger, now=now, offer_now=now)


def test_exception_uses_same_ledger_identity_as_audited_freeze():
    feed, ledger = case()
    # Legacy contract with an exact market match but no explicit immutable
    # issuance day; its frozen original clock predates the current card day.
    # This still matches the ordinary freeze guard and the production audit.
    ace = feed["ace_picks"][0]
    ace["betting"]["betting_day"] = None
    publication = ledger[4]["market_publications"][0]
    publication["betting_day"] = None
    publication["issued_snapshot"] = {"scheduled_at": "2026-12-06T12:00:00+00:00"}
    original = deepcopy((feed, ledger))
    report = _validate_serving_morning_offer(feed, ledger, now=NOW, offer_now=NOW)
    assert report["exception"] == "owner_approved_2026-12-07_started_top"
    assert (report["issued_top"], report["issued_aces"]) == (3, 28)
    assert (feed, ledger) == original


def test_next_prepared_day_is_not_exempt():
    feed, ledger = case()
    with pytest.raises(RuntimeError, match="top_daily_picks=1"):
        _validate_serving_morning_offer(feed, ledger, now=NOW,
            offer_now=datetime(2026, 12, 8, 5, tzinfo=timezone.utc))


@pytest.mark.parametrize("change", ["future", "missing_clock", "missing_ace", "unissued_ace", "second_top"])
def test_exception_rejects_any_other_shape(change):
    feed, ledger = case()
    if change == "future":
        feed["top_daily_picks"][3]["scheduled_at"] = DAY + "T22:00:00+00:00"
    elif change == "missing_clock":
        del ledger[3]["scheduled_at"]
    elif change == "missing_ace":
        feed["ace_picks"].pop()
    elif change == "unissued_ace":
        ledger[4]["market_publications"][0]["issued_at"] = None
    elif change == "second_top":
        ledger[2]["market_publications"][0]["issued_at"] = None
    with pytest.raises(RuntimeError):
        _validate_serving_morning_offer(feed, ledger, now=NOW, offer_now=NOW)
