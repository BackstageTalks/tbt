import pytest
from datetime import datetime, timedelta, timezone

from tbt.schemas import MatchRecord
from tbt.services.market_selection import select_market_sections
from tbt.services.sg_selection import select_sg_picks


import tbt.services.sg_selection as sg
@pytest.fixture(autouse=True)
def _identity_matchup(monkeypatch, request):
    # Selection/publication tests use synthetic extremes; the fitted matchup
    # calibration is covered separately by test_matchup_adjust_*.
    if "matchup" not in request.node.name:
        monkeypatch.setattr(sg, "GAMES_MISMATCH", (0.0, 1.0, 0.0, 0.0, 0.0))
        monkeypatch.setattr(sg, "LONG_MISMATCH", (0.0, 1.0, 0.0, 0.0, 0.0))


def test_matchup_adjust_shortens_lopsided_bo3():
    even = sg._matchup_adjust(22.0, 22.0, 0.02, tour="wta", best_of=3, coef=sg.GAMES_MISMATCH)
    heavy = sg._matchup_adjust(22.0, 22.0, 0.45, tour="wta", best_of=3, coef=sg.GAMES_MISMATCH)
    assert even > 22.5 and heavy < 20.0
    assert sg._matchup_adjust(22.0, 22.0, 0.45, tour="wta", best_of=5, coef=sg.GAMES_MISMATCH) == 22.0
    assert sg._matchup_adjust(22.0, 22.0, None, tour="wta", best_of=3, coef=sg.GAMES_MISMATCH) == 22.0
    long_even = sg._matchup_adjust(.30, .30, .05, tour="atp", best_of=3, coef=sg.LONG_MISMATCH)
    long_heavy = sg._matchup_adjust(.30, .30, .45, tour="atp", best_of=3, coef=sg.LONG_MISMATCH)
    assert long_even > .35 and long_heavy < .15



def historical(match_id, when, p1, p2, total_sets, total_games, *, surface="hard", best_of=3):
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
        best_of=best_of,
        tournament="History",
        stats={
            "total_sets": total_sets,
            "total_games": total_games,
            "p1_sets_won": 2 if best_of != 5 else 3,
            "p2_sets_won": max(0, total_sets - (2 if best_of != 5 else 3)),
        },
    )


def prediction(when, *, best_of=3):
    return {
        "id": "future", "event_id": "999", "scheduled_at": when.isoformat(),
        "tour": "ATP", "tournament": "Future Open", "surface": "hard",
        "best_of": best_of,
        "player1": {"id": "A", "name": "Alpha", "probability": .52},
        "player2": {"id": "B", "name": "Beta", "probability": .48},
        "winner_id": "A", "confidence": .52, "data_depth": .8,
    }


def test_sg_projection_publishes_sets_and_games_when_history_signal_is_deep():
    now = datetime(2026, 9, 7, 12, tzinfo=timezone.utc)
    rows = []
    # A/B are long-match / high-games players, while the tour baseline is kept
    # lower by a broad background sample.
    for i in range(12):
        when = now - timedelta(days=20 + i * 8)
        rows.append(historical(f"a{i}", when, "A", f"X{i}", 3, 31))
        rows.append(historical(f"b{i}", when, "B", f"Y{i}", 3, 30))
    for i in range(60):
        when = now - timedelta(days=30 + i * 3)
        rows.append(historical(f"base{i}", when, f"C{i}", f"D{i}", 2, 20))

    cards, report = select_sg_picks(rows, [prediction(now + timedelta(hours=5))], now=now)
    assert {card["market"] for card in cards} == {"sets", "games"}
    sets = next(card for card in cards if card["market"] == "sets")
    games = next(card for card in cards if card["market"] == "games")
    assert sets["pick"] == "Over 2.5 Sets"
    assert sets["projection_unit"] == "sets"
    assert 2.0 <= sets["projection"] <= 3.0
    assert sets["reference_projection"] == 2.5
    assert sets["projection"] > sets["reference_projection"]
    assert sets["projection_confidence"] >= .60
    assert games["pick"] == "High Total Games"
    assert games["projection_unit"] == "games"
    assert games["projection"] > games["reference_projection"]
    assert sets["projection_scope"] == "match_total"
    assert sets["projection_metric"] == "sets"
    assert games["projection_scope"] == "match_total"
    assert games["projection_metric"] == "games"
    assert games["projection_uncertainty"] >= 3.5
    assert games["projection_confidence"] <= .90
    assert report["projection_only"] is True
    assert report["settlement_enabled"] is True


