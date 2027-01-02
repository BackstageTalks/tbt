from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

from tbt.services.feed import visible_feed
from tbt.services.publication import (
    build_confirmed_daily_offer_snapshot,
    build_daily_offer_snapshot,
    carry_forward_betting_day_market_rows,
    confirm_market_publications,
    validate_no_late_telegram_offer_rows,
)

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"


@pytest.fixture(autouse=True)
def _legacy_morning_lock(monkeypatch, request):
    """These contracts pin the pre-intraday lock; intraday tests opt in."""
    if "intraday" not in request.node.name:
        monkeypatch.setenv("TBT_INTRADAY_APPEND", "false")


def winner_row(event: str, when: str, *, selection: str, odds: float, day: str = "2026-09-21") -> dict:
    return {
        "event_id": event,
        "scheduled_at": when,
        "market": "match_winner",
        "selection": selection,
        "odds": odds,
        "betting_day": day,
        "player1": {"id": f"{event}-p1", "name": "Alpha", "probability": 0.70},
        "player2": {"id": f"{event}-p2", "name": "Beta", "probability": 0.30},
        "betting": {
            "market": "match_winner",
            "selection_id": f"{event}-sel",
            "selection": selection,
            "odds": odds,
            "model_probability": 0.70,
            "edge": 0.08,
            "expected_value": 0.10,
            "betting_day": day,
        },
    }


def publication_for(row: dict, section: str, *, issued: bool = True) -> dict:
    betting = row["betting"]
    return {
        "section": section,
        "market": betting["market"],
        "selection_id": betting["selection_id"],
        "selection": betting["selection"],
        "odds": betting["odds"],
        "model_probability": betting["model_probability"],
        "edge": betting["edge"],
        "expected_value": betting["expected_value"],
        "betting_day": betting["betting_day"],
        "projection": None,
        "opponent_projection": None,
        "projection_scope": None,
        "projection_metric": None,
        "projection_confidence": None,
        "projection_label": None,
        "issued_at": "2026-09-21T06:30:00+00:00" if issued else None,
        "publication_status": "published" if issued else "pending",
    }


def test_r55_release_identity_and_no_bookmaker_experiment():
    release = (WEB / "release.json").read_text(encoding="utf-8")
    app = (WEB / "app.js").read_text(encoding="utf-8")
    index = (WEB / "index.html").read_text(encoding="utf-8")
    assert '"patch": "736-r61"' in release
    assert 'content="736-r61"' in index
    assert '/app.js?v=7360&p=61' in index
    assert "hub-row-started" in app
    assert "hub-offer-status" in app
    assert "bookmaker_availability" not in app


def test_r55_carries_only_issued_rows_and_preserves_morning_order():
    now = datetime(2026, 9, 21, 18, 0, tzinfo=timezone.utc)
    morning_a = winner_row("a", "2026-09-21T08:00:00+00:00", selection="Alpha", odds=1.70)
    morning_b = winner_row("b", "2026-09-21T09:00:00+00:00", selection="Alpha", odds=1.80)
    pending = winner_row("p", "2026-09-21T10:00:00+00:00", selection="Alpha", odds=1.90)
    current_b_changed = winner_row("b", "2026-09-21T09:00:00+00:00", selection="Beta", odds=2.40)
    current_c = winner_row("c", "2026-09-21T21:00:00+00:00", selection="Alpha", odds=1.65)

    prior = {"top_daily_picks": [morning_a, morning_b, pending]}
    current = {"top_daily_picks": [current_c, current_b_changed], "market_selection": {}}
    ledger = [
        {"event_id": "a", "market_publications": [publication_for(morning_a, "top_daily", issued=True)]},
        {"event_id": "b", "market_publications": [publication_for(morning_b, "top_daily", issued=True)]},
        {"event_id": "p", "market_publications": [publication_for(pending, "top_daily", issued=False)]},
        {"event_id": "c", "market_publications": [publication_for(current_c, "top_daily", issued=False)]},
    ]

    merged, report = carry_forward_betting_day_market_rows(current, prior, ledger, now=now)
    rows = merged["top_daily_picks"]
    # An already-issued TOP ledger locks new TOP even without confirmed_only.
    assert [row["event_id"] for row in rows] == ["a", "b"]
    # The already-issued morning choice must win over a later model/provider flip.
    assert rows[1]["selection"] == "Alpha"
    assert rows[1]["odds"] == 1.80
    assert report["carried"]["top_daily_picks"] == 2
    assert report["new"]["top_daily_picks"] == 0
    assert report["skipped_post_confirmation"]["top_daily_picks"] == 1
    assert validate_no_late_telegram_offer_rows(merged, ledger, now=now)["locked"]


