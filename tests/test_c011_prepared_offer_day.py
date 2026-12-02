"""C-011: offer prepared before 06:00, served fresh from 06:00:00.

Selection stays at 06:01; the 06:00 day switch is unchanged; a match
starting before 06:01 never enters the offer.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

import offer_start_check as check
import telegram_offer_publisher as tg
from scripts.morning_clock import (
    early_publication_enabled,
    morning_odds_gate_delay,
    morning_publication_delay,
    morning_publication_not_before,
    morning_selection_now,
)
from tbt.services.feed import prepared_offer_fresh, visible_feed

ZONE = ZoneInfo("Europe/Bratislava")
# CET, CEST and both DST transition Sundays (last Sunday of March/October).
DAYS = ["2026-12-02", "2026-07-02", "2026-03-29", "2026-10-25"]


def local(day, clock):
    return datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=ZONE).astimezone(timezone.utc)


def prev_day(day):
    return (datetime.fromisoformat(day) - timedelta(days=1)).date().isoformat()


def feed(day, *, generated="05:44:00", prepared=True, start="07:00:00"):
    row = {"event_id": "synthetic-new", "scheduled_at": local(day, start).isoformat()}
    payload = {"generated_at": local(day, generated).isoformat(), "upcoming": [row],
               "results": [], "top_daily_picks": [row]}
    if prepared is True:
        payload["prepared_offer_day"] = day
    elif prepared is not False:
        payload["prepared_offer_day"] = prepared
    return payload


@pytest.mark.parametrize("day", DAYS)
def test_0544_generation_hidden_at_0559_and_fresh_from_060000(day):
    payload = feed(day)
    before = visible_feed(payload, now=local(day, "05:59:00"))
    assert before["daily_offer_day"] == prev_day(day)
    assert before["top_daily_picks"] == []  # prepared offer is not "today" yet
    for clock in ("06:00:00", "06:01:00", "23:59:00"):
        after = visible_feed(payload, now=local(day, clock))
        assert after["daily_offer_day"] == day
        assert after["stale"] is False
        assert [r["event_id"] for r in after["top_daily_picks"]] == ["synthetic-new"]
    nxt = (datetime.fromisoformat(day) + timedelta(days=1)).date().isoformat()
    assert visible_feed(payload, now=local(nxt, "06:00:00"))["stale"] is True


@pytest.mark.parametrize("day", DAYS)
@pytest.mark.parametrize("prepared", [False, None, "", 20261202, "2026-12-2", "2026-02-30",
                                      "yesterday", "PREV"])
def test_missing_or_invalid_prepared_day_keeps_old_rules(day, prepared):
    if prepared == "PREV":
        prepared = prev_day(day)
    payload = feed(day, prepared=prepared)
    assert visible_feed(payload, now=local(day, "06:00:00"))["stale"] is True


@pytest.mark.parametrize("day", DAYS)
@pytest.mark.parametrize("generated", ["04:59:59", "03:00:00"])
def test_generation_outside_bounded_window_is_not_fresh(day, generated):
    payload = feed(day, generated=generated)
    assert visible_feed(payload, now=local(day, "06:01:00"))["stale"] is True


def test_future_dated_generation_stays_stale_even_when_prepared():
    day = "2026-12-02"
    payload = feed(day, generated="05:44:00")
    assert visible_feed(payload, now=local(day, "05:30:00"))["stale"] is True
    assert prepared_offer_fresh(payload, day, datetime(2026, 12, 2, 4, 44)) is False  # naive


def test_regular_post_0600_generation_is_unchanged():
    day = "2026-12-02"
    payload = feed(day, generated="06:05:00", prepared=False)
    assert visible_feed(payload, now=local(day, "06:06:00"))["stale"] is False


@pytest.mark.parametrize("day", DAYS)
def test_match_starting_0550_is_excluded_by_0601_selection(day):
    early = feed(day, start="05:50:00")
    served = visible_feed(early, now=local(day, "06:00:00"))
    assert served["top_daily_picks"] == [] and served["upcoming"] == []
    assert morning_selection_now(local(day, "05:44:00")) == local(day, "06:01:00")
    with pytest.raises(RuntimeError, match="start-time guard"):
        check.guard_telegram_starts(early["top_daily_picks"], betting_day=day,
                                    now=local(day, "05:44:00"))


@pytest.mark.parametrize("day", DAYS)
def test_planned_0620_with_known_actual_start_0557_is_not_published(day):
    planned = feed(day, start="06:20:00")
    history = [{"event_id": "synthetic-old", "betting_day": prev_day(day), "issued_at": "x"}]
    frozen = deepcopy(history)
    actual = deepcopy(planned["top_daily_picks"])
    actual[0]["scheduled_at"] = local(day, "05:57:00").isoformat()
    # No Telegram: the pre-POST guard rejects the already started match.
    with pytest.raises(RuntimeError, match="start-time guard"):
        check.guard_telegram_starts(actual, betting_day=day, now=local(day, "06:00:00"))
    # Not published on the member feed either.
    served = visible_feed({**planned, "top_daily_picks": actual, "upcoming": actual},
                          now=local(day, "06:00:00"))
    assert served["top_daily_picks"] == []
    assert history == frozen  # previous betting day untouched


@pytest.mark.parametrize("day", DAYS)
def test_telegram_accepts_prepared_offer_only_for_its_day(day):
    offer = {**feed(day), "betting_day": day}
    cfg = {"sections": {}, "free_top_pick": False}
    tg.select_groups(offer, cfg, local(day, "08:15:00"))
    with pytest.raises(RuntimeError, match="Wrong betting day"):
        tg.select_groups({**offer, "prepared_offer_day": prev_day(day)}, cfg, local(day, "08:15:00"))
    with pytest.raises(RuntimeError, match="Wrong betting day"):
        tg.select_groups({k: v for k, v in offer.items() if k != "prepared_offer_day"},
                         cfg, local(day, "08:15:00"))


@pytest.mark.parametrize("day", DAYS)
def test_publication_clock_not_before_and_odds_gate(day):
    start = local(day, "04:15:00")
    assert morning_publication_not_before(start) == local(day, "05:30:00")
    assert morning_publication_delay(start) == 75 * 60
    assert morning_publication_delay(local(day, "05:44:00")) == 0
    assert morning_publication_delay(start, not_before="05:40") == 85 * 60
    # Early mode: odds priced from 05:15; legacy: from 05:46 (06:01 - 15 min).
    assert morning_odds_gate_delay(start, early=True) == 60 * 60
    assert morning_odds_gate_delay(start, early=False) == 91 * 60


@pytest.mark.parametrize("bad", ["04:59", "06:00", "5:30", "05:60", "x"])
def test_not_before_is_strictly_bounded(bad):
    with pytest.raises(ValueError):
        morning_publication_not_before(local("2026-12-02", "04:15:00"), not_before=bad)


def test_early_publication_is_opt_in(monkeypatch):
    monkeypatch.delenv("TBT_MORNING_EARLY_PUBLICATION", raising=False)
    assert early_publication_enabled() is False
    monkeypatch.setenv("TBT_MORNING_EARLY_PUBLICATION", "true")
    assert early_publication_enabled() is True
