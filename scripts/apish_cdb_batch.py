"""Private NULL-only batch from already archived API.SH match histories. No provider call, no CDB write.

A match is used only when names, winner and every set score pair it one to one, all archived copies
agree, at least six serve/return, ace or break-point values in the CDB equal the source exactly and
none differs. Output has the schema that the guarded staged-stats import verifies again.
"""
import argparse
import gzip
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

from cdb_matchstat_batch import APISH_SCHEMA, COUNT_FIELDS, OTHER_COUNTS, RATE_FIELDS, digest, preflight, unique_object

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
    if any(type(stats[key]) not in (int, float) or not math.isfinite(stats[key])
           or abs(stats[key] - values[key]) > 1e-8 for key in known) or sum(
            key not in COUNT_FIELDS for key in known) < MIN_AGREEING:
        return None
    return {key: value for key, value in sorted(values.items()) if stats.get(key) is None and key in APPROVED}


def pair(pages, rows, *, collection_run=None, observe_copy=None, observe_candidates=None):
    """({match_id: values}, conflicting ids, counts) over every archived page."""
    import apish_cdb_pilot
    from tennis_collect import strict_history
    index = defaultdict(lambda: defaultdict(list))
    for row in rows:
        for pid, _ in row["p"]:
            index[row["tour"]][pid].append(row)
    evidence, conflicts, counts = {}, set(), Counter()
    selected = set()
    original, apish_cdb_pilot.derive = apish_cdb_pilot.derive, with_totals(apish_cdb_pilot.derive)
    try:
        for page in pages:
            include = collection_run and page.get("_archive_run") == collection_run
            if include:
                counts["selected_pages"] += 1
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
                    def observe(mid, values, raw, match=match, include=include):
                        if include:
                            selected.add(mid)
                        if observe_copy is not None:
                            observe_copy(mid, match, raw)

                    try:
                        options = ({"observe_candidates": observe_candidates} if observe_candidates is not None else {})
                        strict_history(dict(data, matches=[match]), pid, index[tour], evidence, conflicts, counts,
                                       observe=observe if include or observe_copy is not None else None, **options)
                    except (KeyError, TypeError, ValueError, AttributeError):
                        counts["rejected_matches"] += 1
    finally:
        apish_cdb_pilot.derive = original
    if collection_run:
        if not counts["selected_pages"]:
            raise ValueError("Selected API.SH collection not found")
        evidence = {mid: record for mid, record in evidence.items() if mid in selected}
        conflicts.intersection_update(selected)
    return evidence, conflicts, counts


def build(pages, history, since=2015, *, collection_run=None):
    import pyarrow.parquet as pq
    from apish_cdb_pilot import load, stats_of
    evidence, conflicts, counts = pair(pages, load(history, since), collection_run=collection_run)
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
    from tennis_state import ROOT, State, github, blob_sha
    State("nightly")  # proves that the repository is private
    # Traverse one immutable Git tree, without the Contents API 1000-file limit.
    tree = "main"
    for part in [*ROOT.split("/"), "pages", None]:
        status, data = github("GET", "/git/trees/" + tree)
        if status != 200 or data.get("truncated") is not False:
            raise RuntimeError("API.SH archive listing unavailable or truncated")
        if part:
            tree, = [e["sha"] for e in data["tree"] if e["path"] == part and e["type"] == "tree"]
    for entry in data["tree"]:
        match = re.search(r"-ash-(main|B)-[0-9]+[.]json[.]gz$", entry["path"])
        if not match:
            continue
        status, blob = github("GET", "/git/blobs/" + entry["sha"])
        if status != 200:
            raise RuntimeError("API.SH archive page unavailable")
        raw = base64.b64decode(blob["content"])
        if blob_sha(raw) != entry["sha"]:
            raise RuntimeError("API.SH archive integrity mismatch")
        page = json.loads(gzip.decompress(raw), object_pairs_hook=unique_object)
        tour = "atp" if match[1] == "main" else "wta"
        if (page.get("account") != "ash:" + match[1] or not isinstance(page.get("responses"), dict)
                or any(not key.startswith(f"history/{tour}/") for key in page["responses"])):
            raise ValueError("Unexpected history page account or tour")
        yield dict(page, _archive_run=entry["path"].split("-ash-", 1)[0].rsplit("-", 1)[-1])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--history", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--extended-dry-run", action="store_true", help="Local verified archive only. Aggregate JSON on stdout.")
    parser.add_argument("--pages", type=Path)
    parser.add_argument("--tree", type=Path)
    parser.add_argument("--tree-sha")
    parser.add_argument("--manifest-sha256")
    parser.add_argument("--collection-run", default="", help="Limit proposals to one archived run. All copies can veto.")
    args = parser.parse_args()
    pins = (args.pages, args.tree, args.tree_sha, args.manifest_sha256)
    if args.extended_dry_run:
        if not all(pins) or args.out or args.collection_run:
            parser.error("Extended dry-run requires the full pinned local archive and CDB, with no output batch")
        from apish_extended_review import review
        print(json.dumps(review(args.history, *pins), sort_keys=True))
        return
    if not args.out or any(pins):
        parser.error("Legacy batch requires --out and does not accept dry-run inputs")
    if args.collection_run and not re.fullmatch(r"[1-9][0-9]{0,18}", args.collection_run):
        parser.error("Expected a numeric collection run ID")
    if args.out.exists():
        raise ValueError("Refusing to reuse a batch path")
    batch, report = build(archived_pages(), args.history, collection_run=args.collection_run)
    if batch["rows"]:
        args.out.write_text(json.dumps(batch, sort_keys=True), encoding="utf-8")
        preflight(args.out, digest(args.out), args.history)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