def test_r55_does_not_carry_yesterday_after_six_am_boundary():
    now = datetime(2026, 9, 22, 5, 0, tzinfo=timezone.utc)  # 07:00 Bratislava
    old = winner_row("old", "2026-09-21T08:00:00+00:00", selection="Alpha", odds=1.70, day="2026-09-21")
    fresh = winner_row("fresh", "2026-09-22T09:00:00+00:00", selection="Alpha", odds=1.75, day="2026-09-22")
    prior = {"top_daily_picks": [old]}
    current = {"top_daily_picks": [fresh], "market_selection": {}}
    ledger = [
        {"event_id": "old", "market_publications": [publication_for(old, "top_daily", issued=True)]},
        {"event_id": "fresh", "market_publications": [publication_for(fresh, "top_daily", issued=False)]},
    ]
    merged, report = carry_forward_betting_day_market_rows(current, prior, ledger, now=now)
    assert [row["event_id"] for row in merged["top_daily_picks"]] == ["fresh"]
    assert report["betting_day"] == "2026-09-22"


def test_r55_visible_feed_keeps_started_offer_until_day_rollover():
    raw = {
        "generated_at": "2026-09-21T08:00:00+00:00",
        "upcoming": [winner_row("x", "2026-09-21T09:00:00+00:00", selection="Alpha", odds=1.70)],
        "top_daily_picks": [winner_row("x", "2026-09-21T09:00:00+00:00", selection="Alpha", odds=1.70)],
        "prime_picks": [], "value_picks": [], "doubles_picks": [], "ace_picks": [], "sg_picks": [],
        "results": [],
    }
    late = visible_feed(deepcopy(raw), now=datetime(2026, 9, 21, 20, 0, tzinfo=timezone.utc))
    assert late["upcoming"] == []
    assert [r["event_id"] for r in late["top_daily_picks"]] == ["x"]

    next_day = visible_feed(deepcopy(raw), now=datetime(2026, 9, 22, 5, 0, tzinfo=timezone.utc))
    assert next_day["top_daily_picks"] == []


def test_r55_persistent_snapshot_keeps_current_day_offer_independent_of_future_discovery():
    now = datetime(2026, 9, 21, 18, 0, tzinfo=timezone.utc)
    morning = winner_row("morning", "2026-09-21T08:00:00+00:00", selection="Alpha", odds=1.70)
    later = winner_row("later", "2026-09-21T21:00:00+00:00", selection="Alpha", odds=1.80)
    feed = {
        "top_daily_picks": [morning, later],
        "prime_picks": [],
        "value_picks": [],
        "doubles_picks": [],
        "ace_picks": [],
        "sg_picks": [],
    }
    snapshot = build_daily_offer_snapshot(feed, now=now)
    assert snapshot["betting_day"] == "2026-09-21"
    assert [row["event_id"] for row in snapshot["top_daily_picks"]] == ["morning", "later"]
    assert snapshot["totals"]["top_daily_picks"] == 2


def test_r55_pipeline_persists_and_reloads_daily_offer_snapshot_asset():
    pipeline = (ROOT / "scripts" / "pipeline.py").read_text(encoding="utf-8")
    assert '"daily_offer_snapshot.json" if "daily_offer_snapshot.json" in assets else None' in pipeline
    assert 'prior_snapshot = read_json(prediction_dir / "daily_offer_snapshot.json", {})' in pipeline
    assert 'snapshot_sources = []' in pipeline
    assert 'snapshot_sources.append(prior_snapshot)' in pipeline
    assert 'snapshot_sources.append(prior_feed)' in pipeline
    assert 'write_json(store.directory / "daily_offer_snapshot.json", snapshot)' in pipeline
    assert 'store.directory / "daily_offer_snapshot.json",' in pipeline


def test_r55_empty_snapshot_cannot_hide_published_rows_from_prior_feed():
    now = datetime(2026, 9, 21, 18, 0, tzinfo=timezone.utc)
    old = winner_row("old", "2026-09-21T08:00:00+00:00", selection="Alpha", odds=1.70)
    fresh = winner_row("fresh", "2026-09-21T21:00:00+00:00", selection="Alpha", odds=1.80)
    empty_snapshot = {
        "schema": 1,
        "betting_day": "2026-09-21",
        "top_daily_picks": [],
    }
    prior_feed = {"top_daily_picks": [old]}
    current = {"top_daily_picks": [fresh], "market_selection": {}}
    ledger = [
        {"event_id": "old", "market_publications": [publication_for(old, "top_daily", issued=True)]},
        {"event_id": "fresh", "market_publications": [publication_for(fresh, "top_daily", issued=False)]},
    ]

    merged, report = carry_forward_betting_day_market_rows(
        current,
        [empty_snapshot, prior_feed],
        ledger,
        now=now,
    )
    assert [row["event_id"] for row in merged["top_daily_picks"]] == ["old"]
    assert report["carried"]["top_daily_picks"] == 1
    assert report["new"]["top_daily_picks"] == 0
    assert report["skipped_post_confirmation"]["top_daily_picks"] == 1


