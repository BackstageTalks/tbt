"""Compare complete archived collection chunks with a constrained planner replay.

Only archived requests are eligible. Each player's earliest archived cursor is
assumed available at start (including cursors carried from a previous run).
Later offsets require a selected response that explicitly unlocks them. The
archive sorts keys inside each chunk, so compare at chunk boundaries only.
Use a single collection run and its pre-import history snapshot.
"""
import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

import apish_cdb_batch as batch
import apish_priority as priority
from tennis_collect import CHUNK, full


def archive(pages, tour):
    responses = {}
    boundaries = set()
    for page in pages:
        for key, data in page["responses"].items():
            match = re.fullmatch(r"history/(atp|wta)/([^/]+)/(\d+)", key)
            if not match or match[1] != tour:
                continue
            cursor = match[2], int(match[3])
            if cursor in responses:
                raise ValueError("duplicate request in archive")
            responses[cursor] = data
        boundaries.add(len(responses))
    return responses, boundaries


def compare(rows, pages, budget=20, tour="atp"):
    responses, boundaries = archive(pages, tour)
    if budget <= 0 or budget not in boundaries:
        raise ValueError("budget must end at an archived chunk boundary")
    ready = {}
    for pid, offset in responses:
        ready[pid] = min(ready.get(pid, offset), offset)
    carried = sum(offset > 0 for offset in ready.values())
    index, matches = defaultdict(list), {}
    for row in rows:
        if row["tour"] != tour:
            continue
        for pid, _ in row["p"]:
            if pid in ready:
                index[pid].append(row)
                if matches.setdefault(row["id"], row) is not row:
                    raise ValueError("duplicate CDB match ID")

    if not matches:
        raise ValueError("no CDB history for archived players")

    def page(cursor):
        pid, offset = cursor
        return {"responses": {f"history/{tour}/{pid}/{offset}": responses[cursor]}}

    def score(cursors):
        evidence, veto, _ = batch.pair(map(page, cursors), matches.values())
        values = completed = 0
        for mid, (stats, _) in evidence.items():
            row = matches[mid]
            if mid in veto or row["group"] != "main tour":
                continue
            new = batch.additions(stats, row["st"])
            if new:
                values += len(new)
                gaps = priority.missing(row["st"])
                completed += bool(gaps and gaps <= new.keys())
        return {"responses": len(cursors), "first": sum(offset == 0 for _, offset in cursors),
                "values": values, "completed": completed}

    planner = priority.Planner(list(matches.values()))
    chosen = []
    while len(chosen) < budget:
        candidates = [(pid, name, ready[pid]) for pid, name in planner.names.items() if pid in ready]
        picks = planner.pick(candidates, min(CHUNK, budget - len(chosen)))
        if not picks:
            break
        for pid, name, offset in picks:
            if ready.pop(pid) != offset:
                raise ValueError("planner skipped a prerequisite")
            cursor = pid, offset
            chosen.append(cursor)
            data = responses[cursor]
            if not (isinstance(data, dict) and isinstance(data.get("matches"), list)
                    and isinstance(data.get("player"), dict) and full(data["player"].get("name")) == full(name)):
                continue
            evidence, _, _ = batch.pair([page(cursor)], index[pid])
            planner.observe(pid, data, set(evidence))
            nxt = data.get("next_offset")
            if type(nxt) is int and nxt > offset and data["matches"] and (pid, nxt) in responses:
                ready[pid] = nxt
    return {"archive_responses": len(responses), "carried_cursors": carried,
            "equal_spend": len(chosen) == budget, "old": score(list(responses)[:budget]),
            "proposed": score(chosen)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", required=True, type=Path)
    parser.add_argument("--pages", required=True, type=Path)
    parser.add_argument("--tour", choices=["atp", "wta"], default="atp")
    parser.add_argument("--budget", type=int, default=20)
    args = parser.parse_args()
    print(json.dumps(compare(priority.local_rows(args.history), priority.local_pages(args.pages),
                             args.budget, args.tour), sort_keys=True))
