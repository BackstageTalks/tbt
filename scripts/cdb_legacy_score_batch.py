"""Fail-closed preflight for a digest-pinned private legacy score batch (tbt #2261).

Source: owner's historical ATP/WTA collection, linked to CDB in tbt-data PR #234/#235.
Only the 17 approved score fields, integer values, internally consistent sets/games.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from cdb_matchstat_batch import digest, unique_object

SCHEMA = "legacy_score_v1"
MAX_BYTES = 64 * 1024 * 1024
SIDES = ("p1", "p2")
SCORE_FIELDS = frozenset((
    "p1_sets_won", "p2_sets_won", "p1_games_won", "p2_games_won",
    "p1_first_set_won", "p2_first_set_won", "total_sets", "total_games",
    "tiebreak_sets", "straight_sets", "deciding_set",
    "p1_set1_games", "p2_set1_games", "p1_set2_games", "p2_set2_games",
    "p1_second_set_won", "p2_second_set_won",
))
FLAGS = frozenset(("p1_first_set_won", "p2_first_set_won", "p1_second_set_won",
                   "p2_second_set_won", "straight_sets", "deciding_set"))
BOUNDS = {"total_sets": 5, "total_games": 100, "tiebreak_sets": 5,
          "p1_sets_won": 3, "p2_sets_won": 3, "p1_games_won": 60, "p2_games_won": 60}
SET_GAMES = 7


def _check_row(values):
    for field, value in values.items():
        if field not in SCORE_FIELDS or type(value) is not int or value < 0:
            raise ValueError("Unsupported legacy score value")
        limit = 1 if field in FLAGS else BOUNDS.get(field, SET_GAMES)
        if value > limit:
            raise ValueError("Legacy score value out of range")
    g = values.get
    if None not in (g("total_sets"), g("p1_sets_won"), g("p2_sets_won")):
        if g("total_sets") != g("p1_sets_won") + g("p2_sets_won"):
            raise ValueError("Inconsistent legacy set totals")
    if None not in (g("total_games"), g("p1_games_won"), g("p2_games_won")):
        if g("total_games") != g("p1_games_won") + g("p2_games_won"):
            raise ValueError("Inconsistent legacy game totals")
    for name in ("first", "second"):
        a, b = g(f"p1_{name}_set_won"), g(f"p2_{name}_set_won")
        if a is not None and b is not None and a + b != 1:
            raise ValueError("Inconsistent legacy set winner")
        idx = 1 if name == "first" else 2
        x, y = g(f"p1_set{idx}_games"), g(f"p2_set{idx}_games")
        if x is not None and y is not None:
            if x == y:
                raise ValueError("Tied legacy set games")
            if (a is not None and a != int(x > y)) or (b is not None and b != int(y > x)):
                raise ValueError("Legacy set winner contradicts games")
    sw = (g("p1_sets_won"), g("p2_sets_won"))
    if None not in sw:
        if g("straight_sets") is not None and g("straight_sets") != int(min(sw) == 0):
            raise ValueError("Legacy straight-sets flag contradicts sets")
        if g("tiebreak_sets") is not None and g("total_sets") is not None and g("tiebreak_sets") > g("total_sets"):
            raise ValueError("Legacy tiebreak count exceeds sets")


def _check_merged(rows, history, years):
    """Existing canonical score values plus additions must stay consistent."""
    import pyarrow.parquet as pq
    wanted = {r["match_id"]: r["stats"] for r in rows}
    found = set()
    for year in sorted(years):
        table = pq.read_table(history / f"history-{year}.parquet", columns=["match_id", "stats_json"])
        for mid, raw in zip(table.column("match_id").to_pylist(), table.column("stats_json").to_pylist()):
            mid = str(mid)
            if mid not in wanted:
                continue
            old = json.loads(raw) if isinstance(raw, str) else (raw or {})
            if not isinstance(old, dict):
                raise ValueError("Invalid canonical stats")
            base = {k: v for k, v in old.items() if k in SCORE_FIELDS and v is not None}
            if any(type(v) not in (int, float) or v != int(v) for v in base.values()):
                raise ValueError("Non-integer canonical score")
            _check_row({**{k: int(v) for k, v in base.items()}, **wanted[mid]})
            found.add(mid)
    if found != set(wanted):
        raise ValueError("Legacy identity missing from pinned years")


def preflight(source, expected_sha, history):
    if (re.fullmatch(r"[a-f0-9]{64}", expected_sha) is None
            or source.stat().st_size > MAX_BYTES or digest(source) != expected_sha):
        raise ValueError("Legacy batch digest or size mismatch")
    batch = json.loads(source.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    if set(batch) != {"source", "year_digests", "rows"} or batch["source"] != SCHEMA:
        raise ValueError("Unexpected legacy batch schema")
    manifest = batch["year_digests"]
    if not isinstance(manifest, dict) or not manifest:
        raise ValueError("Missing legacy source-year pin")
    for year, sha in manifest.items():
        if (re.fullmatch(r"(?:19|20)[0-9]{2}", year) is None
                or not isinstance(sha, str) or re.fullmatch(r"[a-f0-9]{64}", sha) is None
                or digest(history / f"history-{year}.parquet") != sha):
            raise ValueError("Canonical legacy source year changed")
    rows = batch["rows"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("Empty reviewed legacy batch")
    seen, count = set(), 0
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"match_id", "stats"}:
            raise ValueError("Unexpected legacy staging row")
        mid, values = row["match_id"], row["stats"]
        if not isinstance(mid, str) or not mid.strip() or mid in seen:
            raise ValueError("Duplicate or invalid canonical identity")
        seen.add(mid)
        if not isinstance(values, dict) or not values:
            raise ValueError("Empty legacy score row")
        _check_row(values)
        count += len(values)
    _check_merged(rows, history, manifest)
    return rows, {"staged_matches": len(rows), "new_stat_values": count,
                  "changed_years": sorted(map(int, manifest))}


def main():
    source, sha, history, staged, expected = sys.argv[1:]
    try:
        rows, result = preflight(Path(source), sha, Path(history))
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        raise SystemExit("Legacy private batch validation failed") from None
    Path(staged).write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
                            encoding="utf-8")
    Path(expected).write_text(json.dumps(result, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
