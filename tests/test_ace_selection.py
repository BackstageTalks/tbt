from datetime import datetime, timedelta, timezone

from tbt.schemas import MatchRecord
from tbt.services.ace_selection import select_ace_picks
from tbt.services.market_selection import select_market_sections


def historical(match_id, when, p1, p2, a1, a2, d1, d2, surface="hard"):
    return MatchRecord(
        match_id=match_id,
        tour="atp",
        scheduled_at=when,
        player1_id=p1,
        player1_name=p1,
        player2_id=p2,
        player2_name=p2,
        winner_id=p1,
        status="finished",
        surface=surface,
        tournament="History",
        stats={
            "p1_aces": a1, "p2_aces": a2,
            "p1_double_faults": d1, "p2_double_faults": d2,
        },
    )


def prediction(when):
    return {
        "id": "future", "event_id": "999", "scheduled_at": when.isoformat(),
        "tour": "ATP", "tournament": "Future Open", "surface": "hard",
        "player1": {"id": "A", "name": "Alpha", "probability": .55, "rank": 150},
        "player2": {"id": "B", "name": "Beta", "probability": .45, "rank": 450},
        "winner_id": "A", "confidence": .55, "data_depth": .8,
    }


def test_ace_projection_uses_prior_history_and_publishes_both_market_types():
    now = datetime(2026, 9, 7, 12, tzinfo=timezone.utc)
    rows = []
    for i in range(10):
        when = now - timedelta(days=20 + i * 8)
        rows.append(historical(f"a{i}", when, "A", f"X{i}", 9, 3, 1, 2))
        rows.append(historical(f"b{i}", when, "B", f"Y{i}", 3, 8, 4, 2))
    cards, report = select_ace_picks(rows, [prediction(now + timedelta(hours=5))], now=now)
    assert {card["market"] for card in cards} == {"aces", "double_faults"}
    ace = next(card for card in cards if card["market"] == "aces")
    df = next(card for card in cards if card["market"] == "double_faults")
    assert ace["selection_id"] == "A"
    assert df["selection_id"] == "B"
    assert ace["projection"] > ace["opponent_projection"]
    assert df["projection"] > df["opponent_projection"]
    assert ace["price_status"] == "projection_only"
    assert ace["odds"] is None and ace["probability"] is None
    assert report["odds_backed"] is False


def test_same_utc_day_statistics_are_excluded_from_projection():
    now = datetime(2026, 9, 7, 12, tzinfo=timezone.utc)
    rows = []
    for i in range(10):
        when = now - timedelta(days=10 + i * 7)
        rows.append(historical(f"a{i}", when, "A", f"X{i}", 10, 2, 1, 2))
        rows.append(historical(f"b{i}", when, "B", f"Y{i}", 2, 9, 4, 2))
    # These extreme rows are scheduled earlier on the same UTC day and must not
    # influence another match because completion timestamps are unavailable.
    rows.append(historical("same-a", now.replace(hour=1), "A", "Z1", 0, 20, 12, 1))
    rows.append(historical("same-b", now.replace(hour=2), "B", "Z2", 20, 0, 0, 12))
    cards, report = select_ace_picks(rows, [prediction(now + timedelta(hours=5))], now=now)
    assert next(card for card in cards if card["market"] == "aces")["selection_id"] == "A"
    assert report["cutoff_utc"] == "2026-09-07T00:00:00+00:00"


def test_small_samples_do_not_create_fake_ace_picks():
    now = datetime(2026, 9, 7, 12, tzinfo=timezone.utc)
    rows = [
        historical("a", now - timedelta(days=20), "A", "X", 12, 1, 1, 2),
        historical("b", now - timedelta(days=21), "B", "Y", 1, 12, 6, 1),
    ]
    cards, _ = select_ace_picks(rows, [prediction(now + timedelta(hours=5))], now=now)
    assert cards == []


def test_market_sections_accept_projection_cards_without_turning_them_into_bets():
    card = {"event_id": "x", "market": "aces", "price_status": "projection_only", "projection": 7.2}
    sections = select_market_sections([], ace_picks=[card])
    assert sections["ace_picks"] == [card]
    assert "aces_projection" in sections["market_selection"]["current_outputs"]
    assert "aces_odds" in sections["market_selection"]["pending_outputs"]


def test_ace_and_double_fault_targets_fill_independently_when_target_is_one():
    now = datetime(2026, 9, 7, 12, tzinfo=timezone.utc)
    rows = []
    for i in range(10):
        when = now - timedelta(days=20 + i * 8)
        rows.append(historical(f"ia{i}", when, "A", f"IX{i}", 9, 3, 1, 2))
        rows.append(historical(f"ib{i}", when, "B", f"IY{i}", 3, 8, 4, 2))

    cards, report = select_ace_picks(
        rows, [prediction(now + timedelta(hours=5))], now=now, target_count=1,
    )

    assert {card["market"] for card in cards} == {"aces", "double_faults"}
    assert report["target_count_per_market"] == 1
    assert set(report["adaptive_confidence_floor"]) == {"aces", "double_faults"}


