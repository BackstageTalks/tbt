"""Does Tennis Abstract year-end surface Elo add to BlinQ at the start of a season?

Read-only. For each season S the champion configuration is refitted on matches before
October S-1, calibrated on Oct-Dec S-1 and scored on Jan-Mar S. A symmetric one-feature
correction (Elo gap from 31 Dec S-1) is fitted on earlier seasons only and compared with
the same correction without it. Verdict rule fixed in advance: pooled day-cluster 95%
interval of the log-loss change below zero = KEEP_CANDIDATE.
"""
from __future__ import annotations

import argparse
import gc
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

SEASONS = (2023, 2024, 2025, 2026)
SCALE = math.log(10) / 400
# Champion inputs newer than the persisted training table: left out of both arms and reported.
TABLE_GAPS = {"atp_surface_opponent_form_diff"}


def year_end(payload):
    """year -> {elo, hard, clay, grass} from a profile; labels that are not years are ignored."""
    out = {}
    for s in payload.get("sections") or []:
        if s.get("id") != "year-end-rankings":
            continue
        cols = [str(c) for c in s.get("columns") or []]
        for row in s.get("rows") or []:
            row = row if isinstance(row, dict) else dict(zip(cols, row))
            year = str(row.get("Year") or "").strip()
            if not (year.isdigit() and len(year) == 4):
                continue
            values = {}
            for name, col in (("elo", "Elo"), ("hard", "hElo"), ("clay", "cElo"), ("grass", "gElo")):
                try:
                    v = float(str(row.get(col)).replace(",", ""))
                except ValueError:
                    continue
                if 500 < v < 3500:
                    values[name] = v
            if "elo" in values:
                out[int(year)] = values
    return out


def gap(a, b, surface):
    """Player-1 minus player-2 log-odds from half overall, half surface Elo."""
    s = str(surface or "").lower()
    s = "clay" if "clay" in s else "grass" if "grass" in s else "hard"
    f = lambda r: 0.5 * r["elo"] + 0.5 * r.get(s, r["elo"])
    return (f(a) - f(b)) * SCALE


def logit(p):
    p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def fit(x, y, iterations=50):
    """Symmetric logistic regression: no intercept, tiny ridge, Newton steps."""
    w = np.zeros(x.shape[1])
    w[0] = 1.0
    for _ in range(iterations):
        p = 1 / (1 + np.exp(-x @ w))
        step = np.linalg.solve((x * (p * (1 - p))[:, None]).T @ x + 1e-6 * np.eye(len(w)), x.T @ (y - p))
        w += step
        if np.abs(step).max() < 1e-9:
            break
    return w


def loss(p, y):
    p = np.clip(p, 1e-9, 1 - 1e-9)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def compare(p0, p1, y, day, seed=7, draws=2000):
    d = loss(p1, y) - loss(p0, y)
    _, code = np.unique(day, return_inverse=True)
    total, n = np.bincount(code, d), np.bincount(code)
    pick = np.random.default_rng(seed).integers(0, len(n), (draws, len(n)))
    boot = total[pick].sum(1) / n[pick].sum(1)
    return {"n": len(y), "log_loss": [round(float(loss(p, y).mean()), 5) for p in (p0, p1)],
            "log_loss_change": round(float(d.mean()), 5),
            "ci95_by_day": [round(float(v), 5) for v in np.percentile(boot, [2.5, 97.5])],
            "accuracy": [round(float(((p >= .5) == y).mean()), 4) for p in (p0, p1)],
            "picks_changed": int(((p0 >= .5) != (p1 >= .5)).sum())}


