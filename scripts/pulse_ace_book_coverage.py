"""Read already-held Pulse offer archives; emit only aggregate bookmaker/tour coverage.

Explicit offline measurement: no imports that can call a provider or state service.
No event names, IDs, quote prices, source paths or row contents in its output.
"""
import argparse
from collections import defaultdict, Counter
from datetime import datetime, timedelta, timezone
from itertools import combinations
import gzip
import json
import math
from pathlib import Path
import re
import statistics
import unicodedata

BOOKS = ("nike-sk", "tipsport", "fortuna-sk")
METRICS = ("winner", "player_aces", "most_aces", "double_faults")
SCHEMA = ["market", "period", "outcome", "line", "name", "odds"]
KEYS = {"MATCH_RESULT": "winner", "HOME_ACES": "player_aces", "AWAY_ACES": "player_aces",
        "MOST_ACES": "most_aces", "HOME_DOUBLE_FAULTS": "double_faults", "AWAY_DOUBLE_FAULTS": "double_faults",
        "TOTAL_DOUBLE_FAULTS": "double_faults", "MOST_DOUBLE_FAULTS": "double_faults"}
ALLOWED = {"winner": {"HOME", "AWAY"}, "player_aces": {"OVER", "UNDER"},
           "most_aces": {"HOME", "EQUAL", "AWAY"}, "double_faults": {"OVER", "UNDER", "HOME", "EQUAL", "AWAY"}}


def stamp(value):
    try:
        date = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return date.astimezone(timezone.utc) if date.tzinfo else None
    except (ValueError, TypeError):
        return None


def name(value):
    if not isinstance(value, str) or "/" in value:
        return ""
    norm = unicodedata.normalize("NFKD", value.casefold())
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in norm if not unicodedata.combining(c))))


def tour(value):
    key = str(value or "").lower()
    if "united cup" in key:
        return "United Cup"
    if "itf" in key:
        return "ITF"
    if "challenger" in key:
        return "Challenger"
    if re.search(r"\bwta\b", key):
        return "WTA"
    if re.search(r"\batp\b", key):
        return "ATP"
    return "unknown"


def metric_set(prices):
    """At least one valid active full-time recorded choice; not executable market evidence."""
    out = set()
    for row in prices if isinstance(prices, list) else []:
        if not isinstance(row, list) or len(row) != 6:
            continue
        market, period, outcome, line, _, odds = row
        if not isinstance(market, str) or (metric := KEYS.get(market)) is None or period != "FULL_TIME":
            continue
        if not isinstance(outcome, str) or outcome not in ALLOWED[metric]:
            continue
        if type(odds) not in (float, int) or not math.isfinite(odds) or not 1.01 <= odds <= 100:
            continue
        if outcome in ("OVER", "UNDER") and (type(line) not in (int, float)
                                                  or not math.isfinite(line) or line < 0):
            continue
        out.add(metric)
    return out


def _pairs(book_a, book_b):
    """Strict corroboration candidate only, never fuzzy surname or greedy allocation."""
    index = defaultdict(list)
    for ident, record in book_b.items():
        if record["tour"] != "unknown":
            index[(record["tour"], record["pair"])].append((ident, record))
    links, reverse = defaultdict(list), defaultdict(list)
    for ident, record in book_a.items():
        for other, candidate in index[(record["tour"], record["pair"])]:
            if abs(record["start"] - candidate["start"]) <= timedelta(minutes=30):
                links[ident].append(other)
                reverse[other].append(ident)
    return {(ident, other[0]) for ident, other in links.items()
            if len(other) == 1 and len(reverse[other[0]]) == 1}


