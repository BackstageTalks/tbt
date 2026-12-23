import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "api")]
import market_policy_eval as e  # noqa: E402

T = datetime(2026, 12, 21, 8, 0, tzinfo=timezone.utc)
CONFIG = json.loads(e.CONFIG.read_text())


def iso(hours):
    return (T + timedelta(hours=hours)).isoformat()


def ledger(start=4):
    return [{"event_id": "1", "scheduled_at": iso(start), "player1": {"id": "a"}, "player2": {"id": "b"}, "result": {"winner_id": "a", "correct": True}}]


def snap(at=0, captured=-0.1, **extra):
    return {"generated_at": iso(at), "rows": [{
        "event_id": "1", "scheduled_at": iso(4), "tour": "ATP", "competition": "Challenger", "tournament": "X",
        "player1": {"id": "a", "name": "Jan Novak", "probability": 0.7},
        "player2": {"id": "b", "name": "Petr Svoboda", "probability": 0.3},
        "two_way_market": {"player1_implied_probability": 0.6, "player2_implied_probability": 0.4, "player1_odds": 1.6, "player2_odds": 2.4,
                           "captured_at": iso(captured)}, **extra}]}


def board(checkpoints=None):
    meta = {"commence_time": iso(4), "home_team": "Petr Svoboda", "away_team": "Jan Novak"}
    def quote(name, price, at):
        return ["9", "pinnacle", "h2h", name, None, price, iso(at)]
    out = {"events": {"9": meta}, "base": [quote("P. Svoboda", 100, -3), quote("J. Novak", -120, -3)],
           "changes": [quote("J. Novak", -200, -1), quote("P. Svoboda", 160, -1)],
           "snapshots": [{"at": iso(-3), "ok": True}, {"at": iso(-1), "ok": True}], "finished_at_utc": iso(-0.5)}
    if checkpoints:
        out["checkpoints"] = checkpoints
    return out


def test_first_prestart_price_fallback_and_raw_model():
    assert e.decisions([snap(5)]) == ([], {"started": 1})
    (row,), _ = e.decisions([snap(0, captured=1)])               # price from the future: kept, unpriced
    assert row["fair"] is None and row["model"] == 0.7
    (row,), _ = e.decisions([snap(1), snap(0)])
    assert row["at"] == e.ts(iso(0)) and row["fair"] == 0.6
    (row,), _ = e.decisions([snap(0, two_way_market=None), snap(1)])
    assert row["at"] == e.ts(iso(1)) and row["fair"] == 0.6       # first priced row wins
    (row,), _ = e.decisions([snap(0, market_blend={"model_probability": 0.65, "model_winner_id": "b"})])
    assert row["model"] == pytest.approx(0.35)


@pytest.mark.parametrize("bad", [
    {"player2": {"id": "a", "name": "Petr Svoboda", "probability": 0.3}},
    {"player2": {"id": "b", "name": "Petr Svoboda", "probability": 0.4}},
    {"player2": {"id": "b", "name": "Petr Svoboda / Jan Maly", "probability": 0.3}},
    {"prediction_family": "doubles"}, {"scheduled_at": None}])
def test_invalid_rows_are_rejected(bad):
    assert e.decisions([snap(0, **bad)])[0] == []


def test_settlement_checks_identity_and_real_start():
    rows, _ = e.decisions([snap()])
    assert e.settle(rows, e.results(ledger()))[0][0]["win"] == 1.0
    assert e.settle(rows, {"1": ("zzz", e.ts(iso(4)), {"a", "b"})})[1:] == (1, 0)
    assert e.settle(rows, {"1": ("a", e.ts(iso(-1)), {"a", "b"})})[1:] == (0, 1)


def test_replaced_opponent_and_disputed_rows_never_settle():
    rows, _ = e.decisions([snap()])
    (row,) = ledger()
    assert e.settle(rows, e.results([{**row, "player2": {"id": "c"}}]))[1:] == (1, 0)
    assert e.results([{**row, "settlement_quarantine": {"reason": "x"}}]) == {}
    assert e.results([{**row, "excluded_reason": "x"}]) == {}


def moved(snapshot):
    rows, _ = e.decisions([snap()])
    e.movement(rows, [snapshot])
    return rows[0]["move"]


def test_movement_needs_verified_availability():
    assert moved(board()) is None                                # finished_at_utc is not evidence
    assert moved({**board(), "committed_at": e.ts(iso(-0.4))}) > 0.2     # player1 shortened
    assert moved({**board(), "committed_at": e.ts(iso(0.1))}) is None
    assert moved(board([{"slots": 2, "available_at": iso(-0.9)}])) > 0.2


def test_both_sides_of_one_response_move_together():
    one = {**board(), "committed_at": e.ts(iso(-0.4))}
    other = {**one, "changes": one["changes"][::-1]}
    assert moved(one) == moved(other)
    p = lambda o1, o2: (1 / o1) / (1 / o1 + 1 / o2)
    assert moved(one) == pytest.approx(e.logit(p(1.5, 2.6)) - e.logit(p(1 + 100 / 120, 2.0)), abs=1e-3)


def test_price_after_closing_keeps_the_frozen_sample():
    rows, results = synthetic(29, unpriced=1)
    _, manifest = e.evaluate(rows, {}, CONFIG, "2027-01-18")
    late = next(r for r in rows if r["fair"] is None and e.decision_days([r])[0] == "2027-01-17")
    priced = {**late, "at": late["at"] + 30 * 3600, "fair": 0.5, "o1": 1.9, "o2": 1.9, "first": late}
    again = [priced if r is late else r for r in rows]
    assert e.evaluate(again, results, CONFIG, "2027-02-10", manifest)[0]["status"] == "READY"
    (row,), _ = e.decisions([snap(0, two_way_market=None), snap(1)])
    assert row["first"]["at"] == e.ts(iso(0)) and row["first"]["fair"] is None


