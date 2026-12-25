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
import tempfile
from urllib.parse import urlsplit
import unicodedata

import pandas as pd

from _bootstrap import ROOT  # noqa: F401
from tbt.data.history_snapshot import (MANIFEST_SCHEMA_VERSION, SNAPSHOT_SCHEMA_VERSION, list_partition_years,
                                       load_snapshot, manifest_path, partition_path, update_year_manifest)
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


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _json(raw):
    return json.loads(raw, object_pairs_hook=_unique_pairs)


def _native_id(value):
    return str(value) if type(value) in (str, int) and str(value).isascii() and str(value).isdecimal() and int(value) > 0 else ""


def _claims(*values):
    ids = [_native_id(value) for value in values if value not in (None, "")]
    return ids[0] if ids and all(i and i == ids[0] for i in ids) else ""


def _round(value):
    token = " ".join(re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).split())
    aliases = {"final": "f", "semifinal": "sf", "semi final": "sf",
               "quarterfinal": "qf", "quarter final": "qf",
               **{f"round of {n}": f"r{n}" for n in (16, 32, 64, 128)}}
    return aliases.get(token, token)


def _native_only(value):
    if isinstance(value, dict):
        return all(not key.startswith("_tbt_") and _native_only(v) for key, v in value.items())
    if isinstance(value, list):
        return all(_native_only(v) for v in value)
    return True


