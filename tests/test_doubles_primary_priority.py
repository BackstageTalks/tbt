from datetime import datetime, timedelta, timezone
from pathlib import Path
from textwrap import dedent
from types import SimpleNamespace

import pipeline
import pytest

from tbt.services.market_selection import enrich_current_betting_day_odds
from tbt.services.propline_live import discover_propline_fallback


NOW = datetime(2027, 1, 5, 5, tzinfo=timezone.utc)
START = NOW + timedelta(hours=5)
FIRST = "Jamie Murray / Bruno Soares"
SECOND = "Rajeev Ram / Joe Salisbury"
EVENT = {"id": "456", "home_team": FIRST, "away_team": SECOND,
         "commence_time": START.isoformat()}


def pred():
    return {"event_id": "123", "prediction_family": "doubles", "scheduled_at": START.isoformat(),
            "tour": "atp", "tournament": "Test Doubles", "winner_id": "1",
            "confidence": .81, "data_depth": .9,
            "player1": {"id": "1", "name": FIRST, "probability": .81},
            "player2": {"id": "2", "name": SECOND, "probability": .19},
            "quality": {"player1": {"surface_matches": 9}, "player2": {"surface_matches": 9}}}


class Primary:
    def __init__(self, hit):
        self.hit = hit
        self.calls = 0

    def event_odds(self, event_id, provider_id=1):
        assert (event_id, provider_id) == ("123", 1)
        self.calls += 1
        return {"markets": [{"name": "Match Winner", "choices": [
            {"choiceName": FIRST, "decimalOdds": 1.80},
            {"choiceName": SECOND, "decimalOdds": 2.10}]}]} if self.hit else {}


class Secondary:
    max_calls = 10
    min_remaining = 150
    remaining = 900

    def __init__(self):
        self.calls = 0

    def get(self, path, params=None):
        self.calls += 1
        if path.endswith("/events"):
            return [EVENT]
        if path.endswith("/markets"):
            return [{"key": "h2h"}]
        if path.endswith("/odds"):
            assert params["markets"] == "h2h"
            return {"bookmakers": [{"key": "test-book", "markets": [{"key": "h2h", "outcomes": [
                {"name": FIRST, "price": -120}, {"name": SECOND, "price": 110}]}]}]}
        raise AssertionError(path)


def _assert_source_and_run_cover_map(source, rows):
    # Reuse the exact caller loop, not an independently invented fallback map.
    singles = source.index("predictions, odds_report = enrich_current_betting_day_odds(")
    primary = source.index("doubles_predictions, doubles_odds_report = enrich_current_betting_day_odds(")
    secondary = source.index("prop_market_payloads, prop_report = discover_propline_fallback(")
    assert singles < primary < secondary
    a = source.index("                for row in predictions + doubles_predictions:")
    b = source.index("                prop_client = PropLineClient(", a)
    namespace = {"predictions": [], "doubles_predictions": rows,
                 "propline_existing": {}, "primary_match_winner": 0}
    exec(dedent(source[a:b]), namespace)
    return namespace["propline_existing"]


@pytest.mark.parametrize(("hit", "shadow", "secondary_calls"), [
    (True, False, 1), (False, False, 3), (True, True, 3),
])
def test_doubles_primary_avoids_redundant_secondary_but_fallback_and_shadow_remain(hit, shadow, secondary_calls, monkeypatch):
    monkeypatch.setenv("BLINQ_ODDS_MARKET_GUARD_SHADOW", "true" if shadow else "false")
    monkeypatch.setenv("BLINQ_PROPLINE_WINNER_FALLBACK", "true")
    provider = Primary(hit)
    rows, audit = enrich_current_betting_day_odds(
        provider, [pred()], now=NOW, max_events=-1, provider_id=1,
        candidate_min_probability=.55, candidate_min_data_depth=.35, candidate_min_surface_matches=2,
    )
    assert provider.calls == 1
    assert audit["odds_available"] == int(hit)
    source = Path(pipeline.__file__).read_text(encoding="utf-8")
    existing = _assert_source_and_run_cover_map(source, rows)
    assert ("match_winner" in existing["123"]) is hit
    client = Secondary()
    quotes, audit = discover_propline_fallback(client, rows, existing, now=NOW, max_events=-1)
    assert client.calls == secondary_calls
    assert audit["events_queried"] == int(not hit or shadow)
    after, count = pipeline.attach_propline_doubles(rows, quotes, "2027-01-05")
    assert count == int(not hit)
    assert after[0]["betting"]["provider_id"] == (1 if hit else 2)
