"""One board a day prices the matches; anything doubtful is still asked one by one."""
from datetime import datetime, timedelta, timezone

from tbt.errors import ProviderError
from tbt.providers.budget import RequestBudgetExceeded
from tbt.services.bulk_winner_odds import full_market_payloads, prefetch
from tbt.services.market_selection import enrich_current_betting_day_odds, extract_match_winner_odds

NOW = datetime(2026, 12, 15, 5, tzinfo=timezone.utc)


def winner(a="2/3", b="6/5"):
    return dict(marketId=1, marketName="Full time", isLive=False, suspended=False,
                choices=[dict(name="1", fractionalValue=a), dict(name="2", fractionalValue=b)])


class Provider:
    def __init__(self, boards):
        self.boards, self.days, self.single = boards, [], []
        self.request_count = 0

    def events_with_odds_for_status_day(self, day):
        self.request_count += 1
        self.days.append(day.isoformat())
        board = self.boards.get(day.isoformat(), {})
        if isinstance(board, Exception):
            raise board
        return board

    def event_odds(self, event, provider_id=1):
        self.request_count += 1
        self.single.append(event)
        return {"eventId": event, "markets": [winner()]}


def row(event, hours):
    return dict(event_id=event, scheduled_at=(NOW + timedelta(hours=hours)).isoformat(), confidence=.8, data_depth=.9, winner_id="1",
                player1=dict(id="1", name="A One", surface_matches=50), player2=dict(id="2", name="B Two", surface_matches=50))


def run(boards, rows):
    provider, payloads, captured = Provider(boards), {}, {}
    return provider, payloads, captured, prefetch(provider, rows, now=NOW, payloads=payloads, captured=captured, clock=lambda: NOW)


def test_one_call_a_date_and_the_same_price_as_a_single_request():
    rows = [row("11", 5), row("12", 6), row("13", 7), row("14", 30), row("15", -1), row("16", 60)]
    provider, payloads, captured, report = run(
        {"2026-12-15": {"odds": {"11": winner(), "12": dict(winner(), marketId=11), "99": winner()}},
         "2026-12-16": {"odds": {"14": winner("1/2", "2/1")}}}, rows)
    assert provider.days == ["2026-12-15", "2026-12-16"]
    assert report == dict(matches=4, boards=2, boards_failed=0, priced=2, unpriced=2, left_to_single_calls=0)
    single = provider.event_odds("11")
    assert extract_match_winner_odds(payloads["11"], "A One", "B Two") == extract_match_winner_odds(single, "A One", "B Two")
    assert extract_match_winner_odds(payloads["12"], "A One", "B Two") is None
    assert set(captured) == {"11", "12", "13", "14"} and "15" not in payloads and "16" not in payloads


def test_enrichment_uses_the_board_without_a_request():
    rows = [row("11", 5), row("12", 6)]
    provider, payloads, captured, _ = run({"2026-12-15": {"odds": {"11": winner()}}}, rows)
    before = provider.request_count
    out, report = enrich_current_betting_day_odds(provider, rows, now=NOW, candidate_min_probability=0, candidate_min_data_depth=0,
                                                  candidate_min_surface_matches=0, prefetched_payloads=payloads, prefetched_at=captured)
    assert provider.request_count == before and not provider.single
    assert report["odds_requested"] == report["cache_hits"] == 2 and report["odds_available"] == 1
    assert out[0]["betting"]["odds"] and out[0]["betting"]["provider_id"] == 1 and not out[1].get("betting")


def test_doubtful_board_leaves_single_requests():
    for board in (ProviderError("HTTP 500"), {}, {"odds": {}}, {"odds": {"99": winner()}}, None,
                  {"odds": {"11": winner()}, "suspended": True}, {"odds": {"11": winner()}, "isLive": True}, RequestBudgetExceeded("stop")):
        _, payloads, _, report = run({"2026-12-15": board}, [row("11", 5)])
        assert not payloads and report["left_to_single_calls"] == 1, board
    # Close to midnight a match can stand on either date, so one missing board proves nothing.
    late = row("11", 18.5)
    _, payloads, _, report = run({"2026-12-15": {"odds": {"12": winner()}}, "2026-12-16": ProviderError("x")}, [late, row("12", 5)])
    assert set(payloads) == {"12"} and report["left_to_single_calls"] == 1


def test_main_tours_keep_the_request_for_their_other_markets():
    rows = [dict(row("11", 5), tour="ATP", tournament="Brisbane", tournament_level="ATP"),
            dict(row("12", 5), tour="ATP", tournament="M25 Monastir", tournament_level="ITF Men"), row("13", 5)]
    payloads = {"11": {"a": 1}, "12": {"b": 1}, "13": {"c": 1}}
    assert set(full_market_payloads(rows, payloads, {"11", "12"})) == {"12", "13"}
    assert full_market_payloads(rows, payloads, set()) == payloads


def test_known_payloads_are_not_replaced():
    provider = Provider({})
    assert prefetch(provider, [row("11", 5)], now=NOW, payloads={"11": {"x": 1}}, captured={}, clock=lambda: NOW)["matches"] == 0
    assert not provider.days