def test_r55_new_pick_inside_five_minute_cutoff_is_not_added():
    now = datetime(2026, 9, 21, 18, 0, tzinfo=timezone.utc)
    too_late = winner_row("late", "2026-09-21T18:04:00+00:00", selection="Alpha", odds=1.80)
    current = {"top_daily_picks": [too_late], "market_selection": {}}
    ledger = [
        {"event_id": "late", "market_publications": [publication_for(too_late, "top_daily", issued=False)]},
    ]

    merged, report = carry_forward_betting_day_market_rows(
        current,
        {},
        ledger,
        now=now,
    )
    assert merged["top_daily_picks"] == []
    assert report["skipped_cutoff"]["top_daily_picks"] == 1


def test_r55_confirmed_snapshot_excludes_pending_rows():
    now = datetime(2026, 9, 21, 18, 0, tzinfo=timezone.utc)
    issued = winner_row("issued", "2026-09-21T21:00:00+00:00", selection="Alpha", odds=1.70)
    pending = winner_row("pending", "2026-09-21T22:00:00+00:00", selection="Alpha", odds=1.80)
    feed = {
        "top_daily_picks": [issued, pending],
        "prime_picks": [],
        "value_picks": [],
        "doubles_picks": [],
        "ace_picks": [],
        "sg_picks": [],
    }
    ledger = [
        {"event_id": "issued", "market_publications": [publication_for(issued, "top_daily", issued=True)]},
        {"event_id": "pending", "market_publications": [publication_for(pending, "top_daily", issued=False)]},
    ]

    feed["generated_at"] = "2026-09-21T06:00:00+00:00"
    snapshot = build_confirmed_daily_offer_snapshot(feed, ledger, now=now)
    assert snapshot["generated_at"] == now.isoformat()
    assert snapshot["source_feed_generated_at"] == feed["generated_at"]
    assert [row["event_id"] for row in snapshot["top_daily_picks"]] == ["issued"]
    assert snapshot["confirmed_only"] is True
    assert snapshot["totals"]["top_daily_picks"] == 1


def test_r55_confirmation_refuses_new_market_inside_cutoff():
    now = datetime(2026, 9, 21, 18, 0, tzinfo=timezone.utc)
    row = winner_row("late-confirm", "2026-09-21T18:04:00+00:00", selection="Alpha", odds=1.80)
    feed = {"top_daily_picks": [row]}
    ledger = [{
        "event_id": "late-confirm",
        "scheduled_at": row["scheduled_at"],
        "market_publications": [publication_for(row, "top_daily", issued=False)],
    }]

    confirmed, newly_confirmed = confirm_market_publications(ledger, feed, now=now)
    publication = confirmed[0]["market_publications"][0]
    assert newly_confirmed == 0
    assert publication["publication_status"] == "expired_unpublished"
    assert publication["excluded_reason"] == "inside_publication_cutoff"
    assert publication["issued_at"] is None


def test_top_six_published_core_prevent_new_65_percent_fallback():
    now = datetime(2026, 9, 25, 10, tzinfo=timezone.utc)
    core = [winner_row(str(i), "2026-09-25T08:00:00+00:00",
                       selection="Alpha", odds=1.55, day="2026-09-25")
            for i in range(6)]
    for x in core:
        x["blinq_probability"] = 0.70
    weak = [winner_row(f"weak{i}", "2026-09-25T16:00:00+00:00",
                       selection="Alpha", odds=1.65, day="2026-09-25")
            for i in range(4)]
    for x in weak:
        x["blinq_probability"] = 0.65
    ledger = [{"event_id": x["event_id"],
               "market_publications": [publication_for(x, "top_daily")]}
              for x in core]
    merged, report = carry_forward_betting_day_market_rows(
        {"top_daily_picks": weak}, {"top_daily_picks": core}, ledger, now=now,
    )
    assert len(merged["top_daily_picks"]) == 6
    assert report["top_core_available"]["top_daily_picks"] == 6
    # Issuance finality is checked before the legacy fallback rule.
    assert report["skipped_post_confirmation"]["top_daily_picks"] == 4
    assert report["skipped_top_fallback"]["top_daily_picks"] == 0


