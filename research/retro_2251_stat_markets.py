"""#2251 retro backtest: aces / double-fault player milestone markets.

Read-only. No API calls, no CDB writes.

Inputs
  --history  history-2025.parquet history-2026.parquet (tbt-data release tbt-data-v1)
  --propline tbt-data/research/propline-evening-odds (evening captures ~22:00 day before)
Method
  * candidate = PropLine player milestone "N+ Aces/Double Faults" (over N-0.5), captured
    before 06:01 Europe/Bratislava of the match betting day (evening capture of D-1).
  * projection = production ace_selection._history_index + _projection on CDB history
    strictly before the betting-day cutoff (point in time).
  * p_raw = P(count >= N) with normal approximation using production predictive variance
    (max(floor, var, estimate * poisson_scale)), continuity corrected.
  * outcome from CDB stats p{1,2}_aces / p{1,2}_double_faults; missing -> missing_stats (dropped).
  * no calibration (raw p for every market, see comment in main); one ranking per day; top N.
  * only sportsbook quotes captured <= cutoff are pooled (DFS pick'em excluded); half lines only.
Outputs CSV rows appended with source=retro.
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import random
import re
import sys
import unicodedata
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))
from tbt.services.ace_selection import _history_index, _projection  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from propline_evening_odds import _price  # noqa: E402  # noqa: E402

BTS = ZoneInfo("Europe/Bratislava")
MARKETS = {"player_aces": "aces", "player_double_faults": "double_faults"}
NS = (3, 5, 10, 15, 20)
DFS = frozenset(("dabble", "sleeper", "prizepicks", "underdog", "parlayplay", "draftkings_pick6"))


def norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z ]", " ", s).split()[-1] if s.strip() else ""


def betting_day(ts: datetime):
    local = ts.astimezone(BTS)
    return (local - timedelta(hours=6)).date()


def cutoff_for(day) -> datetime:
    return datetime(day.year, day.month, day.day, 6, 1, tzinfo=BTS).astimezone(timezone.utc)


def load_history(paths):
    df = pd.concat([pd.read_parquet(p) for p in paths], ignore_index=True)
    rows = []
    for r in df.itertuples(index=False):
        try:
            stats = json.loads(r.stats_json) if isinstance(r.stats_json, str) else (r.stats_json or {})
        except ValueError:
            stats = {}
        rows.append(SimpleNamespace(
            match_id=str(r.match_id), scheduled_at=r.scheduled_at.to_pydatetime(), status=r.status,
            stats=stats, surface=r.surface, best_of=int(r.best_of) if pd.notna(r.best_of) else None,
            player1_id=str(r.player1_id), player2_id=str(r.player2_id),
            n1=norm(r.player1_name), n2=norm(r.player2_name)))
    rows.sort(key=lambda m: m.scheduled_at)
    return rows


def full(name: str) -> str:
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z ]", " ", s).split())


def parse_threshold(outcome):
    """Milestone 'N+ Aces' / 'N+ Double Faults', or 'Over' with point X.5 -> N = X + 0.5."""
    m = re.match(r"\s*(\d+)\+", str(outcome.get("name") or ""))
    if m:
        return int(m.group(1))
    if str(outcome.get("name") or "").lower() == "over" and outcome.get("point") is not None:
        pt = float(outcome["point"])
        if pt != int(pt):  # integer Over lines can push; skipped (no push grading here)
            return int(math.floor(pt)) + 1
    return None


def load_lines(root):
    """One record per (event, full player name, market, threshold); each price observation keeps
    its own timestamp so pooling can be restricted to quotes captured before the cutoff."""
    out = {}
    for path in sorted(glob.glob(os.path.join(root, "*", "propline-*.json"))):
        doc = json.load(open(path))
        seen = set()
        for ev in doc.get("observed_prematch_priced_events", []) + doc.get("events_in_target_window", []):
            if ev["event_id"] in seen:
                continue
            seen.add(ev["event_id"])
            cap = datetime.fromisoformat(ev["captured_at"])
            sched = datetime.fromisoformat(ev["scheduled_at"])
            raw = ev.get("provider_raw_event") or {}
            players = [full(raw.get("home_team")), full(raw.get("away_team"))]
            ambiguous = norm(players[0]) == norm(players[1])
            for bm in raw.get("bookmakers", []):
                if str(bm.get("key") or "").casefold() in DFS:
                    continue
                for mk in bm.get("markets", []):
                    market = MARKETS.get(mk.get("key"))
                    if not market:
                        continue
                    for oc in mk.get("outcomes", []):
                        thr = parse_threshold(oc)
                        if thr is None or oc.get("price") is None:
                            continue
                        who = full(oc.get("description"))
                        if who not in players:
                            continue
                        key = (ev["event_id"], who, market, thr)
                        rec = out.setdefault(key, {"event_id": ev["event_id"], "player": who, "players": players,
                                                   "ambiguous": ambiguous, "market": market, "threshold": thr,
                                                   "scheduled_at": sched, "obs": []})
                        dec = _price(oc["price"])
                        if dec is not None:
                            rec["obs"].append((cap, dec))
    return list(out.values())


def p_over(proj, market, threshold):
    est = float(proj["estimate"])
    floor = 1.20 ** 2 if market == "aces" else 0.95 ** 2
    scale = 0.90 if market == "aces" else 1.10
    sd = math.sqrt(max(floor, float(proj.get("variance") or 0.0), max(0.0, est) * scale))
    z = (threshold - 0.5 - est) / sd
    return 1.0 - 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--history", nargs="+", required=True)
    ap.add_argument("--propline", required=True)
    ap.add_argument("--out-dir", default="reports")
    ap.add_argument("--holdout-days", type=int, default=14)
    a = ap.parse_args()

    history = load_history(a.history)
    lines = load_lines(a.propline)
    by_day_names = defaultdict(list)
    for m in history:
        by_day_names[betting_day(m.scheduled_at)].append(m)

    cands, stats_missing, unmatched, late = [], 0, 0, 0
    days = sorted({betting_day(l["scheduled_at"]) for l in lines})
    for day in days:
        cut = cutoff_for(day)
        # Results of matches that may still be running at the cutoff must not leak into
        # projections: history is limited to matches scheduled at least 12 h before it.
        idx, base, _ = _history_index(history, cut - timedelta(hours=12))
        for l in (x for x in lines if betting_day(x["scheduled_at"]) == day):
            if l["scheduled_at"] <= cut:
                late += 1
                continue
            pre = [o for t, o in l["obs"] if t <= cut]
            if not pre:
                late += 1
                continue
            if l["ambiguous"]:
                unmatched += 1
                continue
            pair = {norm(x) for x in l["players"]}
            hits = [m for d in (day, day - timedelta(days=1), day + timedelta(days=1))
                    for m in by_day_names.get(d, []) if {m.n1, m.n2} == pair]
            if len(hits) != 1:
                unmatched += 1
                continue
            match = hits[0]
            p1 = norm(l["player"]) == match.n1
            pid, oid = (match.player1_id, match.player2_id) if p1 else (match.player2_id, match.player1_id)
            proj = _projection(pid, oid, l["market"], idx, base[l["market"]], cut,
                               surface=str(match.surface or "unknown").lower(), best_of=match.best_of)
            if not proj:
                continue
            if str(match.status or "").strip().lower() not in {"finished", "completed"}:
                stats_missing += 1
                continue
            field = f"p{1 if p1 else 2}_{l['market']}"
            val = match.stats.get(field)
            if val is None or (isinstance(val, float) and math.isnan(val)):
                stats_missing += 1
                continue
            odds = sorted(pre)[len(pre) // 2]
            cands.append({"day": day, "market": l["market"], "p_raw": p_over(proj, l["market"], l["threshold"]),
                          "odds": odds, "hit": int(float(val) >= l["threshold"]), "has_odds": 1})

    df = pd.DataFrame(cands)
    hold_from = max(days) - timedelta(days=a.holdout_days - 1)
    # No calibration: the production calibrator is one-sided (p >= 0.5) and history before the
    # holdout is too short (< 200 per market on most days); mixing calibrated and raw p in one
    # ranking would be inconsistent, so every market is ranked on the raw projection p.
    cal_rows = []
    df["p"] = df["p_raw"]
    df["split"] = ["holdout" if d >= hold_from else "train" for d in df.day]

    curve = []
    for (split, cat), g0 in list(df.groupby(["split", "market"])) + [((s, "aces+double_faults"), g) for s, g in df.groupby("split")]:
        for n in NS:
            picks = g0.sort_values("p", ascending=False).groupby("day").head(n)
            full = picks.groupby("day").size()
            per_day = list(picks.groupby("day").hit.agg(["sum", "count"]).itertuples(index=False))
            rng = random.Random(7)
            boots = []
            for _ in range(500):
                draw = [rng.choice(per_day) for _ in per_day]
                boots.append(sum(d[0] for d in draw) / sum(d[1] for d in draw))
            boots = sorted(boots) if per_day else [float("nan")] * 500
            curve.append({"source": "retro", "split": split, "category": cat, "market": cat, "N": n,
                          "n_days": int((full >= n).sum()), "days_total": int(len(full)), "n_picks": len(picks),
                          "hit_rate": round(picks.hit.mean(), 4) if len(picks) else None,
                          "ci_low": round(boots[12], 4), "ci_high": round(boots[487], 4),
                          "avg_p": round(picks.p.mean(), 4), "avg_odds": round(picks.odds.mean(), 3),
                          "implied": round((1 / picks.odds).mean(), 4),
                          "roi": round((picks.hit * picks.odds).sum() / len(picks) - 1, 4) if len(picks) else None})
    for m, g in df.groupby("market"):
        g = g.assign(dec=pd.qcut(g.p, 10, labels=False, duplicates="drop"))
        for d, h in g.groupby("dec"):
            cal_rows.append({"source": "retro", "variant": "raw_uncalibrated", "market": m, "decile": int(d),
                             "n": len(h), "mean_p": round(h.p.mean(), 4), "hit_rate": round(h.hit.mean(), 4)})

    for name, rows in (("top_n_curve.csv", curve), ("calibration_deciles.csv", cal_rows)):
        path = os.path.join(a.out_dir, name)
        new = pd.DataFrame(rows)
        old = pd.read_csv(path) if os.path.exists(path) else pd.DataFrame()
        if "source" in old:
            old = old[old.source != "retro"]
        elif len(old):
            old["source"] = "live_2251"
        pd.concat([old, new], ignore_index=True).to_csv(path, index=False)
    print(json.dumps({"days": [str(min(days)), str(max(days))], "holdout_from": str(hold_from),
                      "line_records": len(lines), "candidates": len(df), "late_lines_skipped": late,
                      "unmatched": unmatched, "missing_stats": stats_missing}, indent=1))


if __name__ == "__main__":
    main()
