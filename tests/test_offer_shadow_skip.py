"""Private measurement: which live TOP picks would two skip rules have removed."""
from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from test_market_blend import ON, row as blend_row, sections
from test_offer_shadow_market import pick
from tbt.services import offer_shadow as osh

DAY = datetime(2026, 12, 24, 6, tzinfo=timezone.utc)


def history(row, mine, other):
    for key, (elo, surface, rest, matches) in (("player1", mine), ("player2", other)):
        row[key]["presentation"] = {"history_matches": matches, "context": {
            "overall_elo": elo, "surface_elo": surface, "rest_days": rest}}
    return row


EVEN = (1700, 1700, 3, 100)


def test_long_break_many_matches_and_low_elo_raise_the_risk():
    base = osh.history_risk(*[history(pick(), EVEN, EVEN)] * 2)
    assert base == pytest.approx((.056 + .095) * .3228, abs=1e-3)      # Elo 50 %, market 58 %
    for worse in ((1600, 1700, 3, 100), (1700, 1600, 3, 100), (1700, 1700, 30, 100), (1700, 1700, 3, 400)):
        assert osh.history_risk(*[history(pick(), worse, EVEN)] * 2) > base
    assert osh.history_risk(*[history(pick(), (1700, 1700, 30, 400), EVEN)] * 2) >= osh.HISTORY_SKIP


def test_the_selected_side_counts_not_the_first_player():
    r = history(pick(), EVEN, (1700, 1700, 30, 400))
    r["betting"]["selection_id"] = "b"
    assert osh.history_risk(r, r) >= osh.HISTORY_SKIP


@pytest.mark.parametrize("break_it", [
    lambda r: r["player2"].pop("presentation"),
    lambda r: r["player1"]["presentation"]["context"].update(rest_days=None),
    lambda r: r["betting"].update(fair_implied_probability=.49),
    lambda r: r["betting"].update(captured_at="2026-12-24T12:01:00+00:00"),
])
def test_missing_evidence_is_in_neither_half(break_it):
    r = history(pick(), EVEN, EVEN)
    break_it(r)
    assert osh.history_risk(r, r) is None
    out = osh.skip_rows([r], {"1": r})
    assert out["top_history_skip"] == out["top_history_keep"] == []


def test_fall_of_the_market_chance():
    r = pick()
    assert osh.implied_drop(r, r) is None
    r["match_winner_market"].update(player1_opening_odds=1.40, player2_opening_odds=3.0)
    assert osh.implied_drop(r, r) == pytest.approx((1 / 1.4) / (1 / 1.4 + 1 / 3) - .58)
    r["match_winner_market"].update(player1_t24_odds=1.62, player2_t24_odds=2.30)      # the 24 h quote comes first
    assert osh.implied_drop(r, r) < osh.DROP_SKIP
    assert [len(v) for k, v in osh.skip_rows([r], {"1": r}).items() if "drop" in k] == [0, 1]


def test_live_picks_are_split_settled_and_unchanged():
    risky, calm = blend_row("r", .72, .60), blend_row("c", .72, .60)
    for r, mine in ((risky, (1700, 1700, 30, 400)), (calm, (1800, 1800, 2, 100))):
        history(r, mine, EVEN)
    before = deepcopy([risky, calm])
    live = sections([risky, calm], ON)["top_daily_picks"]
    out = osh.skip_rows(live, {str(r["event_id"]): r for r in (risky, calm)})
    assert [risky, calm] == before
    assert sections([risky, calm], ON)["top_daily_picks"] == live
    ids = {k: [r["event_id"] for r in v] for k, v in out.items() if "history" in k}
    assert ids == {"top_history_skip": [str(risky["event_id"])], "top_history_keep": [str(calm["event_id"])]}
    assert not any(r["published"] for rows in out.values() for r in rows)


def test_capture_and_month_report(monkeypatch):
    a, b = history(pick(), (1700, 1700, 30, 400), EVEN), history(pick("2"), (1800, 1800, 2, 100), EVEN)
    real = osh.skip_rows
    monkeypatch.setattr(osh, "skip_rows", lambda cards, by_event: real([a, b], by_event))
    capture = osh.build_offer_shadow([a, b], observed_at=DAY, public_offer_day="2026-12-24")
    matches = [SimpleNamespace(is_completed=True, match_id="m" + e, player1_id="a", player2_id="b", winner_id=w)
               for e, w in (("1", "b"), ("2", "a"))]
    out = osh.settle_month({"snapshots": [{"offer_shadow": capture}]}, matches,
                           asof=datetime(2026, 12, 25, tzinfo=timezone.utc))
    got = {k: (v["settled"], v["correct"]) for k in ("top_history_skip", "top_history_keep") for v in out["variants"][k].values()}
    assert got == {"top_history_skip": (1, 0), "top_history_keep": (1, 1)}
    labels = {r["variant"]: r["label"] for r in osh.summarize({"2026-12": out})["rows"]}
    assert "PRESKOČIŤ" in labels["top_history_skip"]