def test_unresolved_pick_keeps_its_place():
    rows, _ = synthetic(1, 3)
    rows = [{**r, "win": w, "o1": 1.6, "o2": 2.4} for r, w in zip(rows, (np.nan, 1.0, 0.0))]
    p, days = np.array([0.9, 0.8, 0.7]), e.decision_days(rows)
    out = e.daily(rows, p, days, top=2, low=1.5)
    assert (out["n"], out["unresolved"], out["hit"]) == (1, 1, 1.0)


def test_commit_times_use_last_write():
    text = "@2026-12-21T08:00:00Z\n\nx/2026-12-21/08-1.json.gz\n@2026-12-21T08:15:00Z\n\nx/2026-12-21/08-1.json.gz\n"
    assert e.commit_times(text) == {"2026-12-21/08-1.json.gz": e.ts("2026-12-21T08:15:00Z")}


def synthetic(days, per_day=60, unpriced=0):
    rng, rows, results = np.random.default_rng(1), [], {}
    for day in range(days):
        for i in range(per_day + unpriced):
            p, at, event = float(rng.uniform(0.1, 0.9)), e.ts(iso(24 * day)), f"{day}-{i}"
            price = i < per_day
            rows.append({"event": event, "ids": ("a", "b"), "at": at, "fair": p if price else None,
                         "model": float(np.clip(p + rng.normal(0, 0.2), .05, .95)),
                         "o1": 0.95 / p, "o2": 0.95 / (1 - p), "move": 0.1 if price else None,
                         "move_pp": 0.03 if price else None, "tour": "ATP", "level": "ITF", "utr": False})
            results[event] = ("a" if rng.random() < p else "b", at + 3600, {"a", "b"})
    return rows, results


def test_closing_ignores_results_and_unfinished_day():
    rows, results = synthetic(35)
    early, manifest = e.evaluate(rows, results, CONFIG, "2027-01-17")       # 28th day still open
    assert early["status"] == "COLLECTING" and manifest is None and "priced_singles" not in early
    first, manifest = e.evaluate(rows, {}, CONFIG, "2027-01-18")
    assert first["status"] == "FROZEN_STORE_MANIFEST" and first["closed_on"] == "2027-01-17"
    waiting, _ = e.evaluate(rows, {}, CONFIG, "2027-01-18", manifest)
    assert waiting["status"] == "WAITING_FOR_RESULTS" and "priced_singles" not in waiting
    done, _ = e.evaluate(rows, results, CONFIG, "2027-02-10", manifest)
    assert done["status"] == "READY" and done["closed_on"] == "2027-01-17"
    assert done["priced_singles"]["tests"]["B-A"]["log_loss_pass"] is True
    assert "Not the production selector" in done["simplified_lists"]["warning"]
    changed, _ = e.evaluate(rows[1:], results, CONFIG, "2027-02-10", manifest)
    assert changed["status"] == "UNIVERSE_CHANGED" and "priced_singles" not in changed


def test_full_branch_includes_unpriced_fallback():
    rows, results = synthetic(29, unpriced=20)
    _, manifest = e.evaluate(rows, results, CONFIG, "2027-01-18")
    done, _ = e.evaluate(rows, results, CONFIG, "2027-01-18", manifest)
    assert done["priced_singles"]["n"] == 28 * 60 and done["all_singles_with_fallback"]["n"] == 28 * 80
    assert done["coverage"]["priced"] == 0.75


def test_missing_movement_falls_back_and_holm():
    rows, _ = synthetic(1, 5, unpriced=2)
    for r in rows:
        r["move"] = None
    p = e.policies(rows, CONFIG["weights"])
    assert np.array_equal(p["C"], p["B"]) and np.array_equal(p["D"], p["B"])
    assert all(np.array_equal(p[k][5:], p["A"][5:]) for k in "BCDE")
    assert e.holm({"x": 0.01, "y": 0.04}) == {"x": 0.02, "y": 0.04}


def test_registered_blend_is_shared():
    c = json.loads((ROOT / "scripts/blend_shadow_config.json").read_text())["coefficients"]
    assert CONFIG["weights"]["E"] == c


def test_simplified_top_never_uses_odds_below_150():
    rows, _ = synthetic(1, 60)
    rows = [{**r, "win": 1.0, "fair": 0.7, "o1": 1.49} for r in rows]
    p, days = np.full(60, 0.7), e.decision_days(rows)
    assert e.daily(rows, p, days, top=5, low=1.5) == {"n": 0, "unresolved": 0}
    rows[0]["o1"] = 1.5
    assert e.daily(rows, p, days, top=5, low=1.5)["n"] == 1
    assert "top=5, low=1.5" in (ROOT / "scripts/market_policy_eval.py").read_text()


def test_value_coinflip_rule_is_registered():
    rule = CONFIG["value_coinflip"]
    assert rule["min_settled"] == 150 and "mean(odds) <= 0.05" in rule["rule"] and "0.60" in rule["rule"]
    assert "strong & (gap <= 0.05 + 1e-12)" in (ROOT / "scripts/market_policy_eval.py").read_text()
    from tbt.services.market_selection import VALUE_MAX_ODDS_DIFFERENCE
    assert VALUE_MAX_ODDS_DIFFERENCE == 0.05
