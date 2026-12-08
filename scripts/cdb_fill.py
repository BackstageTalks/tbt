#!/usr/bin/env python3
"""CDB-fill preparation: private, zero-provider-call replay and acceptance.

This program deliberately has no paid provider client and no canonical write
operation. The reviewed production runner will consume its exact-row stage.
All raw evidence and staged match IDs stay in the private runner directory.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import time

from _bootstrap import ROOT  # noqa: F401
from tbt.data.history_snapshot import load_manifest, load_partitions
from tbt.providers.score import parse_event_score
from tbt.errors import ProviderError
from tbt.services.cdb_fill_fields import (
    REGISTRY, extract, null_additions, weighted_gap,
)
from tbt.services.statistics_gapfill import event_id, identity_quarantined
from tbt.services.tennis_verified_cache_policy import (
    PERMANENT, final_detail_identity, verified_envelope,
)
from tbt.services.tennis_response_cache import cache_identity
from tbt.tour_scope import match_is_itf_like, match_is_native_itf_singles
from historical_statistics_cohorts import family as regular_family
from recover_cdb_opponent_service_rates import _sha, _storage
from download_stable_cdb import download_stable

REPO = "BackstageTalks/tbt-data"
MIN_SAMPLE = 20
MIN_UTILIZATION = 0.90
REQUIRED_FAMILIES = {"atp", "wta", "challenger_or_wta125", "itf"}
STATS_PATH = re.compile(r"/api/tennis/event/([1-9][0-9]*)/statistics\Z")
HOST = "tennisapi1.p.rapidapi.com"
POLICY = "cdb_fill_null_only_registry_v1"


def family(match):
    if match_is_itf_like(match):
        return "itf" if match_is_native_itf_singles(match) else ""
    return regular_family(match)


def sample_family(level):
    return "challenger_or_wta125" if level in {"challenger", "wta125"} else level


def lane_accepts(level, lane):
    return bool(level) and (lane == "auto" or (level == "itf") == (lane == "itf"))


def request_inputs(lane, max_requests, dry_run):
    if lane not in {"auto", "atp_wta", "itf"} or type(max_requests) is not int:
        raise ValueError("Invalid cdb-fill inputs")
    if not 1 <= max_requests <= {"auto": 3000, "itf": 1000, "atp_wta": 5000}[lane]:
        raise ValueError("Invalid cdb-fill request cap")
    if type(dry_run) is not bool:
        raise ValueError("Invalid cdb-fill dry_run")
    return lane, max_requests, dry_run


def canonical_identity(match, proof, now):
    """Native identity, final status, UTC date and winner must agree."""
    if not match.is_completed or match.scheduled_at >= now or identity_quarantined(match):
        return False
    if str(match.status).lower() not in {"finished", "completed"}:
        return False
    if event_id(match) != proof.event:
        return False
    p1, p2 = str(match.player1_id), str(match.player2_id)
    return (p1 != p2 and {p1, p2} == {proof.home, proof.away}
            and str(match.winner_id) in {p1, p2}
            and "/" not in str(match.player1_name)
            and "/" not in str(match.player2_name))


def score_facts(match, detail, home_is_player1):
    """Reuse structured scores without requesting an additional API endpoint."""
    try:
        values = parse_event_score(detail, home_is_player1=home_is_player1,
                                   best_of=match.best_of)
    except ProviderError:
        return {}
    if not values:
        return {}
    p1, p2 = values.get("p1_sets_won"), values.get("p2_sets_won")
    if p1 == p2 or str(match.winner_id) != str(match.player1_id if p1 > p2 else match.player2_id):
        return {}
    return {k: v for k, v in values.items() if k in REGISTRY}


def offline_score(match):
    """Only reconstruct proven conventional two-set scores from canonical stats."""
    old = match.stats or {}
    if not match.is_completed or str(match.status).lower() not in {"finished", "completed"}:
        return {}
    if old.get("total_sets") != 2 or match.best_of not in (None, 3):
        return {}
    pairs = [(old.get(f"p1_set{n}_games"), old.get(f"p2_set{n}_games")) for n in (1, 2)]
    if any(type(x) not in (int, float) or x != int(x) or x < 0 for pair in pairs for x in pair):
        return {}
    if any(not (max(pair) == 6 and min(pair) <= 4 or
                max(pair) == 7 and min(pair) in (5, 6)) for pair in pairs):
        return {}
    s1 = sum(a > b for a, b in pairs)
    s2 = 2 - s1
    if s1 == s2 or str(match.winner_id) != str(match.player1_id if s1 > s2 else match.player2_id):
        return {}
    return {"p1_sets_won": s1, "p2_sets_won": s2,
            "p1_games_won": sum(a for a, _ in pairs), "p2_games_won": sum(b for _, b in pairs),
            "total_games": sum(a + b for a, b in pairs),
            "straight_sets": 1, "deciding_set": 0,
            "tiebreak_sets": sum(set(pair) == {6, 7} for pair in pairs),
            "p1_first_set_won": int(pairs[0][0] > pairs[0][1]),
            "p2_first_set_won": int(pairs[0][1] > pairs[0][0]),
            "p1_second_set_won": int(pairs[1][0] > pairs[1][1]),
            "p2_second_set_won": int(pairs[1][1] > pairs[1][0])}


def stage_row(match, incoming):
    adds, conflicts = null_additions(match.stats or {}, incoming)
    if not adds:
        return None, conflicts
    return {"schema": 1, "policy": POLICY, "match_id": str(match.match_id),
            "utc_year": match.scheduled_at.year, "prewrite_hash": _sha(_storage(match)),
            "source_stats_hash": _sha(match.stats or {}), "additions": adds}, conflicts


def revalidate_rows(matches, rows):
    """Unrelated changes to the year do not invalidate an unchanged target."""
    by_id = {}
    counts = Counter(str(m.match_id) for m in matches)
    for m in matches:
        if counts[str(m.match_id)] == 1:
            by_id[str(m.match_id)] = m
    valid, skipped = [], Counter()
    seen = set()
    for row in rows:
        mid = row["match_id"]
        if mid in seen:
            raise ValueError("Duplicate stage identity")
        seen.add(mid)
        m = by_id.get(mid)
        if (row.get("policy") != POLICY or row.get("schema") != 1
                or m is None or row.get("utc_year") != m.scheduled_at.year
                or row.get("prewrite_hash") != _sha(_storage(m))
                or row.get("source_stats_hash") != _sha(m.stats or {})):
            skipped["changed_or_missing_match"] += 1
            continue
        additions, conflicts = null_additions(m.stats or {}, row["additions"])
        if conflicts or additions != row["additions"]:
            skipped["conflict_or_filled"] += 1
            continue
        if additions:
            valid.append(row)
    return valid, skipped


def _receipt(row, now):
    """Validate immutable V2 archive receipts, including their original clock.

    Legacy cache rows without final event authority are not silently promoted.
    Their raw source key can be linked later against a verified detail and
    original receipt time; a request ledger alone is not a raw response.
    """
    from tbt.services.private_tennis_cache import _unpack
    kind = row.get("cache_kind")
    if kind != "verified_final_statistics_v2":
        return None
    envelope = _unpack(row)
    if envelope.get("host") != HOST or envelope.get("params") != {}:
        return None
    stamp = verified_envelope(kind, row["source_key"], envelope, now=now,
                              max_receipt_age=PERMANENT)
    if stamp != row.get("fetched_at"):
        raise ValueError("Private raw receipt mismatch")
    found = STATS_PATH.fullmatch(envelope["endpoint"])
    if not found:
        return None
    return found[1], envelope


def cache_index(db, table, now):
    """Index the immutable private archive on disk, never in public artifacts."""
    db.execute("CREATE TABLE receipts (event TEXT PRIMARY KEY, stamp REAL, envelope TEXT)")
    tally = Counter()
    rows = table.query_entities("PartitionKey eq 'tennisapi1' and state eq 'raw'")
    for row in rows:
        tally["raw_rows"] += 1
        if row.get("cache_kind") != "verified_final_statistics_v2":
            tally["other_cache_kinds"] += 1
            continue
        try:
            result = _receipt(row, now)
        except (ValueError, KeyError, TypeError):
            tally["unverified_receipts"] += 1
            continue
        if result is None:
            continue
        eid, envelope = result
        db.execute("""INSERT INTO receipts VALUES (?, ?, ?)
                      ON CONFLICT(event) DO UPDATE SET stamp=excluded.stamp,
                      envelope=excluded.envelope WHERE excluded.stamp > receipts.stamp""",
                   (eid, envelope["fetched_at"], json.dumps(envelope, allow_nan=False)))
        tally["verified_receipts"] += 1
    db.commit()
    tally["unique_verified_events"] = db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]
    return tally


def acceptance(samples):
    """Actual unique real responses only, minimum five per requested family.

    Acceptance is based on valid source observations, not the number of derived
    columns. Already-present matching canonical observations also count as used.
    """
    by_family = defaultdict(list)
    for item in samples:
        by_family[item["family"]].append(item)
    selected = []
    for level in sorted(REQUIRED_FAMILIES):
        selected.extend(by_family[level][:5])
    observed = sum(row["observed"] for row in selected)
    usable = sum(row["usable"] for row in selected)
    coverage = dict(Counter(x["family"] for x in selected))
    ratio = usable / observed if observed else 0
    return {"samples": len(selected), "families": coverage,
            "observed": observed, "usable": usable, "utilization": ratio,
            "passed": (len(selected) >= MIN_SAMPLE
                       and set(coverage) == REQUIRED_FAMILIES
                       and all(coverage[k] >= 5 for k in REQUIRED_FAMILIES)
                       and ratio >= MIN_UTILIZATION)}


def replay(history, db, now, lane, stage_path):
    """One season at a time; global duplicate native IDs remain quarantined."""
    years = sorted(map(int, load_manifest(history)["years"]), reverse=True)
    ids, mids = Counter(), Counter()
    for year in years:
        for m in load_partitions(history, years=[year]):
            mids[str(m.match_id)] += 1
            eid = event_id(m)
            if eid:
                ids[eid] += 1
    summary = Counter()
    groups, cohort_gains = Counter(), Counter()
    samples, conflicts = defaultdict(list), Counter()
    observed_coverage = defaultdict(set)
    unknown_keys = Counter()
    with stage_path.open("w", encoding="utf-8") as stage:
        for year in years:
            for m in load_partitions(history, years=[year]):
                level = family(m)
                if not level or not m.is_completed or m.scheduled_at >= now:
                    continue
                if mids[str(m.match_id)] != 1:
                    summary["id_ambiguous"] += 1
                    continue
                eid = event_id(m)
                receipt = db.execute("SELECT envelope FROM receipts WHERE event=?", (eid,)).fetchone() if eid and ids[eid] == 1 else None
                values = offline_score(m)
                cohort = f"{level}:{year}"
                if receipt:
                    envelope = json.loads(receipt[0])
                    detail = envelope["final_detail"]
                    proof = final_detail_identity(detail, eid)
                    if proof is not None and canonical_identity(m, proof, now):
                        event = detail.get("event", detail)
                        start = event.get("startTimestamp")
                        winning = event.get("winnerCode")
                        actual_winner = proof.home if winning == 1 else proof.away if winning == 2 else None
                        if (type(start) is int and
                            datetime.fromtimestamp(start, timezone.utc).date() == m.scheduled_at.date()
                            and actual_winner == str(m.winner_id)):
                            score = score_facts(m, detail, proof.home == str(m.player1_id))
                            values.update(score)
                            sets = score.get("total_sets", (m.stats or {}).get("total_sets"))
                            nsets = int(sets) if type(sets) in (int, float) and sets in range(2, 6) else None
                            parsed = extract(envelope["payload"],
                                             home_is_player1=proof.home == str(m.player1_id),
                                             expected_sets=nsets, existing=m.stats)
                            summary["cache_replayed"] += 1
                            unknown_keys.update(parsed.unknown_keys)
                            conflicts.update(parsed.conflicts)
                            observed_coverage[cohort].update(parsed.values)
                            # Do not let a conflicting API games family erase
                            # independently derived score facts or vice versa.
                            overlap = {k for k in values.keys() & parsed.values.keys()
                                       if values[k] != parsed.values[k]}
                            if overlap:
                                conflicts["group:games_vs_score"] += 1
                            values.update({k: v for k, v in parsed.values.items()
                                           if not overlap or REGISTRY[k].group != "games"})
                            label = sample_family(level)
                            if parsed.observed and len(samples[label]) < 5:
                                samples[label].append({"family": label,
                                    "observed": parsed.observed, "usable": parsed.usable})
                        else:
                            summary["id_ambiguous"] += 1
                    else:
                        summary["id_ambiguous"] += 1
                elif not eid or ids[eid] != 1:
                    summary["id_ambiguous"] += 1
                if not lane_accepts(level, lane):
                    continue
                if not values:
                    continue
                row, bad = stage_row(m, values)
                conflicts.update(bad)
                if row:
                    stage.write(json.dumps(row, sort_keys=True, allow_nan=False) + "\n")
                    summary["staged_matches"] += 1
                    summary["staged_values"] += len(row["additions"])
                    cohort_gains[cohort] += len(row["additions"])
                    groups.update(REGISTRY[k].report for k in row["additions"])
    sample = acceptance([x for items in samples.values() for x in items])
    return {"status": "DRY_RUN_ONLY", "provider_calls": 0, "verified_cdb_additions": 0,
            "counts": dict(summary), "new_values_by_group": dict(groups),
            "conflict_count": sum(conflicts.values()), "unknown_source_observations": sum(unknown_keys.values()),
            "top_staged_cohort": cohort_gains.most_common(1)[0][0] if cohort_gains else None,
            "acceptance": sample, "coverage_cohorts": len(observed_coverage)}


def run(args):
    from azure.data.tables import TableServiceClient
    from tbt.services.admin_storage import _connection_string
    from tbt.services.private_tennis_cache import TABLE
    from verify_primary_pilot_archive import verify_repo
    verify_repo()
    args.work.mkdir(mode=0o700, parents=True, exist_ok=True)
    history = args.work / "history"
    download_stable(REPO, "tbt-data-v1", history)
    connection = _connection_string()
    if not connection:
        raise ValueError("Private cache connection unavailable")
    now = datetime.now(timezone.utc)
    with TableServiceClient.from_connection_string(connection) as service:
        table = service.get_table_client(TABLE)
        with sqlite3.connect(args.work / "receipts.sqlite") as db:
            cache = cache_index(db, table, time.time())
            report = replay(history, db, now, args.lane, args.work / "stage.jsonl")
    report["cache"] = dict(cache)
    (args.work / "report.json").write_text(json.dumps(report, sort_keys=True, indent=2))
    print(json.dumps(report, sort_keys=True), flush=True)
    if not report["acceptance"]["passed"]:
        raise SystemExit("Private real-response acceptance gate not satisfied")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lane", choices=("auto", "atp_wta", "itf"), required=True)
    parser.add_argument("--max-requests", type=int, default=1000)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    request_inputs(args.lane, args.max_requests, args.dry_run)
    if not args.dry_run:
        # Owner/Claude requires real-cache acceptance and review before any write.
        raise SystemExit("Production activation blocked: private acceptance/review required")
    try:
        run(args)
    except Exception:
        # No raw response, match ID, SDK exception, credential or traceback in
        # a public Actions log. Only the aggregate report is safe to print.
        raise SystemExit("CDB-fill private offline replay failed") from None


if __name__ == "__main__":
    main()
