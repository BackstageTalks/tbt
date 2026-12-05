from datetime import timedelta
from unittest.mock import Mock
from copy import deepcopy

from morning_prices import refresh_stale_primary, reserved_for_winners, source_summary
from test_match_winner_primary_recovery import NOW, Provider, row
from tbt.errors import ProviderError


def test_stale_primary_is_refreshed_or_withheld_without_changing_history():
    r = row()
    r["betting"] = {"provider_id": 1, "market": "match_winner", "odds": 1.7,
                    "captured_at": (NOW - timedelta(hours=4)).isoformat()}
    provider = Provider()
    provider.request_limit = 900
    provider.request_count = 10
    original = deepcopy(r)
    fresh = refresh_stale_primary(provider, [r], [], {}, NOW, clock=lambda: NOW)
    assert fresh[0]["betting"]["odds"] == 1.8 and provider.request_limit == 900
    provider.event_odds = Mock(side_effect=ProviderError("5xx"))
    assert "betting" not in refresh_stale_primary(provider, [r], [], {}, NOW, clock=lambda: NOW)[0]
    assert refresh_stale_primary(provider, [r], [], {"top_daily_picks": [r]}, NOW, clock=lambda: NOW) == [original]
    assert r == original and reserved_for_winners(14500) == 400


def test_sources_and_alert_thresholds():
    ref = {"by_player_id": {"a": 1.4}}
    r = row()
    r["betting"] = {"provider_id": 1, "market": "match_winner", "odds": 1.8, "selection_id": "a"}
    audit = source_summary([r], {}, [r], {"123": ref})
    assert audit["primary"] == 1 and audit["top_compared"] == 1
    assert audit["alerts"] == ["TOP differs from market median by over 20%"]
    r["betting"].update(provider_id=2, odds_market_median={"player1": 1.5})
    audit = source_summary([r], {}, [], {})
    assert audit["propline_median"] == 1 and len(audit["alerts"]) == 3


def test_recovery_checks_quote_age_including_exact_three_hour_boundary(monkeypatch):
    monkeypatch.setenv("BLINQ_PROPLINE_WINNER_FALLBACK", "false")
    from morning_recovery import current_winner_prices
    bet = {"provider_id": 1, "odds_price_at": (NOW - timedelta(hours=3)).isoformat()}
    feed = {"top_daily_picks": [{"betting": bet}]}
    assert current_winner_prices(feed, NOW)
    assert not current_winner_prices(feed, NOW + timedelta(seconds=1))
    bet["provider_id"] = 2
    assert not current_winner_prices(feed, NOW)


def test_propline_winner_fallback_flag_default_on_and_off(monkeypatch):
    import morning_recovery
    from datetime import datetime, timezone
    now = datetime(2026, 11, 30, 6, 0, tzinfo=timezone.utc)
    feed = {"top_daily_picks": [{"event_id": "1", "betting": {
        "market": "match_winner", "provider_id": 2, "captured_at": now.isoformat()}}]}
    fn = getattr(morning_recovery, "current_winner_prices", None)
    if fn is None:
        return
    monkeypatch.delenv("BLINQ_PROPLINE_WINNER_FALLBACK", raising=False)
    assert fn(feed, now) is True
    monkeypatch.setenv("BLINQ_PROPLINE_WINNER_FALLBACK", "false")
    assert fn(feed, now) is False


def test_primary_refresh_reports_only_typed_source_rejections():
    from test_primary_winner_reject_reasons import native, with_sources

    for first, code in [(None, "source_missing_one_side"), ("private-a", "source_conflict")]:
        candidate = row()
        candidate["player1"]["name"] = "Player A"
        candidate["player2"]["name"] = "Player B"
        candidate["betting"] = {"market": "match_winner", "provider_id": 1}
        provider = Provider()
        provider.request_limit, provider.request_count = 900, 0
        provider.event_odds = Mock(return_value=native(with_sources(first, "private-b")))
        counts = {}
        result = refresh_stale_primary(provider, [candidate], [], {}, NOW,
                                       clock=lambda: NOW, reject_counts=counts)
        assert counts == {code: 1}
        assert "betting" not in result[0]


def test_public_refresh_report_excludes_nested_private_data_and_unknown_keys():
    from morning_prices import public_refresh_report

    private = {"name": "Fixture Player", "event_id": 321, "odds": 1.87}
    report = {"requests": 13, "rows": [private], "daily": "Fixture Player",
              "row_quarantine": {"count": 1, "rows": [private]},
              "odds": {"primary_winner_reject_reasons": {"source_conflict": 1, **private},
                       "native_winner_shape_samples": [private]}}
    assert public_refresh_report(report) == {
        "requests": 13, "row_quarantine": {"count": 1}, "ace_winner": {},
        "odds": {"primary_winner_reject_reasons": {"source_conflict": 1}}}