def evaluate(frame):
    """frame: season, day, tour, group, p0, gap, target (only matches with both Elos)."""
    out, pooled = {"by_season": {}}, []
    for s in SEASONS[1:]:
        past, now = frame[frame.season < s], frame[frame.season == s]
        if len(past) < 200 or len(now) < 50:
            out["by_season"][str(s)] = {"skipped": [len(past), len(now)]}
            continue
        y = past.target.to_numpy(float)
        x, xn = logit(past.p0), logit(now.p0)
        w0, w1 = fit(x[:, None], y), fit(np.c_[x, past.gap], y)
        now = now.assign(q0=1 / (1 + np.exp(-xn * w0[0])),
                         q1=1 / (1 + np.exp(-(np.c_[xn, now.gap] @ w1))))
        out["by_season"][str(s)] = {**compare(now.q0.to_numpy(), now.q1.to_numpy(), now.target.to_numpy(float), now.day),
                                    "weights_without_with": [[round(float(v), 3) for v in w] for w in (w0, w1)]}
        pooled.append(now)
    if not pooled:
        return {**out, "verdict": "INSUFFICIENT_DATA"}
    a = pd.concat(pooled)
    cut = lambda m: compare(a.q0[m].to_numpy(), a.q1[m].to_numpy(), a.target[m].to_numpy(float), a.day[m]) if m.sum() > 50 else {"n": int(m.sum())}
    out["pooled"] = cut(np.ones(len(a), bool))
    sure = np.maximum(a.q0, 1 - a.q0)
    out["slices"] = {"atp": cut(a.tour == "atp"), "wta": cut(a.tour == "wta"), "main_tour": cut(a.group == "main tour"),
                     "january": cut(pd.to_datetime(a.day).dt.month == 1), "model_55_to_70": cut((sure >= .55) & (sure < .70))}
    lo, hi = out["pooled"]["ci95_by_day"]
    out["verdict"] = "KEEP_CANDIDATE" if hi < 0 else "DROP" if out["pooled"]["log_loss_change"] >= 0 or lo > 0 else "HOLD_RESEARCH"
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--history", type=Path, required=True)
    ap.add_argument("--work", type=Path, required=True)
    a = ap.parse_args()
    from apish_cdb_pilot import load
    from apish_player_profiles import REPO, archived
    from audit_court_speed_ablation import _download_verified_table, _fit_arm
    from release_store import ReleaseStore
    from tbt.models.artifact import load_model
    from tbt.models.feature_builder import stable_hash

    elo = {pid: year_end(r["payload"]) for pid, r in archived().items() if r["status"] == "ok"}
    rows = {str(r["id"]): r for r in load(a.history, SEASONS[0])
            if r["day"].month <= 3 and r["day"].year in SEASONS and r["group"] != "ITF"}
    table, _ = _download_verified_table(REPO, a.work / "table")
    table["match_id"] = table.match_id.astype(str)
    when = pd.to_datetime(table.scheduled_at, utc=True)
    table = table[when >= "2021-01-01"].copy()
    when = pd.to_datetime(table.scheduled_at, utc=True)
    ReleaseStore(REPO, "tbt-model-production-v1", a.work / "champion").download(
        extra_names=("model.joblib", "training_report.json"), required_names=("model.joblib", "training_report.json"))
    champion = load_model(str(a.work / "champion/model.joblib"))
    absent = set(champion.feature_names) - set(table.columns)
    if absent - TABLE_GAPS:
        raise SystemExit(f"training table misses champion inputs: {sorted(absent - TABLE_GAPS)}")
    features = [f for f in champion.feature_names if f not in absent]
    parts, coverage = [], {}
    for s in SEASONS:
        cut = [pd.Timestamp(x, tz="UTC") for x in (f"{s-1}-10-01", f"{s}-01-01", f"{s}-04-01")]
        test = table[(when >= cut[1]) & (when < cut[2]) & table.match_id.isin(rows.keys())]
        got = []
        for mid, target, surface in zip(test.match_id, test.target, test.surface):
            r = rows[mid]
            one, two = (r["p"][1][0], r["p"][0][0]) if stable_hash(mid) % 2 else (r["p"][0][0], r["p"][1][0])
            if int(r["winner"] == one) != int(target):
                raise SystemExit("orientation disagrees with training target")
            e1, e2 = elo.get(one, {}).get(s - 1), elo.get(two, {}).get(s - 1)
            got.append((str(r["day"]), r["group"], gap(e1, e2, surface) if e1 and e2 else np.nan))
        keep = np.array([g[2] == g[2] for g in got], bool)
        coverage[str(s)] = {"jan_mar_matches": len(test), "both_elo": int(keep.sum())}
        if keep.sum() < 50:
            continue
        model, p = _fit_arm(champion, table[when < cut[0]], table[(when >= cut[0]) & (when < cut[1])], test,
                            features)
        f = pd.DataFrame({"season": s, "tour": test.tour.to_numpy(), "target": test.target.to_numpy(), "p0": p,
                          "day": [g[0] for g in got], "group": [g[1] for g in got], "gap": [g[2] for g in got]})
        parts.append(f[keep])
        print("SEASON_FITTED", s, coverage[str(s)], flush=True)
        del model
        gc.collect()
    result = {"players_with_year_end_elo": sum(bool(v) for v in elo.values()), "coverage": coverage,
              "champion": champion.version, "inputs_left_out_of_both_arms": sorted(absent),
              "table_last_match": str(when.max())}
    result.update(evaluate(pd.concat(parts, ignore_index=True)) if parts else {"verdict": "INSUFFICIENT_DATA"})
    print("TA_YEAR_END_ELO_BACKTEST")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
