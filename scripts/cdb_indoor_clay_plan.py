"""Plan for stored matches that the provider calls "Red clay indoor" but the CDB calls indoor hard.

Reads a downloaded copy of the history partitions. It never contacts the release store: `--rehearse` changes
only a copy in another directory. A real write needs the owner's consent, a backup and the CDB writer lock.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil

import pandas as pd

from _bootstrap import ROOT  # noqa: F401
from tbt.data.history_snapshot import list_partition_years, load_snapshot, manifest_path, partition_path, update_year_manifest
from tbt.utils import agreed_setting, normalize_surface, surface_setting

RAW = "Red clay indoor"
OLD = "indoor_hard"
NEW = "clay"
GUARDS = ("match_id", "scheduled_at", "tournament_id", "player1_id", "player2_id", "surface", "indoor", "ground_type")


def _text(value) -> str:
    return "" if value is None or pd.isna(value) else str(value)


def _row(row) -> dict:
    context = json.loads(row.provider_context_json or "{}")
    facts = context.get("_tbt_match_facts") or {}
    values = {key: _text(getattr(row, key)) for key in GUARDS if key != "ground_type"}
    return {**values, "ground_type": _text(facts.get("ground_type")), "_context": context}


def _refusal(item) -> str | None:
    if item["indoor"] != "True":
        return "indoor_flag_differs"
    event = item["_context"]
    environment = event.get("_tbt_environment") or {}
    court = environment.get("court") if isinstance(environment.get("court"), dict) else {}
    texts = [text for text in (event.get("groundType"), event.get("surface"), court.get("surface")) if isinstance(text, str) and text]
    if any(normalize_surface(text) not in (NEW, "unknown") for text in texts):
        return "other_material"
    settings = [environment.get("indoor"), court.get("setting"), event.get("indoor"), *texts]
    if agreed_setting(True, *settings) is not True or any(surface_setting(value) is False for value in settings):
        return "other_setting"
    return None


def plan(directory) -> tuple[list[dict], dict]:
    rows, counts = [], {}
    for year in list_partition_years(directory):
        frame = pd.read_parquet(partition_path(directory, year), columns=[k for k in GUARDS if k != "ground_type"] + ["provider_context_json"])
        if frame["match_id"].astype(str).duplicated().any():
            raise SystemExit(f"Duplicate match identity in {year}")
        named = frame[frame["surface"].eq(OLD) & frame["provider_context_json"].fillna("").str.contains(RAW, regex=False)]
        for row in named.itertuples(index=False):
            item = _row(row)
            reason = "raw_label_differs" if item["ground_type"] != RAW else _refusal(item)
            counts[reason or "planned"] = counts.get(reason or "planned", 0) + 1
            if reason is None:
                item.pop("_context")
                rows.append({"utc_year": year, **item, "new_surface": NEW})
    return rows, counts


def digest(rows) -> str:
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def apply(directory, rows) -> list[int]:
    """Change only `surface`, and only in rows that still hold every guarded value of the plan."""
    years = sorted({row["utc_year"] for row in rows})
    for year in years:
        batch = {row["match_id"]: row for row in rows if row["utc_year"] == year}
        path = partition_path(directory, year)
        before = pd.read_parquet(path, engine="pyarrow")
        ids = before["match_id"].astype(str)
        chosen = ids.isin(batch)
        if ids.duplicated().any() or int(chosen.sum()) != len(batch):
            raise SystemExit(f"Planned identity missing or duplicated in {year}")
        for row in before[chosen].itertuples(index=False):
            now, planned = _row(row), batch[str(row.match_id)]
            if any(now[key] != planned[key] for key in GUARDS) or _refusal(now) or planned["surface"] != OLD or planned["new_surface"] != NEW:
                raise SystemExit("Row changed since the plan: " + str(row.match_id))
        after = before.copy(deep=True)
        after.loc[chosen, "surface"] = NEW
        pd.testing.assert_frame_equal(after.drop(columns="surface"), before.drop(columns="surface"), check_dtype=True)
        if set(ids[after["surface"].ne(before["surface"]) & ~(after["surface"].isna() & before["surface"].isna())]) != set(batch):
            raise ValueError("Unplanned surface change")
        temporary = path.with_name(path.name + ".surface.tmp")
        try:
            after.to_parquet(temporary, engine="pyarrow", compression="zstd", index=False)
            if len(load_snapshot(temporary)) != len(after):
                raise ValueError("Candidate partition unreadable")
            meta = {"sha256": hashlib.sha256(temporary.read_bytes()).hexdigest(), "bytes": temporary.stat().st_size, "rows": len(after)}
            temporary.replace(path)
            update_year_manifest(directory, year, meta)
        finally:
            temporary.unlink(missing_ok=True)
    return years


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--rehearse", type=Path, help="empty directory for a changed copy")
    parser.add_argument("--private-out", type=Path, help="full plan with match IDs; keep it out of public logs")
    args = parser.parse_args()
    rows, counts = plan(args.directory)
    by_year = {str(y): sum(r["utc_year"] == y for r in rows) for y in sorted({r["utc_year"] for r in rows})}
    print(json.dumps({"mode": "read_only", "planned": len(rows), "by_year": by_year, "counts": counts, "plan_sha256": digest(rows)}))
    if args.private_out:
        args.private_out.write_text(json.dumps(rows, indent=1))
    if args.rehearse:
        if args.rehearse.exists() and any(args.rehearse.iterdir()):
            raise SystemExit("The rehearsal directory must be empty")
        args.rehearse.mkdir(parents=True, exist_ok=True)
        for source in [manifest_path(args.directory), *(partition_path(args.directory, y) for y in list_partition_years(args.directory))]:
            shutil.copy2(source, args.rehearse / source.name)
        apply(args.rehearse, rows)
        again, _ = plan(args.rehearse)
        print(json.dumps({"mode": "rehearsal_copy", "changed": len(rows), "left_after": len(again)}))


if __name__ == "__main__":
    main()
