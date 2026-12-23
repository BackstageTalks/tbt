"""API.SH Tennis Abstract -> CDB marginal-yield pilot (read-only, one ASH account).

Picks the players with the most incomplete CDB singles, makes at most MAX_CALLS
one-credit /matches calls, pairs strictly 1:1 and counts values that would fill
NULLs. Never writes CDB; stdout and the report hold aggregates only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from matchstat_draws_pair import games, keys, norm
from tbt.services.tiers import tier_of

URL = "https://api.api.sh/tennisabstract/v1/matches"
MAX_CALLS = 30
RAW = ("aces", "double_faults", "serve_points", "first_serves_in", "first_serve_points_won",
       "second_serve_points_won", "break_points_saved", "break_points_faced")
CORE = ("service_points_won", "return_points_won", "first_serve_win", "second_serve_win",
        "aces", "double_faults", "break_point_serve_win", "break_point_return_win")
COLUMNS = ("match_id", "tour", "scheduled_at", "status", "winner_id", "player1_id", "player2_id",
           "player1_name", "player2_name", "stats_json", "tournament", "tournament_id",
           "tournament_level", "provider_context_json", "prediction_family", "is_doubles", "doubles")


class Stop(Exception):
    """Account-level refusal: no further calls."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(key, name, tour):
    params = {"player": name, "tour": tour, "limit": 500, "raw": 0}
    if tour == "wta":
        params["career"] = "true"
    req = Request(URL + "?" + urlencode(params), headers={"x-api-key": key, "Accept": "application/json"})
    try:
        with build_opener(NoRedirect()).open(req, timeout=60) as res:
            payload = json.loads(res.read(8_000_000))
    except HTTPError as exc:
        if exc.code in (401, 402, 403, 429):
            raise Stop("HTTP_%d" % exc.code) from None
        return None, "HTTP_%d" % exc.code
    except (URLError, OSError, ValueError):
        return None, "network_or_json"
    if not isinstance(payload, dict) or payload.get("success") is False or not isinstance(payload.get("matches"), list):
        return None, "unexpected_response"
    return payload, "ok"


def invalid_reason(a, b):
    """Why derive() refuses a row: absent counts versus present but inconsistent ones."""
    for s in (a, b):
        nulls = [k for k in RAW if s.get(k) is None]
        if len(nulls) == len(RAW):
            return "all_null"
        if nulls:
            return "some_null"
        if any(type(s[k]) is not int for k in RAW):
            return "not_integer"
        if any(s[k] < 0 for k in RAW):
            return "negative"
        n, f = s["serve_points"], s["first_serves_in"]
        if n == 0:
            return "all_zero" if not any(s[k] for k in RAW) else "zero_serve_points"
        if f > n or s["first_serve_points_won"] > f or s["second_serve_points_won"] > n - f:
            return "serve_split"
        if s["aces"] > n or s["double_faults"] > n - f:
            return "aces_or_double_faults"
        if not s["break_points_saved"] <= s["break_points_faced"] <= n:
            return "break_points"
    return "other"


def derive(a, b):
    """Canonical values for player a (b = opponent); None unless all counts are consistent."""
    for s in (a, b):
        if not isinstance(s, dict) or any(type(s.get(k)) is not int or s[k] < 0 for k in RAW):
            return None
        n, f = s["serve_points"], s["first_serves_in"]
        if not (0 < n and f <= n and s["aces"] <= n and s["double_faults"] <= n - f
                and s["first_serve_points_won"] <= f and s["second_serve_points_won"] <= n - f
                and s["break_points_saved"] <= s["break_points_faced"] <= n):
            return None
    won = [s["first_serve_points_won"] + s["second_serve_points_won"] for s in (a, b)]
    out = {"aces": a["aces"], "double_faults": a["double_faults"],
           "service_points_won": won[0] / a["serve_points"],
           "return_points_won": 1 - won[1] / b["serve_points"]}
    if a["first_serves_in"]:
        out["first_serve_win"] = a["first_serve_points_won"] / a["first_serves_in"]
    if a["serve_points"] > a["first_serves_in"]:
        out["second_serve_win"] = a["second_serve_points_won"] / (a["serve_points"] - a["first_serves_in"])
    if a["break_points_faced"]:
        out["break_point_serve_win"] = a["break_points_saved"] / a["break_points_faced"]
    if b["break_points_faced"]:
        out["break_point_return_win"] = 1 - b["break_points_saved"] / b["break_points_faced"]
    return out


