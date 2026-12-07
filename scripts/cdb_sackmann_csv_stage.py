#!/usr/bin/env python3
"""Sackmann 2016–26 singles: private deterministic NULL-only staging and local rehearsal.

Private staging and rehearsal use existing canonical IDs. Publication delegates to
the existing guarded release writer and verifies an independent live readback.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

from _bootstrap import ROOT  # noqa: F401
from tbt.data.player_identity import normalize_player_name, _profile_rows
from tbt.data.tennis_score import compare_evidence
from tbt.data.sackmann_stats import (
    SACKMANN_COUNT_FIELDS, SACKMANN_RATE_FIELDS, additions, complete_score,
    source_score, source_statistics, uint,
)
from tbt.services.cdb_fill_fields import REGISTRY
from tbt.services.countries import normalize_country_code
from tbt.services.statistics_gapfill import event_id, identity_quarantined

SOURCE_COMMIT = "83733587353df8a41f2fd4f516147d5aa83f5a8d"
SOURCE_REPOSITORY = "Aneeshers/tennis-sackmann-archive"
PILOT_PATHS = (
    "wta/wta_matches_qual_itf_2025.csv",
    "wta/wta_matches_qual_itf_2026.csv",
)
SOURCE_PINS = Path(__file__).with_name("sackmann_source_sha256.json")
FAMILIES = {"atp": ("", "qual_chall_", "futures_"), "wta": ("", "qual_itf_")}
POLICY = "sackmann_verified_csv_null_only_v1"
SEASON_SCOPES = tuple(f"season-{tour}-{year}" for tour in ("atp", "wta")
                      for year in range(2026, 2015, -1))


def digest(path):
    with Path(path).open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def source_files(root):
    return [root / tour / f"{tour}_matches_{family}{year}.csv"
            for year in range(2016, 2027) for tour, families in FAMILIES.items()
            for family in families]


def season_scope(tour, year):
    scope = f"season-{tour}-{year}"
    if scope not in SEASON_SCOPES:
        raise ValueError("invalid_season")
    return scope


def season_parts(scope):
    if scope not in SEASON_SCOPES:
        raise ValueError("invalid_season")
    _, tour, year = scope.split("-")
    return tour, int(year)


def previous_scope(scope):
    index = SEASON_SCOPES.index(scope)
    return SEASON_SCOPES[index - 1] if index else "pilot-expanded"


def selected_source_files(root, scope):
    if scope in ("pilot", "pilot-original", "pilot-expanded"):
        return [root / k for k in PILOT_PATHS]
    if scope in SEASON_SCOPES:
        tour, year = season_parts(scope)
        return [root / tour / f"{tour}_matches_{family}{year}.csv"
                for family in FAMILIES[tour]
                if f"{tour}/{tour}_matches_{family}{year}.csv" not in PILOT_PATHS]
    raise ValueError("invalid_scope")


def source_manifest(root):
    if subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip() != SOURCE_COMMIT:
        raise ValueError("source_commit_mismatch")
    paths = source_files(root) + [root / tour / f"{tour}_players.csv" for tour in FAMILIES]
    paths += [root / "LICENSE", root / "README.md"] + [root / t / "UPSTREAM_README.md" for t in FAMILIES]
    hashes = {p.relative_to(root).as_posix(): digest(p) for p in paths}
    if hashes != json.loads(SOURCE_PINS.read_text(encoding="utf-8")):
        raise ValueError("source_asset_sha_mismatch")
    # SHA pins every source asset, including the two player tables.
    return {"repository": SOURCE_REPOSITORY, "commit": SOURCE_COMMIT,
            "upstream": ["https://github.com/JeffSackmann/tennis_atp", "https://github.com/JeffSackmann/tennis_wta"],
            "attribution": "Jeff Sackmann / Tennis Abstract",
            "license": "CC BY-NC-SA 4.0", "sha256": hashes}


def dump_json(path, data):
    path.write_text(json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def dump_rows(path, rows):
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n")


def read_rows(path):
    if not path or not path.is_file():
        return []
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def read_sources(root, paths, manifest):
    """Collapse truly identical rows only; a conflicting key is never eligible."""
    grouped, rejects, counts = {}, [], Counter()
    for path in paths:
        rel = path.relative_to(root).as_posix()
        if digest(path) != manifest["sha256"][rel]:
            raise ValueError("source_file_sha_mismatch")
        tour = rel.split("/")[0]
        with path.open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            required = {"tourney_id", "match_num", "tourney_date", "winner_id", "loser_id",
                        "winner_name", "loser_name", "score", "round", "best_of"}
            if not required <= set(reader.fieldnames or []) or len(set(reader.fieldnames or [])) != len(reader.fieldnames or []):
                raise ValueError("invalid_csv_schema")
            for number, row in enumerate(reader, 2):
                counts["raw_rows"] += 1
                origin = {"source": "sackmann", "commit": SOURCE_COMMIT,
                          "file": rel, "row": number, "sha256": manifest["sha256"][rel]}
                extras = row.pop(None, [])
                key = (tour, str(row.get("tourney_id") or ""), str(row.get("match_num") or ""))
                invalid = any(v is None for v in row.values()) or any(str(v or "").strip() for v in extras)
                if not key[1] or not key[2]:
                    rejects.append({"reason": "missing_source_key", "origins": [origin]})
                    continue
                signature = (row, tuple(extras or []), invalid)
                if key not in grouped:
                    grouped[key] = {"row": row, "tour": tour, "key": key, "origins": [origin],
                                    "signatures": [signature], "conflict": False, "invalid": invalid}
                else:
                    first = grouped[key]
                    first["origins"].append(origin)
                    if signature in first["signatures"]:
                        counts["identical_duplicate_rows"] += 1
                    else:
                        first["signatures"].append(signature)
                        first["conflict"] = True
    counts["unique_source_matches"] = len(grouped) + len(rejects)
    clean = []
    for value in grouped.values():
        if value["conflict"] or value["invalid"]:
            rejects.append({"reason": "conflicting_duplicate" if value["conflict"] else "malformed_csv_row",
                            "source_key": value["key"], "origins": value["origins"]})
        else:
            value.pop("signatures")
            clean.append(value)
    return clean, rejects, counts


def dob(value):
    if value is None:
        return ""
    text = str(value).strip()
    # ISO date or exact YYYYMMDD, never estimate from age.
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:T.*)?", text):
        text = text[:10].replace("-", "")
    if not re.fullmatch(r"\d{8}", text):
        return ""
    try:
        return datetime.strptime(text, "%Y%m%d").date().isoformat()
    except ValueError:
        return ""


def hand(value):
    return {"r": "R", "right": "R", "right-handed": "R",
            "l": "L", "left": "L", "left-handed": "L"}.get(str(value or "").strip().lower(), "")


def wikidata_id(row):
    raw = str(row.get("wikidata_id") or row.get("wikidata") or "").strip()
    return raw if re.fullmatch(r"Q[1-9][0-9]*", raw) else ""


def read_players(root, manifest, include_wikidata=False):
    result, conflicts = {}, set()
    for tour in FAMILIES:
        rel = f"{tour}/{tour}_players.csv"
        if digest(root / rel) != manifest["sha256"][rel]:
            raise ValueError("player_file_sha_mismatch")
        with (root / rel).open(encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                pid = str(row.get("player_id") or "").strip()
                if not pid:
                    continue
                key = (tour, pid)
                first = row.get("name_first") or row.get("first_name") or ""
                last = row.get("name_last") or row.get("last_name") or ""
                record = {"name": normalize_player_name(f"{first} {last}"),
                          "dob": dob(row.get("dob") or row.get("birth_date")),
                          "country": normalize_country_code(row.get("ioc") or row.get("country_code") or row.get("country")) or "",
                          "hand": hand(row.get("hand"))}
                if include_wikidata and (identifier := wikidata_id(row)):
                    record["wikidata"] = identifier
                if key in result and result[key] != record:
                    conflicts.add(key)
                result[key] = record
    return {k: v for k, v in result.items() if k not in conflicts}


def profile_index(path, known, *, include_unobserved=False):
    """Index profiles; optionally include explicit-tour rivals for ambiguity checks.

    A profile-only ID is never itself sufficient for admission in the season path.
    """
    owners = defaultdict(set)
    for tour, pid in known:
        owners[pid].add(tour)
    by_key, bad = {}, set()
    for row in _profile_rows(json.loads(path.read_text(encoding="utf-8"))):
        pid = str(row.get("id") or row.get("player_id") or row.get("api_team_id") or row.get("team_id") or "").strip()
        tour = str(row.get("tour") or "").strip().lower()
        if not tour and len(owners[pid]) == 1:
            tour = next(iter(owners[pid]))
        key = (tour, pid)
        if key not in known and not (include_unobserved and pid and tour in FAMILIES):
            continue
        name = {normalize_player_name(row.get(k)) for k in ("name", "display_name", "canonical_name", "player_name")}
        name.discard("")
        # Require a CDB observed name or an explicit profile name for this ID.
        names = name | known.get(key, set())
        birth = dob(row.get("birth_date") or row.get("date_of_birth") or row.get("dateOfBirth"))
        country = row.get("country")
        if isinstance(country, dict):
            country = country.get("alpha3") or country.get("alpha2") or country.get("code")
        country = normalize_country_code(row.get("country_code") or row.get("country_code3") or country) or ""
        identity_conflict = False
        if include_unobserved:
            # Read the published player-profile schema, including exact explicit
            # aliases. Never infer identity from initial/surname or token sorting.
            from tbt.data.player_identity import comparator_name_key
            aliases = row.get("aliases")
            if not isinstance(aliases, list):
                aliases = []
            for alias in [row.get(k) for k in ("name", "display_name", "canonical_name", "player_name")] + aliases:
                if isinstance(alias, str) and alias.strip():
                    names.add(normalize_player_name(alias))
                    names.add(comparator_name_key(alias))
            names.discard("")
            dates = {dob(row.get(k)) for k in ("birth_date", "date_of_birth", "dateOfBirth", "birthDate")}
            dates.discard("")
            # The profile producer writes a UTC Unix-second birth_timestamp.
            # Only use a real date; conflicts disable the biographic route.
            stamp = row.get("birth_timestamp")
            if type(stamp) is int and stamp > 0:
                try:
                    d = datetime.fromtimestamp(stamp, tz=timezone.utc).date()
                    if 1900 <= d.year <= 2026:
                        dates.add(d.isoformat())
                except (ValueError, OSError, OverflowError):
                    pass
            birth = next(iter(dates)) if len(dates) == 1 else ""
            raw_country = row.get("country")
            codes = [row.get(k) for k in ("country_code", "country_code2", "country_code3",
                                         "countryAlpha2", "countryAlpha3", "country_alpha3")]
            if isinstance(raw_country, dict):
                codes.extend(raw_country.get(k) for k in ("alpha2", "alpha3", "code"))
            else:
                codes.append(raw_country)
            codes = {normalize_country_code(c) for c in codes} - {""}
            country = next(iter(codes)) if len(codes) == 1 else ""
            identity_conflict = len(dates) > 1 or len(codes) > 1
        item = {"names": names, "dob": birth, "country": country, "hand": hand(row.get("hand") or row.get("plays"))}
        if identity_conflict:
            item["identity_conflict"] = True
        if identifier := wikidata_id(row):
            item["wikidata"] = identifier
        if key in by_key and by_key[key] != item:
            bad.add(key)
        by_key[key] = item
    return {k: v for k, v in by_key.items() if k not in bad}


def held_canonical_ids(mappings):
    """Major-conflict holds belong to canonical players, not external aliases."""
    return {
        str(item["cdb_player_id"])
        for item in mappings
        if item.get("status") == "quarantine"
        and item.get("evidence", {}).get("large_conflict_matches")
        and item.get("cdb_player_id") is not None
        and str(item["cdb_player_id"])
    }


def resolve_players(required, source_players, known, profiles, existing):
    """Confirmed mappings first; new links require unique normalized full name + DOB."""
    table, mapped, reasons = {}, {}, {}
    for item in existing:
        key = (item.get("source"), str(item.get("external_player_id") or ""))
        if not all(key) or key in table or item.get("status") not in {"confirmed", "quarantine"}:
            raise ValueError("invalid_existing_external_ids")
        table[key] = item
    index = defaultdict(set)
    for (tour, pid), profile in profiles.items():
        if profile["dob"]:
            for name in profile["names"]:
                index[(tour, name, profile["dob"])].add(pid)
    target_sources = defaultdict(set)
    held_targets = held_canonical_ids(table.values())
    for key, item in table.items():
        if item["status"] == "confirmed":
            target_sources[(key[0], str(item.get("cdb_player_id") or ""))].add(key[1])
    for tour, eid in sorted(required):
        namespace = "sackmann:" + tour
        key = (namespace, eid)
        previous = table.get(key)
        if previous and previous["status"]=="quarantine" and previous.get("evidence",{}).get("large_conflict_matches"):
            reasons[(tour, eid)] = "large_conflict_player"
            continue
        player = source_players.get((tour, eid))
        reason, pid, evidence = "", "", {}
        if previous and previous["status"] == "confirmed":
            pid = str(previous.get("cdb_player_id") or "")
            if pid in held_targets:
                reason = "large_conflict_player"
            elif (tour, pid) not in known or not isinstance(previous.get("evidence"), dict) or not previous["evidence"]:
                reason = "existing_mapping_unverified"
            elif not player or not player["name"] or player["name"] not in (known[(tour, pid)] | profiles.get((tour, pid), {}).get("names", set())):
                reason = "existing_mapping_name_conflict"
            elif player["dob"] and profiles.get((tour, pid), {}).get("dob") and player["dob"] != profiles[(tour, pid)]["dob"]:
                reason = "existing_mapping_dob_conflict"
            elif len(target_sources[(namespace, pid)]) != 1:
                reason = "existing_mapping_collision"
            else:
                mapped[(tour, eid)] = pid
                continue
        elif not player or not player["name"] or not player["dob"]:
            reason = "missing_source_player_or_dob"
        else:
            options = index[(tour, player["name"], player["dob"])]
            if len(options) != 1:
                reason = "ambiguous_name_dob" if options else "no_name_dob_match"
            else:
                pid = next(iter(options))
                profile = profiles[(tour, pid)]
                evidence = {"method": "exact_normalized_name_and_dob", "name": player["name"],
                            "dob": player["dob"], "source_country": player["country"],
                            "cdb_country": profile["country"], "source_hand": player["hand"], "cdb_hand": profile["hand"]}
                if pid in held_targets:
                    reason = "large_conflict_player"
                elif player["hand"] and profile["hand"] and player["hand"] != profile["hand"]:
                    reason = "hand_conflict"
                elif target_sources[(namespace, pid)] - {eid}:
                    reason = "external_target_collision"
        if reason:
            reasons[(tour, eid)] = reason
            # Preserve the last confirmed mapping; conflicting observations are
            # quarantined for this batch, not silently allowed to remap the ID.
            if not previous or previous["status"] != "confirmed":
                table[key] = {"source": namespace, "external_player_id": eid, "cdb_player_id": None,
                              "status": "quarantine", "evidence": {"reason": reason, **evidence}}
        else:
            table[key] = {"source": namespace, "external_player_id": eid, "cdb_player_id": pid,
                          "status": "confirmed", "evidence": evidence}
            mapped[(tour, eid)] = pid
            target_sources[(namespace, pid)].add(eid)
    # Detect multiple new source IDs proposed for a CDB target independently of order.
    # The first confirmed proposal cannot survive if a second name/DOB source is ambiguous.
    proposals = defaultdict(list)
    for tour, eid in required:
        prior=table.get(("sackmann:"+tour,eid),{})
        if prior.get("status")=="quarantine" and prior.get("evidence",{}).get("large_conflict_matches"):
            continue
        player = source_players.get((tour, eid))
        if player and player["dob"]:
            options = index[(tour, player["name"], player["dob"])]
            if len(options) == 1:
                proposals[(tour, next(iter(options)))].append(eid)
    existing_keys = {(r["source"], str(r["external_player_id"])) for r in existing if r["status"] == "confirmed"}
    for (tour, pid), eids in proposals.items():
        if pid in held_targets or len(set(eids)) <= 1:
            continue
        for eid in eids:
            key = ("sackmann:" + tour, eid)
            if key in existing_keys:
                continue
            mapped.pop((tour, eid), None)
            reasons[(tour, eid)] = "external_target_collision"
            table[key] = {"source": key[0], "external_player_id": eid, "cdb_player_id": None,
                          "status": "quarantine", "evidence": {"reason": "external_target_collision"}}
    return mapped, reasons, [table[k] for k in sorted(table)]


def round_key(value):
    x = normalize_player_name(value).replace(" ", "")
    return {"final": "f", "semifinal": "sf", "semifinals": "sf", "quarterfinal": "qf",
            "quarterfinals": "qf", "roundrobin": "rr", "roundof128": "r128",
            "roundof64": "r64", "roundof32": "r32", "roundof16": "r16"}.get(x, x)


def _pair_value(value):
    if type(value) not in (int, float) or value < 0 or int(value) != value:
        raise ValueError("invalid_canonical_score")
    return int(value)


def canonical_score(match):
    """Exact completed score only: all sets stored, or event-bound raw home/away."""
    if not match.is_completed or str(match.status).lower() not in {"finished", "completed"}:
        return None
    winner_first = str(match.winner_id) == str(match.player1_id)
    best = match.best_of
    old = match.stats or {}
    candidates = []
    try:
        total = _pair_value(old.get("total_sets"))
        if total in (2, 3, 4, 5):
            pairs = [tuple(_pair_value(old.get(f"p{s}_set{i}_games")) for s in (1, 2)) for i in range(1, total+1)]
            score = complete_score(pairs, best, winner_first=winner_first)
            if score is not None:
                candidates.append(score)
    except (TypeError, ValueError, OverflowError):
        pass
    raw = match.provider_payload or {}
    event = raw.get("event") if isinstance(raw.get("event"), dict) else raw
    home, away = event.get("homeTeam"), event.get("awayTeam")
    hs, aws = event.get("homeScore"), event.get("awayScore")
    eid = event_id(match)
    if eid and str(event.get("id")) == str(eid) and all(isinstance(x, dict) for x in (home, away, hs, aws)):
        home_id, away_id = str(home.get("id")), str(away.get("id"))
        if {home_id, away_id} == {str(match.player1_id), str(match.player2_id)}:
            try:
                pairs = []
                stopped = False
                for i in range(1, 6):
                    a, b = hs.get(f"period{i}"), aws.get(f"period{i}")
                    if a is None and b is None:
                        stopped = True
                        continue
                    if stopped:
                        raise ValueError("noncontiguous_score")
                    pair = (_pair_value(a), _pair_value(b))
                    pairs.append(pair if home_id == str(match.player1_id) else pair[::-1])
                score = complete_score(pairs, best, winner_first=winner_first)
                if score is None:
                    return None
                candidates.append(score)
            except (TypeError, ValueError, OverflowError):
                return None
    if not candidates or any(s != candidates[0] for s in candidates):
        return None
    score = candidates[0]
    # Every existing set/aggregate score witness must agree.
    facts = {"total_sets": len(score), "total_games": sum(a+b for a,b in score),
             "p1_sets_won": sum(a>b for a,b in score), "p2_sets_won": sum(b>a for a,b in score),
             "p1_games_won": sum(a for a,b in score), "p2_games_won": sum(b for a,b in score)}
    for i, pair in enumerate(score, 1):
        for s, value in enumerate(pair, 1):
            facts[f"p{s}_set{i}_games"] = value
    if any(old.get(k) is not None and (type(old[k]) not in (int, float) or old[k] != v) for k, v in facts.items()):
        return None
    return score


def match_source(item, mapped, source_players, index):
    row, tour = item["row"], item["tour"]
    w, l = (str(row.get(k) or "").strip() for k in ("winner_id", "loser_id"))
    if not w or not l or w == l:
        return None, "invalid_source_players"
    for eid, key in ((w, "winner_name"), (l, "loser_name")):
        if source_players.get((tour, eid), {}).get("name") != normalize_player_name(row.get(key)):
            return None, "source_player_name_conflict"
    if not mapped.get((tour,w)) or not mapped.get((tour,l)):
        return None, "player_identity_unconfirmed"
    winner, loser = mapped[(tour,w)], mapped[(tour,l)]
    if winner == loser:
        return None, "player_identity_collision"
    parsed = source_score(row)
    if not parsed:
        return None, "retired_or_incomplete_score"
    start = dob(row.get("tourney_date"))
    if not start or not round_key(row.get("round")):
        return None, "invalid_event_start_or_round"
    start = date.fromisoformat(start)
    # G is the source Grand Slam level; no negative date slack.
    limit = start + timedelta(days=21 if str(row.get("tourney_level")).upper() == "G" else 14)
    options = index.get((tour, tuple(sorted((winner, loser)))), [])
    window = [m for m in options if start <= m.scheduled_at.astimezone(timezone.utc).date() <= limit
              and round_key(m.round_name) == round_key(row.get("round"))]
    if not window:
        return None, "missing_in_cdb"
    if len(window) != 1:
        return None, "multiple_cdb_candidates"
    m = window[0]
    if str(m.winner_id) != winner or identity_quarantined(m):
        return None, "winner_or_provider_identity_conflict"
    if m.best_of != uint(row.get("best_of")):
        return None, "best_of_conflict"
    expected = parsed if str(m.player1_id) == winner else tuple((b,a) for a,b in parsed)
    witness = canonical_score(m)
    if witness is None:
        return None, "canonical_score_unavailable"
    if witness != expected:
        return None, "score_conflict"
    # Retain the strict standard exact-score admission, but apply the same
    # independent evidence validator as the waves (including observed TBs).
    rule, reason = compare_evidence(row, m)
    if rule != "A":
        return None, reason
    return m, "matched"


def relevant_years(history, paths):
    from tbt.data.history_snapshot import load_manifest
    available = {int(y) for y in load_manifest(history)["years"]}
    years = set()
    for path in paths:
        year = int(path.stem[-4:])
        years.update((year-1,year,year+1))
    return sorted(available & years)


def plan(root, history, profiles_path, paths, manifest, existing):
    from tbt.data.history_snapshot import load_partitions
    from recover_cdb_opponent_service_rates import _sha, _storage
    clean, rejects, counts = read_sources(root, paths, manifest)
    counts["source_matches_with_statistics"] = sum(
        any(item["row"].get(f"{side}_{field}") for side in ("w", "l")
            for field in ("ace", "df", "svpt", "1stIn", "1stWon", "2ndWon", "SvGms", "bpSaved", "bpFaced"))
        for item in clean
    )
    players = read_players(root, manifest)
    required = {(item["tour"], str(item["row"].get(k) or "").strip())
                for item in clean for k in ("winner_id", "loser_id") if item["row"].get(k)}
    years = relevant_years(history, paths)
    known = defaultdict(set)
    ids = set()
    for year in years:
        for m in load_partitions(history, years=[year]):
            if not m.match_id or str(m.match_id) in ids:
                raise ValueError("canonical_match_id_collision")
            ids.add(str(m.match_id))
            tour = str(m.tour).lower()
            for pid, name in ((m.player1_id, m.player1_name), (m.player2_id, m.player2_name)):
                if pid and normalize_player_name(name):
                    known[(tour,str(pid))].add(normalize_player_name(name))
    profiles = profile_index(profiles_path, known)
    mapped, map_reasons, table = resolve_players(required, players, known, profiles, existing)
    pairs = set()
    for item in clean:
        row, tour = item["row"], item["tour"]
        w,l = (mapped.get((tour,str(row.get(k) or "").strip())) for k in ("winner_id","loser_id"))
        if w and l and w != l:
            pairs.add((tour,tuple(sorted((w,l)))))
    index = defaultdict(list)
    if pairs:
        for year in years:
            for m in load_partitions(history, years=[year]):
                key = (str(m.tour).lower(), tuple(sorted((str(m.player1_id),str(m.player2_id)))))
                if key in pairs:
                    index[key].append(m)
    matched = defaultdict(list)
    for item in clean:
        m, reason = match_source(item,mapped,players,index)
        if m is None:
            if reason == "player_identity_unconfirmed" and any(
                map_reasons.get((item["tour"], str(item["row"][k]).strip())) == "large_conflict_player"
                for k in ("winner_id", "loser_id")
            ):
                reason = "large_conflict_player"
            rejects.append({"reason":reason,"source_key":item["key"],"origins":item["origins"]})
        else:
            matched[str(m.match_id)].append((m,item))
    from cdb_sackmann_waves import large_conflict_sides, wave_quality_gate
    stage, fields, groups, conflicts = [], Counter(), Counter(), Counter()
    season_totals = defaultdict(Counter)
    table_by_key = {(e["source"], str(e["external_player_id"])): e for e in table}
    held = held_canonical_ids(table)
    blocked = defaultdict(set)
    candidates = []
    for mid, entries in sorted(matched.items()):
        if len(entries) != 1:
            for m,item in entries:
                rejects.append({"reason":"multiple_source_keys_one_cdb_match","source_key":item["key"],"origins":item["origins"]})
            continue
        m,item = entries[0]
        counts["matched"] += 1
        row = item["row"]
        season = Path(item["origins"][0]["file"]).stem[-4:]
        season_totals[season]["matched"] += 1
        try:
            incoming = source_statistics(row,winner_is_p1=mapped[(item["tour"],str(row["winner_id"]).strip())] == str(m.player1_id))
            adds, bad = additions(m.stats or {},incoming)
        except (ValueError,TypeError,OverflowError):
            rejects.append({"reason":"invalid_source_statistics","source_key":item["key"],"origins":item["origins"]})
            counts["matched_invalid_statistics"] += 1
            continue
        if bad:
            counts["conflict_matches"] += 1
            conflicts.update(bad)
            rejects.append({"reason":"conflict(field)","fields":sorted(bad),"source_key":item["key"],"origins":item["origins"]})
            large = large_conflict_sides(m.stats or {}, incoming, bad)
            if large:
                counts["large_conflict_matches"] += 1
            for external in (row["winner_id"], row["loser_id"]):
                eid = str(external).strip()
                cid = mapped[(item["tour"], eid)]
                side = "p1" if cid == str(m.player1_id) else "p2"
                if side in large:
                    blocked[("sackmann:" + item["tour"], eid)].add(mid)
            continue
        candidates.append((mid, m, item, season, adds))
    for key, match_ids in blocked.items():
        mapping = table_by_key[key]
        table_by_key[key] = {**mapping, "status": "quarantine", "evidence": {
            **mapping["evidence"], "large_conflict_matches": sorted(match_ids)}}
        held.add(str(mapping["cdb_player_id"]))
    for mid, m, item, season, adds in candidates:
        if any(str(cid) in held for cid in (m.player1_id, m.player2_id)):
            rejects.append({"reason":"large_conflict_player","source_key":item["key"],"origins":item["origins"]})
            continue
        if not adds:
            counts["matched_no_new_fields"] += 1
            continue
        season_totals[season]["new_stat_values"] += len(adds)
        fields.update(adds.keys())
        groups.update(REGISTRY[k].report for k in adds)
        stage.append({"schema":1,"policy":POLICY,"match_id":mid,"utc_year":m.scheduled_at.astimezone(timezone.utc).year,
                      "prewrite_hash":_sha(_storage(m)),"source_stats_hash":_sha(m.stats or {}),
                      "additions":adds,"origins":item["origins"]})
    total, n, c = counts["unique_source_matches"], counts["matched"], counts["conflict_matches"]
    counts["matched"] = n
    counts["conflict_matches"] = c
    counts.setdefault("large_conflict_matches", 0)
    counts["canonical_profiles_with_dob"] = sum(bool(profile["dob"]) for profile in profiles.values())
    counts["staged_matches"] = len(stage)
    counts["new_stat_values"] = sum(fields.values())
    counts["canonical_rows_checked"] = len(ids)
    reasons = Counter(r["reason"] for r in rejects)
    counts["quarantined_matches"] = len(rejects)
    counts["quarantined_players"] = len(held)
    counts["quarantined_player_matches"] = reasons["large_conflict_player"]
    for rejected in rejects:
        season = Path(rejected["origins"][0]["file"]).stem[-4:]
        season_totals[season]["quarantine"] += 1
    report = {"schema":1,"state":"READ_ONLY_NOT_WRITE_AUTHORIZED","counts":dict(counts),
              "matched_ratio": n/total if total else 0,
              "conflict_match_ratio": c/n if n else None,
              "large_conflict_match_ratio": counts["large_conflict_matches"] / n if n else None,
              "quality_gate": wave_quality_gate(n, counts["large_conflict_matches"]),
              "quarantine_reasons":dict(reasons),"player_quarantine_reasons":dict(Counter(map_reasons.values())),
              "new_fields":dict(fields),"new_groups":dict(groups),"conflict_fields":dict(conflicts),
              "by_season":{season:dict(season_totals[season])
                           for season in sorted({path.stem[-4:] for path in paths})},
              "provider_requests":0,"production_mutated":False,"write_authorized":False}
    return stage,[table_by_key[k] for k in sorted(table_by_key)],rejects,report


def rehearse(history, work, stage):
    """Run the existing exact partition writer locally, then full separate readback."""
    from tbt.data.history_snapshot import load_partitions, load_snapshot
    from offline_exact_cdb_write import write_exact_stats_partition
    from recover_cdb_opponent_service_rates import _sha, _storage, verify_readback
    by_year = defaultdict(list)
    for row in stage:
        by_year[int(row["utc_year"])].append(row)
    work.mkdir(parents=True,exist_ok=False)
    shutil.copyfile(history/"history_manifest.json",work/"history_manifest.json")
    total = 0
    for year, rows in sorted(by_year.items()):
        name = f"history-{year}.parquet"
        shutil.copyfile(history/name,work/name)
        records = load_snapshot(work / name)
        index = {str(m.match_id):m for m in records}
        for row in rows:
            m = index[row["match_id"]]
            if _sha(_storage(m)) != row["prewrite_hash"] or _sha(m.stats or {}) != row["source_stats_hash"]:
                raise ValueError("canonical_prewrite_drift")
            if any(m.stats.get(k) is not None for k in row["additions"]):
                raise ValueError("nonnull_overwrite")
            m.stats = {**(m.stats or {}),**row["additions"]}
        write_exact_stats_partition(work,year,records,set(r["match_id"] for r in rows),
                                    approved_count_fields=SACKMANN_COUNT_FIELDS,
                                    approved_rate_fields=SACKMANN_RATE_FIELDS)
        proof = verify_readback(load_partitions(history,years=[year]),load_snapshot(work / name),rows)
        if proof["new_stat_values"] != sum(len(r["additions"]) for r in rows):
            raise ValueError("local_readback_count_mismatch")
        total += proof["new_stat_values"]
        # Recompute the same NULL-only delta against persisted local values.
        after = {str(m.match_id):m for m in load_snapshot(work / name)}
        for row in rows:
            more,bad = additions(after[row["match_id"]].stats,row["additions"])
            if more or bad:
                raise ValueError("second_run_not_zero")
    return {"local_rehearsal_new_values":total,"local_second_run_new_values":0,
            "existing_values_overwritten":0,"production_mutated":False}


def public_summary(report):
    private_keys = {"source_commit","canonical_manifest_sha256","profiles_sha256",
                    "score_diagnostics","notation_diagnostics","private_major_conflict_samples"}
    return {k:v for k,v in report.items() if k not in private_keys}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--history",type=Path,required=True)
    p.add_argument("--profiles",type=Path,required=True)
    p.add_argument("--profiles-sha",required=True)
    p.add_argument("--external-ids",type=Path)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--scope",choices=["pilot","pilot-original","pilot-expanded","season"]+list(SEASON_SCOPES),required=True)
    p.add_argument("--tour",choices=["atp","wta"])
    p.add_argument("--year",type=int)
    a = p.parse_args()
    if a.scope == "season":
        a.scope = season_scope(a.tour, a.year)
    elif a.tour is not None or a.year is not None:
        p.error("--tour/--year require --scope season")
    if digest(a.profiles) != a.profiles_sha:
        raise SystemExit("player_profile_sha_mismatch")
    a.out.mkdir(parents=True,exist_ok=False)
    manifest = source_manifest(a.source)
    paths = selected_source_files(a.source, a.scope)
    external = read_rows(a.external_ids)
    if a.scope in ("pilot-original","pilot-expanded") or a.scope in SEASON_SCOPES:
        from cdb_sackmann_waves import pilot_plan
        stage,table,rejects,report = pilot_plan(a.source,a.history,paths,manifest,external,a.scope,profiles_path=a.profiles)
    else:
        stage,table,rejects,report = plan(a.source,a.history,a.profiles,paths,manifest,external)
    report.update(rehearse(a.history,a.out/"rehearsal",stage))
    report["source_commit"] = SOURCE_COMMIT
    report["scope"] = a.scope
    if a.scope in SEASON_SCOPES:
        report["tour"], report["year"] = season_parts(a.scope)
    report["canonical_manifest_sha256"] = digest(a.history/"_tbt_bundle_manifest.json")
    report["profiles_sha256"] = a.profiles_sha
    dump_json(a.out/"source-manifest.json",manifest)
    dump_json(a.out/"report.json",report)
    dump_rows(a.out/"stage.jsonl",stage)
    dump_rows(a.out/"external_ids.jsonl",table)
    dump_rows(a.out/"quarantine.jsonl",rejects)
    # Never print real IDs, raw rows, names, private digests or exception details.
    # The sample projection contains run-local ordinal event IDs and numeric
    # comparisons only; the true ID/origin/provenance crosswalk stays private.
    public = public_summary(report)
    dump_json(a.out/"summary.json",public)
    print(json.dumps(public,sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (ValueError,TypeError,KeyError,OSError,OverflowError) as exc:
        # Keep potentially private exception strings out of public Actions logs.
        raise SystemExit("Sackmann private stage failed: " + type(exc).__name__) from None