def test_failed_primary_call_has_one_attempt_and_one_withheld_row():
    candidate = row()
    candidate["betting"] = {"market": "match_winner", "provider_id": 1}
    provider = Provider()
    provider.request_limit, provider.request_count = 900, 0
    provider.event_odds = Mock(side_effect=ProviderError("private"))
    totals = {}
    refresh_stale_primary(provider, [candidate], [], {}, NOW, clock=lambda: NOW, totals=totals)
    assert totals == {"attempts": 1, "withheld": 1, "call_errors": 1}


def test_public_artifact_matches_redacted_log(tmp_path, capsys):
    import json
    from pipeline import emit_public_refresh_report

    private = {"name": "Private Name", "event_id": "private-event", "odds": 2.37}
    emit_public_refresh_report(tmp_path, {"requests": 7, "ace_projection": private,
                                         "odds": {"sample_offers": [private]}})
    logged = json.loads(capsys.readouterr().out)
    saved = json.loads((tmp_path / "refresh_report.json").read_bytes())
    assert logged == saved == {"requests": 7, "ace_winner": {}, "row_quarantine": {},
                               "odds": {"primary_winner_reject_reasons": {}}}

def test_winner_status_counts_use_absolute_difference_and_preserve_primary():
    from morning_prices import winner_status_counts

    def primary(event, odds):
        return {"event_id": event, "betting": {"market": "match_winner", "provider_id": 1,
                "selection_id": "a", "odds": odds, "odds_price_at": NOW.isoformat(), "captured_at": NOW.isoformat()}}

    rows = [primary("edge", 1.8), primary("high", 1.81), primary("low", 1.59)]
    rows += [{"event_id": event} for event in ("old", "unpriced", "limited")]
    ref = {"by_player_id": {"a": 1.7}, "odds_price_at": NOW.isoformat()}
    original = deepcopy(rows)
    counts = winner_status_counts(rows + rows[:1], dict.fromkeys(("edge", "high", "low"), ref),
                                  None, NOW, {"limited": "budget"}, None, {"old"})
    assert {k: v for k, v in counts.items() if v} == {
        "ok": 1, "conflict": 2, "stale": 1, "missing": 1, "propline_skipped_budget": 1}
    assert rows == original

def test_recent_capture_without_source_time_is_stale_for_diagnostics():
    from morning_prices import stale, operationally_stale
    quote = {"captured_at": NOW.isoformat()}
    assert stale(quote, NOW)
    assert not operationally_stale(quote, NOW)

def test_diagnostics_leave_published_feed_and_results_byte_identical():
    import json
    from morning_prices import winner_status_counts
    frozen = row()
    frozen["betting"] = {"market": "match_winner", "provider_id": 1, "odds": 1.8,
                         "captured_at": NOW.isoformat()}
    feed = {"top_daily_picks": [frozen], "results": [{**deepcopy(frozen), "outcome": "won"}]}
    before = json.dumps(feed).encode()
    provider = Mock(request_limit=900, request_count=0)
    rows = refresh_stale_primary(provider, [frozen], [], feed, NOW, clock=lambda: NOW)
    assert winner_status_counts(rows, {}, None, NOW, {}, None, set())["stale"] == 1
    provider.event_odds.assert_not_called()
    assert json.dumps(feed).encode() == before


def test_fortuna_public_report_keeps_only_verified_aggregate_and_unknown_state():
    from morning_prices import public_refresh_report

    key = "fortuna_aces_attachment"
    result = public_refresh_report({key: {
        "source_status": "loaded", "eligible_events": 2, "eligible_exact_pairs": 1,
        "matched_aces": 1, "prices": [{"price": 1.91}], "event_id": "private",
        "unmatched_aces": 1,
    }})[key]
    assert result == {"source_status": "loaded", "eligible_events": 2,
                      "eligible_exact_pairs": 1, "matched_aces": 1}
    for status in ("no_evening_snapshot", "invalid_latest_snapshot", "not_checked_no_candidates"):
        assert public_refresh_report({key: {"source_status": status, "matched_aces": 0}})[key] == {
            "source_status": status}
    assert public_refresh_report({key: {"source_status": "unavailable:secret", "matched_aces": 0}})[key] == {
        "source_status": "unavailable"}
    assert public_refresh_report({key: {"source_status": "loaded", "eligible_exact_pairs": 0,
                                         "matched_aces": 0}})[key] == {
        "source_status": "loaded", "eligible_exact_pairs": 0, "matched_aces": 0}
