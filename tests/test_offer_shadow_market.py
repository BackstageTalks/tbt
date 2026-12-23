"""Private measurement: market favourite leads, the model only removes picks."""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_market_blend import ON, row as blend_row, sections
from test_offer_shadow_itf_w35 import _pick
from tbt.services import offer_shadow as osh


def pick(event="1", *, model=.55, fair=.58, odds=1.62, other=2.30, **changes):
    r = _pick(event_id=event, id="m" + event, competition="Challenger", tour="ATP",
              tournament="Challenger Test", odds=odds, model_probability=model,
              blinq_probability=model, fair_implied_probability=fair, **changes)
    r["player1"]["probability"], r["player2"]["probability"] = model, 1 - model
    r["match_winner_market"] = {"player1_odds": odds, "player2_odds": other, "provider_id": 1}
    return r


def test_market_leads_and_the_model_only_filters():
    agree, against = pick(), pick("2", model=.56, fair=.42, odds=2.25, other=1.61)
    before = deepcopy([agree, against])
    picks, refused = osh.market_rows([agree, against])
    assert [agree, against] == before
    assert [(r["event_id"], r["selected_player_id"], r["odds"]) for r in picks] == [("1", "a", 1.62)]
    assert [(r["event_id"], r["selected_player_id"], r["odds"]) for r in refused] == [("2", "b", 1.61)]
    assert refused[0]["probability"] == pytest.approx(.58)


def test_five_a_day_by_market_probability():
    rows = [pick(str(i), model=.75 - i / 50, fair=.551 + i / 200) for i in range(7)]
    picks, _ = osh.market_rows(rows)
    assert [r["event_id"] for r in picks] == ["6", "5", "4", "3", "2"]


@pytest.mark.parametrize("changes", [
    {"fair": .549}, {"odds": 1.49}, {"captured_at": "2026-12-24T12:01:00+00:00"},
    {"competition": "ITF Men", "tournament": "ITF M25 Test"},
])
def test_guards_stay(changes):
    r = pick(**{k: v for k, v in changes.items() if k in {"fair", "odds", "captured_at"}})
    r.update({k: v for k, v in changes.items() if k in {"competition", "tournament"}})
    assert osh.market_rows([r]) == ([], [])


def test_capture_settles_picks_and_refused_separately():
    capture = osh.build_offer_shadow(
        [pick(), pick("2", model=.56, fair=.42, odds=2.25, other=1.61)],
        observed_at=datetime(2026, 12, 24, 6, tzinfo=timezone.utc), public_offer_day="2026-12-24")
    matches = [SimpleNamespace(is_completed=True, match_id=m, player1_id="a", player2_id="b", winner_id="a")
               for m in ("m1", "m2")]
    out = osh.settle_month({"snapshots": [{"offer_shadow": capture}]}, matches,
                           asof=datetime(2026, 12, 25, tzinfo=timezone.utc))["variants"]
    got = {k: (v["settled"], v["correct"]) for k in ("top_market", "top_market_refused") for v in out[k].values()}
    assert got == {"top_market": (1, 1), "top_market_refused": (1, 0)}


def test_published_top_card_carries_the_marker_the_web_reads():
    card = sections([blend_row("w", .72, .60)], ON)["top_daily_picks"][0]
    app = (Path(__file__).resolve().parents[1] / "web/app.js").read_text(encoding="utf-8")
    assert f"selection_tier==='{card['selection_tier']}'?Number(row?.blend_probability)" in app
    assert 0 < card["blend_probability"] < card["probability"]