def test_same_utc_day_score_is_excluded():
    now = datetime(2026, 9, 7, 12, tzinfo=timezone.utc)
    rows = []
    for i in range(8):
        when = now - timedelta(days=10 + i * 8)
        rows.append(historical(f"a{i}", when, "A", f"X{i}", 3, 30))
        rows.append(historical(f"b{i}", when, "B", f"Y{i}", 3, 30))
    for i in range(40):
        rows.append(historical(f"base{i}", now - timedelta(days=20 + i * 4), f"C{i}", f"D{i}", 2, 20))
    # Same-day short matches must not leak into the later upcoming projection.
    rows.append(historical("same-a", now.replace(hour=1), "A", "Z1", 2, 12))
    rows.append(historical("same-b", now.replace(hour=2), "B", "Z2", 2, 12))
    cards, report = select_sg_picks(rows, [prediction(now + timedelta(hours=5))], now=now)
    assert any(card["market"] == "sets" and card["pick"] == "Over 2.5 Sets" for card in cards)
    assert report["cutoff_utc"] == "2026-09-07T00:00:00+00:00"


def test_missing_best_of_is_inferred_for_supported_atp_fixture():
    now = datetime(2026, 9, 7, 12, tzinfo=timezone.utc)
    rows = []
    for i in range(12):
        when = now - timedelta(days=20 + i * 8)
        rows.append(historical(f"a{i}", when, "A", f"X{i}", 3, 31, best_of=None))
        rows.append(historical(f"b{i}", when, "B", f"Y{i}", 3, 30, best_of=None))
    for i in range(60):
        when = now - timedelta(days=30 + i * 3)
        rows.append(historical(f"base{i}", when, f"C{i}", f"D{i}", 2, 20, best_of=None))

    row = prediction(now + timedelta(hours=5), best_of=3)
    row.pop("best_of")
    cards, report = select_sg_picks(rows, [row], now=now)

    assert {card["market"] for card in cards} == {"sets", "games"}
    assert all(card["best_of"] == 3 for card in cards)
    assert all(card["best_of_source"] == "inferred_atp_standard" for card in cards)
    assert report["missing_best_of"] == 0
    assert report["upcoming_best_of_inferred"] == 1
    assert report["history_best_of_inferred"] == 0
    assert report["history_format_facts"]["exact_from_finished_score"] == len(rows)
    assert report["history_matches_with_structured_score"] == len(rows)


def test_unknown_tour_without_best_of_remains_fail_closed():
    now = datetime(2026, 9, 7, 12, tzinfo=timezone.utc)
    row = prediction(now + timedelta(hours=5), best_of=3)
    row.pop("best_of")
    row["tour"] = "unknown"
    cards, report = select_sg_picks([], [row], now=now)
    assert cards == []
    assert report["missing_best_of"] == 1


def test_market_sections_accept_sg_projection_cards_without_turning_them_into_bets():
    card = {"event_id": "x", "market": "games", "price_status": "projection_only", "projection": 24.1}
    sections = select_market_sections([], sg_picks=[card])
    assert sections["sg_picks"] == [card]
    assert "games_projection" in sections["market_selection"]["current_outputs"]
    assert "games_projection" in sections["market_selection"]["projection_only_outputs"]
    assert sections["market_selection"]["odds_backed_outputs"] == ["match_winner"]
    assert "games_odds" in sections["market_selection"]["pending_outputs"]


def test_historical_provider_format_conflict_is_rejected_fail_closed():
    now = datetime(2026, 9, 7, 12, tzinfo=timezone.utc)
    match = historical("conflict", now - timedelta(days=10), "A", "B", 3, 31, best_of=3)
    match.provider_payload = {
        "_tbt_match_format": {
            "schema": 2,
            "status": "verified",
            "best_of": 5,
            "source": "provider_detail",
        }
    }
    cards, report = select_sg_picks([match], [prediction(now + timedelta(hours=5))], now=now)
    assert cards == []
    assert report["history_matches_with_structured_score"] == 0
    assert report["history_format_facts"]["provider_score_conflicts_rejected"] == 1