def stats_of(row):
    try:
        value = json.loads(row.get("stats_json") or "{}")
    except (TypeError, ValueError):
        value = {}
    return value if isinstance(value, dict) else {}


def slim(row, *, totals=False):
    """Finished singles reduced to what pairing needs; None for anything else."""
    winner = row.get("winner_id")
    if winner is None or winner != winner or winner == "":
        return None
    tier = tier_of(row)
    tour = str(row.get("tour") or "").lower()
    if tier == "doubles" or tour not in ("atp", "wta"):
        return None
    try:
        day = dt.date.fromisoformat(str(row.get("scheduled_at"))[:10])
    except ValueError:
        return None
    st = stats_of(row)
    group = "ITF" if tier.startswith("ITF") else "unclassified" if tier == "unclassified" else (
        "Challenger/WTA125" if tier in ("Challenger", "WTA 125") else "main tour")
    return {"id": row["match_id"], "tour": tour, "day": day, "group": group, "winner": str(winner),
            "p": ((str(row["player1_id"]), row["player1_name"] or ""), (str(row["player2_id"]), row["player2_name"] or "")),
            "st": {k: v for k, v in st.items() if k[3:] in CORE or (totals and k[3:] in ("service_points_total", "return_points_total"))
                   or k == "total_sets" or k[3:] == "games_won" or re.fullmatch(r"p[12]_set[1-5]_games", k)},
            "gap": any(st.get(f"p{i}_{f}") is None for i in (1, 2) for f in CORE)}


def choose(rows, limit):
    """Even ATP/WTA split over main-tour singles, most incomplete matches first (no ITF, owner 2026-12-15)."""
    gaps, names = defaultdict(Counter), {}
    for r in rows:
        if not r["gap"] or r["group"] != "main tour":
            continue
        for pid, name in r["p"]:
            tokens = norm(name)
            if len(tokens) < 2 or any(len(t) == 1 for t in tokens):
                continue  # initials cannot be looked up safely
            names[pid] = name
            gaps[r["tour"]][pid] += 1
    queues = [(k, [p for p, _ in sorted(c.items(), key=lambda x: (-x[1], x[0]))]) for k, c in sorted(gaps.items())]
    out, used = [], set()
    while len(out) < limit and any(q for _, q in queues):
        for tour, q in queues:
            while q and q[0] in used:
                q.pop(0)
            if q and len(out) < limit:
                pid = q.pop(0)
                used.add(pid)
                out.append((pid, names[pid], tour))
    return out


def pair(payload, pid, name, index, used, c, fills):
    """Count NULL fills for one player's response; strict identity, winner, score and value checks."""
    if not keys(name) & keys((payload.get("player") or {}).get("name")):
        c["wrong_player"] += 1
        return
    for m in payload["matches"]:
        c["rows"] += 1
        level = str(m.get("level_name") or m.get("level") or "unknown").lower()
        level = level if re.fullmatch(r"[a-z0-9 +-]{1,20}", level) else "other"
        fills["source_rows_by_level"][level] += 1
        if not isinstance(m.get("stats"), dict) or not isinstance(m.get("opponent_stats"), dict):
            c["no_stats"] += 1
            continue
        fills["source_stats_by_level"][level] += 1
        score = str(m.get("score") or "")
        if not score or re.search(r"[a-zA-Z]", score) or m.get("result") not in ("win", "loss"):
            c["retired_or_no_score"] += 1
            continue
        mine, theirs = derive(m["stats"], m["opponent_stats"]), derive(m["opponent_stats"], m["stats"])
        if not mine or not theirs:
            c["invalid_stats"] += 1
            reason = invalid_reason(m["stats"], m["opponent_stats"])
            fills["invalid_by_reason"][reason] += 1
            fills["invalid_by_level_reason"][level + ":" + reason] += 1
            continue
        try:
            day = dt.date.fromisoformat(str(m.get("date"))[:10])
        except ValueError:
            c["bad_date"] += 1
            continue
        opp = keys((m.get("opponent") or {}).get("name"))
        # Source date may be the tournament start, hence the asymmetric window.
        near = [r for r in index.get(pid, ()) if -3 <= (r["day"] - day).days <= 16
                and keys(r["p"][1 if r["p"][0][0] == pid else 0][1]) & opp]
        g = games(score)
        ok = []
        for r in near:
            me = 1 if r["p"][0][0] == pid else 2
            win = r["winner"] == pid
            w = (me if win else 3 - me)
            have = (r["st"].get(f"p{w}_games_won"), r["st"].get(f"p{3 - w}_games_won"))
            if win == (m["result"] == "win") and (None in have or list(map(int, have)) == g):
                ok.append((r, me))
        if len(ok) != 1:
            c["ambiguous" if ok else "winner_or_score_conflict" if near else "not_in_cdb"] += 1
            continue
        r, me = ok[0]
        if r["id"] in used:
            c["duplicate"] += 1
            continue
        new, conflict = [], False
        for side, values in ((me, mine), (3 - me, theirs)):
            for f, v in values.items():
                old = r["st"].get(f"p{side}_{f}")
                if old is None:
                    new.append(f)
                elif abs(float(old) - v) > (2.5 if isinstance(v, int) else 0.12):
                    conflict = True
        if conflict:
            c["value_conflict"] += 1
            continue
        used.add(r["id"])
        c["paired"] += 1
        if new:
            c["matches_filled"] += 1
            c["new_values"] += len(new)
            fills["filled_by_group"][r["group"]] += 1
            fills["filled_by_year"][str(r["day"].year)] += 1
            fills["values_by_field"].update(new)


