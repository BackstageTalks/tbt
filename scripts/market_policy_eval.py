"""Pre-registered, read-only comparison of Match Winner policies (#2505).

Reads local copies of already stored private files and prints aggregates only.
No network, no fitting, no writes to the offer, ledger, model or CDB:

  python scripts/market_policy_eval.py --ledger ledger.json \
      --candidates selection_candidates_*.json.gz --snapshots propline-odds-snapshots

A = champion, B = margin-free market, C = market + movement,
D = model + market + movement, E = blend registered on 2026-12-04 (PR #2507).
Coefficients, window and minimums are frozen in market_policy_eval_config.json.
"""
import argparse
import gzip
import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
from tbt.services.propline_movement import _name, american_to_decimal  # noqa: E402

CONFIG = Path(__file__).with_name("market_policy_eval_config.json")
HOUR = 3600


def ts(value):
    try:
        out = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return out.timestamp() if out.tzinfo else None


def logit(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def sigmoid(z):
    return 1 / (1 + np.exp(-z))


def results(ledger):
    """event -> (winner, earliest known start)."""
    out = {}
    for row in ledger:
        res = row.get("result") or {}
        if res.get("winner_id") and res.get("correct") is not None:
            starts = [ts(x) for x in (res.get("scheduled_at"), row.get("scheduled_at"),
                                      row.get("original_scheduled_at")) if x]
            out[str(row["event_id"])] = (str(res["winner_id"]), min(s for s in starts if s))
    return out


def decisions(snapshots, settled):
    """First complete two-way price per event that was stored before its start."""
    rows = {}
    for snap in sorted(snapshots, key=lambda s: ts(s["generated_at"])):
        at = ts(snap["generated_at"])
        for x in snap["rows"]:
            event = str(x["event_id"])
            if event in rows or event not in settled or at >= settled[event][1]:
                continue
            two = x.get("two_way_market") or {}
            p1, p2 = str(x["player1"]["id"]), str(x["player2"]["id"])
            fair, o1, o2 = (two.get(k) for k in ("player1_implied_probability", "player1_odds", "player2_odds"))
            captured = ts(two.get("captured_at"))
            # The raw champion value survives even when the PR #2507 gate is ON.
            kept = x.get("market_blend")
            model = x["player1"]["probability"]
            if kept:
                model = kept["model_probability"]
                model = model if str(kept["model_winner_id"]) == p1 else 1 - model
            if (not fair or not 0 < fair < 1 or not o1 or not o2 or captured is None or captured > at
                    or settled[event][0] not in (p1, p2)):
                continue
            rows[event] = {"event": event, "at": at, "fair": fair, "model": model, "o1": o1, "o2": o2,
                           "names": (_name(x["player1"]["name"]), _name(x["player2"]["name"])),
                           "start": settled[event][1], "win": float(settled[event][0] == p1),
                           "tour": x.get("tour") or "", "level": x.get("competition") or "unknown",
                           "utr": "UTR" in f"{x.get('competition')} {x.get('tournament')}"}
    return list(rows.values())


def same_player(a, b):
    a, b = set(a.split()), set(b.split())
    shared = {w for w in a & b if len(w) > 2}
    rest_a, rest_b = {w[0] for w in a - b}, {w[0] for w in b - a}
    return bool(shared) and (not rest_a or not rest_b or bool(rest_a & rest_b))


def available(snap, seen):
    """When a quote could first be read: its checkpoint, else the final upload."""
    ok = [s for s in snap["snapshots"]]
    for point in snap.get("checkpoints") or []:
        covered = ok[:point["slots"]]
        if covered and seen <= ts(covered[-1]["at"]):
            return ts(point["available_at"])
    return ts(snap["finished_at_utc"]) + 60


def movement(rows, snapshots):
    """Median same-book change (logit, player1 side) known at the decision."""
    by_day = defaultdict(list)
    for row in rows:
        by_day[int(row["start"] // 86400)].append(row)
    series = defaultdict(lambda: defaultdict(list))
    for snap in snapshots:
        link = {}
        for eid, meta in snap["events"].items():
            start = ts(meta.get("commence_time"))
            home, away = _name(meta.get("home_team")), _name(meta.get("away_team"))
            if start is None:
                continue
            hits = []
            for day in (-1, 0, 1):
                for row in by_day.get(int(start // 86400) + day, ()):
                    if abs(row["start"] - start) > 14 * HOUR:
                        continue
                    for flip in (0, 1):
                        if same_player(home, row["names"][flip]) and same_player(away, row["names"][1 - flip]):
                            hits.append((row, flip))
            if len(hits) == 1:
                link[eid] = (*hits[0], home, away)
        state = {}

        def point(eid, book, seen):
            pair = state[eid, book]
            h, a = (american_to_decimal(pair.get(k)) for k in ("h", "a"))
            if not h or not a or not 0.97 < 1 / h + 1 / a < 1.25:
                return
            row, flip = link[eid][:2]
            p = (1 / h) / (1 / h + 1 / a)
            series[row["event"]][book].append((seen, available(snap, seen), 1 - p if flip else p))

        for phase in ("base", "changes"):
            touched = {}
            for quote in snap.get(phase) or []:
                if quote[2] != "h2h" or quote[0] not in link:
                    continue
                _, _, home, away = link[quote[0]]
                name = _name(quote[3])
                is_home, is_away = same_player(name, home), same_player(name, away)
                if is_home == is_away:
                    continue
                state.setdefault((quote[0], quote[1]), {})["h" if is_home else "a"] = quote[5]
                touched[quote[0], quote[1], quote[6]] = True
                if phase == "changes":
                    point(quote[0], quote[1], ts(quote[6]))
            if phase == "base":
                for eid, book, seen in touched:
                    point(eid, book, ts(seen))
        good = [s["at"] for s in snap["snapshots"] if s.get("ok")]
        if good:
            for eid, book in state:
                point(eid, book, ts(good[-1]))
    for row in rows:
        moves = []
        for points in series[row["event"]].values():
            known = sorted(p for p in points if p[1] <= row["at"] and row["at"] - 24 * HOUR <= p[0] < row["start"])
            if known and row["at"] - known[-1][0] <= 8 * HOUR and known[-1][0] - known[0][0] >= HOUR:
                moves.append((float(logit(known[-1][2]) - logit(known[0][2])), known[-1][2] - known[0][2]))
        row["move"] = float(np.median([m[0] for m in moves])) if moves else None
        row["move_pp"] = float(np.median([m[1] for m in moves])) if moves else None


def policies(rows, weights):
    f = np.array([r["fair"] for r in rows])
    m = np.array([r["model"] for r in rows])
    v = np.array([r["move"] or 0.0 for r in rows])
    known = np.array([r["move"] is not None for r in rows])
    out = {"A": m, "B": f}
    for key in "CD":
        w = weights[key]
        p = sigmoid(w["model"] * logit(m) + w["market"] * logit(f) + w["move"] * v)
        out[key] = np.where(known, p, f)       # no usable movement: fall back to B
    w, pick = weights["E"], m >= 0.5
    q = sigmoid(w["model"] * logit(np.maximum(m, 1 - m)) + w["market"] * logit(np.where(pick, f, 1 - f)) + w["intercept"])
    out["E"] = np.where(pick, q, 1 - q)
    return out


def log_loss(p, y):
    p = np.clip(p, 0.001, 0.999)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def correct(p, y):
    return np.where(p == 0.5, 0.5, (p > 0.5) == (y > 0.5)).astype(float)


def day_bootstrap(values, days, draws=10000):
    """(mean, lo95, hi95, one-sided p that the mean is not below zero)."""
    keys = sorted(set(days))
    sums = np.array([values[days == k].sum() for k in keys])
    sizes = np.array([(days == k).sum() for k in keys])
    pick = np.random.default_rng(2505).integers(0, len(keys), (draws, len(keys)))
    means = sums[pick].sum(1) / sizes[pick].sum(1)
    return (float(values.mean()), *map(float, np.percentile(means, [2.5, 97.5])),
            float((1 + (means >= 0).sum()) / (draws + 1)))


def holm(p_values):
    out, worst = {}, 0.0
    for i, (key, p) in enumerate(sorted(p_values.items(), key=lambda kv: kv[1])):
        worst = max(worst, min(1.0, p * (len(p_values) - i)))
        out[key] = worst
    return out


def daily(rows, p, days, *, top, low, high=99.0, also=None):
    """Simplified list: at most `top` a day by probability; other selector gates are not replayed."""
    y = np.array([r["win"] for r in rows])
    side = p >= 0.5
    prob = np.where(side, p, 1 - p)
    odds = np.where(side, [r["o1"] for r in rows], [r["o2"] for r in rows]).astype(float)
    won = np.where(side, y, 1 - y)
    ok = (odds >= low) & (odds <= high) & ~np.array([r["utr"] for r in rows])
    if also is not None:
        ok &= also
    chosen, counts = [], []
    for day in sorted(set(days)):
        idx = np.where(ok & (days == day))[0]
        idx = idx[np.argsort(-prob[idx], kind="stable")][:top]
        chosen.extend(idx)
        counts.append(len(idx))
    if not chosen:
        return {"n": 0}
    chosen = np.array(chosen)
    return {"n": len(chosen), "per_day": round(float(np.mean(counts)), 2), "zero_days": counts.count(0),
            "hit": round(float(won[chosen].mean()), 4),
            "roi": round(float((won[chosen] * odds[chosen] - 1).mean()), 4)}


def closing_day(rows, days, need):
    """First day on which every minimum is met, so later data cannot be re-tested."""
    moved = np.array([r["move_pp"] is not None and abs(r["move_pp"]) >= 0.02 for r in rows], bool)
    for day in sorted(set(days)):
        past = days <= day
        if (past.sum() >= need["candidates"] and moved[past].sum() >= need["moved_2pp"]
                and len(set(days[past])) >= need["days"]):
            return day
    return None


def evaluate(rows, config):
    days = np.array([str(datetime.fromtimestamp(r["at"], timezone.utc).date()) for r in rows])
    need, last = config["minimums"], config["window"]["to"]
    keep = np.array([config["window"]["from"] <= d <= last for d in days], bool)
    rows, days = [r for r, k in zip(rows, keep) if k], days[keep]
    end = closing_day(rows, days, need)
    if end:
        keep = days <= end
        rows, days = [r for r, k in zip(rows, keep) if k], days[keep]
    moved = sum(r["move_pp"] is not None and abs(r["move_pp"]) >= 0.02 for r in rows)
    size = {"candidates": len(rows), "moved_2pp": moved, "days": len(set(days))}
    report = {"version": config["version"], "size": size, "minimums": need,
              "status": "READY" if end else "COLLECTING", "closed_on": end}
    if not end:
        return report       # no peeking: metrics stay hidden until every minimum is met
    y = np.array([r["win"] for r in rows])
    probs = policies(rows, config["weights"])
    group = np.array([r["tour"] + " / " + r["level"] for r in rows])
    report["all_singles"] = {
        k: {"accuracy": round(float(correct(p, y).mean()), 4), "log_loss": round(float(log_loss(p, y).mean()), 4),
            "brier": round(float(((p - y) ** 2).mean()), 4)} for k, p in probs.items()}
    tests, raw = {}, {}
    for a, b in (("B", "A"), ("E", "A"), ("C", "B"), ("D", "B")):
        mean, lo, hi, p = day_bootstrap(log_loss(probs[a], y) - log_loss(probs[b], y), days)
        acc = day_bootstrap(correct(probs[a], y) - correct(probs[b], y), days)
        tests[f"{a}-{b}"] = {"log_loss": [round(mean, 5), round(lo, 5), round(hi, 5)],
                             "accuracy": [round(v, 4) for v in acc[:3]], "log_loss_pass": hi < 0}
        raw[f"{a}-{b}"] = p
    adjusted = holm({k: raw[k] for k in ("C-B", "D-B")})
    for key, p in adjusted.items():
        tests[key]["holm_p"] = round(p, 4)
        tests[key]["log_loss_pass"] = bool(tests[key]["log_loss_pass"] and p < 0.05)
    report["tests"] = tests
    report["by_level"] = {g: {"n": int((group == g).sum()), **{k: round(float(correct(p, y)[group == g].mean()), 4)
                              for k, p in probs.items()}} for g in sorted(set(group)) if (group == g).sum() >= 100}
    m = probs["A"]
    report["top_simplified"] = {k: daily(rows, p, days, top=5, low=1.4, also=np.maximum(p, 1 - p) >= 0.6)
                                for k, p in probs.items()}
    report["value_current_like"] = daily(rows, m, days, top=3, low=1.8, also=np.maximum(m, 1 - m) >= 0.6)
    e = probs["E"]
    report["value_candidate"] = daily(rows, e, days, top=3, low=1.7, high=2.0,
                                      also=((m >= 0.5) == (e >= 0.5)) & (np.maximum(m, 1 - m) >= 0.6))
    return report


def load(path):
    raw = Path(path).read_bytes()
    return json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--candidates", nargs="+", required=True)
    ap.add_argument("--snapshots", required=True, help="folder with the PropLine archive")
    args = ap.parse_args()
    snaps = [s for path in args.candidates for s in load(path)["snapshots"]]
    rows = decisions(snaps, results(load(args.ledger)))
    movement(rows, [load(p) for p in sorted(Path(args.snapshots).rglob("*.json.gz"))])
    print(json.dumps(evaluate(rows, json.loads(CONFIG.read_text())), indent=2))


if __name__ == "__main__":
    main()