def _native_receipt(receipt, raw, key):
    """Parse only the original, existing TennisAPI category-calendar JSON shape.

    This is the documented category_events route in tbt.providers.rapidapi;
    neither a typed receipt nor a hash by itself proves the source's claims.
    Unknown source hosts, shapes and categories HOLD. A trusted independent
    archive index must attest the provenance of the pinned bytes separately.
    """
    if receipt.get("source_kind") != "tennisapi1_original_category_calendar":
        raise SystemExit("Unsupported receipt source kind")
    url = urlsplit(str(receipt.get("source_url") or ""))
    stamp = pd.Timestamp(receipt["scheduled_at"]).tz_convert("UTC")
    native_category = {"atp": 3, "wta": 6}.get(key[0])
    path = f"/api/tennis/category/{native_category}/events/{stamp.day}/{stamp.month}/{stamp.year}"
    if (native_category is None or url.scheme != "https" or url.netloc != "tennisapi1.p.rapidapi.com"
            or url.path != path or url.query or url.fragment):
        raise SystemExit("Native source URL is not the exact supported calendar route")
    try:
        payload = _json(raw)
        if not isinstance(payload, dict) or not isinstance(payload.get("events"), list) or not _native_only(payload):
            raise ValueError("non-native or merged source")
        event_id = _native_id(receipt.get("native_event_id"))
        event_keys = ("id", "eventId", "event_id")
        # Count every occurrence mentioning the target under ANY supported
        # alias, even a contradictory row. Filtering those first with
        # _claims would silently let a clean duplicate hide bad evidence.
        events = [event for event in payload["events"] if isinstance(event, dict)
                  and event_id and any(_native_id(event.get(k)) == event_id for k in event_keys)]
        if not event_id or len(events) != 1:
            raise ValueError("missing or ambiguous native event")
        event = events[0]
        if (_native_id(event.get("id")) != event_id
                or _claims(*(event.get(k) for k in event_keys)) != event_id
                or not isinstance(event.get("tournament"), dict)):
            raise ValueError("missing or conflicting native event/tournament aliases")
        tournament = event["tournament"]
        season = event.get("season") or {}
        native_season = _native_id(season.get("id"))
        native_tournament = _native_id(tournament.get("id"))
        raw_category = (tournament.get("category") or {}).get("id")
        if (native_tournament != key[1]
                or _claims(tournament.get("id"), tournament.get("tournamentId"),
                           event.get("tournamentId"), event.get("tournament_id")) != native_tournament
                or _native_id(raw_category) != str(native_category)
                or _claims(raw_category, tournament.get("categoryId"), event.get("categoryId"),
                           event.get("category_id"), (event.get("category") or {}).get("id")) != str(native_category)
                or not native_season
                or _claims(season.get("id"), season.get("seasonId"), event.get("seasonId"),
                           event.get("seasonid"), event.get("season_id")) != native_season):
            raise ValueError("native category or edition mismatch or conflicting aliases")
        if type(event.get("startTimestamp")) is not int or pd.Timestamp(event["startTimestamp"], unit="s", tz="UTC") != stamp:
            raise ValueError("native UTC start mismatch")
        for field in ("scheduled_at", "scheduledAt", "startTime"):
            if event.get(field) not in (None, ""):
                v = event[field]
                other = pd.Timestamp(v, unit="s", tz="UTC") if type(v) is int else pd.Timestamp(v)
                if other.tz is None or other != stamp:
                    raise ValueError("conflicting native schedule alias")
        wanted_round = _round(receipt["round_name"])
        round_aliases = ((event.get("roundInfo") or {}).get("name"), event.get("roundName"), event.get("round_name"))
        if (not wanted_round or _round(round_aliases[0]) != wanted_round
                or any(_round(value) != wanted_round for value in round_aliases if value not in (None, ""))):
            raise ValueError("native round mismatch")
        if (event.get("status") or {}).get("type") != "finished":
            raise ValueError("native status not finished")
        home, away = event["homeTeam"], event["awayTeam"]
        h, a = _native_id(home.get("id")), _native_id(away.get("id"))
        if (not h or not a or h == a or {h, a} != {receipt["player1_id"], receipt["player2_id"]}
                or _claims(home.get("id"), event.get("homeTeamId"), event.get("home_team_id")) != h
                or _claims(away.get("id"), event.get("awayTeamId"), event.get("away_team_id")) != a
                or home.get("type") not in (1, "1") or away.get("type") not in (1, "1")
                or type(event.get("winnerCode")) is not int or event["winnerCode"] not in (1, 2)):
            raise ValueError("native singles identity mismatch")
        w = h if event["winnerCode"] == 1 else a
        # winnerCode is the native orientation. Any additional native
        # winner ID must confirm the SAME participant, never override it.
        if (w != receipt["winner_id"]
                or _claims(w, event.get("winnerId"), event.get("winner_id"), event.get("winnerTeamId"),
                           event.get("winner_team_id"), (event.get("winner") or {}).get("id")) != w):
            raise ValueError("native winner mismatch or conflicting aliases")
        names = {h:home.get("name"), a:away.get("name")}
        pair = (receipt["official_player1"], receipt["official_player2"])
        if (not all(isinstance(n, str) and n.strip() for n in names.values())
                or set(pair) != set(names.values()) or receipt["official_winner"] != names[w]):
            raise ValueError("reported official names/winner differ from source bytes")
        # Only the match's own raw groundType is sufficient. No current
        # tournament fallback, reconstructed summary or conflicting raw witness.
        surface = event.get("groundType")
        if (not isinstance(surface, str) or normalize_surface(surface) != NEW
                or surface_setting(surface) is not True or _material(surface)
                or _refusal({"indoor": "True", "_context": event})
                or receipt["official_surface"] != surface):
            raise ValueError("source bytes do not prove own indoor clay surface")
        return {"event_id": event_id, "season_id": native_season}
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise SystemExit("Native receipt semantic proof failed: " + str(exc)) from exc


