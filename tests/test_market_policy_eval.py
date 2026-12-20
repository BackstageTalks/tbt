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
    return [{"event_id": "1", "scheduled_at": iso(start), "result": {"winner_id": "a", "correct": True}}]


def snap(at=0, captured=-0.1, **extra):
    return {"generated_at": iso(at), "rows": [{
        "event_id": "1", "tour": "ATP", "competition": "Challenger", "tournament": "X",
        "player1": {"id": "a", "name": "Jan Novak", "probability": 0.7},
        "player2": {"id": "b", "name": "Petr Svoboda", "probability": 0.3},
        "two_way_market": {"player1_implied_probability": 0.6, "player1_odds": 1.6, "player2_odds": 2.4,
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


def test_first_prestart_price_and_raw_model_kept():
    settled = e.results(ledger())
    assert e.decisions([snap(5)], settled) == []                 # after start
    assert e.decisions([snap(0, captured=1)], settled) == []      # price from the future
    rows = e.decisions([snap(1), snap(0)], settled)
    assert len(rows) == 1 and rows[0]["at"] == e.ts(iso(0))
    blended = snap(0, market_blend={"model_probability": 0.65, "model_winner_id": "b"})
    assert e.decisions([blended], settled)[0]["model"] == pytest.approx(0.35)


def test_movement_orientation_and_availability():
    rows = e.decisions([snap()], e.results(ledger()))
    e.movement(rows, [board()])
    assert rows[0]["move"] > 0.2                                  # price of player1 shortened
    late = board()
    late["finished_at_utc"] = iso(0.1)
    rows = e.decisions([snap()], e.results(ledger()))
    e.movement(rows, [late])
    assert rows[0]["move"] is None                               # not readable at the decision
    late["checkpoints"] = [{"slots": 2, "available_at": iso(-0.9)}]
    e.movement(rows, [late])
    assert rows[0]["move"] > 0.2


def synthetic(days, per_day=60):
    rng, rows = np.random.default_rng(1), []
    for day in range(days):
        for _ in range(per_day):
            p = float(rng.uniform(0.1, 0.9))
            rows.append({"at": e.ts(iso(24 * day)), "fair": p, "model": float(np.clip(p + rng.normal(0, 0.2), .05, .95)),
                         "o1": 0.95 / p, "o2": 0.95 / (1 - p), "win": float(rng.random() < p), "move": 0.1,
                         "move_pp": 0.03, "tour": "ATP", "level": "ITF", "utr": False})
    return rows


def test_metrics_hidden_until_minimums_then_window_closes():
    early = e.evaluate(synthetic(27), CONFIG)
    assert early["status"] == "COLLECTING" and "tests" not in early and "all_singles" not in early
    done, later = e.evaluate(synthetic(28), CONFIG), e.evaluate(synthetic(35), CONFIG)
    assert done["status"] == "READY" and done["closed_on"] == "2027-01-17"
    assert later == done                                         # no second look
    assert done["tests"]["B-A"]["log_loss_pass"] is True
    assert set(done["all_singles"]) == set("ABCDE")


def test_missing_movement_falls_back_and_holm():
    rows = synthetic(1, 5)
    for r in rows:
        r["move"] = None
    p = e.policies(rows, CONFIG["weights"])
    assert np.array_equal(p["C"], p["B"]) and np.array_equal(p["D"], p["B"])
    assert e.holm({"x": 0.01, "y": 0.04}) == {"x": 0.02, "y": 0.04}


def test_registered_blend_is_shared():
    c = json.loads((ROOT / "scripts/blend_shadow_config.json").read_text())["coefficients"]
    assert CONFIG["weights"]["E"] == c