def test_double_fault_confidence_is_predictive_and_capped_below_old_97_percent():
    now = datetime(2026, 9, 7, 12, tzinfo=timezone.utc)
    rows = []
    for i in range(30):
        when = now - timedelta(days=10 + i * 3)
        rows.append(historical(f"ca{i}", when, "A", f"CX{i}", 12, 2, 0, 1))
        rows.append(historical(f"cb{i}", when, "B", f"CY{i}", 2, 11, 12, 1))

    cards, report = select_ace_picks(rows, [prediction(now + timedelta(hours=5))], now=now)
    df = next(card for card in cards if card["market"] == "double_faults")

    assert df["projection_confidence"] <= .88
    assert df["projection_uncertainty"] > 1.0
    assert df["projection_model"] == "ace-count-projection-v4"
    assert report["settlement_enabled"] is True
    assert "empirical_calibration" in report
    assert report["uncertainty_model"] == "future_count_predictive_variance"


def test_local_aces_projection_bypasses_only_missing_bookmaker_market():
    now = datetime(2026, 11, 2, 9, tzinfo=timezone.utc)
    rows = []
    for i in range(10):
        when = now - timedelta(days=20 + i * 8)
        rows.append(historical(f"ca{i}", when, "A", f"CX{i}", 9, 3, 1, 2))
        rows.append(historical(f"cb{i}", when, "B", f"CY{i}", 3, 8, 4, 2))
    future = [prediction(now + timedelta(hours=5))]
    restricted, _ = select_ace_picks(
        rows, future, now=now, available_markets_by_event={},
    )
    assert restricted == []
    local, _ = select_ace_picks(
        rows, future, now=now, available_markets_by_event={},
        allow_local_aces_fallback=True,
    )
    assert {row["market"] for row in local} == {"aces"}
    assert local[0]["odds"] is None
    assert local[0]["price_status"] == "projection_only"


def test_aces_and_most_aces_require_two_known_top_1000_ranks():
    from tbt.services.ace_selection import select_ace_winner_picks
    now = datetime(2026, 9, 7, 12, tzinfo=timezone.utc)
    history = []
    for i in range(10):
        when = now - timedelta(days=20 + i * 8)
        history.append(historical(f"a{i}", when, "A", f"X{i}", 9, 3, 1, 2))
        history.append(historical(f"b{i}", when, "B", f"Y{i}", 3, 8, 4, 2))
    variants = {
        "top1000-boundary": (1000, 1000),
        "top1000-string": ("999", "1"),
        "rank1001": (1001, 120),
        "rank2001": (25, 2001),
        "unranked": (25, None),
        "missing": (25, None),
        "not-a-number": (25, "NaN"),
        "infinite": (25, float("inf")),
        "boolean": (25, True),
        "fractional": (25, 999.5),
        "zero": (25, 0),
    }
    future = []
    for key, (r1, r2) in variants.items():
        row = prediction(now + timedelta(hours=5))
        row["event_id"] = key
        row["player1"]["rank"] = r1
        if key == "missing":
            row["player2"].pop("rank")
        else:
            row["player2"]["rank"] = r2
        future.append(row)
    cards, _ = select_ace_picks(
        history, future, now=now, per_market_limit=30, total_limit=60,
        target_count=30,
    )
    good = {"top1000-boundary", "top1000-string"}
    assert {row["event_id"] for row in cards if row["market"] == "aces"} == good
    assert "rank2001" in {row["event_id"] for row in cards if row["market"] == "double_faults"}
    winners, _ = select_ace_winner_picks(history, future, now=now)
    assert {row["event_id"] for row in winners} == good


def test_aces_and_derived_most_aces_exclude_sub_250_tiers():
    from tbt.services.ace_selection import select_ace_winner_picks
    now = datetime(2026, 11, 22, 12, tzinfo=timezone.utc)
    history = []
    for i in range(10):
        when = now - timedelta(days=20 + i * 8)
        history.append(historical(f"a{i}", when, "A", f"X{i}", 9, 3, 1, 2))
        history.append(historical(f"b{i}", when, "B", f"Y{i}", 3, 8, 4, 2))
    future = [
        {**prediction(now + timedelta(hours=5)), "event_id":str(i), "tour":tour,
         **({"competition": "WTA 250"} if tour == "WTA" else {})}
        for i,tour in enumerate(["ATP","WTA","ITF","ATP Challenger","WTA 125","unknown",""],1)
    ]
    future.extend([
        {**prediction(now + timedelta(hours=5)), "event_id":"mislabelled-challenger",
         "tour":"ATP", "competition":"ATP Challenger"},
        {**prediction(now + timedelta(hours=5)), "event_id":"mislabelled-itf",
         "tour":"WTA", "competition":"ITF Women"},
    ])
    cards, _ = select_ace_picks(history, future, now=now,
                                 per_market_limit=20,total_limit=40)
    assert {row["tour"] for row in cards if row["market"]=="aces"} == {"ATP","WTA"}
    assert any(row["tour"]=="ITF" and row["market"]=="double_faults" for row in cards)
    more, _ = select_ace_winner_picks(history,future,now=now)
    assert {row["tour"] for row in more} == {"ATP","WTA"}
    blocked = {"mislabelled-itf", "mislabelled-challenger"}
    assert not any(row["event_id"] in blocked for row in cards if row["market"] == "aces")
    assert not any(row["event_id"] in blocked for row in more)