def test_sets_and_games_fill_independently_when_target_is_one():
    now = datetime(2026, 9, 7, 12, tzinfo=timezone.utc)
    rows = []
    for i in range(12):
        when = now - timedelta(days=20 + i * 8)
        rows.append(historical(f"ia{i}", when, "A", f"IX{i}", 3, 31))
        rows.append(historical(f"ib{i}", when, "B", f"IY{i}", 3, 30))
    for i in range(60):
        when = now - timedelta(days=30 + i * 3)
        rows.append(historical(f"ibase{i}", when, f"IC{i}", f"ID{i}", 2, 20))

    cards, report = select_sg_picks(
        rows, [prediction(now + timedelta(hours=5))], now=now, target_count=1,
    )

    assert {card["market"] for card in cards} == {"sets", "games"}
    assert report["target_count_per_market"] == 1
    assert set(report["adaptive_confidence_floor"]) == {"sets", "games"}


def test_games_suspension_is_owner_gated_and_off_by_default(monkeypatch):
    now = datetime(2026, 9, 7, 12, tzinfo=timezone.utc)
    rows = []
    for i in range(12):
        when = now - timedelta(days=20 + i * 8)
        rows.append(historical(f"a{i}", when, "A", f"X{i}", 3, 31))
        rows.append(historical(f"b{i}", when, "B", f"Y{i}", 3, 30))
    for i in range(60):
        when = now - timedelta(days=30 + i * 3)
        rows.append(historical(f"base{i}", when, f"C{i}", f"D{i}", 2, 20))
    pred = [prediction(now + timedelta(hours=5))]
    monkeypatch.delenv("TBT_GAMES_SUSPENDED", raising=False)
    cards, _ = select_sg_picks(rows, pred, now=now)
    assert {c["market"] for c in cards} == {"sets", "games"}
    monkeypatch.setenv("TBT_GAMES_SUSPENDED", "true")
    cards, report = select_sg_picks(rows, pred, now=now)
    assert {c["market"] for c in cards} == {"sets"}
    assert report["games_suspended"] is True


def test_sets_suspension_is_owner_gated(monkeypatch):
    now = datetime(2026, 9, 7, 12, tzinfo=timezone.utc)
    rows = []
    for i in range(12):
        when = now - timedelta(days=20 + i * 8)
        rows.append(historical(f"a{i}", when, "A", f"X{i}", 3, 31))
        rows.append(historical(f"b{i}", when, "B", f"Y{i}", 3, 30))
    for i in range(60):
        when = now - timedelta(days=30 + i * 3)
        rows.append(historical(f"base{i}", when, f"C{i}", f"D{i}", 2, 20))
    pred = [prediction(now + timedelta(hours=5))]
    monkeypatch.delenv("TBT_GAMES_SUSPENDED", raising=False)
    first, second = [], []
    monkeypatch.setenv("TBT_SETS_SUSPENDED", "false")
    select_sg_picks(rows, pred, now=now, tier_pool=first)
    monkeypatch.setenv("TBT_SETS_SUSPENDED", "true")
    cards, report = select_sg_picks(rows, pred, now=now, tier_pool=second)
    assert first == second and {r["market"] for r in first} == {"sets", "games"}
    assert {c["market"] for c in cards} == {"games"}
    assert report["sets_suspended"] is True
    # Suspended SETS stay out of the published cards but remain available,
    # flagged shadow-only and with their own confidence floor, for shadow.
    shadow = report["shadow_only_candidates"]
    assert shadow and {c["market"] for c in shadow} == {"sets"}
    assert all(c["shadow_only"] is True and "projection_score" not in c for c in shadow)
    assert report["adaptive_confidence_floor"]["sets"] is not None
    assert report["shadow_only_selected"]["sets"] == len(shadow)
    assert report["shadow_confidence_floor"] == {"sets": 0.60}


def test_matchup_sets_card_keeps_under_consistent():
    tot = {"estimate": 2.6, "samples": 24, "surface_samples": 8}
    lng = {"estimate": 0.60, "samples": 24, "surface_samples": 8}
    card = sg._sets_card(prediction(datetime(2026, 9, 7, tzinfo=timezone.utc)), tot, tot, lng, lng,
                         best_of=3, baseline_sets=2.3, baseline_long=0.30, mismatch=0.45, tour="atp")
    assert card is not None and card["pick"] == "Under 2.5 Sets" and card["projection"] < 2.5


