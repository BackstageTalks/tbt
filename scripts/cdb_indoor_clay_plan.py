"""Plan for stored matches that the provider calls "Red clay indoor" but the CDB calls indoor hard.

Reads a downloaded copy of the history partitions. It never contacts the release store: `--rehearse` changes
only a copy in another directory. A real write needs the owner's consent, a backup and the CDB writer lock.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
import shutil
import unicodedata

import pandas as pd

from _bootstrap import ROOT  # noqa: F401
from tbt.data.history_snapshot import list_partition_years, load_manifest, load_snapshot, manifest_path, partition_path, update_year_manifest
from tbt.utils import event_hall_witnesses, normalize_surface, surface_setting

RAW = "Red clay indoor"
OLD = "indoor_hard"
NEW = "clay"
GUARDS = ("match_id", "tour", "scheduled_at", "tournament_id", "player1_id", "player2_id", "player1_name", "player2_name", "surface", "indoor", "round_name", "winner_id", "ground_type", "context_sha256")
RECEIPT_KEYS = ("match_id", "tour", "scheduled_at", "tournament_id", "player1_id", "player2_id", "round_name", "winner_id")
OFFICIAL_KEYS = ("official_player1", "official_player2", "official_winner", "official_surface")
DERIVED = {"ground_type", "context_sha256"}


def _text(value) -> str:
    return "" if value is None or pd.isna(value) else str(value)


def _row(row) -> dict:
    context = json.loads(row.provider_context_json or "{}")
    facts = context.get("_tbt_match_facts") or {}
    values = {key: _text(getattr(row, key)) for key in GUARDS if key not in DERIVED}
    return {**values, "ground_type": _text(facts.get("ground_type")), "context_sha256": hashlib.sha256(row.provider_context_json.encode()).hexdigest(), "_context": context}


def _refusal(item) -> str | None:
    if item["indoor"] != "True":
        return "indoor_flag_differs"
    event = item["_context"]
    environment = event.get("_tbt_environment") if isinstance(event.get("_tbt_environment"), dict) else {}
    witnesses = [w for scope in (event, environment) for w in event_hall_witnesses(scope)]
    # Inspect explicit structured material/setting on BOTH native and compact witnesses.
    # Shared helper does not include these nested fields.
    for scope in (event, environment):
        tournament = scope.get("tournament") if isinstance(scope.get("tournament"), dict) else {}
        unique = tournament.get("uniqueTournament") if isinstance(tournament.get("uniqueTournament"), dict) else {}
        for node in (scope, tournament, unique):
            court = node.get("court") if isinstance(node.get("court"), dict) else {}
            for part in (node, court):
                witnesses.extend(part[key] for key in ("surface", "setting", "groundType", "ground_type") if key in part and part[key] is not None)
                for key in ("indoor", "isIndoor"):
                    if key in part:
                        witnesses.append({"true": True, "1": True, "false": False, "0": False}.get(str(part[key]).strip().lower()))
    if any(_material(text) for text in witnesses if isinstance(text, str)):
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
    seen_matches = set()
    proof_root = Path(path).resolve().parent
    for row in json.loads(Path(path).read_text()):
        key = str(row["tour"]).lower(), str(row["tournament_id"])
        first, last = (pd.Timestamp(row[name], tz="UTC") for name in ("first_day", "last_day"))
        if key in found or not str(row.get("evidence") or "").startswith("https://") or row.get("surface") != "clay indoor":
            raise SystemExit("Edition list needs unique, evidenced indoor clay editions")
        if not pd.Timedelta(0) <= last - first <= pd.Timedelta(days=14):
            raise SystemExit("An edition covers at most 15 days")
        receipts = {}
        for receipt in row.get("match_receipts", []):
            rid = receipt.get("match_id")
            if (not isinstance(rid, str) or not rid or rid in seen_matches
                    or any(not isinstance(receipt.get(k), str) or not receipt[k] for k in (*RECEIPT_KEYS, *OFFICIAL_KEYS))
                    or normalize_surface(receipt["official_surface"]) != NEW or surface_setting(receipt["official_surface"]) is not True
                    or (receipt["tour"].lower(), receipt["tournament_id"]) != key
                    or receipt["player1_id"] == receipt["player2_id"]
                    or receipt["winner_id"] not in (receipt["player1_id"], receipt["player2_id"])
                    or not str(receipt.get("official_match_url") or "").startswith("https://")
                    or not re.fullmatch(r"[a-f0-9]{64}", str(receipt.get("source_sha256") or ""))):
                raise SystemExit("Invalid, incomplete or duplicated match-level receipt")
            # Verify the exact independently reviewed source bytes; path is local and contained.
            source_rel = Path(str(receipt.get("source_file") or ""))
            source = (proof_root / source_rel).resolve()
            if source_rel.is_absolute() or not source.is_relative_to(proof_root) or not source.is_file():
                raise SystemExit("Match receipt source file missing or outside proof directory")
            if hashlib.sha256(source.read_bytes()).hexdigest() != receipt["source_sha256"]:
                raise SystemExit("Match receipt source SHA256 mismatch")
            stamp = pd.Timestamp(receipt["scheduled_at"])
            if stamp.tz is None or not first <= stamp < last + pd.Timedelta(days=1):
                raise SystemExit("Match receipt outside its edition")
            seen_matches.add(rid)
            receipts[rid] = receipt
        found[key] = first, last + pd.Timedelta(days=1), receipts
    return found


def _name(value) -> set[str]:
    plain = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()
    return {word for word in re.split(r"[^a-z]+", plain) if len(word) > 2}


def _same_people(item, receipt) -> bool:
    """The official page names people, not our IDs. Both names and the winner must fit in exactly one orientation."""
    ours = {item["player1_id"]: _name(item["player1_name"]), item["player2_id"]: _name(item["player2_name"])}
    first, second, winner = (_name(receipt[key]) for key in ("official_player1", "official_player2", "official_winner"))
    one, two = ours[item["player1_id"]], ours[item["player2_id"]]
    straight, turned = bool(one & first and two & second), bool(one & second and two & first)
    loser = next(names for key, names in ours.items() if key != item["winner_id"])
    return straight != turned and bool(ours[item["winner_id"]] & winner) and not loser & winner


def _confirmed(item, editions) -> bool:
    window = editions.get((item["tour"].lower(), item["tournament_id"]))
    if not window or not window[0] <= pd.Timestamp(item["scheduled_at"]) < window[1]:
        return False
    receipt = window[2].get(item["match_id"])
    if not receipt or not item["round_name"] or not item["winner_id"]:
        return False
    return (all(item[k] == receipt[k] for k in RECEIPT_KEYS if k != "scheduled_at")
            and pd.Timestamp(item["scheduled_at"]) == pd.Timestamp(receipt["scheduled_at"]) and _same_people(item, receipt))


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
        frame = pd.read_parquet(partition_path(directory, year), columns=[k for k in GUARDS if k not in DERIVED] + ["provider_context_json"])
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


def apply(directory, rows, editions, *, expected_input_sha256: str) -> list[int]:
    """Change only `surface`. Every row of every year is validated before the first partition is replaced."""
    years, ready = sorted({row["utc_year"] for row in rows}), []
    if check_input(directory) != expected_input_sha256:
        raise SystemExit("Rehearsal input changed since plan")
    expected, _ = plan(directory, editions)
    if rows != expected:
        raise SystemExit("Rehearsal plan differs from independently regenerated exact plan")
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
        apply(args.rehearse, rows, editions, expected_input_sha256=pinned)
        again, _ = plan(args.rehearse, editions)
        print(json.dumps({"mode": "rehearsal_copy", "changed": len(rows), "left_after": len(again)}))


if __name__ == "__main__":
    main()