def test_confirmed_snapshot_freezes_only_effective_membership_access_rules():
    now = datetime(2026, 9, 21, 18, 0, tzinfo=timezone.utc)
    issued = winner_row("issued-access", "2026-09-21T21:00:00+00:00", selection="Alpha", odds=1.70)
    feed = {
        "top_daily_picks": [issued], "prime_picks": [], "value_picks": [],
        "doubles_picks": [], "ace_picks": [], "sg_picks": [],
    }
    ledger = [{
        "event_id": "issued-access",
        "market_publications": [publication_for(issued, "top_daily", issued=True)],
    }]
    ui_config = {
        "ui_patch": "736-r61",
        "access_contract_revision": 1,
        "secret_admin_note": "must-not-leak",
        "dashboard": {"daily_hub": {"enabled": True, "tabs": {
            "daily": {"enabled": True, "headline": "presentation-only", "plans": {
                "rookie": {"visible_rows": 1, "blur_remaining": True, "selection_mode": "stable_random", "see_all": False, "row_overrides": {"3": "hidden"}},
                "elite": {"visible_rows": "ALL", "blur_remaining": False, "selection_mode": "first", "see_all": True},
            }}
        }}},
    }
    snapshot = build_confirmed_daily_offer_snapshot(feed, ledger, now=now, ui_config=ui_config)
    contract = snapshot["access_contract"]
    assert contract["schema"] == 1
    assert contract["source"] == "effective_ui_config_at_issuance"
    assert contract["ui_patch"] == "736-r61"
    assert contract["tabs"]["daily"]["plans"]["rookie"]["visible_rows"] == 1
    assert contract["tabs"]["daily"]["plans"]["elite"]["visible_rows"] == "ALL"
    assert "secret_admin_note" not in str(contract)
    assert "headline" not in str(contract)


def test_confirmed_snapshot_remains_backward_compatible_without_ui_config():
    now = datetime(2026, 9, 21, 18, 0, tzinfo=timezone.utc)
    issued = winner_row("issued-no-access", "2026-09-21T21:00:00+00:00", selection="Alpha", odds=1.70)
    feed = {"top_daily_picks": [issued], "prime_picks": [], "value_picks": [], "doubles_picks": [], "ace_picks": [], "sg_picks": []}
    ledger = [{"event_id": "issued-no-access", "market_publications": [publication_for(issued, "top_daily", issued=True)]}]
    snapshot = build_confirmed_daily_offer_snapshot(feed, ledger, now=now)
    assert "access_contract" not in snapshot


def test_confirmed_daily_snapshot_preserves_two_top_and_two_esa_separately_from_viac_es():
    """A finished match may leave the live offer but must remain in Results evidence."""
    now = datetime(2026, 11, 15, 15, 0, tzinfo=timezone.utc)
    when = "2026-11-15T17:00:00+00:00"
    top = [
        winner_row(f"top-{i}", when, selection="Alpha", odds=1.70,
                   day="2026-11-15") for i in range(2)
    ]
    aces = [
        winner_row(f"aces-{i}", when, selection="Over 8.5", odds=1.85,
                   day="2026-11-15") for i in range(2)
    ]
    viac_es = winner_row("viac", when, selection="Alpha", odds=1.90,
                         day="2026-11-15")
    pending = winner_row("unissued", when, selection="Under 7.5", odds=1.90,
                         day="2026-11-15")
    for card in aces + [pending]:
        card["market"] = "aces"
        card["betting"]["market"] = "aces"
    viac_es["market"] = "most_aces"
    viac_es["betting"]["market"] = "most_aces"
    cards = top + aces + [viac_es, pending]
    ledger = [
        {
            "event_id": card["event_id"],
            "market_publications": [publication_for(
                card, "top_daily" if card in top else
                "ace_winner" if card is viac_es else "ace",
                issued=card is not pending,
            )],
        } for card in cards
    ]
    feed = {
        "generated_at": "2026-11-15T12:00:00+00:00",
        "top_daily_picks": top,
        "prime_picks": [], "value_picks": [], "doubles_picks": [],
        "ace_picks": aces + [viac_es, pending], "sg_picks": [],
    }
    snapshot = build_confirmed_daily_offer_snapshot(feed, ledger, now=now)
    assert snapshot["confirmed_only"] is True
    assert snapshot["betting_day"] == "2026-11-15"
    assert [row["event_id"] for row in snapshot["top_daily_picks"]] == [
        "top-0", "top-1",
    ]
    assert [row["event_id"] for row in snapshot["ace_picks"]] == [
        "aces-0", "aces-1", "viac",
    ]
    assert snapshot["totals"]["top_daily_picks"] == 2
    assert snapshot["totals"]["ace_picks"] == 3
    # The two ESÁ O/U are distinct from the independent Viac Es offer.
    assert sum(row["market"] == "aces" for row in snapshot["ace_picks"]) == 2
    assert sum(row["market"] == "most_aces" for row in snapshot["ace_picks"]) == 1


