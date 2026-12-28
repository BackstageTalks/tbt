from copy import deepcopy
from datetime import datetime, timezone

import pytest

from tbt.services import aces_limits, offer_flags

DAY = "2026-12-29"
NOW = datetime(2026, 12, 29, 4, tzinfo=timezone.utc)
ON = {"TBT_ACES_DAILY_LIMIT": "5.0", "TBT_MOST_ACES_MIN_GAP": "1.5"}


def pick(n, confidence, market="most_aces", gap=2.0, day="2026-12-29"):
    return {"event_id": str(n), "market": market, "projection_confidence": confidence, "projection_gap": gap,
            "scheduled_at": f"{day}T12:00:00+00:00"}


def issued(n, market="most_aces", status="published", at="2026-12-29T03:40:00+00:00", day=DAY):
    return {"event_id": str(n), "market_publications": [
        {"market": market, "publication_status": status, "issued_at": at, "betting_day": day}]}


def ids(rows):
    return [row["event_id"] for row in rows]


@pytest.mark.parametrize("env", [{}, {"TBT_ACES_DAILY_LIMIT": "", "TBT_MOST_ACES_MIN_GAP": "x"}, {"TBT_ACES_DAILY_LIMIT": "0"}])
def test_off_changes_nothing(env):
    rows = [pick(n, .6 + n / 100, gap=.9) for n in range(8)]
    before = deepcopy(rows)
    for market in aces_limits.MARKETS:
        assert aces_limits.apply(rows, market, [issued(1)], DAY, NOW, env)[0] == before


def test_the_surest_five_stay_in_their_order():
    rows = [pick(1, .61), pick(2, .9), pick(3, .7), pick(4, .8), pick(5, .7, gap=3), pick(6, .75), pick(7, .7)]
    kept, counts = aces_limits.apply(rows, "most_aces", [], DAY, NOW, ON)
    assert ids(kept) == ["2", "3", "4", "5", "6"]          # 3 before 7 by match id, 5 before both by the gap
    assert counts == {"candidates": 7, "published_before": 0, "kept": 5}


def test_gap_limit_is_exact_and_only_for_most_aces():
    rows = [pick(1, .9, gap=1.49), pick(2, .6, gap=1.5)]
    assert ids(aces_limits.apply(rows, "most_aces", [], DAY, NOW, ON)[0]) == ["2"]
    aces = [pick(1, .9, "aces", gap=.9), pick(2, .9, "double_faults", gap=.5)]
    assert aces_limits.apply(aces, "aces", [], DAY, NOW, ON)[0] == aces


def test_limit_counts_the_whole_day_and_never_drops_an_issued_pick():
    ledger = [issued(n) for n in (1, 2, 3, 4)] + [
        issued(20, "aces"), issued(21, status="pending", at=None), issued(22, day="2026-12-28"), {"event_id": "23"}]
    rows = [pick(1, .6, gap=1.0), pick(8, .95), pick(9, .99)]
    kept, counts = aces_limits.apply(rows, "most_aces", ledger, DAY, NOW, ON)
    assert ids(kept) == ["1", "9"] and counts["published_before"] == 4
    assert ids(aces_limits.apply(rows, "most_aces", ledger + [issued(5)], DAY, NOW, ON)[0]) == ["1"]


def test_other_markets_and_days_pass():
    rows = [pick(1, .7, "double_faults"), *(pick(n, .7, "aces") for n in range(2, 9)), pick(10, .6, "aces", day="2026-12-30")]
    kept = aces_limits.apply(rows, "aces", [], DAY, NOW, ON)[0]
    assert ids(kept) == ["1", "2", "3", "4", "5", "6", "10"]


def test_admin_settings_are_whole_and_bounded():
    assert offer_flags._validate("TBT_ACES_DAILY_LIMIT", 5) == 5
    assert offer_flags._validate("TBT_MOST_ACES_MIN_GAP", 1.5) == 1.5
    for bad in (2.5, -1, 21):
        with pytest.raises(ValueError):
            offer_flags._validate("TBT_ACES_DAILY_LIMIT", bad)


@pytest.mark.parametrize("section,minutes", [("aces", 5), ("ace", 30)])
def test_a_match_about_to_start_does_not_take_a_place(section, minutes, monkeypatch):
    from datetime import timedelta
    from tbt.services import publication
    monkeypatch.delenv("TBT_INTRADAY_CUTOFF_MIN", raising=False)
    now = datetime(2026, 12, 29, 10, tzinfo=timezone.utc)
    ledger = [issued(50, "other")]
    if minutes == 30:    # the morning offer is out
        ledger[0]["market_publications"][0]["section"] = sorted(publication.DAILY_TELEGRAM_SECTIONS)[0]
    assert aces_limits.cutoff_minutes(ledger, now) == max(minutes, publication.PUBLICATION_CUTOFF_MINUTES)
    late = {**pick(1, .9), "scheduled_at": (now + timedelta(minutes=aces_limits.cutoff_minutes(ledger, now))).isoformat()}
    soon = {**pick(2, .8), "scheduled_at": (now + timedelta(hours=2)).isoformat()}
    kept, _ = aces_limits.apply([late, soon], "most_aces", ledger, DAY, now, {**ON, "TBT_ACES_DAILY_LIMIT": "1"})
    assert ids(kept) == ["2"]