def measure(documents, start, end):
    if start.tzinfo is None or end.tzinfo is None or not start < end:
        raise ValueError("Invalid measurement interval")
    records, versions = defaultdict(dict), defaultdict(list)
    counts, day_reads = Counter(), defaultdict(set)
    for doc in documents:
        if not isinstance(doc, dict) or doc.get("schema") != 1 or doc.get("price") != SCHEMA:
            counts["rejected_documents"] += 1
            continue
        captured = stamp(doc.get("captured_at"))
        if not captured or not start <= captured < end or not isinstance(doc.get("sections"), dict):
            counts["outside_or_invalid"] += 1
            continue
        counts["archives"] += 1
        day_reads[captured.date().isoformat()].add(captured)
        for section in ("vitaz", "esa", "dvojchyby"):
            section_rows = doc["sections"].get(section, [])
            if not isinstance(section_rows, list):
                counts["rejected_sections"] += 1
                continue
            for row in section_rows:
                if not isinstance(row, dict):
                    counts["rejected_rows"] += 1
                    continue
                book, identifier = row.get("book"), row.get("event_id")
                players, scheduled = row.get("players"), stamp(row.get("scheduled_at"))
                # A2 adds per-row timestamps. Earlier docs only prove by end-of-scan.
                seen = stamp(row.get("captured_at")) if "captured_at" in row else captured
                if (book not in BOOKS or not isinstance(identifier, (str, int)) or not identifier
                        or not isinstance(players, list) or len(players) != 2 or not scheduled or not seen
                        or not start <= seen <= captured or seen >= scheduled):
                    counts["rejected_rows"] += 1
                    continue
                pair = tuple(sorted(name(item) for item in players))
                if not all(pair) or len(set(pair)) != 2:
                    counts["rejected_rows"] += 1
                    continue
                available = metric_set(row.get("prices"))
                if not available:
                    continue
                classification = tour(row.get("league"))
                versions[book, str(identifier)].append((pair, classification, scheduled, seen, available, "captured_at" in row))
    # A native ID with different pair/tour or a large rescheduling span is quarantined.
    for (book, identifier), rows in versions.items():
        if (len({(r[0], r[1]) for r in rows}) != 1
                or max(r[2] for r in rows) - min(r[2] for r in rows) > timedelta(minutes=30)):
            counts["conflicting_native_events"] += 1
            continue
        pair, classification = rows[0][:2]
        first = {}
        # Lead time to that receipt's scheduled start, not an actual-start assertion.
        for _, _, scheduled, seen, available, precise in sorted(rows, key=lambda r: r[3]):
            for metric in available:
                first.setdefault(metric, (int((scheduled - seen).total_seconds() // 60), precise))
        records[book][identifier] = {"pair": pair, "tour": classification,
                                      "start": min(r[2] for r in rows), "metrics": first}
    by_book, unions = {}, {}
    classes = ("United Cup", "ATP", "WTA", "Challenger", "ITF", "unknown")
    for book in BOOKS:
        by_book[book] = {}
        for classification in classes:
            rows = [r for r in records[book].values() if r["tour"] == classification]
            by_book[book][classification] = {}
            for metric in METRICS:
                samples = [r["metrics"][metric] for r in rows if metric in r["metrics"]]
                lead = [r[0] for r in samples]
                by_book[book][classification][metric] = {
                    "matches": len(samples), "per_event_capture": sum(r[1] for r in samples),
                    "archive_end_capture": sum(not r[1] for r in samples),
                    "lead_minutes_min": min(lead) if lead else None,
                    "lead_minutes_median": statistics.median(lead) if lead else None,
                    "at_least_120m": sum(x >= 120 for x in lead)}
    for a, b in combinations(BOOKS, 2):
        joined = _pairs(records[a], records[b])
        unions[f"{a}+{b}"] = {}
        for classification in classes:
            unions[f"{a}+{b}"][classification] = {}
            for metric in METRICS:
                left = by_book[a][classification][metric]["matches"]
                right = by_book[b][classification][metric]["matches"]
                overlap = sum(records[a][x]["tour"] == classification and metric in records[a][x]["metrics"]
                              and metric in records[b][y]["metrics"] for x, y in joined)
                unions[f"{a}+{b}"][classification][metric] = {
                    "strict_corroborated_overlap": overlap,
                    "union_min_possible": max(left, right),
                    "union_max_after_strict_overlap": left + right - overlap,
                    "exact_union_measured": False}
    return {"status": "OBSERVATIONS_ONLY" if counts["archives"] else "NOT_MEASURED",
            "metric_definition": "distinct native events with an active full-time choice in stored offer; no contract or actual-start claim",
            "union_definition": "conditional on unique native events per book; only strict 1:1 name/time/tour corroboration, no exact cross-book union claim",
            "archive_counts": dict(counts),
            "distinct_archive_times_per_utc_day": {d: len(v) for d, v in sorted(day_reads.items())},
            "by_book_and_tour": by_book, "book_pair_union_bounds": unions}


def read_documents(paths):
    for path in paths:
        path = Path(path)
        # Explicit paths only; no downloader. Bound decoding to avoid memory surprises.
        try:
            opener = gzip.open if path.suffix == ".gz" else open
            with opener(path, "rb") as stream:
                raw = stream.read(20_000_001)
            if len(raw) > 20_000_000:
                raise ValueError("Oversized input")
            yield json.loads(raw)
        except (OSError, ValueError):
            yield None  # Report count only; never disclose path or content.


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measure", action="store_true", help="explicit read-only opt-in")
    parser.add_argument("--from-utc")
    parser.add_argument("--to-utc")
    parser.add_argument("archive", nargs="*")
    args = parser.parse_args(argv)
    if not args.measure:
        return
    start, end = stamp(args.from_utc), stamp(args.to_utc)
    if not start or not end or start >= end or not args.archive:
        parser.error("Provide valid UTC interval and existing archive files")
    print(json.dumps(measure(read_documents(args.archive), start, end), ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
