import datetime as dt

import numpy as np
import pandas as pd

import apish_player_profiles as prof
import backtest_ta_year_end_elo as bt


def payload(name="Adam Brown"):
    return {"player": {"name": name}, "sections": [{"id": "year-end-rankings", "columns": ["Year", "Elo", "hElo", "cElo"],
            "rows": [["2024", "1900", "1950", ""], {"Year": 2023, "Elo": 1800}, ["Current", "2000", "2000", "2000"]]}]}


def test_year_end_parsing_and_gap():
    y = bt.year_end(payload())
    assert y == {2024: {"elo": 1900, "hard": 1950}, 2023: {"elo": 1800}}
    assert abs(bt.gap(y[2024], y[2023], "Hardcourt outdoor") - 125 * bt.SCALE) < 1e-9
    assert bt.gap(y[2024], y[2023], "clay") == 100 * bt.SCALE  # no clay value -> overall


def test_collect_persists_skips_archived_and_caps():
    saved, seen = {}, []
    wanted = [("atp", str(i), "Adam Brown") for i in range(60)] + [("atp", "x", "Brown A.")]

    def get(key, player, tour):
        seen.append(player)
        return payload("Other Person" if len(seen) == 1 else "Adam Brown"), "ok"
    r = prof.collect("k", wanted, {"0": {}}, {}, 30, get, lambda p, o: saved.update(o["players"]))
    assert r["calls"] == len(seen) == 30 and len(saved) == 30
    assert r["counts"]["already_archived"] == r["counts"]["wrong_player"] == r["counts"]["unresolvable_name"] == 1

    def stop(*_):
        raise prof.Stop("HTTP_402")
    assert prof.collect("k", wanted, {}, {}, 30, stop, None)["counts"] == {"stopped_HTTP_402": 1}


def test_choice_uses_season_start_not_current_rank():
    row = lambda m, pid: {"day": dt.date(2024, m, 5), "group": "main tour", "tour": "atp", "p": ((pid, "A B"), ("z", "C D"))}
    assert {p for _, p, _ in prof.choose([row(1, "a"), row(7, "summer")], 5)} == {"a", "z"}


def synthetic(signal):
    rng = np.random.default_rng(1)
    n = 12000
    base, g = rng.normal(0, 1, n), rng.normal(0, 1, n)
    y = rng.random(n) < 1 / (1 + np.exp(-(base + signal * g)))
    return pd.DataFrame({"season": np.repeat(bt.SEASONS, n // 4), "tour": "atp", "group": "main tour", "gap": g,
                         "target": y.astype(int), "p0": 1 / (1 + np.exp(-base)),
                         "day": [f"2024-01-{1 + i % 28:02d}" for i in range(n)]})


def test_verdict_finds_real_signal_and_rejects_noise():
    assert bt.evaluate(synthetic(0.5))["verdict"] == "KEEP_CANDIDATE"
    assert bt.evaluate(synthetic(0.0))["verdict"] != "KEEP_CANDIDATE"
