"""Offline API.SH baseline yield and proposed main-tour queue. No provider or CDB writes.

Use a pre-import history snapshot. Credit each confirmed match to the first
archived response in input order after applying all duplicate vetoes. A response
is not a provider attempt (timeouts and refusals may have no archive).
"""
import argparse
import gzip
import json
import re
from collections import Counter, defaultdict, deque
from pathlib import Path

import apish_cdb_batch as batch
import apish_cdb_pilot as pilot
from tennis_collect import full

TARGET = {f"p{i}_{role}_points_{kind}" for i in (1, 2)
          for role in ("service", "return") for kind in ("won", "total")}
CONFIRM = batch.APPROVED - batch.COUNT_FIELDS


def missing(stats):
    return {k for k in TARGET if stats.get(k) is None}


def priority(rows, recent, limit):
    """Rank possible two-player completions, discounting the last two zero-yield pages.

    A row needs enough existing non-total fields for the production agreement
    gate. The source must still prove the actual values and pairing separately.
    """
    opportunities, fields = Counter(), Counter()
    seen = set()
    for row in rows:
        st = row["st"]
        gaps = missing(st)
        if (row["group"] != "main tour" or not gaps or row["id"] in seen
                or sum(st.get(k) is not None for k in CONFIRM) < batch.MIN_AGREEING):
            continue
        a, b = row["p"]
        if (a[0] == b[0] or row["winner"] not in (a[0], b[0])
                or not full(a[1]) or not full(b[1]) or full(a[1]) == full(b[1])):
            continue
        sets = st.get("total_sets")
        if sets not in (2, 3, 4, 5) or any(
                st.get(f"p{i}_set{n}_games") is None for i in (1, 2) for n in range(1, int(sets)+1)):
            continue
        seen.add(row["id"])
        for pid, _ in row["p"]:
            opportunities[pid] += 1
            fields[pid] += len(gaps)

    def order(pid):
        zeros = list(recent.get(pid, ()))[-2:].count(0)
        return (-opportunities[pid] / (1 + zeros), -fields[pid], pid)

    return sorted(opportunities, key=order)[:limit]


def replay(rows, pages, limit=30):
    """Use production batch gates, keeping provenance without logging request IDs."""
    index = defaultdict(list)
    by_id = {}
    for row in rows:
        if row["id"] in by_id:
            raise ValueError("duplicate CDB match ID")
        by_id[row["id"]] = row
        for pid, _ in row["p"]:
            index[row["tour"], pid].append(row)

    evidence, veto, requests = {}, set(), []
    for page in pages:
        for key, data in page["responses"].items():
            match = re.fullmatch(r"history/(atp|wta)/([^/]+)/(\d+)", key)
            if not match:
                continue
            tour, pid, offset = match.groups()
            records, bad, _ = batch.pair([{"responses": {key: data}}], index[tour, pid])
            veto.update(bad)
            for mid, (values, _) in records.items():
                if evidence.setdefault(mid, values) != values:
                    veto.add(mid)
            requests.append((tour, pid, "first" if int(offset) == 0 else "continuation", list(records)))
    if not requests:
        raise ValueError("no archived history responses")

    counts = defaultdict(Counter)
    recent = defaultdict(lambda: defaultdict(lambda: deque(maxlen=2)))
    credited = set()
    for tour, pid, kind, ids in requests:
        counter = counts[tour, kind]
        counter["responses"] += 1
        values = 0
        for mid in ids:
            row = by_id[mid]
            if mid in veto or mid in credited or row["group"] != "main tour":
                continue
            new = batch.additions(evidence[mid], row["st"])
            if new:
                credited.add(mid)
                values += len(new)
                gaps = missing(row["st"])
                counter["completed"] += bool(gaps and gaps <= new.keys())
        recent[tour][pid].append(values)
        counter["values"] += values
        counter["zero"] += values == 0

    report = {}
    for tour in ("atp", "wta"):
        subset = [r for r in rows if r["tour"] == tour]
        baseline = {pid for pid, _, _ in pilot.choose(subset, limit)}
        proposed = set(priority(subset, recent[tour], limit))
        result = {"old_players": len(baseline), "proposed_players": len(proposed),
                  "common_players": len(baseline & proposed)}
        for kind in ("first", "continuation"):
            c = counts[tour, kind]
            result[kind] = {key: c[key] for key in ("responses", "zero", "values", "completed")}
            for key in ("values", "completed"):
                result[kind][key + "_per_100_responses"] = (
                    round(100 * c[key] / c["responses"], 2) if c["responses"] else None)
        report[tour] = result
    return report


def local_rows(history):
    """pilot.slim omits totals, so preserve those before evaluating NULLs."""
    import pyarrow.parquet as pq
    for path in sorted(history.glob("history-*.parquet")):
        if not re.fullmatch(r"history-\d{4}\.parquet", path.name) or int(path.stem[-4:]) < 2015:
            continue
        file = pq.ParquetFile(path)
        for part in file.iter_batches(batch_size=5000, columns=list(pilot.COLUMNS)):
            for raw in part.to_pylist():
                row = pilot.slim(raw)
                if row:
                    stats = pilot.stats_of(raw)
                    row["st"].update({k: stats[k] for k in batch.COUNT_FIELDS if k in stats})
                    yield row


def local_pages(directory):
    for path in sorted(directory.glob("*-ash-*.json.gz")):
        with gzip.open(path) as stream:
            yield json.load(stream)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", required=True, type=Path)
    parser.add_argument("--pages", required=True, type=Path)
    parser.add_argument("--limit", type=int, default=30, help="players per tour")
    args = parser.parse_args()
    rows = list(local_rows(args.history))
    if not rows or args.limit < 1:
        parser.error("need CDB rows and positive limit")
    print(json.dumps(replay(rows, local_pages(args.pages), args.limit), sort_keys=True))
