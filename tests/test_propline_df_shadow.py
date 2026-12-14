import json
from propline_evening_odds import double_fault_milestones, accepted_source_urls, SOURCE_URL


def test_df_milestones_parsed_from_real_snapshot_shape():
    event = {"id": "1", "home_team": "Amit Vales", "away_team": "Tom Trotter"}
    book = {"key": "napoleon", "markets": [{"key": "player_double_faults", "id": "m1",
            "last_update": "2026-12-14T04:00:00Z", "outcomes": [
                {"name": "2+ Double Faults", "description": "Amit Vales", "price": -150},
                {"name": "3+ Double Faults", "description": "Amit Vales", "price": 140},
                {"name": "2+ Double Faults", "description": "Somebody Else", "price": 100}]}]}
    groups = double_fault_milestones(event, book)
    assert len(groups) == 1 and groups[0]["kind"] == "player_double_faults_milestone"
    assert [(q["threshold"], round(q["odds"], 2)) for q in groups[0]["verified_single_prices"]] == [(2, 1.67), (3, 2.4)]


def test_legacy_archive_urls_still_accepted():
    urls = accepted_source_urls("42")
    assert SOURCE_URL in urls
    assert "https://api.prop-line.com/v1/sports/tennis/odds?markets=player_aces%2Ctotal_aces" in urls


def test_df_only_event_reaches_shadow_input():
    from copy import deepcopy
    from test_propline_evening_odds import example, collect, DAY, NOW
    bulk = example()
    ev = bulk["events"][0] if isinstance(bulk, dict) else bulk[0]
    for book in ev["bookmakers"]:
        book["markets"] = [{"key": "player_double_faults", "id": "df1", "outcomes": [
            {"name": "2+ Double Faults", "description": ev["home_team"], "price": -120}]}]
    result = collect(DAY, now=NOW, get=lambda: (bulk, 450))
    events = result["observed_prematch_priced_events"]
    assert events and events[0]["double_faults_markets"] and not events[0]["aces_markets"]
