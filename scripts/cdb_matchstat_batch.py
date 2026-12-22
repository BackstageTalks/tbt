"""Fail-closed preflight for a digest-pinned private Matchstat batch."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path

COUNT_FIELDS = frozenset(f"p{side}_{name}" for side in (1, 2)
                         for name in ("service_points_total", "return_points_total"))
RATE_FIELDS = frozenset(f"p{side}_{name}" for side in (1, 2) for name in (
    "first_serve_win", "second_serve_win", "service_points_won", "return_points_won",
    "break_point_serve_win", "break_point_return_win",
))
OTHER_COUNTS = frozenset(f"p{side}_{name}" for side in (1, 2)
                         for name in ("aces", "double_faults"))
SCHEMA = "matchstat_draws_v1"
RAPTOR_SCHEMA = "raptor_ace_df_v1"
APISH_SCHEMA = "apish_history_v1"  # same fields and checks, archived API.SH histories
MAX_BYTES = 16 * 1024 * 1024


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def unique_object(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def preflight(source, expected_sha, history, *, tag=None):
    if (re.fullmatch(r"[a-f0-9]{64}", expected_sha) is None
            or source.stat().st_size > MAX_BYTES or digest(source) != expected_sha):
        raise ValueError("Matchstat batch digest or size mismatch")
    batch = json.loads(source.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    if set(batch) != {"source", "year_digests", "rows"} or batch["source"] not in (SCHEMA, APISH_SCHEMA, RAPTOR_SCHEMA):
        raise ValueError("Unexpected Matchstat batch schema")
    raptor = batch["source"] == RAPTOR_SCHEMA
    if tag is not None and tag.startswith("blinq-matchstat-raptor-") != raptor:
        raise ValueError("Source and private release tag disagree")
    manifest = batch["year_digests"]
    if not isinstance(manifest, dict) or not manifest:
        raise ValueError("Missing Matchstat source-year pin")
    for year, sha in manifest.items():
        if (re.fullmatch(r"(?:19|20)[0-9]{2}", year) is None
                or not isinstance(sha, str) or re.fullmatch(r"[a-f0-9]{64}", sha) is None
                or digest(history / f"history-{year}.parquet") != sha):
            raise ValueError("Canonical Matchstat source year changed")
    rows = batch["rows"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("Empty reviewed Matchstat batch")
    seen, count = set(), 0
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"match_id", "stats"}:
            raise ValueError("Unexpected Matchstat staging row")
        mid, values = row["match_id"], row["stats"]
        if not isinstance(mid, str) or not mid.strip() or mid in seen:
            raise ValueError("Duplicate or invalid canonical identity")
        seen.add(mid)
        if not isinstance(values, dict) or not values:
            raise ValueError("Empty Matchstat statistics")
        for field, value in values.items():
            if raptor and (field not in OTHER_COUNTS or type(value) is not int):
                raise ValueError("Raptor supports only integer ace and double fault counts")
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError("Invalid Matchstat statistic")
            if field in COUNT_FIELDS or field in OTHER_COUNTS:
                if int(value) != value or (field in COUNT_FIELDS and value == 0):
                    raise ValueError("Invalid Matchstat count")
            elif field not in RATE_FIELDS or value > 1:
                raise ValueError("Invalid or unsupported Matchstat rate")
            count += 1
    return rows, {"staged_matches": len(rows), "new_stat_values": count,
                  "changed_years": sorted(map(int, manifest))}


def main():
    source, sha, history, staged, expected = sys.argv[1:]
    try:
        rows, result = preflight(Path(source), sha, Path(history), tag=os.getenv("MATCHSTAT_TAG"))
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        # Do not let exception messages disclose source content or an identity.
        raise SystemExit("Matchstat private batch validation failed") from None
    Path(staged).write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
                            encoding="utf-8")
    Path(expected).write_text(json.dumps(result, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