def test_sg_preselection_funnel_tracks_first_failure_without_changing_cards(monkeypatch):
    now = datetime(2026, 12, 26, 7, tzinfo=timezone.utc)
    when = now + timedelta(hours=5)
    history = []
    for i in range(12):
        before = now - timedelta(days=20 + i * 8)
        history.extend([historical(f"a{i}", before, "A", f"X{i}", 3, 31),
                        historical(f"b{i}", before, "B", f"Y{i}", 3, 30)])
    for i in range(60):
        history.append(historical(f"base{i}", now - timedelta(days=30 + i * 3),
                                  f"C{i}", f"D{i}", 2, 20))

    def event(event_id, **kwargs):
        return {**prediction(when), "event_id": event_id, **kwargs}

    original_sets_card = sg._sets_card
    original_games_card = sg._games_card
    # Exercise the selector's existing card-rejection boundary without
    # imposing any synthetic probability/line policy on production.
    monkeypatch.setattr(sg, "_sets_card", lambda row, *a, **k:
                        None if row["event_id"] == "rejected" else original_sets_card(row, *a, **k))
    monkeypatch.setattr(sg, "_games_card", lambda row, *a, **k:
                        None if row["event_id"] == "rejected" else original_games_card(row, *a, **k))
    rows = [
        event("itf", competition="ITF M25"),
        event("identity", player1={"name": "missing"}),
        event("format", tour="unknown", tournament="unknown"),
        event("baseline", tour="WTA", tournament="WTA Future Open"),
        event("board"),
        event("history", player2={"id": "unseen", "name": "missing"}),
        event("rejected"),
        event("line"),
        event("candidate"),
    ]
    board = {key: {"sets", "games"} for key in ("history", "rejected", "line", "candidate")}
    lines = {key: {"sets": [2.5], "games": [22.5]} for key in board}
    lines["line"] = {"sets": [3.5], "games": []}
    monkeypatch.setenv("TBT_SETS_SUSPENDED", "sk")
    monkeypatch.setenv("TBT_GAMES_SUSPENDED", "true")
    cards, report = select_sg_picks(history, rows, now=now,
                                   available_markets_by_event=board, bookmaker_lines_by_event=lines)
    counts = sg.public_sg_preselection_funnel(report)
    assert counts["input"] == dict(input_rows=9, itf_excluded=1,
                                   missing_player_identity=1, missing_best_of=1,
                                   missing_baseline=1, eligible=5)
    expected = dict(not_on_discovered_board=1, insufficient_history=1,
                    projection_rejected=1, no_compatible_line=1, candidate_before_limit=1)
    assert counts["markets"] == {"sets": expected, "games": expected}
    assert counts["board"] == {"market_board_supplied": True, "line_board_supplied": True}
    assert counts["mode"] == {"sets": "slovak_only", "games": "paused"}
    assert report["candidate_cards"] == {"sets": 1, "games": 1}
    assert not cards and {c["market"] for c in report["shadow_only_candidates"]} == {"sets", "games"}
    assert all(c["event_id"] == "candidate" for c in report["shadow_only_candidates"])


def test_sg_empty_or_unsupplied_board_must_not_hide_the_reason(monkeypatch):
    now = datetime(2026, 12, 26, 7, tzinfo=timezone.utc)
    row = prediction(now + timedelta(hours=2))
    base = historical("only", now - timedelta(days=20), "A", "B", 2, 19)
    for key in ("TBT_SETS_SUSPENDED", "TBT_GAMES_SUSPENDED"):
        monkeypatch.setenv(key, "false")
    _, absent = select_sg_picks([base], [row], now=now, available_markets_by_event={},
                                bookmaker_lines_by_event={})
    _, missing = select_sg_picks([base], [row], now=now)
    for m in ("sets", "games"):
        assert absent["preselection_funnel"]["markets"][m]["not_on_discovered_board"] == 1
        assert missing["preselection_funnel"]["markets"][m]["not_on_discovered_board"] == 0
        assert missing["preselection_funnel"]["markets"][m]["insufficient_history"] == 1
    assert missing["preselection_funnel"]["board"] == {
        "market_board_supplied": False, "line_board_supplied": False}
    _, empty = select_sg_picks([], [], now=now)
    assert all(v == 0 for v in empty["preselection_funnel"]["input"].values())
    assert all(v == 0 for counts in empty["preselection_funnel"]["markets"].values() for v in counts.values())
