"""Exercise the exact-stats-only guard on one disposable year. No publisher."""
from __future__ import annotations

from copy import copy
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from import_offline_linked_serve_return import _signature
from offline_exact_cdb_write import verify_persisted, write_exact_stats_partition
from tbt.data.history_snapshot import load_snapshot, manifest_path, partition_path

# Separate allow-list at the write boundary. Never inherit additions to the
# general offline importer, especially the two rates under formula review.
_DETAIL = {
    f"{side}_{field}"
    for side in ("p1", "p2")
    for field in ("first_strike_serve_win", "return_in_play_rate", "return_deep_rate",
                  "break_point_serve_win", "break_point_return_win", "net_points_win")
}


def _project(matches, rows):
    pending = {str(r["match_id"]): r for r in rows}
    if len(pending) != len(rows):
        raise ValueError("Duplicate charting stage identity")
    changed = set()
    projected = list(matches)
    for index, match in enumerate(matches):
        mid = str(match.match_id)
        row = pending.pop(mid, None)
        if row is None:
            continue
        if row["canonical"] != _signature(match):
            raise ValueError("Charting stage identity changed")
        values = row["incoming_stats"]
        if not values or not set(values) <= _DETAIL or any(
            type(v) not in (int, float) or not 0 <= v <= 1 for v in values.values()
        ):
            raise ValueError("Unexpected charting detail")
        old = match.stats or {}
        if any(old.get(k) is not None and old[k] != v for k, v in values.items()):
            raise ValueError("Charting overwrite forbidden")
        additions = {k: v for k, v in values.items() if old.get(k) is None}
        if additions:
            projected[index] = copy(match)
            projected[index].stats = {**old, **additions}
            changed.add(mid)
    if pending:
        raise ValueError("Missing canonical match")
    return projected, changed


def verify(directory: Path, year: int, matches: list, rows: list[dict]) -> dict:
    if not rows:
        return dict(overwrites=0, replay_delta=0, canonical_rows_checked=0, added_values=0)
    projected, changed = _project(matches, rows)
    expected = sum(len(r["incoming_stats"]) for r in rows)
    with TemporaryDirectory(prefix="charting-replay-") as temp:
        scratch = Path(temp)
        for src in (manifest_path(directory), partition_path(directory, year)):
            copyfile(src, scratch / src.name)
        write_exact_stats_partition(scratch, year, projected, changed)
        proof = verify_persisted(directory, scratch, rows, [year])
        if proof["added_values"] != expected or proof["existing_values_overwritten"]:
            raise ValueError("Charting stage is not strictly additive")
        _, replay = _project(load_snapshot(partition_path(scratch, year)), rows)
        if replay:
            raise ValueError("Charting replay was not idempotent")
        return dict(overwrites=proof["existing_values_overwritten"], replay_delta=len(replay),
                    canonical_rows_checked=proof["canonical_rows_checked"], added_values=expected)
