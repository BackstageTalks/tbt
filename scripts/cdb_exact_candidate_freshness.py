#!/usr/bin/env python3
"""Read-only, six-event CDB source-candidate freshness review.

No provider transport, importer or public identities. The private manifest is
a bounded candidate witness, not cross-provider identity or write authority.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re

from audit_statistics_inventory import statistics_value_change
from cdb_coverage_inventory import (
    checked_snapshot, decode, dimensions, positive_provider_aliases, reason,
    register_identity, unique,
)
from review_tml_cc0_current_cdb_events import corroborate_complete_set_score
from tbt.data.sackmann_stats import additions, source_score, source_statistics
from tbt.services.statistics_gapfill import BREAK_POINT_FIELDS, MODEL_INPUT_FIELDS, TARGET_FIELDS

CORE = set(MODEL_INPUT_FIELDS) - set(BREAK_POINT_FIELDS)
RAW = {"ace", "df", "svpt", "1stIn", "1stWon", "2ndWon"}
BOX = {p + "_" + k for p in ("w", "l") for k in RAW}
SCOPES = Counter({("tml", 2021): 4, ("tennisstats", 2022): 2})
FIELDS = {
    "source", "year", "source_key", "source_sha256", "match_id", "event_id",
    "players", "winner", "tournament_id", "scheduled_at", "winner_score", "box",
}
HEX = re.compile(r"[0-9a-f]{64}\Z")
MATCH = re.compile(r"[0-9a-f]{24}\Z")
NUM = re.compile(r"[1-9][0-9]{0,20}\Z")
SOURCE_KEY = re.compile(r"[A-Za-z0-9:_-]{1,80}\Z")


def utc(text):
    if not isinstance(text, str):
        raise ValueError("UTC timestamp required")
    value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if value.utcoffset() is None or value.utcoffset().total_seconds() != 0:
        raise ValueError("UTC timestamp required")
    return value.astimezone(timezone.utc)


def source_box(candidate):
    raw = candidate["box"]
    if (not isinstance(raw, dict) or set(raw) != BOX
            or any(type(v) is not int or v < 0 for v in raw.values())):
        raise ValueError("Incomplete source boxscore")
    # Positive denominators for both first- and second-serve rates; original
    # count constraints, mirrored serve/return and registry bounds reuse the
    # existing typed postmatch normalization.
    for side in ("w", "l"):
        if not 0 < raw[side + "_1stIn"] < raw[side + "_svpt"]:
            raise ValueError("Incomplete source service denominators")
    original = {**raw, "best_of": "3", "score": candidate["winner_score"]}
    if not source_score(original):
        raise ValueError("Illegal source set tape")
    stats = source_statistics(original, winner_is_p1=candidate["winner"] == candidate["players"][0])
    if not CORE <= stats.keys():
        raise ValueError("Incomplete core source statistics")
    return original, stats


def validate_manifest(raw, expected_sha):
    if not HEX.fullmatch(str(expected_sha)) or sha256(raw).hexdigest() != expected_sha:
        raise ValueError("Private manifest SHA mismatch")
    if len(raw) > 24 * 1024:
        raise ValueError("Private manifest oversized")
    manifest = json.loads(raw, object_pairs_hook=unique, parse_constant=lambda _: (
        _ for _ in ()).throw(ValueError("Nonfinite manifest")))
    if (not isinstance(manifest, dict) or set(manifest) != {"schema", "candidates"}
            or type(manifest["schema"]) is not int or manifest["schema"] != 1
            or not isinstance(manifest["candidates"], list)
            or len(manifest["candidates"]) != 6):
        raise ValueError("Exactly six scoped candidates required")
    counts = Counter()
    seen = (set(), set(), set())
    for item in manifest["candidates"]:
        if not isinstance(item, dict) or set(item) != FIELDS:
            raise ValueError("Invalid candidate schema")
        source, year = item["source"], item["year"]
        if type(year) is not int or (source, year) not in SCOPES:
            raise ValueError("Outside approved candidate scope")
        if (not isinstance(item["source_key"], str) or not SOURCE_KEY.fullmatch(item["source_key"])
                or not isinstance(item["source_sha256"], str) or not HEX.fullmatch(item["source_sha256"])
                or not isinstance(item["match_id"], str) or not MATCH.fullmatch(item["match_id"])
                or not all(isinstance(item[k], str) and NUM.fullmatch(item[k]) for k in ("event_id", "tournament_id"))
                or not isinstance(item["players"], list) or len(item["players"]) != 2
                or not all(isinstance(p, str) and NUM.fullmatch(p) for p in item["players"])
                or len(set(item["players"])) != 2 or item["winner"] not in item["players"]
                or not isinstance(item["winner_score"], str) or utc(item["scheduled_at"]).year != year):
            raise ValueError("Invalid candidate identity")
        for group, value in zip(seen, (item["match_id"], item["event_id"], (source, item["source_key"]))):
            if value in group:
                raise ValueError("Duplicate candidate identity")
            group.add(value)
        source_box(item)
        counts[source, year] += 1
    if counts != SCOPES:
        raise ValueError("Wrong candidate allocation")
    return manifest["candidates"]


def review(candidate, row):
    out = Counter({"rows": 1})
    if row is None:
        out["held_missing_canonical"] += 1
        return out
    context, stats = row["provider_context_json"], row["stats_json"]
    if not isinstance(context, dict) or not isinstance(stats, dict):
        out["held_malformed_canonical"] += 1
        return out
    p1, p2 = (str(row.get(k)) for k in ("player1_id", "player2_id"))
    identity = context.get("_tbt_event_identity")
    if (row.get("match_id") != candidate["match_id"]
            or not isinstance(identity, dict) or identity.get("status") != "finished"
            or positive_provider_aliases(context) != {candidate["event_id"]}
            or identity.get("event_id") != candidate["event_id"]
            or (identity.get("home"), identity.get("away")) != (p1, p2)
            or [p1, p2] != candidate["players"] or str(row.get("winner_id")) != candidate["winner"]
            or str(row.get("tournament_id")) != candidate["tournament_id"]
            or row.get("scheduled_at") != utc(candidate["scheduled_at"])):
        out["held_native_identity_or_time"] += 1
        return out
    tour, tier, discipline, _, _ = dimensions(row)
    if ((tour, tier, discipline) != ("atp", "Challenger", "singles")
            or row.get("status") != "finished" or reason(row, discipline)[0] != "eligible"):
        out["held_canonical_scope"] += 1
        return out
    marker = context.get("_tbt_statistics") or {}
    score_marker = context.get("_tbt_score") or {}
    if (marker.get("status") == "conflict" or marker.get("reason") in {
            "provider_stat_conflict", "provider_identity_mismatch"}
            or score_marker.get("status") == "identity_mismatch"):
        out["held_existing_provider_conflict"] += 1
        return out
    original, incoming = source_box(candidate)
    loser = p2 if candidate["winner"] == p1 else p1
    if (corroborate_complete_set_score(original, row, candidate["winner"], loser)
            != "exact_full_set_score_review_only"):
        out["held_canonical_full_score_unproven"] += 1
        return out
    add, conflicts = additions(stats, incoming)
    # Conflict in any supplied field/dependency holds the whole row.
    if conflicts:
        out["held_populated_conflict"] += 1
        return out
    delta = {k: v for k, v in add.items() if k in CORE}
    if any(stats.get(k) is not None for k in delta):
        raise ValueError("Non-NULL candidate")
    out["reviewed_exact_canonical_context"] += 1
    out["provisional_core_null_cells"] += len(delta)
    out["provisional_primary_null_cells"] += sum(k in TARGET_FIELDS for k in delta)
    out["provisional_rows_with_gain"] += bool(delta)
    out["no_core_gap"] += not delta
    out["provisional_new_quality_ready"] += statistics_value_change(
        stats, {**stats, **delta})["new_quality_ready_rows"]
    return out


def run(history, receipt, manifest_path, expected_sha):
    import pyarrow.parquet as pq
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError("Missing private manifest")
    candidates = validate_manifest(manifest_path.read_bytes(), expected_sha)
    pin, stamp, years = checked_snapshot(history, receipt)
    if not {"2021", "2022"} <= years.keys():
        raise ValueError("Canonical target seasons absent")
    selected = {c["match_id"] for c in candidates}
    rows = {}
    seen = (set(), set())
    for y, entry in sorted(years.items()):
        p = pq.ParquetFile(history / entry["asset"])
        if p.metadata.num_rows != entry["rows"]:
            raise ValueError("Canonical row count mismatch")
        columns = None if y in {"2021", "2022"} else [
            "match_id", "scheduled_at", "provider_context_json"]
        for batch in p.iter_batches(columns=columns, batch_size=2048):
            for row in batch.to_pylist():
                row["provider_context_json"] = decode(row["provider_context_json"])
                register_identity(row, y, seen)
                if row["match_id"] in selected:
                    # Same canonical ID in an unexpected season is held.
                    if y not in {"2021", "2022"}:
                        continue
                    row["stats_json"] = decode(row["stats_json"])
                    rows[row["match_id"]] = row
    if len(seen[0]) != sum(v["rows"] for v in years.values()):
        raise ValueError("Canonical inventory row accounting mismatch")
    results = defaultdict(Counter)
    for candidate in candidates:
        key = candidate["source"] + ":" + str(candidate["year"])
        results[key].update(review(candidate, rows.get(candidate["match_id"])))
    return {
        "status": "READ_ONLY_EXACT_CANDIDATE_FRESHNESS",
        "manifest_sha256": expected_sha, "canonical_manifest_sha256": pin,
        "canonical_generated_at": stamp,
        "counts": {k: dict(v) for k, v in sorted(results.items())},
        "provider_api_requests": 0, "canonical_writes": 0,
        "verified_canonical_new_cells": 0, "import_ready": False,
        "independent_source_crosswalk_attested": False,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--history", required=True, type=Path)
    parser.add_argument("--receipt", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--confirm-read-only", action="store_true", required=True)
    args = parser.parse_args()
    try:
        # Never emit row identities, values or exception text in workflow logs.
        report = run(args.history, args.receipt, args.manifest, args.manifest_sha256)
    except Exception:
        raise SystemExit("CDB exact candidate freshness failed closed") from None
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