def test_atp_250_forward_only_cutoff_preserves_frozen_nov21_telegram_aces():
    from tbt.services.feed import ace_eligibility_reason

    row = prediction(datetime(2026, 11, 21, 14, tzinfo=timezone.utc))
    row.update(tour="ATP", tournament="ATP Challenger", competition="ATP Challenger")
    # Already reserved/sent before the rule change: must not disappear from
    # the confirmed November 21 website snapshot during deployment.
    for stamp in ("2026-11-21T14:00:00+00:00", "2026-11-22T04:59:59+00:00"):
        assert ace_eligibility_reason({**row, "scheduled_at": stamp}) == "eligible"
    # 22 Nov 06:00 Bratislava is the first new day restricted to ATP 250+.
    for stamp in ("2026-11-22T05:00:00+00:00", "2026-11-22T14:00:00+00:00"):
        assert ace_eligibility_reason({**row, "scheduled_at": stamp}) == "excluded_atp_below_250"
    assert ace_eligibility_reason({**row, "scheduled_at": None}) == "excluded_atp_below_250"
    assert ace_eligibility_reason({**row, "competition": "ATP 250",
                                   "tournament": "Main Draw",
                                   "scheduled_at": "2026-11-22T05:00:00+00:00"}) == "eligible"
    # Grandfathering never permits ITF/Futures, even on a frozen betting day.
    assert ace_eligibility_reason({**row, "competition": "ITF Men",
                                   "scheduled_at": "2026-11-21T14:00:00+00:00"}) == "excluded_itf_futures"

def test_wta_aces_grade_requires_verified_250_plus_and_rejects_generic_wta():
    from tbt.services.feed import ace_eligibility_reason, main_tour_aces
    base = prediction(datetime(2026, 11, 19, 14, tzinfo=timezone.utc))
    base["tour"] = "WTA"
    base["tournament"] = "Women's Open"
    assert ace_eligibility_reason(base) == "unverified_wta_level"
    for grade in ("WTA 250", "WTA 500", "WTA 1000", "WTA Finals", "Grand Slam"):
        row = {**base, "competition": grade}
        assert ace_eligibility_reason(row) == "eligible", grade
        assert main_tour_aces(row), grade
    for bad in ("WTA 125", "WTA Challenger", "WTA Junior"):
        row = {**base, "competition": bad}
        assert not main_tour_aces(row), bad
    assert ace_eligibility_reason({**base, "tour": "WTA 125"}) == "excluded_wta_below_250"
    assert ace_eligibility_reason({**base, "tour": "WTA", "competition": "WTA 125"}) == "excluded_wta_below_250"
    assert ace_eligibility_reason({**base, "tour": "WTA", "competition": "ITF Women"}) == "excluded_itf_futures"
    assert ace_eligibility_reason({**base, "tournament": "Wimbledon"}) == "eligible"
    assert ace_eligibility_reason({**base, "tournament": "Wimbledon Juniors"}) == "excluded_wta_below_250"
    assert ace_eligibility_reason({**base, "competition": "WTA 250",
                                   "player1": {**base["player1"], "rank": None}}) == "missing_player_rank"


def test_wta_grade_rollout_preserves_old_final_offer_and_activates_next_day():
    from tbt.services.feed import ace_eligibility_reason
    base = prediction(datetime(2026, 11, 19, 14, tzinfo=timezone.utc))
    base.update(tour="WTA", competition="WTA 125")
    before = {**base, "scheduled_at": "2026-11-18T04:59:59+00:00"}
    after = {**base, "scheduled_at": "2026-11-18T05:00:00+00:00"}
    assert ace_eligibility_reason(before) == "eligible"
    assert ace_eligibility_reason(after) == "excluded_wta_below_250"
    assert ace_eligibility_reason({**after, "competition": "WTA 500"}) == "eligible"
    assert ace_eligibility_reason({**after, "competition": ""}) == "unverified_wta_level"
    assert ace_eligibility_reason({**after, "scheduled_at": None}) == "excluded_wta_below_250"
