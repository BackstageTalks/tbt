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
from tbt.data.history_snapshot import list_partition_years, load_manifest, load_snapshot, manifest_path, partition_path, update_year_manifest
from tbt.utils import event_hall_witnesses, normalize_surface, surface_setting

RAW = "Red clay indoor"
OLD = "indoor_hard"
NEW = "clay"
GUARDS = ("match_id", "tour", "scheduled_at", "tournament_id", "player1_id", "player2_id", "surface", "indoor", "ground_type")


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
    environment = event.get("_tbt_environment") if isinstance(event.get("_tbt_environment"), dict) else {}
    witnesses = [w for scope in (event, environment) for w in event_hall_witnesses(scope)]
    court = environment.get("court") if isinstance(environment.get("court"), dict) else {}
    witnesses += [value for value in (court.get("setting"), court.get("surface")) if value is not None]
    if any(normalize_surface(text) not in (NEW, "unknown") and _material(text) for text in witnesses if isinstance(text, str)):
        return "other_material"
    if any(surface_setting(value) is False for value in witnesses):
        return "other_setting"
    return None


def _material(text) -> bool:
    return any(word in text.lower() for word in ("hard", "grass", "carpet", "acrylic"))


def load_editions(path) -> dict:
    """Editions a person checked against an official page: {(tour, tournament_id): (first, last)}.

    The stored label alone proves nothing: `match_facts` copies the tournament's current surface into old matches
    when the event has none. Linz 2025 was indoor hard and carries the clay label of 2026.
    """
    found = {}
    for row in json.loads(Path(path).read_text()):
        key = str(row["tour"]).lower(), str(row["tournament_id"])
        first, last = (pd.Timestamp(row[name], tz="UTC") for name in ("first_day", "last_day"))
        if key in found or not str(row.get("evidence") or "").startswith("https://") or row.get("surface") != "clay indoor":
            raise SystemExit("Edition list needs unique, evidenced indoor clay editions")
        if not pd.Timedelta(0) <= last - first <= pd.Timedelta(days=14):
            raise SystemExit("An edition covers at most 15 days")
        found[key] = first, last + pd.Timedelta(days=1)
    return found


def _confirmed(item, editions) -> bool:
    window = editions.get((item["tour"].lower(), item["tournament_id"]))
    return bool(window) and window[0] <= pd.Timestamp(item["scheduled_at"]) < window[1]


def check_input(directory) -> str:
    """Every partition must match the manifest, and a match ID may exist only once in the whole history."""
    years = load_manifest(directory).get("years") or {}
    on_disk = list_partition_years(directory)
    if sorted(int(y) for y in years) != on_disk:
        raise SystemExit("Partitions and manifest differ")
    ids = []
    for year in on_disk:
        path = partition_path(directory, year)
        if hashlib.sha256(path.read_bytes()).hexdigest() != years[str(year)].get("sha256"):
            raise SystemExit(f"Partition {year} does not match the manifest")
        ids.append(pd.read_parquet(path, columns=["match_id"])["match_id"].astype(str))
    if pd.concat(ids).duplicated().any():
        raise SystemExit("A match ID exists more than once in the history")
    return hashlib.sha256(json.dumps({y: years[y]["sha256"] for y in sorted(years)}, sort_keys=True).encode()).hexdigest()


def plan(directory, editions) -> tuple[list[dict], dict]:
    rows, counts = [], {}
    for year in list_partition_years(directory):
        frame = pd.read_parquet(partition_path(directory, year), columns=[k for k in GUARDS if k != "ground_type"] + ["provider_context_json"])
        named = frame[frame["surface"].eq(OLD) & frame["provider_context_json"].fillna("").str.contains(RAW, regex=False)]
        for row in named.itertuples(index=False):
            item = _row(row)
            reason = "raw_label_differs" if item["ground_type"] != RAW else _refusal(item)
            if reason is None and not _confirmed(item, editions):
                reason = "edition_unconfirmed"
            counts[reason or "planned"] = counts.get(reason or "planned", 0) + 1
            if reason is None:
                item.pop("_context")
                rows.append({"utc_year": year, **item, "new_surface": NEW})
    return rows, counts


def digest(rows) -> str:
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def apply(directory, rows) -> list[int]:
    """Change only `surface`. Every row of every year is validated before the first partition is replaced."""
    years, ready = sorted({row["utc_year"] for row in rows}), []
    check_input(directory)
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
        ready.append((year, path, after))
    staged = []
    try:
        for year, path, after in ready:
            temporary = path.with_name(path.name + ".surface.tmp")
            staged.append((year, path, temporary, len(after)))
            after.to_parquet(temporary, engine="pyarrow", compression="zstd", index=False)
            if len(load_snapshot(temporary)) != len(after):
                raise ValueError("Candidate partition unreadable")
        for year, path, temporary, count in staged:
            meta = {"sha256": hashlib.sha256(temporary.read_bytes()).hexdigest(), "bytes": temporary.stat().st_size, "rows": count}
            temporary.replace(path)
            update_year_manifest(directory, year, meta)
    finally:
        for _, _, temporary, _ in staged:
            temporary.unlink(missing_ok=True)
    return years


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--editions", type=Path, required=True, help="private JSON of officially confirmed editions")
    parser.add_argument("--rehearse", type=Path, help="empty directory for a changed copy")
    parser.add_argument("--private-out", type=Path, help="full plan with match IDs; keep it out of public logs")
    args = parser.parse_args()
    pinned = check_input(args.directory)
    editions = load_editions(args.editions)
    rows, counts = plan(args.directory, editions)
    by_year = {str(y): sum(r["utc_year"] == y for r in rows) for y in sorted({r["utc_year"] for r in rows})}
    print(json.dumps({"mode": "read_only", "planned": len(rows), "by_year": by_year, "counts": counts, "plan_sha256": digest(rows), "input_sha256": pinned}))
    if args.private_out:
        args.private_out.write_text(json.dumps(rows, indent=1))
    if args.rehearse:
        if args.rehearse.exists() and any(args.rehearse.iterdir()):
            raise SystemExit("The rehearsal directory must be empty")
        args.rehearse.mkdir(parents=True, exist_ok=True)
        for source in [manifest_path(args.directory), *(partition_path(args.directory, y) for y in list_partition_years(args.directory))]:
            shutil.copy2(source, args.rehearse / source.name)
        apply(args.rehearse, rows)
        again, _ = plan(args.rehearse, editions)
        print(json.dumps({"mode": "rehearsal_copy", "changed": len(rows), "left_after": len(again)}))


if __name__ == "__main__":
    main()