def test_confirmed_snapshot_retains_actual_five_pick_top_60_policy():
    """Prevent the 17 Nov 2026 web=5 / Telegram=3 regression."""
    from tbt.services.entitlements import _daily_rows

    now = datetime(2026, 11, 17, 6, 15, tzinfo=timezone.utc)
    rows = []
    for i, probability in enumerate((.75, .71, .69, .63, .61), 1):
        card = winner_row(
            f"top-{i}", "2026-11-17T17:00:00+00:00",
            selection="Alpha", odds=1.70, day="2026-11-17",
        )
        card["blinq_probability"] = probability
        card["betting"]["blinq_probability"] = probability
        card["betting"]["model_probability"] = probability
        card["player1"]["probability"] = probability
        card["player2"]["probability"] = 1 - probability
        rows.append(card)

    feed = {
        "generated_at": "2026-11-17T05:01:00+00:00",
        "market_selection": {"top_daily_rule": {"policy": "sports_tiered_top5_60_v23"}},
        "top_daily_picks": rows,
        "value_picks": [], "prime_picks": [], "doubles_picks": [],
        "ace_picks": [], "sg_picks": [],
    }
    ledger = [
        {"event_id": card["event_id"],
         "market_publications": [publication_for(card, "top_daily", issued=True)]}
        for card in rows
    ]
    snapshot = build_confirmed_daily_offer_snapshot(feed, ledger, now=now)
    assert snapshot["totals"]["top_daily_picks"] == 5
    assert snapshot["market_selection"]["top_daily_rule"]["policy"] == "sports_tiered_top5_60_v23"
    assert [r["event_id"] for r in _daily_rows(snapshot)] == [r["event_id"] for r in rows]
    # Without the preserved rule, the legacy 68% fallback discards two picks.
    old = {k: v for k, v in snapshot.items() if k != "market_selection"}
    assert len(_daily_rows(old)) == 3


def test_confirmed_morning_snapshot_blocks_later_top_value_and_aces_additions():
    now = datetime(2026, 11, 17, 8, 0, tzinfo=timezone.utc)
    issued = winner_row(
        "sent-top", "2026-11-17T11:00:00+00:00",
        selection="Alpha", odds=1.70, day="2026-11-17",
    )
    new_top = winner_row(
        "late-top", "2026-11-17T18:00:00+00:00",
        selection="Alpha", odds=1.70, day="2026-11-17",
    )
    new_value = winner_row(
        "late-value", "2026-11-17T18:00:00+00:00",
        selection="Alpha", odds=1.80, day="2026-11-17",
    )
    new_aces = winner_row(
        "late-aces", "2026-11-17T18:00:00+00:00",
        selection="Alpha", odds=1.80, day="2026-11-17",
    )
    new_aces["market"] = "aces"
    new_aces["betting"]["market"] = "aces"
    prior = {
        "schema": 1, "confirmed_only": True, "betting_day": "2026-11-17",
        "top_daily_picks": [issued],
    }
    candidate = {
        "top_daily_picks": [new_top],
        "value_picks": [new_value],
        "ace_picks": [new_aces],
        "market_selection": {"top_daily_rule": {"policy": "sports_tiered_top5_60_v23"}},
    }
    ledger = [
        {"event_id": issued["event_id"],
         "market_publications": [publication_for(issued, "top_daily", issued=True)]},
    ]
    merged, report = carry_forward_betting_day_market_rows(
        candidate, [prior], ledger, now=now,
    )
    assert [row["event_id"] for row in merged["top_daily_picks"]] == ["sent-top"]
    assert merged["value_picks"] == []
    assert merged["ace_picks"] == []
    for key in ("top_daily_picks", "value_picks", "ace_picks"):
        assert report["new"][key] == 0
        assert report["skipped_post_confirmation"][key] == 1

    with __import__("pytest").raises(RuntimeError, match="already-issued|Already-issued"):
        validate_no_late_telegram_offer_rows(candidate, ledger, now=now)
    assert validate_no_late_telegram_offer_rows(merged, ledger, now=now)["locked"]
    # The next betting day may publish genuinely new picks.
    next_day = datetime(2026, 11, 18, 8, 0, tzinfo=timezone.utc)
    assert not validate_no_late_telegram_offer_rows(candidate, ledger, now=next_day)["locked"]


