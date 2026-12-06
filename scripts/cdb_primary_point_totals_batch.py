"""Validate a digest-pinned, private TennisAPI point-totals batch."""
from __future__ import annotations

from collections import Counter
import json
from datetime import datetime, timezone
from pathlib import Path
import re
import sys

from _bootstrap import ROOT  # noqa: F401
from cdb_matchstat_batch import digest, unique_object
from plan_primary_point_totals import CONTROLS, FIELDS, exact_identity
from tbt.data.history_snapshot import load_partitions
from tbt.services.statistics_gapfill import event_id

SOURCE = "tennisapi1_verified_point_totals_v1"
MAX_BYTES = 64 * 1024
PAIRS = (("p1_service_points_total", "p2_return_points_total"),
         ("p2_service_points_total", "p1_return_points_total"))


def read_batch(source, expected_digest, history):
    if (re.fullmatch(r"[a-f0-9]{64}", expected_digest) is None
            or source.stat().st_size > MAX_BYTES or digest(source) != expected_digest):
        raise ValueError("Primary batch digest or size mismatch")
    manifest = source.with_name("SHA256SUMS")
    if manifest.stat().st_size > 256 or manifest.read_text(encoding="ascii").splitlines() != [
        f"{expected_digest}  tennisapi-point-totals.json"
    ]:
        raise ValueError("Primary batch checksum manifest mismatch")
    batch = json.loads(source.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    if not isinstance(batch, dict) or set(batch) != {"source", "year_digests", "rows"} or batch["source"] != SOURCE:
        raise ValueError("Unexpected primary source schema")
    years = batch["year_digests"]
    if not isinstance(years, dict) or len(years) != 1:
        raise ValueError("Primary batch must pin one year")
    year, sha = next(iter(years.items()))
    if (re.fullmatch(r"20[0-9]{2}", year) is None or not isinstance(sha, str)
            or re.fullmatch(r"[a-f0-9]{64}", sha) is None
            or digest(history / f"history-{year}.parquet") != sha):
        raise ValueError("Primary source year changed")
    return int(year), batch["rows"]


def _positive_count(value):
    return type(value) in (float, int) and 0 < value == int(value)


def validate_rows(year, rows, matches, now):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 24:
        raise ValueError("Unexpected primary batch size")
    requested = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"match_id", "stats"}:
            raise ValueError("Unexpected primary staging row")
        mid = row["match_id"]
        if not isinstance(mid, str) or not mid or mid in requested:
            raise ValueError("Ambiguous primary canonical match")
        requested.add(mid)

    ids = Counter(event_id(match) for match in matches)
    selected = {}
    for match in matches:
        mid = str(match.match_id)
        if mid in requested:
            if mid in selected:
                raise ValueError("Ambiguous primary canonical match")
            selected[mid] = match
    if set(selected) != requested:
        raise ValueError("Primary canonical match missing")
    for row in rows:
        match = selected[row["match_id"]]
        identity = exact_identity(match, now)
        if match.scheduled_at.year != year or identity is None or ids[identity[0]] != 1:
            raise ValueError("Primary identity no longer exact")
        old = match.stats or {}
        new = row["stats"]
        if (not isinstance(new, dict) or not new or not new.keys() <= FIELDS
                or len([key for key in CONTROLS if old.get(key) is not None]) < 4):
            raise ValueError("Unapproved primary field or missing controls")
        if any(old.get(key) is not None or type(value) is not int or value <= 0
               for key, value in new.items()):
            raise ValueError("Primary row would overwrite or has an invalid point count")
        totals = {**old, **new}
        if any(not _positive_count(totals.get(a)) or not _positive_count(totals.get(b))
               or totals[a] != totals[b] for a, b in PAIRS):
            raise ValueError("Primary point totals do not reconcile")

    return rows, {"staged_matches": len(rows),
                  "new_stat_values": sum(len(row["stats"]) for row in rows),
                  "changed_years": [year], "source": SOURCE}


def main():
    source, sha, history, out, expected = map(str, sys.argv[1:])
    try:
        year, rows = read_batch(Path(source), sha, Path(history))
        rows, result = validate_rows(
            year, rows, load_partitions(Path(history)), datetime.now(timezone.utc),
        )
        Path(out).write_text("".join(json.dumps(row, sort_keys=True) + chr(10) for row in rows), encoding="utf-8")
        Path(expected).write_text(json.dumps(result, sort_keys=True) + chr(10), encoding="utf-8")
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        raise SystemExit("Private TennisAPI batch validation failed") from None


if __name__ == "__main__":
    main()