def load_editions(path, expected_sha256) -> dict:
    """Independently pinned edition manifest with parsed native own-match receipts.

    The stored label alone proves nothing: `match_facts` copies the tournament's current surface into old matches
    when the event has none. Linz 2025 was indoor hard and carries the clay label of 2026.
    """
    found = {}
    seen_matches = set()
    proof_root = Path(path).resolve().parent
    pinned = Path(path).read_bytes()
    if not re.fullmatch(r"[a-f0-9]{64}", str(expected_sha256 or "")) or hashlib.sha256(pinned).hexdigest() != expected_sha256:
        raise SystemExit("Edition receipt manifest digest mismatch")
    for row in _json(pinned):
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
            raw = source.read_bytes()
            if hashlib.sha256(raw).hexdigest() != receipt["source_sha256"]:
                raise SystemExit("Match receipt source SHA256 mismatch")
            stamp = pd.Timestamp(receipt["scheduled_at"])
            if stamp.tz is None or not first <= stamp < last + pd.Timedelta(days=1):
                raise SystemExit("Match receipt outside its edition")
            seen_matches.add(rid)
            parsed = _native_receipt(receipt, raw, key)
            receipts[rid] = {**receipt, "_native": parsed}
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
    ctx = item["_context"]
    native = receipt["_native"]
    identity = ctx.get("_tbt_event_identity") or {}
    if not isinstance(identity, dict) or identity.get("status") in {"mismatch", "conflict"}:
        return False
    # Require the canonical native marker as well as consistent aliases.
    if (_native_id(ctx.get("_tbt_provider_event_id")) != native["event_id"]
            or _claims(ctx.get("_tbt_provider_event_id"), ctx.get("provider_event_id"),
                       ctx.get("event_id"), ctx.get("eventId"), ctx.get("id"), identity.get("event_id")) != native["event_id"]):
        return False
    # Stored compact context may carry stale root or nested aliases too.
    # An absent optional witness is not a contrary witness; an explicit
    # incompatible one is not silently discarded.
    season = ctx.get("season") if isinstance(ctx.get("season"), dict) else {}
    tournament = ctx.get("tournament") if isinstance(ctx.get("tournament"), dict) else {}
    if (_claims(native["season_id"], season.get("id"), season.get("seasonId"),
                ctx.get("seasonId"), ctx.get("seasonid"), ctx.get("season_id")) != native["season_id"]
            or _claims(item["tournament_id"], tournament.get("id"), tournament.get("tournamentId"),
                       ctx.get("tournamentId"), ctx.get("tournament_id")) != item["tournament_id"]
            or _claims(item["winner_id"], ctx.get("winnerId"), ctx.get("winner_id"), ctx.get("winnerTeamId"),
                       ctx.get("winner_team_id")) != item["winner_id"]):
        return False
    return (all(item[k] == receipt[k] for k in RECEIPT_KEYS if k != "scheduled_at")
            and pd.Timestamp(item["scheduled_at"]) == pd.Timestamp(receipt["scheduled_at"]) and _same_people(item, receipt))


def check_input(directory) -> str:
    """Strict manifest, partition metadata, UTC year and global unique IDs."""
    directory = Path(directory).resolve()
    mp = manifest_path(directory)
    if mp.is_symlink() or not mp.is_file():
        raise SystemExit("Missing or linked history manifest")
    raw = mp.read_bytes()
    try:
        manifest = _json(raw)
        if (type(manifest.get("manifest_schema_version")) is not int
                or manifest["manifest_schema_version"] != MANIFEST_SCHEMA_VERSION
                or type(manifest.get("partition_schema_version")) is not int
                or manifest["partition_schema_version"] != SNAPSHOT_SCHEMA_VERSION):
            raise ValueError("invalid manifest schema")
        years = manifest.get("years")
        if not isinstance(years, dict) or not years or any(not re.fullmatch(r"[0-9]{4}", y) for y in years):
            raise ValueError("invalid manifest years")
        on_disk = list_partition_years(directory)
        all_files = {p.name for p in directory.glob("history-*.parquet")}
        if sorted(int(y) for y in years) != on_disk or all_files != {partition_path(directory, y).name for y in on_disk}:
            raise ValueError("partitions and manifest differ")
        seen = set()
        for year in on_disk:
            path = partition_path(directory, year)
            entry = years[str(year)]
            if (path.is_symlink() or not isinstance(entry, dict)
                    or type(entry.get("year")) is not int or entry["year"] != year
                    or entry.get("asset") != path.name
                    or type(entry.get("rows")) is not int or entry["rows"] <= 0
                    or type(entry.get("bytes")) is not int or entry["bytes"] != path.stat().st_size
                    or not re.fullmatch(r"[a-f0-9]{64}", str(entry.get("sha256") or ""))
                    or hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]):
                raise ValueError(f"partition {year} metadata does not match manifest")
            frame = pd.read_parquet(path, columns=["match_id", "scheduled_at"])
            if len(frame) != entry["rows"]:
                raise ValueError(f"partition {year} row count does not match manifest")
            if any(not isinstance(mid, str) or not mid for mid in frame["match_id"]):
                raise ValueError("missing or invalid match ID")
            ids = set(frame["match_id"])
            if len(ids) != len(frame) or seen & ids:
                raise ValueError("A match ID exists more than once in the history")
            if any(pd.isna(t) or pd.Timestamp(t).tz is None or pd.Timestamp(t).tz_convert("UTC").year != year for t in frame["scheduled_at"]):
                raise ValueError("partition UTC year differs")
            seen.update(ids)
    except (ValueError, KeyError, AttributeError, TypeError, OSError) as exc:
        raise SystemExit("Invalid history manifest: " + str(exc)) from exc
    # Bind metadata as well as partition digests, including untouched years.
    return hashlib.sha256(raw).hexdigest()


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