def main_tour_gaps(rows):
    """Main-tour CDB matches per tour and year: total, incomplete, and missing by field (either side)."""
    out = defaultdict(Counter)
    for r in rows:
        if r["group"] != "main tour":
            continue
        a = out[f"{r['tour']} {r['day'].year}"]
        a["n"] += 1
        a["incomplete"] += r["gap"]
        for f in CORE:
            a[f] += any(r["st"].get(f"p{i}_{f}") is None for i in (1, 2))
    return {k: dict(v) for k, v in sorted(out.items())}


def run(rows, key, limit, get=fetch):
    index = defaultdict(list)
    for r in rows:
        for pid, _ in r["p"]:
            index[pid].append(r)
    c, fills, calls, credits, used, stop = Counter(), defaultdict(Counter), Counter(), 0, set(), None
    for pid, name, tour in choose(rows, min(limit, MAX_CALLS)):
        try:
            payload, state = get(key, name, tour)
        except Stop as exc:
            stop = str(exc)
            break
        calls[state] += 1
        if payload is None:
            credits += state == "HTTP_404"
            continue
        credits += payload.get("credits_used") if type(payload.get("credits_used")) is int else 1
        pair(payload, pid, name, index, used, c, fills)
    total = sum(calls.values())
    return {"calls": dict(calls), "credits": credits, "stopped": stop, "counts": dict(c),
            "new_values_per_call": round(c["new_values"] / total, 1) if total else 0,
            "filled_matches_per_call": round(c["matches_filled"] / total, 1) if total else 0,
            "main_tour_gaps": main_tour_gaps(rows),
            "cdb_gap_matches": dict(Counter(r["group"] for r in rows if r["gap"])),
            **{k: dict(v) for k, v in sorted(fills.items())}}


def load(history, since, *, totals=False, rounds=False):
    import pyarrow.parquet as pq
    rows = []
    for path in sorted(history.glob("history-*.parquet")):
        year = re.fullmatch(r"history-(\d{4})\.parquet", path.name)
        if not year or int(year[1]) < since:
            continue
        f = pq.ParquetFile(path)
        cols = [x for x in COLUMNS if x in f.schema_arrow.names]
        if rounds and "round_name" in f.schema_arrow.names:
            cols.append("round_name")
        for batch in f.iter_batches(batch_size=5000, columns=cols):
            for raw in batch.to_pylist():
                r = slim(raw, totals=totals)
                if r:
                    if rounds and r["group"] == "Challenger/WTA125":
                        r["round_name"] = raw.get("round_name")
                    rows.append(r)
    return rows


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--history", type=Path, required=True)
    p.add_argument("--calls", type=int, default=MAX_CALLS)
    p.add_argument("--since", type=int, default=2015)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    key = os.environ.get("APISH_KEY", "")
    if not key or not 1 <= a.calls <= MAX_CALLS:
        raise SystemExit("ASH missing or calls out of range")
    rows = load(a.history, a.since)
    if not rows:
        raise SystemExit("no CDB rows")
    text = json.dumps(run(rows, key, a.calls), indent=1, sort_keys=True)
    a.out.write_text(text)
    print(text)


if __name__ == "__main__":
    main()