def test_unconfirmed_offer_does_not_freeze_before_first_morning_publication():
    now = datetime(2026, 11, 17, 6, 0, tzinfo=timezone.utc)
    pick = winner_row(
        "first", "2026-11-17T18:00:00+00:00",
        selection="Alpha", odds=1.70, day="2026-11-17",
    )
    ledger = [{"event_id": pick["event_id"],
               "market_publications": [publication_for(pick, "top_daily", issued=False)]}]
    raw = {"top_daily_picks": [pick]}
    merged, report = carry_forward_betting_day_market_rows(
        raw, {"betting_day": "2026-11-17", "confirmed_only": False},
        ledger, now=now,
    )
    assert [r["event_id"] for r in merged["top_daily_picks"]] == ["first"]
    assert report["skipped_post_confirmation"]["top_daily_picks"] == 0
    assert not validate_no_late_telegram_offer_rows(raw, ledger, now=now)["locked"]


def test_issued_ledger_locks_morning_categories_even_without_prior_snapshot():
    now = datetime(2026, 11, 29, 8, 0, tzinfo=timezone.utc)
    day = "2026-11-29"
    rows = {
        name: winner_row(name, f"{day}T18:00:00+00:00", selection="Alpha",
                         odds=odds, day=day)
        for name, odds in (("issued", 1.7), ("late", 1.8), ("value", 1.9),
                           ("prime", 1.4), ("ace", 1.7))
    }
    rows["ace"]["market"] = rows["ace"]["betting"]["market"] = "aces"
    issued = publication_for(rows["issued"], "top_daily")
    issued["issued_at"] = f"{day}T06:30:00+00:00"
    ledger = [{"event_id": "issued", "market_publications": [issued]}]
    feed = {
        "top_daily_picks": [rows["issued"], rows["late"]],
        "value_picks": [rows["value"]],
        "ace_picks": [rows["ace"]],
        "prime_picks": [rows["prime"]],
        "upcoming": [{"event_id": "unpriced", "probability": .72}],
    }
    frozen_ledger = deepcopy(ledger)
    original_feed = deepcopy(feed)
    merged, report = carry_forward_betting_day_market_rows(
        feed, [], ledger, now=now,
    )
    assert merged["top_daily_picks"] == [rows["issued"]]
    assert merged["value_picks"] == merged["ace_picks"] == []
    assert merged["prime_picks"] == [rows["prime"]]
    assert merged["upcoming"] == original_feed["upcoming"]
    assert ledger == frozen_ledger
    assert feed == original_feed
    for key in ("top_daily_picks", "value_picks", "ace_picks"):
        assert report["skipped_post_confirmation"][key] == 1
    assert validate_no_late_telegram_offer_rows(merged, ledger, now=now)["locked"]

def test_supplements_are_append_only_by_match_and_market_across_categories():
    day = "2026-09-21"
    now = datetime.fromisoformat(day + "T10:00:00+00:00")
    issued = winner_row("old", day + "T08:00:00+00:00", selection="Alpha", odds=1.7)
    issued["match_id"] = "canonical-old"
    same_match = winner_row("alias", day + "T18:00:00+00:00", selection="Beta", odds=2.1)
    same_match["match_id"] = "canonical-old"
    extra = winner_row("new", day + "T18:00:00+00:00", selection="Alpha", odds=1.8)
    prior = {"top_daily_picks": [issued]}
    ledger = [{"event_id": "old", "market_publications": [publication_for(issued, "top_daily")]}]
    candidate = {"prime_picks": [same_match, extra, deepcopy(extra)]}
    first, _ = carry_forward_betting_day_market_rows(candidate, prior, ledger, now=now)
    assert first["top_daily_picks"] == [issued] and first["prime_picks"] == [extra]
    ledger.append({"event_id": "new", "market_publications": [publication_for(extra, "prime")]})
    changed = deepcopy(extra)
    changed["betting"]["odds"] = 2.2
    again, _ = carry_forward_betting_day_market_rows({"prime_picks": [changed]}, first, ledger, now=now)
    assert again["prime_picks"] == [extra] and again["top_daily_picks"] == [issued]