def _separate_output(source, proof, output):
    output = Path(output)
    if output.exists() or output.is_symlink():
        raise SystemExit("Output must be a new path")
    target = output.resolve()
    for protected in (Path(source).resolve(), Path(proof).resolve()):
        if target == protected or target.is_relative_to(protected) or protected.is_relative_to(target):
            raise SystemExit("Output must be disjoint from input and proof")
    if not target.parent.is_dir():
        raise SystemExit("Output parent must already exist")
    return target


def rehearse(source, destination, rows, editions, *, proof, expected_input_sha256):
    """Stage an independent copy; promote the complete directory or discard it.

    No writer accepts the input directory. The mutator is a nested closure
    operating only on the newly created temporary sibling candidate directory.
    """
    source = Path(source).resolve()
    destination = _separate_output(source, proof, destination)
    if check_input(source) != expected_input_sha256:
        raise SystemExit("Rehearsal input changed since plan")
    expected, _ = plan(source, editions)
    if rows != expected:
        raise SystemExit("Rehearsal plan differs from independently regenerated exact plan")

    def change_stage(directory):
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


    with tempfile.TemporaryDirectory(prefix=".indoor-clay-", dir=destination.parent) as temp:
        stage = Path(temp) / "candidate"
        stage.mkdir()
        for path in [manifest_path(source), *(partition_path(source, y) for y in list_partition_years(source))]:
            shutil.copy2(path, stage / path.name)
        changed = change_stage(stage)
        check_input(stage)
        again, _ = plan(stage, editions)
        if again or check_input(source) != expected_input_sha256:
            raise SystemExit("Rehearsal verification failed or input changed")
        if destination.exists() or destination.is_symlink():
            raise SystemExit("Rehearsal output now exists")
        # Staged sibling has same filesystem; one directory rename is the
        # only publication step. Any earlier I/O failure deletes the stage.
        stage.rename(destination)
    return changed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--editions", type=Path, required=True, help="private JSON of officially confirmed editions")
    parser.add_argument("--editions-sha256", required=True, help="independently trusted receipt manifest SHA256")
    parser.add_argument("--rehearse", type=Path, help="new disjoint directory for an atomically promoted changed copy")
    parser.add_argument("--private-out", type=Path, help="full plan with match IDs; keep it out of public logs")
    args = parser.parse_args()
    proof = args.editions.resolve().parent
    private_out = _separate_output(args.directory, proof, args.private_out) if args.private_out else None
    target = _separate_output(args.directory, proof, args.rehearse) if args.rehearse else None
    if private_out and target and (private_out == target or private_out.is_relative_to(target) or target.is_relative_to(private_out)):
        raise SystemExit("Private plan and rehearsal destinations must be disjoint")
    pinned = check_input(args.directory)
    editions = load_editions(args.editions, args.editions_sha256)
    rows, counts = plan(args.directory, editions)
    by_year = {str(y): sum(r["utc_year"] == y for r in rows) for y in sorted({r["utc_year"] for r in rows})}
    print(json.dumps({"mode": "read_only", "planned": len(rows), "by_year": by_year, "counts": counts, "plan_sha256": digest(rows), "input_sha256": pinned}))
    if private_out:
        # Exclusive create; cannot overwrite any existing path or hardlink.
        with private_out.open("x") as stream:
            json.dump(rows, stream, indent=1)
    if target:
        rehearse(args.directory, target, rows, editions, proof=proof, expected_input_sha256=pinned)
        print(json.dumps({"mode": "rehearsal_copy", "changed": len(rows), "left_after": 0}))


if __name__ == "__main__":
    main()
