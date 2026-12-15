"""#2169 daily read-only CDB coverage audit for the current season, by tier.

Usable = finished singles where both players have the field (NULL/absent is a gap,
zero is an observation). `pair` = service+return points won; `full` = all core fields.
No writes, no provider calls.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

from tbt.services.tiers import tier_of

FIELDS = ("service_points_won", "return_points_won", "first_serve_win", "second_serve_win",
          "aces", "double_faults", "break_point_serve_win", "break_point_return_win")
SKIP = {"doubles", "unclassified"}


def census(rows):
    agg = defaultdict(lambda: defaultdict(int))
    for r in rows:
        if r.get("winner_id") in (None, ""):
            continue
        tier = tier_of(r)
        if tier in SKIP:
            continue
        try:
            st = json.loads(r.get("stats_json") or "{}")
        except ValueError:
            st = {}
        st = st if isinstance(st, dict) else {}
        has = {f: all(st.get(f"p{i}_{f}") is not None for i in (1, 2)) for f in FIELDS}
        for key in (tier, "ALL", "ALL_NO_ITF" if not tier.startswith("ITF") else None):
            if key is None:
                continue
            a = agg[key]
            a["n"] += 1
            a["pair"] += has["service_points_won"] and has["return_points_won"]
            a["full"] += all(has.values())
            for f in FIELDS:
                a[f] += has[f]
    out = {}
    for k, a in agg.items():
        n = a["n"]
        out[k] = {"n": n, **{f: round(100 * a[f] / n, 1) for f in ("pair", "full", *FIELDS)}}
    return out


def markdown(res, label):
    lines = [f"### CDB coverage {label}", "", "| tier | n | serve+return % | all fields % | BP serve % |",
             "|---|---:|---:|---:|---:|"]
    for k in sorted(res, key=lambda k: (k.startswith("ALL"), k)):
        r = res[k]
        lines.append(f"| {k} | {r['n']} | {r['pair']} | {r['full']} | {r['break_point_serve_win']} |")
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--history", type=Path, required=True)
    p.add_argument("--snapshot-report", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--summary", type=Path)
    a = p.parse_args()
    import pandas as pd
    rows = pd.read_parquet(a.history).to_dict("records")
    res = census(rows)
    snap = json.loads(a.snapshot_report.read_text()) if a.snapshot_report and a.snapshot_report.exists() else {}
    a.out.write_text(json.dumps({"snapshot": snap, "coverage": res}, sort_keys=True, indent=1))
    md = markdown(res, a.history.name)
    if a.summary:
        with a.summary.open("a") as fh:
            fh.write(md + "\n")
    print(md)


if __name__ == "__main__":
    main()
