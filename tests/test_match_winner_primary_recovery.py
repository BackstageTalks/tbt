from datetime import datetime, timezone
from copy import deepcopy
from tbt.services.market_selection import enrich_current_betting_day_odds, extract_match_winner_odds
from tbt.services.propline_live import discover_propline_fallback

NOW = datetime(2026, 9, 7, 8, tzinfo=timezone.utc)


def row():
    return {"event_id": "123", "scheduled_at": "2026-09-07T12:00:00+00:00",
            "tour": "ATP", "competition": "ATP", "tournament": "Test", "surface": "hard",
            "player1": {"id": "a", "name": "Alpha", "probability": .8},
            "player2": {"id": "b", "name": "Beta", "probability": .2},
            "winner_id": "a", "confidence": .8, "data_depth": 1.,
            "quality": {"player1": {"matches": 50, "surface_matches": 12},
                        "player2": {"matches": 50, "surface_matches": 12}, "surface_known": True}}


class Provider:
    def __init__(self): self.calls = 0
    def event_odds(self, event_id, provider_id=1):
        self.calls += 1
        return {"markets": [{"marketName": "Full time", "choices": [
            {"choiceName": "Alpha", "fractionalValue": "4/5"},
            {"choiceName": "Beta", "fractionalValue": "3/2"}]}]}


def test_failed_prefetch_is_retried_once_and_primary_remains_authoritative():
    provider = Provider()
    cache = {"123": None}
    rows, report = enrich_current_betting_day_odds(provider, [row()], now=NOW, prefetched_payloads=cache)
    assert provider.calls == report["failed_prefetch_retried"] == 1
    assert report["odds_available"] == 1
    assert rows[0]["betting"]["provider_id"] == 1
    assert rows[0]["betting"]["odds"] == 1.8
    before = deepcopy(rows)
    class Prop:
        max_calls = 10
        min_remaining = 150
        remaining = 900
        calls = 0
        def get(self, path, params=None):
            self.calls += 1
            if path.endswith("/events"):
                return [{"id": "99", "home_team": "Beta", "away_team": "Alpha", "commence_time": row()["scheduled_at"]}]
            if path.endswith("/markets"):
                return [{"key": "h2h"}]
            raise AssertionError("no H2H call when primary already supplied price")
    fallback, audit = discover_propline_fallback(Prop(), rows, {"123": {"match_winner"}}, now=NOW)
    assert not fallback and audit["priced_by_market"]["match_winner"] == 0
    assert rows == before


def test_valid_empty_prefetch_does_not_repeat_paid_request():
    provider = Provider()
    rows, report = enrich_current_betting_day_odds(provider, [row()], now=NOW, prefetched_payloads={"123": {}})
    assert provider.calls == 0
    assert report["odds_unavailable"] == 1
    assert report["cache_hits"] == 1


def test_primary_provider_price_timestamp_is_not_invented():
    market = extract_match_winner_odds(Provider().event_odds("123"), "Alpha", "Beta")
    assert market["odds_price_at"] is None
    assert market["odds_bookmaker"] is None
