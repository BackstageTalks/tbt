"""Synthetic exact-scope discovery regression: no provider or CDB access."""
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from tbt.services.projection_odds import (
    _attach_ace, enrich_projection_odds, prefetch_projection_market_board,
)
from tbt.services.propline_live import discover_propline_fallback


NOW = datetime(2027, 1, 5, 5, tzinfo=timezone.utc)
START = (NOW + timedelta(hours=5)).isoformat()
CAP = NOW.isoformat()


def row():
    return {"event_id": "123", "market": "double_faults", "selection_id": "1",
            "player1": {"id": "1", "name": "First Player"},
            "player2": {"id": "2", "name": "Second Player"},
            "scheduled_at": START, "projection": 2.5,
            "projection_confidence": .75, "price_status": "projection_only"}


def total(stat="Double Faults", player="First Player", line=1.5):
    return [{"marketName": f"{player} Total {stat}", "choiceName": side,
             "line": line, "decimalOdds": price}
            for side, price in (("Over", 1.7), ("Under", 2.0))]


class NeverProvider:
    def event_odds(self, *args, **kwargs):
        raise AssertionError("cache-only discovery must not call a real provider")


class Secondary:
    max_calls = 10
    min_remaining = 150
    remaining = 900

    def __init__(self):
        self.calls = 0

    def get(self, path, params=None):
        self.calls += 1
        if path.endswith("/events"):
            return [{"id": "456", "home_team": "First Player",
                     "away_team": "Second Player", "commence_time": START}]
        if path.endswith("/markets"):
            return [{"key": "player_double_faults"}]
        if path.endswith("/odds"):
            assert params["markets"] == "player_double_faults"
            return {"bookmakers": [{"key": "TestBook", "markets": [
                {"key": "player_double_faults", "outcomes": [
                    {"name": "Over", "description": "First Player",
                     "point": 1.5, "price": 1.7},
                    {"name": "Under", "description": "First Player",
                     "point": 1.5, "price": 2.0}]}]}]}
        raise AssertionError(path)


def prefetch(payload, provider_id=1):
    return prefetch_projection_market_board(
        NeverProvider(), [row()], now=NOW, max_events=1, provider_id=provider_id,
        initial_payloads={"123": payload})


def test_df_discovery_no_false_complete_for_cross_scope_pairs():
    for key, left, right in (
        ("bookmaker", "A", "B"),
        ("captured_at", "2027-01-05T04:00:00Z", "2027-01-05T04:01:00Z"),
        ("marketId", "m1", "m2"),
        ("source_id", "s1", "s2"),
    ):
        mixed = total()
        mixed[0][key], mixed[1][key] = left, right
        payload = {"rows": mixed}
        assert not _attach_ace(row(), payload, CAP, 1)[1]
        _, covered, report = prefetch(payload)
        assert "double_faults" not in covered.get("123", set()), key
        assert report["complete_markets_by_type"]["double_faults"] == 0
        # The same two outcomes with the same exact scope are still covered.
        mixed[1][key] = left
        assert _attach_ace(row(), payload, CAP, 1)[1]
        _, covered, report = prefetch(payload)
        assert "double_faults" in covered["123"], key
        assert report["complete_markets_by_type"]["double_faults"] == 1


def test_df_discovery_rejects_split_nested_markets_and_most_df():
    choices = total()
    payload = [{"marketName": "First Player Total Double Faults", "bookmaker": "A",
                "choices": [choice]} for choice in choices]
    _, covered, _ = prefetch(payload)
    assert "double_faults" not in covered.get("123", set())
    majority = [{"marketName": "Most Double Faults", "choiceName": name,
                 "decimalOdds": 1.8, "bookmaker": book}
                for name, book in (("First Player", "A"), ("Second Player", "B"))]
    _, covered, _ = prefetch({"rows": majority})
    assert "double_faults" not in covered.get("123", set())


def test_false_complete_must_not_suppress_existing_bounded_fallback():
    mixed = total()
    mixed[0]["bookmaker"], mixed[1]["bookmaker"] = "A", "B"
    payloads, board, _ = prefetch({"rows": mixed})
    # Other target categories are already complete, so only DF can trigger the
    # already-budgeted fallback. Never expand its configured event/call cap.
    existing = {"123": set(board.get("123", set())) |
                {"match_winner", "aces", "sets", "games"}}
    client = Secondary()
    with patch.dict("os.environ", {"BLINQ_ODDS_MARKET_GUARD_SHADOW": "false"}):
        fallback, report = discover_propline_fallback(
            client, [row()], existing, now=NOW, max_events=1)
    assert client.calls == 3
    assert report["priced_by_market"]["double_faults"] == 1
    result, _, attachment = enrich_projection_odds(
        NeverProvider(), [row()], [], max_events=0, prefetched_payloads=payloads,
        alternate_market_payloads=fallback)
    assert attachment["priced_cards"]["double_faults"] == 1
    assert result[0]["odds_source"] == "propline"
    assert result[0]["odds_bookmaker"] == "TestBook"
    assert result[0]["odds"] == 1.7 and result[0]["market_line"] == 1.5


def test_valid_primary_df_and_ace_discovery_preserved():
    for key in ("bookmaker", "captured_at", "marketId", "source_id"):
        choices = total()
        for choice in choices:
            choice[key] = "2027-01-05T04:00:00Z" if key == "captured_at" else "same"
        payloads, board, report = prefetch({"rows": choices})
        assert "double_faults" in board["123"]
        assert report["complete_markets_by_type"]["double_faults"] == 1
        existing = {"123": set(board["123"]) | {"match_winner", "aces", "sets", "games"}}
        client = Secondary()
        with patch.dict("os.environ", {"BLINQ_ODDS_MARKET_GUARD_SHADOW": "false"}):
            fallback, report = discover_propline_fallback(
                client, [row()], existing, now=NOW, max_events=1)
        assert not fallback.get("123") and client.calls == 1
        attached, _, reports = enrich_projection_odds(
            NeverProvider(), [row()], [], max_events=0, prefetched_payloads=payloads)
        assert reports["priced_cards"]["double_faults"] == 1
        assert attached[0]["odds_source"] == "rapidapi"
    _, board, report = prefetch({"rows": total(stat="Aces")})
    assert "aces" in board["123"] and report["complete_markets_by_type"]["aces"] == 1