def test_empty_confirmed_premium_offer_does_not_lock_first_safe_picks():
    now = datetime(2026, 11, 17, 7, 0, tzinfo=timezone.utc)
    first = winner_row("first", "2026-11-17T18:00:00+00:00",
                       selection="Alpha", odds=1.70, day="2026-11-17")
    started = winner_row("started", "2026-11-17T06:59:00+00:00",
                         selection="Alpha", odds=1.70, day="2026-11-17")
    prime = winner_row("issued-prime", "2026-11-17T10:00:00+00:00",
                       selection="Alpha", odds=1.70, day="2026-11-17")
    ledger = [
        {"event_id": first["event_id"], "market_publications": [publication_for(first, "top_daily", issued=False)]},
        {"event_id": started["event_id"], "market_publications": [publication_for(started, "top_daily", issued=False)]},
        {"event_id": prime["event_id"], "market_publications": [publication_for(prime, "prime", issued=True)]},
    ]
    feed = {"top_daily_picks": [first, started], "prime_picks": [prime]}
    prior = build_confirmed_daily_offer_snapshot(feed, ledger, now=now)
    assert prior["confirmed_only"] is True and prior["top_daily_picks"] == []
    assert len(prior["prime_picks"]) == 1
    merged, report = carry_forward_betting_day_market_rows(feed, prior, ledger, now=now)
    assert [row["event_id"] for row in merged["top_daily_picks"]] == ["first"]
    assert report["skipped_post_confirmation"]["top_daily_picks"] == 0
    assert report["skipped_cutoff"]["top_daily_picks"] == 1


def _intraday_case():
    now = datetime(2026, 11, 17, 8, 0, tzinfo=timezone.utc)
    issued = winner_row("sent-top", "2026-11-17T11:00:00+00:00", selection="Alpha", odds=1.70, day="2026-11-17")
    late = winner_row("late-top", "2026-11-17T18:00:00+00:00", selection="Alpha", odds=1.70, day="2026-11-17")
    soon = winner_row("soon-top", "2026-11-17T08:20:00+00:00", selection="Alpha", odds=1.70, day="2026-11-17")
    changed = deepcopy(issued)
    changed["odds"] = 2.50
    changed["betting"]["odds"] = 2.50
    prior = {"schema": 1, "confirmed_only": True, "betting_day": "2026-11-17", "top_daily_picks": [issued]}
    candidate = {"top_daily_picks": [changed, late, soon],
                 "market_selection": {"top_daily_rule": {"policy": "sports_tiered_top5_60_v23"}}}
    ledger = [{"event_id": issued["event_id"],
               "market_publications": [publication_for(issued, "top_daily", issued=True)]}]
    return now, issued, candidate, prior, ledger


def test_intraday_append_adds_only_new_rows_before_cutoff(monkeypatch):
    monkeypatch.setenv("TBT_INTRADAY_APPEND", "true")
    monkeypatch.setenv("TBT_INTRADAY_CUTOFF_MIN", "30")
    now, issued, candidate, prior, ledger = _intraday_case()
    merged, report = carry_forward_betting_day_market_rows(candidate, [prior], ledger, now=now)
    ids = [row["event_id"] for row in merged["top_daily_picks"]]
    assert ids == ["sent-top", "late-top"]          # soon-top is inside the 30 min cutoff
    assert merged["top_daily_picks"][0]["odds"] == issued["odds"]   # issued row never changes
    assert "publication_source" not in merged["top_daily_picks"][0]
    assert merged["top_daily_picks"][1]["publication_source"] == "intraday"
    assert report["intraday_new"]["top_daily_picks"] == 1
    assert validate_no_late_telegram_offer_rows(merged, ledger, now=now)["locked"]


def test_intraday_append_off_keeps_morning_lock(monkeypatch):
    monkeypatch.setenv("TBT_INTRADAY_APPEND", "false")
    now, _, candidate, prior, ledger = _intraday_case()
    merged, report = carry_forward_betting_day_market_rows(candidate, [prior], ledger, now=now)
    assert [row["event_id"] for row in merged["top_daily_picks"]] == ["sent-top"]


def test_intraday_rows_past_cutoff_still_refused_by_deploy_guard(monkeypatch):
    monkeypatch.setenv("TBT_INTRADAY_APPEND", "true")
    now, _, candidate, prior, ledger = _intraday_case()
    merged, _ = carry_forward_betting_day_market_rows(candidate, [prior], ledger, now=now)
    later = datetime(2026, 11, 17, 17, 45, tzinfo=timezone.utc)   # late-top now 15 min to start
    with pytest.raises(RuntimeError):
        validate_no_late_telegram_offer_rows(merged, ledger, now=later)
    untagged = deepcopy(merged)
    untagged["top_daily_picks"][1].pop("publication_source")
    with pytest.raises(RuntimeError):
        validate_no_late_telegram_offer_rows(untagged, ledger, now=now)


