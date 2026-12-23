"""API.SH main-tour request planner and offline baseline replay.

Use a pre-import history snapshot. Credit each confirmed match to the first
archived response in input order after applying all duplicate vetoes. A response
is not a provider attempt (timeouts and refusals may have no archive).
"""
import argparse
import datetime as dt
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


def eligible(row):
    st = row["st"]
    if (row["group"] != "main tour" or not missing(st)
            or sum(st.get(k) is not None for k in CONFIRM) < batch.MIN_AGREEING):
        return False
    a, b = row["p"]
    if (a[0] == b[0] or row["winner"] not in (a[0], b[0])
            or any(pid in ("", "None", "nan") for pid in (a[0], b[0]))
            or not full(a[1]) or not full(b[1]) or full(a[1]) == full(b[1])):
        return False
    sets = st.get("total_sets")
    return sets in (2, 3, 4, 5) and all(
        st.get(f"p{i}_set{n}_games") is not None for i in (1, 2) for n in range(1, int(sets)+1))


class Planner:
    """One tour. Estimate distinct two-sided completions before spending a credit."""

    def __init__(self, rows, cursors=None):
        self.cursors = {} if cursors is None else cursors
        self.covered = set()
        self.targets = defaultdict(dict)
        self.names = {}
        self.stats = {}
        self.observed = {}
        self.veto = set()
        self.proposals = {}
        newest = {}
        for row in rows:
            if not eligible(row):
                continue
            mid, day = row["id"], row["day"]
            self.stats[mid] = row["st"]
            for pid, name in row["p"]:
                self.targets[pid][mid] = (day, len(missing(row["st"])))
                if pid not in newest or day > newest[pid]:
                    newest[pid] = day
                    self.names[pid] = name

    def record(self, mid, values, raw):
        """Measure local batch-eligible targets, retracting conflicting copies."""
        if mid not in self.stats or mid in self.veto:
            return
        expanded = dict(values)
        for side, player in enumerate(raw, 1):
            expanded[f"p{side}_service_points_total"] = player["serve_points"]
            expanded[f"p{3-side}_return_points_total"] = player["serve_points"]
        if self.observed.setdefault(mid, expanded) != expanded:
            self.veto.add(mid)
            self.proposals.pop(mid, None)
            return
        new = batch.additions(expanded, self.stats[mid])
        if new:
            self.proposals[mid] = (len(new), missing(self.stats[mid]) <= new.keys())

    def report(self, counts):
        counts["main_tour_proposed_fields"] = sum(n for n, _ in self.proposals.values())
        counts["main_tour_proposed_completions"] = sum(done for _, done in self.proposals.values())

    def observe(self, pid, data, matched_ids):
        hits = self.targets.get(pid, {}).keys() & set(matched_ids)
        fresh = len(hits - self.covered)
        self.covered.update(hits)
        previous = self.cursors.pop(pid, {})
        nxt = data.get("next_offset")
        if type(nxt) is int and nxt > 0 and data.get("matches"):
            dates = [str(m.get("date", ""))[:10] for m in data["matches"] if isinstance(m, dict)]
            ordered = (len(dates) == len(data["matches"]) and dates == sorted(dates, reverse=True)
                       and all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) for d in dates))
            # Match the asymmetric date window in strict_history.
            try:
                through = (dt.date.fromisoformat(dates[-1]) + dt.timedelta(days=16)).isoformat() if ordered else None
            except (ValueError, OverflowError):
                through = None
            self.cursors[pid] = {"offset": nxt, "through": through,
                                 "zeros": 0 if fresh else min(2, previous.get("zeros", 0) + 1)}
        return fresh

    def pick(self, candidates, limit):
        # A first page is capped at 500. For inherited offsets without date
        # evidence, discount uncertain coverage instead of assuming exact CDB ranks.
        pool = {}
        for pid, name, offset in candidates:
            if pid not in self.targets or full(name) != full(self.names[pid]):
                continue
            cursor = self.cursors.get(pid, {})
            if cursor.get("offset") != offset:
                cursor = {}
            cutoff = cursor.get("through")
            penalty = 1 + cursor.get("zeros", 0) + (offset // 500 if not cutoff else 0)
            goals = {mid: n for mid, (day, n) in self.targets[pid].items()
                     if mid not in self.covered and (not cutoff or day.isoformat() <= cutoff)}
            if goals:
                pool[pid] = ((pid, name, offset), goals, penalty)
        selected = []
        while pool and len(selected) < limit:
            def score(pid):
                (_, _, offset), goals, penalty = pool[pid]
                return (-min(500, len(goals)) / penalty, -sum(goals.values()) / penalty, offset, pid)

            request, goals, _ = pool.pop(min(pool, key=score))
            selected.append(request)
            # Avoid buying both opponents for the same opportunities in one chunk.
            for pid in list(pool):
                other = pool[pid][1]
                for mid in other.keys() & goals.keys():
                    del other[mid]
                if not other:
                    del pool[pid]
        return selected


def priority(rows, recent, limit):
    planner = Planner(rows)
    for pid, history in recent.items():
        planner.cursors[pid] = {"zeros": list(history)[-2:].count(0), "offset": 0}
    candidates = [(pid, name, 0) for pid, name in planner.names.items()]
    return [pid for pid, _, _ in planner.pick(candidates, limit)]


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
    yield from pilot.load(history, 2015, totals=True)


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
