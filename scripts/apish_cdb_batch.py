"""Private NULL-only batch from already archived API.SH match histories. No provider call, no CDB write.

A match is used only when names, winner and every set score pair it one to one, all archived copies
agree, at least six serve/return, ace or break-point values in the CDB equal the source exactly and
none differs. Output has the schema that the guarded staged-stats import verifies again.
"""
import argparse
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path

from cdb_matchstat_batch import APISH_SCHEMA, COUNT_FIELDS, OTHER_COUNTS, RATE_FIELDS, digest, preflight

APPROVED = COUNT_FIELDS | OTHER_COUNTS | RATE_FIELDS
MIN_AGREEING = 6


def with_totals(derive):
    """derive() plus the point counts its rates were divided by."""
    def values(a, b):
        out = derive(a, b)
        return out and dict(out, service_points_total=a["serve_points"], return_points_total=b["serve_points"])
    return values


def additions(values, stats):
    """Approved missing values of one match, or None when the CDB does not confirm the source."""
    known = [key for key in values if stats.get(key) is not None]
    if any(abs(stats[key] - values[key]) > 1e-8 for key in known) or sum(
            key not in COUNT_FIELDS for key in known) < MIN_AGREEING:
        return None
    return {key: value for key, value in sorted(values.items()) if stats.get(key) is None and key in APPROVED}


def pair(pages, rows):
    """({match_id: values}, conflicting ids, counts) over every archived page."""
    import apish_cdb_pilot
    from tennis_collect import strict_history
    index = defaultdict(lambda: defaultdict(list))
    for row in rows:
        for pid, _ in row["p"]:
            index[row["tour"]][pid].append(row)
    evidence, conflicts, counts = {}, set(), Counter()
    original, apish_cdb_pilot.derive = apish_cdb_pilot.derive, with_totals(apish_cdb_pilot.derive)
    try:
        for page in pages:
            for request, data in page["responses"].items():
                kind, tour, pid, _ = (request.split("/") + [""] * 4)[:4]
                if kind != "history" or tour not in ("atp", "wta"):
                    continue
                # The collector archives a malformed answer too; it must not block the valid ones.
                if not (isinstance(data, dict) and isinstance(data.get("player"), dict)
                        and isinstance(data.get("matches"), list)):
                    counts["rejected_pages"] += 1
                    continue
                for match in data["matches"]:
                    try:
                        strict_history(dict(data, matches=[match]), pid, index[tour], evidence, conflicts, counts)
                    except (KeyError, TypeError, ValueError, AttributeError):
                        counts["rejected_matches"] += 1
    finally:
        apish_cdb_pilot.derive = original
    return evidence, conflicts, counts


def build(pages, history, since=2015):
    import pyarrow.parquet as pq
    from apish_cdb_pilot import load, stats_of
    evidence, conflicts, counts = pair(pages, load(history, since))
    staged, digests, report = [], {}, Counter(matched=len(evidence), conflicts=len(conflicts), rejected_pages=counts["rejected_pages"],
                                     rejected_matches=counts["rejected_matches"])
    for path in sorted(history.glob("history-*.parquet")):
        before = len(staged)
        for part in pq.ParquetFile(path).iter_batches(batch_size=5000, columns=["match_id", "stats_json"]):
            for row in part.to_pylist():
                mid = row["match_id"]
                if mid not in evidence or mid in conflicts:
                    continue
                new = additions(evidence[mid][0], stats_of(row))
                if new is None:
                    report["not_confirmed"] += 1
                elif new:
                    staged.append({"match_id": mid, "stats": new})
                    report.update("new_" + key[3:] for key in new)
        if len(staged) > before:
            digests[path.stem[-4:]] = digest(path)
    report["staged_matches"] = len(staged)
    return {"source": APISH_SCHEMA, "year_digests": digests, "rows": staged}, dict(report)


def archived_pages():
    """Every stored API.SH response page, from private tbt-data only."""
    import base64
    from tennis_state import ROOT, State, github
    State("nightly")  # proves that the repository is private
    status, listing = github("GET", f"/contents/{ROOT}/pages")
    if status != 200 or len(listing) >= 1000:
        raise RuntimeError("archive listing unavailable or truncated")
    for item in listing:
        if "-ash-" in item["name"]:
            status, blob = github("GET", "/git/blobs/" + item["sha"])
            if status != 200:
                raise RuntimeError("archived page unavailable")
            yield json.loads(gzip.decompress(base64.b64decode(blob["content"])))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--history", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    batch, report = build(archived_pages(), args.history)
    if batch["rows"]:
        args.out.write_text(json.dumps(batch, sort_keys=True), encoding="utf-8")
        preflight(args.out, digest(args.out), args.history)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
