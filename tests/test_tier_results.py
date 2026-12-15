from datetime import datetime, timezone
from types import SimpleNamespace
import pytest
from tbt.services.offer_shadow import _digest
from tbt.services.tier_results import observations, metrics, rolling


def test_day_bootstrap_drawdown_buckets():
    rows = [[86400*i, "ATP 500", "top", price, result, None, i]
            for i, (price, result) in enumerate([(2, True), (1.7, False), (1.4, False),
                                                  (3, True), (2, None)])]
    m = metrics(rows, 14)
    assert m["n"] == 4 and m["drawdown"] == 2 and m["coverage"] == .8
    assert m["lower"] == -1 and m["roi"] == .25 and m["clv"] is None
    assert m["buckets"]["1.70–2.20"]["n"] == 2
    assert m["series"][-1][1] == 1
    assert metrics(rows[:1], 14)["lower"] is None


def test_prestart_close_and_identity():
    t = lambda h: f"2026-01-02T{h}:00:00+00:00"
    now = datetime(2026, 1, 3, tzinfo=timezone.utc)
    match = SimpleNamespace(match_id="m", scheduled_at=t(13), player1_id="a", player2_id="b",
                            winner_id="b", is_completed=True, tournament_level="Challenger")
    row = dict(match_id="m", event_id="e", section="value", selected_player_id="a",
               player1_id="b", player2_id="a", scheduled_at=t(13), odds=2.2, provider_id=1)
    cap = dict(public_offer_day="2026-01-02", captured_at=t(10), schema=1,
               variants={"tier_baseline": [row, row]})
    cap["sha256"] = _digest(cap)
    snaps = [{"offer_shadow": cap}] + [dict(generated_at=t(h), rows=[dict(
        event_id="e", player2={"id": "a"}, two_way_market=dict(provider_id=1,
        captured_at=t(h), player2_odds=price))]) for h, price in [(12, 2), (14, 3)]]
    rows = list(observations({"snapshots": snaps}, [match], now))
    m = rolling({"jan": {"tier_rows": rows}}, now)[0]["windows"]["14"]
    assert m["clv"] == pytest.approx(.1) and m["n"] == 1 and m["roi"] == -1
    match.scheduled_at = t(10)
    assert not list(observations({"snapshots": snaps}, [match], now))


def test_month_roundtrip(monkeypatch):
    from tbt.services import admin_storage, offer_shadow
    entities = []
    table = SimpleNamespace(upsert_entity=lambda entity, mode: entities.append(entity),
                            query_entities=lambda query: entities)
    monkeypatch.setattr(admin_storage, "_table", lambda name: table)
    report = dict(schema=1, variants={}, tier_rows=[[i, "ATP 250", "top", 2, True, None, str(i)]
                                                    for i in range(18000)])
    offer_shadow.save_month("2026-10", report)
    assert "tiers1" in entities[0]
    assert offer_shadow.load_months()["2026-10"] == report


@pytest.mark.parametrize("market,side,stat", [("games","over","total_games"), ("sets","under","total_sets"),
                                               ("aces","over","p2_aces"), ("double_faults","under","p2_double_faults")])
def test_total_side(market, side, stat):
    from tbt.services.tier_results import totals, quote_snapshot
    start = "2026-12-01T10:00:00Z"
    sources = {"e": dict(player1={"id": "a"}, player2={"id": "b"}, id="m", scheduled_at=start)}
    pick = dict(event_id="e", provider_id=1, scheduled_at=start, market=market, ou_side=side, odds=1.8, market_line=3.5,
                selection_id="b" if stat.startswith("p2") else f"{market}:{side}:3.5")
    rows = list(totals([pick], sources))
    cap = dict(public_offer_day="2026-12-01", captured_at="2026-12-01T09:00:00Z", schema=1,
               variants={"tier_baseline": rows})
    cap["sha256"] = _digest(cap)
    match = SimpleNamespace(match_id="m", scheduled_at=start, player1_id="a", player2_id="b",
                            winner_id="b", is_completed=True, stats={stat: 4})
    now = datetime(2026, 12, 2, tzinfo=timezone.utc)
    stamp = "2026-12-01T09:30:00+00:00"
    later = dict(pick, odds=1.5, captured_at=stamp)
    quotes = quote_snapshot([later, dict(later, market_line=4.5, odds=2.1)], datetime.fromisoformat(stamp))
    snaps = [{"offer_shadow": cap}, {"generated_at": stamp, "tier_quotes": quotes}]
    result = list(observations({"snapshots": snaps}, [match], now))
    assert result[0][5] == pytest.approx(.2)
    assert result[0][4] == (side == "over")
