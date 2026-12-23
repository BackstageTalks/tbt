"""Offline comparison on the same archived responses and CDB. No staging output."""
import argparse
import gzip
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from apish_cdb_batch import additions, COUNT_FIELDS, OTHER_COUNTS, RATE_FIELDS
from apish_cdb_pilot import load, stats_of
from apish_priority import TARGET
from tennis_collect import strict_history

CORE = RATE_FIELDS - {k for k in RATE_FIELDS if "break_point" in k}
RAW_CORE = ("serve_points", "first_serves_in", "first_serve_points_won", "second_serve_points_won")


def quarantine(key):
    if key in OTHER_COUNTS:
        return {key}
    if "break_point" in key:
        side = int(key[1]) if "_serve_" in key else 3 - int(key[1])
        return {f"p{side}_break_point_serve_win", f"p{3-side}_break_point_return_win"}
    return CORE | COUNT_FIELDS


def proposal(copies, stats, reasons):
    merged, blocked = {}, set()
    for values, raw in copies:
        for i, player in enumerate(raw):
            first = copies[0][1][i]
            if any(player[k] != first[k] for k in RAW_CORE):
                reasons.add("archive_core_counts")
                blocked.update(CORE)
            if any(player[k] != first[k] for k in ("break_points_saved", "break_points_faced")):
                reasons.add("archive_break_counts")
                blocked.update(quarantine(f"p{i+1}_break_point_serve_win"))
        for key, value in values.items():
            if key in merged and merged[key] != value:
                reasons.add("archive_value_" + key[3:])
                blocked.update(quarantine(key))
            merged[key] = value
            old = stats.get(key)
            if old is None:
                continue
            if type(old) not in (int, float) or not math.isfinite(old) or old < 0 or (
                    old > 1 if key in RATE_FIELDS else old != int(old)):
                reasons.add("cdb_definition_or_unit_" + key[3:])
                blocked.update(CORE)
            elif abs(value - old) > 1e-8:
                reasons.add("cdb_value_" + key[3:])
                blocked.update(quarantine(key))
    if blocked & CORE:
        return {}
    safe = {k: v for k, v in merged.items() if k not in blocked}
    new = additions(safe, stats) or {}
    # Partial recovery only for independent raw counts, never inferred rates.
    return {k: v for k, v in new.items() if not blocked or k in OTHER_COUNTS}


def compare(copies, stats, report):
    reasons = set()
    new = proposal(copies, stats, reasons)
    report.update(reasons)
    if reasons:
        source = any(r.startswith("archive_") for r in reasons)
        cdb = any(r.startswith("cdb_") for r in reasons)
        report["both" if source and cdb else "archive_only" if source else "cdb_only"] += 1
    first = copies[0][0]
    old = (additions(first, stats) or {}) if all(v == first for v, _ in copies) else {}
    for label, delta in (("old", old), ("new", new)):
        report[label + "_fields"] += len(delta)
        report[label + "_matches"] += bool(delta)
        report[label + "_complete"] += bool(TARGET.intersection(delta)) and all(
            stats.get(k) is not None or k in delta for k in TARGET)
    report["overwrite"] += sum(stats.get(k) is not None for k in new)
    report["rerun"] += len(proposal(copies, {**stats, **new}, set()))
    report["recovered_matches"] += bool(new and not old)


def replay(pages, history):
    import pyarrow.parquet as pq
    index = defaultdict(lambda: defaultdict(list))
    for row in load(history, 2015):
        for pid, _ in row["p"]:
            index[row["tour"]][pid].append(row)
    observations = defaultdict(list)
    evidence, conflicts, counts = {}, set(), Counter()

    def observe(mid, values, raw):
        expanded = dict(values)
        for i, player in enumerate(raw, 1):
            expanded[f"p{i}_service_points_total"] = player["serve_points"]
            expanded[f"p{3-i}_return_points_total"] = player["serve_points"]
        observations[mid].append((expanded, raw))

    for path in sorted(pages.glob("*.json.gz")):
        with gzip.open(path) as stream:
            page = json.load(stream)
        for request, data in page["responses"].items():
            if not request.startswith("history/"):
                continue
            _, tour, pid, offset = request.split("/")
            counts["archive_responses"] += 1
            if not isinstance(data, dict) or not isinstance(data.get("matches"), list):
                counts["bad_page"] += 1
                continue
            for match in data["matches"]:
                try:
                    strict_history(dict(data, matches=[match]), pid, index[tour],
                                   evidence, conflicts, counts, observe=observe)
                except (KeyError, TypeError, ValueError, AttributeError):
                    counts["malformed"] += 1
    if not counts["archive_responses"] or not index:
        raise ValueError("Missing histories or CDB")
    counts["collector_conflicts"] = len(conflicts)
    counts["collector_candidates"] = sum(n for m, (_, n) in evidence.items() if m not in conflicts)
    counts["matched"] = len(evidence)
    for mid in conflicts:
        copies = observations[mid]
        disagree = any(v != copies[0][0] for v, _ in copies)
        counts["collector_archive_disagreement" if disagree else "collector_cdb_only"] += 1
    for path in history.glob("history-*.parquet"):
        for batch in pq.ParquetFile(path).iter_batches(5000, columns=["match_id", "stats_json"]):
            for row in batch.to_pylist():
                if row["match_id"] in observations:
                    compare(observations.pop(row["match_id"]), stats_of(row), counts)
    if observations or counts["rerun"] or counts["overwrite"]:
        raise RuntimeError("Incomplete or unsafe replay")
    for label in ("old", "new"):
        for metric in ("fields", "complete"):
            key = label + "_" + metric
            counts[key + "_per_100_responses"] = round(100 * counts[key] / counts["archive_responses"], 2)
    return dict(counts, provider_calls=0, writes=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=Path, required=True)
    parser.add_argument("--history", type=Path, required=True)
    print(json.dumps(replay(**vars(parser.parse_args())), sort_keys=True))
