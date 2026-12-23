"""Pre-registered, read-only comparison of Match Winner policies (#2505).

Reads local copies of already stored private files and prints aggregates only.
No network, no fitting, no writes to the offer, ledger, model or CDB:

  python scripts/market_policy_eval.py --ledger ledger.json \
      --candidates selection_candidates_*.json.gz --snapshots propline-odds-snapshots \
      --commits propline-commits.txt --manifest frozen-universe.json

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
from hashlib import sha256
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
    """event -> (winner, earliest known start, both player ids); disputed rows never settle."""
    out = {}
    for row in ledger:
        res = row.get("result") or {}
        if row.get("settlement_quarantine") or row.get("excluded_reason"):
            continue
        if res.get("winner_id") and res.get("correct") is not None:
            starts = [ts(x) for x in (res.get("scheduled_at"), row.get("scheduled_at"),
                                      row.get("original_scheduled_at")) if x]
            out[str(row["event_id"])] = (str(res["winner_id"]), min(s for s in starts if s),
                                            {str((row.get(k) or {}).get("id")) for k in ("player1", "player2")})
    return out


def probabilities(x):
    """Raw champion p(player1), or None unless the row is a valid singles row."""
    p1, p2 = x.get("player1") or {}, x.get("player2") or {}
    ids = str(p1.get("id") or ""), str(p2.get("id") or "")
    values = p1.get("probability"), p2.get("probability")
    if (x.get("prediction_family") == "doubles" or not all(ids) or ids[0] == ids[1]
            or any("/" in str(p.get("name") or "/") for p in (p1, p2))
            or not all(isinstance(v, (int, float)) and 0 < v < 1 for v in values)
            or abs(sum(values) - 1) > 1e-6):
        return None
    # The raw champion value survives even when the PR #2507 gate is ON.
    kept = x.get("market_blend")
    if kept:
        p, winner = kept["model_probability"], str(kept["model_winner_id"])
        return None if winner not in ids else p if winner == ids[0] else 1 - p
    return values[0]


def decisions(snapshots):
    """Frozen universe from the archive alone, so later results cannot change it.

    First complete two-way price per event stored before its scheduled start,
    otherwise the first valid unpriced row (every policy then falls back to A).
    """
    priced, unpriced, skipped = {}, {}, defaultdict(int)
    for snap in sorted(snapshots, key=lambda s: ts(s["generated_at"])):
        at = ts(snap["generated_at"])
        for x in snap["rows"]:
            event, start = str(x.get("event_id") or ""), ts(x.get("scheduled_at"))
            if not event or event in priced:
                continue
            model = probabilities(x)
            if model is None or start is None or start <= at:
                skipped["invalid_row" if model is None else "started"] += 1
                continue
            ids = str(x["player1"]["id"]), str(x["player2"]["id"])
            row = {"event": event, "at": at, "ids": ids, "model": model, "start": start,
                   "names": (_name(x["player1"]["name"]), _name(x["player2"]["name"])),
                   "tour": x.get("tour") or "", "level": x.get("competition") or "unknown",
                   "utr": "UTR" in f"{x.get('competition')} {x.get('tournament')}",
                   "fair": None, "o1": None, "o2": None, "move": None, "move_pp": None}
            two = x.get("two_way_market") or {}
            f1, f2, o1, o2 = (two.get(k) for k in ("player1_implied_probability", "player2_implied_probability",
                                                   "player1_odds", "player2_odds"))
            captured = ts(two.get("captured_at"))
            if (f1 and f2 and o1 and o2 and 0 < f1 < 1 and abs(f1 + f2 - 1) <= 1e-4 and min(o1, o2) > 1
                    and captured is not None and captured <= at):
                if event in unpriced and set(unpriced[event]["ids"]) != set(ids):
                    skipped["identity_changed"] += 1
                # The earlier unpriced decision stays: a sample closed before this price must keep it.
                priced[event] = {**row, "fair": f1, "o1": o1, "o2": o2, "first": unpriced.pop(event, None)}
            else:
                unpriced.setdefault(event, row)
    return list(priced.values()) + list(unpriced.values()), dict(skipped)


def settle(rows, results_by_event):
    """Attach winners; drop rows whose real start preceded the decision."""
    out, missing, late = [], 0, 0
    for row in rows:
        winner, start, players = results_by_event.get(row["event"], (None, None, None))
        if winner not in row["ids"] or players != set(row["ids"]):
            missing += 1
        elif start <= row["at"]:
            late += 1
        else:
            out.append({**row, "win": float(winner == row["ids"][0])})
    return out, missing, late


def same_player(a, b):
    a, b = set(a.split()), set(b.split())
    shared = {w for w in a & b if len(w) > 2}
    rest_a, rest_b = {w[0] for w in a - b}, {w[0] for w in b - a}
    return bool(shared) and (not rest_a or not rest_b or bool(rest_a & rest_b))


def available(snap, seen):
    """When a quote was verifiably readable: its checkpoint, else the last commit.

    Without commit evidence the quote is unusable. finished_at_utc is written
    before the upload and is never accepted as availability.
    """
    for point in snap.get("checkpoints") or []:
        covered = snap["snapshots"][:point["slots"]]
        if covered and seen <= ts(covered[-1]["at"]):
            return ts(point["available_at"])
    return snap.get("committed_at") or math.inf


def commit_times(text):
    """Last commit per file name from ``git log --reverse --format=@%cI --name-only``."""
    out, at = {}, None
    for line in filter(None, map(str.strip, text.splitlines())):
        if line.startswith("@"):
            at = ts(line[1:])
        elif at is not None:
            out["/".join(line.split("/")[-2:])] = at
    return out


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
            # One response may change both sides: apply all of it before reading the pair.
            batches = defaultdict(list)
            for quote in snap.get(phase) or []:
                batches["" if phase == "base" else quote[6]].append(quote)
            for seen in sorted(batches):
                touched = set()
                for quote in batches[seen]:
                    if quote[2] != "h2h" or quote[0] not in link:
                        continue
                    _, _, home, away = link[quote[0]]
                    name = _name(quote[3])
                    is_home, is_away = same_player(name, home), same_player(name, away)
                    if is_home == is_away:
                        continue
                    state.setdefault((quote[0], quote[1]), {})["h" if is_home else "a"] = quote[5]
                    touched.add((quote[0], quote[1], quote[6]))
                for eid, book, at in sorted(touched):
                    point(eid, book, ts(at))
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
    m = np.array([r["model"] for r in rows])
    priced = np.array([r["fair"] is not None for r in rows])
    f = np.array([r["fair"] if r["fair"] is not None else 0.5 for r in rows])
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
    return {k: np.where(priced, p, m) for k, p in out.items()}      # no price: A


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
    """Simplified list: at most `top` a day by probability; other selector gates are not replayed.

    Ranked over the whole frozen universe; a pick without a result keeps its place and is not scored.
    """
    y = np.array([r["win"] for r in rows], float)
    side = p >= 0.5
    prob = np.where(side, p, 1 - p)
    odds = np.where(side, [r["o1"] for r in rows], [r["o2"] for r in rows]).astype(float)
    won = np.where(side, y, 1 - y)
    ok = (odds >= low) & (odds <= high) & ~np.array([r["utr"] for r in rows])
    if also is not None:
        ok &= also
    chosen, counts, open_picks = [], [], 0
    for day in sorted(set(days)):
        idx = np.where(ok & (days == day))[0]
        idx = idx[np.argsort(-prob[idx], kind="stable")][:top]
        chosen.extend(i for i in idx if not np.isnan(y[i]))
        open_picks += int(np.isnan(y[idx]).sum())
        counts.append(len(idx))
    if not chosen:
        return {"n": 0, "unresolved": open_picks}
    chosen = np.array(chosen)
    return {"n": len(chosen), "unresolved": open_picks, "per_day": round(float(np.mean(counts)), 2), "zero_days": counts.count(0),
            "hit": round(float(won[chosen].mean()), 4),
            "roi": round(float((won[chosen] * odds[chosen] - 1).mean()), 4)}


def is_moved(row):
    return row["move_pp"] is not None and abs(row["move_pp"]) >= 0.02


def decision_days(rows):
    return np.array([str(datetime.fromtimestamp(r["at"], timezone.utc).date()) for r in rows])


def freeze(rows, config, last_archive_day):
    """Close on the first finished day that meets every minimum. Uses no results."""
    need, window = config["minimums"], config["window"]
    universe = rows
    rows = [r for r, d in zip(rows, decision_days(rows))
            if window["from"] <= d <= window["to"] and d < last_archive_day]
    days, end = decision_days(rows), None
    priced = np.array([r["fair"] is not None for r in rows], bool)
    moved = np.array([is_moved(r) for r in rows], bool)
    paired = np.array([r["move"] is not None for r in rows], bool)
    for day in sorted(set(days)):
        past = days <= day
        if (priced[past].sum() >= need["candidates"] and moved[past].sum() >= need["moved_2pp"]
                and paired[past].sum() >= need["pairs"] and len(set(days[past & priced])) >= need["days"]):
            end = day
            break
    if end:
        rows = [r for r, d in zip(rows, days) if d <= end]
        # First priced only after closing: the sample keeps the unpriced decision it had at closing.
        later = [r["first"] for r, d in zip(universe, decision_days(universe)) if d > end and r.get("first")]
        rows += [r for r, d in zip(later, decision_days(later)) if window["from"] <= d <= end]
    listing = sorted([r["event"], datetime.fromtimestamp(r["at"], timezone.utc).isoformat()] for r in rows)
    sizes = {"candidates": sum(r["fair"] is not None for r in rows), "moved_2pp": sum(map(is_moved, rows)),
             "pairs": sum(r["move"] is not None for r in rows), "days": len(set(decision_days(rows))),
             "all_singles": len(rows)}
    digest = sha256(json.dumps([config["version"], end, listing]).encode()).hexdigest()
    return rows, {"closed_on": end, "size": sizes, "universe_sha256": digest, "events": listing}


def scores(p, y):
    return {"accuracy": round(float(correct(p, y).mean()), 4), "log_loss": round(float(log_loss(p, y).mean()), 4),
            "brier": round(float(((p - y) ** 2).mean()), 4)}


def compare(probs, y, days, pairs):
    tests = {}
    for a, b in pairs:
        mean, lo, hi, p = day_bootstrap(log_loss(probs[a], y) - log_loss(probs[b], y), days)
        acc = day_bootstrap(correct(probs[a], y) - correct(probs[b], y), days)
        tests[f"{a}-{b}"] = {"log_loss": [round(v, 5) for v in (mean, lo, hi)], "p": round(p, 4),
                             "accuracy": [round(v, 4) for v in acc[:3]], "log_loss_pass": hi < 0}
    return tests


def evaluate(rows, outcomes, config, last_archive_day, manifest=None):
    need = config["minimums"]
    rows, frozen = freeze(rows, config, last_archive_day)
    report = {"version": config["version"], "minimums": need,
              **{k: frozen[k] for k in ("closed_on", "size", "universe_sha256")}, "status": "COLLECTING"}
    if not frozen["closed_on"]:
        return report, None     # no peeking: metrics stay hidden until the sample closes
    if manifest is None:
        report["status"] = "FROZEN_STORE_MANIFEST"
        return report, {"version": config["version"], **frozen}
    if manifest.get("universe_sha256") != frozen["universe_sha256"]:
        report["status"] = "UNIVERSE_CHANGED"
        return report, None
    settled, missing, late = settle(rows, outcomes)
    usable = len(rows) - late
    with_price = [r for r in settled if r["fair"] is not None]
    report["coverage"] = {
        "settled": round(len(settled) / usable, 4) if usable else 0.0, "unsettled": missing, "started_early": late,
        "priced": round(frozen["size"]["candidates"] / len(rows), 4),
        "movement_of_priced": round(frozen["size"]["pairs"] / frozen["size"]["candidates"], 4),
        "settled_pairs": sum(r["move"] is not None for r in with_price)}
    if (report["coverage"]["settled"] < need["settled_share"] or report["coverage"]["settled_pairs"] < need["pairs"]):
        report["status"] = "WAITING_FOR_RESULTS"
        return report, None
    report["status"] = "READY"
    for label, group in (("priced_singles", with_price), ("all_singles_with_fallback", settled)):
        y, days = np.array([r["win"] for r in group]), decision_days(group)
        probs = policies(group, config["weights"])
        report[label] = {"n": len(group), **{k: scores(p, y) for k, p in probs.items()}}
        versus_a = [(k, "A") for k in "BCDE"]
        tests = compare(probs, y, days, versus_a + ([("C", "B"), ("D", "B")] if group is with_price else []))
        if group is with_price:
            for key, p in holm({k: tests[k]["p"] for k in ("C-B", "D-B")}).items():
                tests[key]["holm_p"] = round(p, 4)
                tests[key]["log_loss_pass"] = bool(tests[key]["log_loss_pass"] and p < 0.05)
        report[label]["tests"] = tests
        kind = np.array([r["tour"] + " / " + r["level"] for r in group])
        report[label]["by_level"] = {
            g: {"n": int((kind == g).sum()), **{k: scores(p[kind == g], y[kind == g]) for k, p in probs.items()}}
            for g in sorted(set(kind)) if (kind == g).sum() >= 100}
    won = {r["event"]: r["win"] for r in settled}
    with_price = [{**r, "win": won.get(r["event"], math.nan)} for r in rows if r["fair"] is not None]
    days, probs = decision_days(with_price), policies(with_price, config["weights"])
    m, e = probs["A"], probs["E"]
    strong = np.maximum(m, 1 - m) >= 0.6
    o1, o2 = (np.array([r[k] for r in with_price], float) for k in ("o1", "o2"))
    gap = 2 * np.abs(o1 - o2) / (o1 + o2)     # the formula of the live VALUE rule
    report["simplified_lists"] = {
        "warning": "Not the production selector. Cannot justify activation without a full select_market_sections replay.",
        "top": {k: daily(with_price, p, days, top=5, low=1.5, also=np.maximum(p, 1 - p) >= 0.6)
                for k, p in probs.items()},
        "value_current_like": daily(with_price, m, days, top=3, low=1.8, also=strong),
        "value_candidate": daily(with_price, e, days, top=3, low=1.7, high=2.0,
                                 also=((m >= 0.5) == (e >= 0.5)) & strong),
        # Owner 2026-12-22: VALUE = coin flips only, odds gap at most 5 %.
        "value_coinflip_5pct": daily(with_price, m, days, top=3, low=1.0, also=strong & (gap <= 0.05 + 1e-12))}
    return report, None


def load(path):
    raw = Path(path).read_bytes()
    return json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--candidates", nargs="+", required=True)
    ap.add_argument("--snapshots", required=True, help="folder with the PropLine archive")
    ap.add_argument("--commits", required=True, help="text from: git log --reverse --format=@%%cI --name-only")
    ap.add_argument("--manifest", help="private frozen universe; created once at closing, then required")
    args = ap.parse_args()
    snaps = [s for path in args.candidates for s in load(path)["snapshots"]]
    rows, skipped = decisions(snaps)
    commits, boards = commit_times(Path(args.commits).read_text()), []
    for path in sorted(Path(args.snapshots).rglob("*.json.gz")):
        board = load(path)
        board["committed_at"] = commits.get("/".join(path.parts[-2:]))
        boards.append(board)
    movement([r for r in rows if r["fair"] is not None], boards)
    target = Path(args.manifest) if args.manifest else None
    stored = json.loads(target.read_text()) if target and target.exists() else None
    last = max(str(s["generated_at"])[:10] for s in snaps)
    report, manifest = evaluate(rows, results(load(args.ledger)), json.loads(CONFIG.read_text()), last, stored)
    if manifest and target:
        with target.open("x") as handle:
            json.dump(manifest, handle)
    print(json.dumps({**report, "skipped_rows": skipped, "boards_without_commit": sum(
        b["committed_at"] is None for b in boards)}, indent=2))


if __name__ == "__main__":
    main()
