"""An expired, never-issued intraday pick must not block a web deployment (#2417)."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from tbt.services.publication import (
    omit_expired_intraday_rows, validate_no_late_telegram_offer_rows,
)
from test_r55_daily_offer_snapshot import publication_for, winner_row

DAY = "2026-09-21"
NOW = datetime(2026, 9, 21, 10, 0, tzinfo=timezone.utc)


def artifacts(start, *, source="intraday"):
    issued = winner_row("issued", f"{DAY}T10:05:00+00:00", selection="Alpha", odds=1.7)
    extra = winner_row("extra", start, selection="Alpha", odds=1.8)
    if source:
        extra.update(publication_source=source, intraday_cutoff_min=30)
    ledger = [
        {"event_id": "issued", "market_publications": [publication_for(issued, "top_daily")]},
        {"event_id": "extra", "market_publications": [publication_for(extra, "value", issued=False)]},
    ]
    return {"top_daily_picks": [issued], "value_picks": [extra], "ace_picks": []}, ledger


def test_expired_intraday_row_is_left_out_and_deploy_continues():
    feed, ledger = artifacts(f"{DAY}T10:20:00+00:00")
    before = deepcopy(feed)
    with pytest.raises(RuntimeError, match="value_picks=1"):
        validate_no_late_telegram_offer_rows(feed, ledger, now=NOW)
    clean, omitted = omit_expired_intraday_rows(feed, ledger, now=NOW)
    assert omitted == {"value_picks": 1} and clean["value_picks"] == []
    assert clean["top_daily_picks"] == before["top_daily_picks"], "issued rows stay"
    assert feed == before
    assert validate_no_late_telegram_offer_rows(clean, ledger, now=NOW)["locked"]


def test_row_near_its_cutoff_is_left_out_but_a_later_one_stays():
    near, ledger = artifacts(f"{DAY}T10:38:00+00:00")
    assert omit_expired_intraday_rows(near, ledger, now=NOW)[1] == {"value_picks": 1}
    later, ledger = artifacts(f"{DAY}T10:45:00+00:00")
    assert omit_expired_intraday_rows(later, ledger, now=NOW) == (later, {})


@pytest.mark.parametrize("start,source", [
    (f"{DAY}T10:20:00+00:00", None), (f"{DAY}T10:20:00+00:00", "manual"), ("not a time", "intraday")])
def test_other_origin_or_unknown_start_still_stops_the_deploy(start, source):
    feed, ledger = artifacts(start, source=source)
    clean, omitted = omit_expired_intraday_rows(feed, ledger, now=NOW)
    assert omitted == {} and clean is feed
    with pytest.raises(RuntimeError):
        validate_no_late_telegram_offer_rows(clean, ledger, now=NOW)


def test_later_steps_remove_only_what_the_prepared_feed_left_out():
    feed, ledger = artifacts(f"{DAY}T10:45:00+00:00")
    later = NOW + timedelta(minutes=10)
    assert omit_expired_intraday_rows(feed, ledger, now=later, deployed=feed)[1] == {}
    without = {**feed, "value_picks": []}
    assert omit_expired_intraday_rows(feed, ledger, now=later, deployed=without)[0] == without
    # A pick that is still publishable may not silently disappear.
    assert omit_expired_intraday_rows(feed, ledger, now=NOW, deployed=without)[0] == feed


def test_omission_survives_the_turn_of_the_betting_day():
    feed, ledger = artifacts("2026-09-22T04:05:00+00:00")
    prepared, omitted = omit_expired_intraday_rows(
        feed, ledger, now=datetime(2026, 9, 22, 3, 55, tzinfo=timezone.utc))
    assert omitted == {"value_picks": 1}
    after = datetime(2026, 9, 22, 4, 1, tzinfo=timezone.utc)
    assert omit_expired_intraday_rows(feed, ledger, now=after, deployed=prepared)[0] == prepared
