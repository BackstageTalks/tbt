from datetime import datetime, timedelta, timezone
from pathlib import Path
import json

from tbt.schemas import MatchRecord
from tbt.services.engine import _betting_metrics, _match_void_reason, _settle_match_winner_publications

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
CSS = (ROOT / "web" / "blinq-app.css").read_text(encoding="utf-8")
INDEX = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
RELEASE = json.loads((ROOT / "web" / "release.json").read_text(encoding="utf-8"))
UI = json.loads((ROOT / "web" / "ui-config.json").read_text(encoding="utf-8"))


def test_r50_release_and_header_upgrade_cleanup():
    assert RELEASE["patch"] == UI["ui_patch"] == "736-r61"
    assert 'content="736-r61"' in INDEX
    assert 'id="topUpgradeLabel">Upgrade</span></button>' in INDEX
    assert 'label.textContent=lcopy(\'Upgrade\',\'Upgrade\',\'Upgrade\')' in APP
    assert "BlinQ runtime patch 7.3.6-r55" in CSS
    assert "border:0!important;border-radius:0!important;background:transparent!important;box-shadow:none!important" in CSS


def test_upgrade_modal_removes_generic_duplicate_badges_and_copy():
    # The requirement pill remains only for a genuinely locked section.
    assert "lockedContext?`<span class=\"upgrade-requires-pill is-required-context\"" in APP
    assert "upgrade-account-role" not in APP
    assert "More predictions, more data and premium functions in one BlinQ workspace." not in APP
    assert "Every higher level adds more data, functions and access." not in APP
    assert "const summaryLabel=isAdmin?'ADMIN':(currentLabel||publicPlanLabel('rookie'));" in APP


def test_results_match_winner_highlights_selected_player_not_row_order():
    assert "function resultPickIdentity(publication,row)" in APP
    assert "const p1Selected=selectable&&pickIdentity.side==='p1';" in APP
    assert "const p2Selected=selectable&&pickIdentity.side==='p2';" in APP
    assert "results-match-player${p1Class}" in APP
    assert "results-opponent${p2Class}" in APP
    assert "results-pick-mark" in APP
    assert ".results-match-player.is-pick strong" in CSS
    assert ".results-opponent.is-pick strong" in CSS


def _retired_match():
    now = datetime.now(timezone.utc)
    return MatchRecord(
        match_id="m-ret",
        tour="atp",
        scheduled_at=now - timedelta(hours=2),
        player1_id="10",
        player1_name="Player A",
        player2_id="20",
        player2_name="Player B",
        winner_id="20",
        status="finished",
        provider_payload={
            "id": 123456,
            "status": {"type": "finished", "description": "Retired"},
            "winnerCode": 2,
        },
    )


def test_finished_provider_row_with_retired_description_is_void_not_loss():
    match = _retired_match()
    assert _match_void_reason(match) == "retired"
    issued = (match.scheduled_at - timedelta(hours=1)).isoformat()
    row = {
        "market_publications": [
            {
                "market": "match_winner",
                "section": "top_daily",
                "selection_id": "10",
                "selection": "Player A",
                "odds": 1.67,
                "issued_at": issued,
            }
        ]
    }
    _settle_match_winner_publications(row, match, datetime.now(timezone.utc))
    result = row["market_publications"][0]["result"]
    assert result["status"] == "void"
    assert result["reason"] == "retired"
    assert result["correct"] is None
    assert result["profit_units"] == 0.0


def test_void_match_winner_does_not_enter_betting_hit_rate_denominator():
    void_pub = {
        "market": "match_winner",
        "section": "top_daily",
        "odds": 1.67,
        "result": {"status": "void", "reason": "retired", "correct": None, "profit_units": 0.0, "staked_units": 0.0},
    }
    win_pub = {
        "market": "match_winner",
        "section": "top_daily",
        "odds": 1.50,
        "result": {"correct": True, "profit_units": 0.5, "staked_units": 1.0},
    }
    metrics = _betting_metrics([void_pub, win_pub])
    assert metrics["n"] == 1
    assert metrics["wins"] == 1
    assert metrics["losses"] == 0
    assert metrics["voids"] == 1
    assert metrics["hit_rate"] == 1.0


def test_refunded_retirement_never_dilutes_roi_even_for_legacy_settlements():
    """Older ledgers may retain a stale loss while marking an actual refund."""
    from copy import deepcopy
    from tbt.services.engine import betting_performance, performance_windows

    issued = (datetime(2026, 9, 26, tzinfo=timezone.utc) - timedelta(hours=2)).isoformat()
    scheduled = datetime(2026, 9, 26, tzinfo=timezone.utc).isoformat()
    win = {
        "market": "match_winner", "section": "top_daily",
        "issued_at": issued, "selection_id": "p1", "odds": 1.83,
        "result": {"status": "hit", "correct": True, "staked_units": 1.0, "profit_units": .83},
    }
    refunded = {
        "market": "match_winner", "section": "top_daily",
        "issued_at": issued, "selection_id": "p2", "odds": 1.68,
        # Stale settlement fields must lose to the explicit retirement status.
        "result": {"status": "retired", "correct": False, "staked_units": 1.0,
                   "profit_units": -1.0, "reason": "retired"},
    }
    boolean_void = {
        "market": "match_winner", "section": "top_daily",
        "issued_at": issued, "selection_id": "p3", "odds": 1.70,
        "result": {"status": "miss", "correct": False, "void": True,
                   "staked_units": 1.0, "profit_units": -1.0},
    }
    before = deepcopy([win, refunded, boolean_void])
    summary = _betting_metrics([win, refunded, boolean_void])
    assert (summary["n"], summary["wins"], summary["losses"], summary["voids"]) == (1, 1, 0, 2)
    assert summary["staked_units"] == 1.0
    assert summary["profit_units"] == .83
    assert summary["roi"] == .83
    rows = [
        {"event_id": f"event-{i}", "scheduled_at": scheduled, "market_publications": [pub]}
        for i, pub in enumerate([win, refunded, boolean_void])
    ]
    overall = betting_performance(rows)["overall"]
    assert (overall["wins"], overall["losses"], overall["voids"]) == (1, 0, 2)
    assert overall["roi"] == .83
    windows, _ = performance_windows([], rows, now=datetime(2026, 9, 27, tzinfo=timezone.utc))
    assert windows["3"]["betting"]["overall"]["roi"] == .83
    assert [win, refunded, boolean_void] == before  # ledger is immutable
