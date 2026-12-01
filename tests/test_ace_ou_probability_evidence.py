"""Private, exact and prospective evidence through the normal market lifecycle."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from tbt.services.ace_ou_evidence import FIELD, win_push_loss, public_market_publication
from tbt.services.market_selection import annotate_market_publication_candidates
from tbt.services.projection_odds import _player_ou_probability
from tbt.services.publication import (
    confirm_market_publications, prepare_market_publication_evidence,
    restore_published_market_snapshots, validate_market_publication_candidate,
)

NOW = datetime(2026, 11, 30, 5, tzinfo=timezone.utc)
START = NOW + timedelta(hours=4)


def fixture(*, line=6, side="over", priced=True):
    source = {
        "event_id": "ace-123", "scheduled_at": START.isoformat(),
        "player1": {"id": "p1", "name": "First"}, "player2": {"id": "p2", "name": "Second"},
    }
    card = {
        **deepcopy(source), "market": "aces", "selection_id": "p1",
        "projection_model": "ace-count-projection-v4", "projection_scope": "player",
        "projection_metric": "aces", "projection": 6, "opponent_projection": 3,
        "projection_confidence": .90, "model_probability": .45, "model_version": "winner-not-aces",
        "price_contract": "player_total_ou", "market_line": line, "ou_side": side,
        "selection": f"First {side} {line}", "data_depth": .78,
        "price_status": "priced_projection" if priced else "projection_only",
        "odds": 1.9 if priced else None, "provider_id": 2 if priced else None,
        "captured_at": (NOW - timedelta(minutes=3)).isoformat() if priced else None,
        "odds_contract_version": "ace_df_real_api_v1" if priced else None,
        "odds_source": "propline" if priced else None,
    }
    pending = annotate_market_publication_candidates([source], ace_picks=[card])
    ledger = [{**source, "market_publications": pending[0]["market_publication_candidates"]}]
    return ledger, {"generated_at": NOW.isoformat(), "ace_picks": [card]}


def publication(ledger):
    return ledger[0]["market_publications"][0]


@pytest.mark.parametrize("line", [0, 3, 5.5, 6, 7, 7.5, 99.5])
def test_win_push_loss_uses_discrete_exact_line_and_side(line):
    over = win_push_loss(6, line, "over")
    under = win_push_loss(6, line, "under")
    assert over["win"] == under["loss"]
    assert under["win"] == over["loss"]
    assert over["push"] == under["push"]
    assert sum(over.values()) == pytest.approx(1)
    assert sum(under.values()) == pytest.approx(1)
    if line % 1:
        assert over["push"] == 0
        assert over["win"] == _player_ou_probability(6, "aces", line)
    if line == 0:
        assert under["win"] == 0
        assert under["push"] > 0
    if line == 6:
        assert over["push"] > 0
        assert over["win"] == under["win"] < 0.5


@pytest.mark.parametrize("bad", [True, float("nan"), -1, 2.25, 101])
def test_noncanonical_lines_do_not_get_distribution(bad):
    assert win_push_loss(6, bad, "over") is None


@pytest.mark.parametrize("priced", [True, False])
def test_real_prepare_confirm_freezes_private_evidence_without_changing_offer(priced):
    ledger, feed = fixture(priced=priced)
    original_feed = deepcopy(feed)
    prepared, count = prepare_market_publication_evidence(ledger, feed, NOW)
    assert count == 1
    assert feed == original_feed
    assert publication(ledger).get("prepared_snapshot") is None
    prepared_evidence = publication(prepared)["prepared_snapshot"][FIELD]
    over = prepared_evidence["probabilities"]
    assert prepared_evidence["player_ids"] == ["p1", "p2"]
    assert prepared_evidence["projection_model"] == "ace-count-projection-v4"
    assert prepared_evidence["calibration"] == "none_for_exact_ou"
    assert prepared_evidence["side"] == "over"
    assert prepared_evidence["line"] == 6
    assert over["win"] != feed["ace_picks"][0]["projection_confidence"]
    assert over["push"] > 0
    if priced:
        assert prepared_evidence["quote"]["decimal_odds"] == 1.9
        assert prepared_evidence["expected_value_per_unit"] == pytest.approx(over["win"] * .9 - over["loss"])
        assert prepared_evidence["expected_value_per_unit"] != pytest.approx(over["win"] * 1.9 - 1)
    else:
        assert "quote" not in prepared_evidence
        assert "expected_value_per_unit" not in prepared_evidence
    confirmed, count = confirm_market_publications(prepared, feed, NOW + timedelta(seconds=1), require_prepared=True)
    assert count == 1
    issued = publication(confirmed)
    assert issued["issued_snapshot"][FIELD] == prepared_evidence
    assert issued["model_probability"] is None
    assert FIELD not in public_market_publication(issued)["issued_snapshot"]
    again, count = prepare_market_publication_evidence(confirmed, feed, NOW + timedelta(seconds=2))
    assert count == 0
    assert again == confirmed
    restored = restore_published_market_snapshots(feed, confirmed)
    assert FIELD not in restored["ace_picks"][0]["market_publications"][0]["issued_snapshot"]


@pytest.mark.parametrize("field,new", [("market_line", 5.5), ("ou_side", "under"), ("selection_id", "p2")])
def test_other_player_side_or_line_cannot_use_issued_probability_or_price(field, new):
    ledger, feed = fixture()
    prepared, _ = prepare_market_publication_evidence(ledger, feed, NOW)
    confirmed, _ = confirm_market_publications(prepared, feed, NOW + timedelta(seconds=1), require_prepared=True)
    later = deepcopy(feed)
    later["ace_picks"][0][field] = new
    with pytest.raises(RuntimeError, match="untracked odds snapshot"):
        validate_market_publication_candidate(later, confirmed)
    quarantine = []
    restored = restore_published_market_snapshots(later, confirmed, quarantine_report=quarantine)
    assert restored["ace_picks"] == []
    assert quarantine[0]["reason"] == "no_compatible_issued_snapshot"


@pytest.mark.parametrize("field,value", [
    ("projection_model", "not-the-count-model"), ("scheduled_at", NOW.isoformat()),
    ("player2", {"id": "someone_else"}), ("player1", {"id": "p2"}),
])
def test_incomplete_or_wrong_provenance_never_gets_probability_evidence(field, value):
    ledger, feed = fixture()
    feed["ace_picks"][0][field] = value
    prepared, count = prepare_market_publication_evidence(ledger, feed, NOW)
    assert count == 1  # Existing public eligibility deliberately unchanged.
    assert FIELD not in publication(prepared)["prepared_snapshot"]


def test_future_or_mismatched_quote_not_used_but_model_evidence_retained():
    ledger, feed = fixture()
    feed["ace_picks"][0]["captured_at"] = (NOW + timedelta(seconds=10)).isoformat()
    publication(ledger)["captured_at"] = feed["ace_picks"][0]["captured_at"]
    prepared, _ = prepare_market_publication_evidence(ledger, feed, NOW)
    assert "quote" not in publication(prepared)["prepared_snapshot"][FIELD]


def test_strict_confirmation_verifies_exact_snapshot_and_original_evidence():
    ledger, feed = fixture()
    prepared, _ = prepare_market_publication_evidence(ledger, feed, NOW)
    tampered = deepcopy(prepared)
    publication(tampered)["prepared_snapshot"][FIELD]["probabilities"]["push"] = 0
    with pytest.raises(RuntimeError, match="ACEs O/U evidence mismatch"):
        confirm_market_publications(tampered, feed, NOW + timedelta(seconds=1), require_prepared=True)
    tampered_feed = deepcopy(feed)
    tampered_feed["ace_picks"][0]["scheduled_at"] = (START + timedelta(minutes=1)).isoformat()
    with pytest.raises(RuntimeError, match="ACEs O/U evidence mismatch"):
        confirm_market_publications(prepared, tampered_feed, NOW + timedelta(seconds=1), require_prepared=True)


@pytest.mark.parametrize("side,actual,expected", [
    ("over", 7, "hit"), ("over", 6, "void"), ("over", 5, "miss"),
    ("under", 7, "miss"), ("under", 6, "void"), ("under", 5, "hit"),
])
def test_frozen_whole_line_probability_buckets_match_real_settlement(side, actual, expected):
    from types import SimpleNamespace
    from tbt.services.engine import _settle_projection_publications

    ledger, feed = fixture(side=side)
    prepared, _ = prepare_market_publication_evidence(ledger, feed, NOW)
    confirmed, _ = confirm_market_publications(prepared, feed, NOW + timedelta(seconds=1), require_prepared=True)
    evidence = deepcopy(publication(confirmed)["issued_snapshot"][FIELD])
    settled_fixture = SimpleNamespace(
        status="finished", scheduled_at=START, player1_id="p1", player2_id="p2",
        stats={"p1_aces": actual, "p2_aces": 1},
    )
    _settle_projection_publications(confirmed[0], settled_fixture, START + timedelta(hours=2))
    settled = publication(confirmed)
    assert settled["issued_snapshot"][FIELD] == evidence
    assert settled["result"]["status"] == expected
    assert settled["result"].get("profit_units", 0) == pytest.approx(
        {"hit": .90, "void": 0.0, "miss": -1.0}[expected]
    )