def test_intraday_deploy_guard_uses_stamped_cutoff(monkeypatch):
    monkeypatch.setenv("TBT_INTRADAY_APPEND", "true")
    monkeypatch.setenv("TBT_INTRADAY_CUTOFF_MIN", "10")
    now, _, candidate, prior, ledger = _intraday_case()
    merged, _ = carry_forward_betting_day_market_rows(candidate, [prior], ledger, now=now)
    assert [r["event_id"] for r in merged["top_daily_picks"]] == ["sent-top", "late-top", "soon-top"]
    monkeypatch.delenv("TBT_INTRADAY_CUTOFF_MIN")   # deploy step without admin env
    assert validate_no_late_telegram_offer_rows(merged, ledger, now=now)["locked"]


@pytest.mark.parametrize("in_confirmed_offer", [False, True])
def test_intraday_match_moved_past_six_stays_in_its_issue_day(monkeypatch, in_confirmed_offer):
    """19 December 2026: 05:00 match moved to 07:00 entered the confirmed offer."""
    monkeypatch.setenv("TBT_INTRADAY_APPEND", "true")
    now = datetime(2026, 9, 21, 7, 20, tzinfo=timezone.utc)
    morning = winner_row("a", "2026-09-21T10:00:00+00:00", selection="Alpha", odds=1.70)
    moved = winner_row("m", "2026-09-21T05:00:00+00:00", selection="Alpha", odds=1.60)
    moved.pop("betting_day"), moved["betting"].pop("betting_day")
    moved_pub = publication_for({**moved, "betting": {**moved["betting"], "betting_day": None}}, "top_daily")
    moved_pub["issued_snapshot"] = {"scheduled_at": "2026-09-21T03:00:00+00:00"}
    ledger = [{"event_id": "a", "market_publications": [publication_for(morning, "top_daily")]},
              {"event_id": "m", "market_publications": [moved_pub]}]
    confirmed = {"confirmed_only": True, "betting_day": "2026-09-21",
                 "top_daily_picks": [morning] + ([moved] if in_confirmed_offer else [])}
    prior_feed = {"top_daily_picks": [moved], "prime_picks": []}
    merged, report = carry_forward_betting_day_market_rows(
        {"top_daily_picks": [deepcopy(moved)], "market_selection": {}}, [confirmed, prior_feed], ledger, now=now)
    # A pick that the morning offer itself carried must stay; only a late joiner is refused.
    assert [r["event_id"] for r in merged["top_daily_picks"]] == (["a", "m"] if in_confirmed_offer else ["a"])
    assert report["moved_from_another_day"] == ({} if in_confirmed_offer else {"top_daily_picks": 2})


def test_intraday_new_sk_ace_appends_before_cutoff_and_not_after(monkeypatch):
    monkeypatch.setenv("TBT_INTRADAY_APPEND", "true")
    monkeypatch.setenv("TBT_INTRADAY_CUTOFF_MIN", "30")
    now, issued_top, _, prior, ledger = _intraday_case()
    def aces(event, when):
        row=winner_row(event, when, selection="Alpha Over 4.5 Aces", odds=1.8, day="2026-11-17")
        row.update(market="aces", selection_id=row["player1"]["id"],price_contract="player_total_ou",
                   market_line=4.5,ou_side="over",price_status="priced_projection", provider_id=5,
                   odds_source="pulse_sk",odds_bookmaker="Tipsport",odds_contract_version="ace_df_real_api_v1",
                   captured_at=now.isoformat(),odds_scheduled_at=when,
                   odds_provider_event_id="event-"+event,odds_market_id="market-"+event)
        row["betting"].update(market="aces",selection_id=row["selection_id"])
        return row
    late=aces("late-ace", "2026-11-17T18:00:00+00:00")
    too_soon=aces("soon-ace", "2026-11-17T08:20:00+00:00")
    current={"top_daily_picks":[issued_top],"ace_picks":[late,too_soon]}
    merged, report=carry_forward_betting_day_market_rows(current,[prior],ledger,now=now)
    assert [row["event_id"] for row in merged["ace_picks"]] == ["late-ace"]
    assert merged["ace_picks"][0]["publication_source"] == "intraday"
    assert merged["ace_picks"][0]["odds"] == 1.8
    assert report["intraday_new"]["ace_picks"] == 1
    assert validate_no_late_telegram_offer_rows(merged,ledger,now=now)["locked"]
