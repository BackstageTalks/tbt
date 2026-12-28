"""Offline aggregate comparison on a pinned private checkout. No network or writes."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
from statistics import median

from closing_archives import Archives, CLV, PILOT, days
from closing_observations import Evidence
from closing_receipts import price, stamp

SECTIONS = {"prime": "LOCKS", "locks": "LOCKS", "ace": "Aces O/U", "ace_winner": "Most aces",
            "top_daily": "TOP", "value": "VALUE", "sets": "Sets", "games": "Games"}
SOURCES = {"primary": "RapidAPI", "rapidapi": "RapidAPI", "tennisapi_provider_1": "RapidAPI",
           "propline": "PropLine", "pulse_sk": "Pulse", "blinq_statistical": "Statistical"}


def pilot_inventory(archives, first, until):
    """Like-for-like UTC window. The evening-only extra markets count, too."""
    board, pilot = set(), set()
    counts = Counter()
    for doc in archives.hourly(first, until):
        if not first <= stamp(doc["started_at_utc"]) < until:
            continue
        counts["hourly_files"] += 1
        counts["successful_ticks"] += sum(tick["ok"] is True for tick in doc["snapshots"])
        for quote in doc["base"] + doc["changes"] + doc.get("evening", {}).get("rows", []):
            seen = stamp(quote[6])
            start = stamp(doc["events"][quote[0]].get("commence_time"))
            if start and quote[5] is not None and first <= seen < min(start, until):
                board.add(tuple(quote[:3]))
    for day in days(first, until - timedelta(microseconds=1)):
        folder = f"{PILOT}/{day.date()}"
        for name in archives.by_folder[folder]:
            if not name.endswith(".json.gz"):
                continue
            doc = archives.read(f"{folder}/{name}")
            counts["pilot_files"] += 1
            for event in doc["events"]:
                seen, start = stamp(event.get("observed_at")), stamp(event.get("commence_time"))
                if event.get("live") or not seen or not start or not first <= seen < min(until, start):
                    continue
                for book in event.get("bookmakers", []):
                    for market in book.get("markets", []):
                        if any(o.get("price") is not None for o in market.get("outcomes", [])):
                            pilot.add((str(event["event_id"]), book.get("key") or book.get("title"), market["key"]))
    counts.update(hourly_contracts=len(board), pilot_contracts=len(pilot))
    for label, dimensions in (("books", (1,)), ("markets", (2,)), ("book_markets", (1, 2)),
                              ("event_book_markets", (0, 1, 2))):
        def project(rows):
            return {tuple(row[i] for i in dimensions) for row in rows}
        counts[f"pilot_only_{label}"] = len(project(pilot) - project(board))
    for _, _, market in pilot - board:
        category = market if market in ("spreads", "player_games_won", "h2h", "player_aces",
                                         "total_aces", "total_sets", "total_games", "totals") else "other"
        counts["exclusive_" + category] += 1
    return dict(counts)


def _records(archives, first, until):
    records = {}
    for day in days(first, until - timedelta(microseconds=1)):
        folder = f"{CLV}/{day:%Y/%m/%d}"
        for name in archives.by_folder[folder]:
            if not re.fullmatch(r"\d{6}-0-[0-9a-f]{20}\.json\.gz", name):
                continue
            for record in archives.read(f"{folder}/{name}")["rows"]:
                key = record["publication_hash"]
                if key in records or not first <= stamp(record["scheduled_at"]) < until:
                    raise ValueError("Duplicate or unexpected baseline receipt")
                records[key] = record
    if not records:
        raise ValueError("Missing baseline")
    return records


def compare(archives, ledger, first, until, now):
    baseline = _records(archives, first, until)
    batches = defaultdict(dict)
    seen = set()
    for row in ledger:
        for x in row.get("market_publications") or []:
            key = hashlib.sha256(str(x.get("publication_key") or "").encode()).hexdigest()
            if key not in baseline:
                continue
            old = baseline[key]
            if (key in seen or stamp(x.get("issued_at")) != stamp(old["issued_at"])
                    or x.get("odds") != old["issued_odds"] or x.get("section") != old["section"]
                    or x.get("market") != old["market"]):
                raise ValueError("Baseline publication conflict")
            seen.add(key)
            # Use the frozen receipt clock. Today's ledger carries later result
            # timestamps that were unknown at issue and must not extend the window.
            start = stamp(old["scheduled_at"])
            view = {**row, "scheduled_at": old["scheduled_at"]}
            pub = {k: v for k, v in x.items() if k != "result"}
            batches[start.date()][key] = view, pub
    if seen != set(baseline):
        raise ValueError("Missing ledger publication")
    aggregate = defaultdict(Counter)
    ages = defaultdict(list)
    for day, batch in sorted(batches.items()):
        starts = {stamp(r["scheduled_at"]) for r, _ in batch.values()}
        issued = min(stamp(x["issued_at"]) for _, x in batch.values())
        observed = min(now, max(starts) + timedelta(hours=2))
        series = Evidence(archives, issued, max(starts), observed, starts)
        for key, (r, x) in batch.items():
            old = baseline[key]
            start = stamp(old["scheduled_at"])
            new = series.quote(key, r, x, min(now, start + timedelta(hours=2)), -120)
            old_at = stamp(old.get("received_at"))
            old_close = price(old.get("closing_odds"))
            source = SOURCES.get(x.get("odds_source"), "No bookmaker")
            section = SECTIONS.get(x.get("section"), "Other")
            for label in ("all", "section/" + section, "source/" + source,
                          "section_source/" + section + "/" + source, "day/" + str(day)):
                counts = aggregate[label]
                counts["picks"] += 1
                counts["issued_price"] += int(price(old["issued_odds"]))
                counts["before_any"] += int(old_close)
                counts["before_60"] += int(bool(old_close and old_at and 0 < (start-old_at).total_seconds() <= 3600))
                counts["after_any"] += int(price(new["last_known_odds"]))
                counts["after_60"] += int(price(new["closing_odds"]))
                counts["verified_actual"] += int(new["clv_pct"] is not None)
                counts["movement"] += int(new["movement_pp"] is not None)
                counts["pulse_pairs"] += int(bool(new["pulse_pairs"]))
                if new["movement_pp"] is not None:
                    counts["movement_" + new["movement_source"]] += 1
                if new.get("source"):
                    counts["observed_" + new["source"]] += 1
                for period, at in (("before", old_at), ("after", stamp(new.get("received_at")))):
                    if at:
                        ages[label, period].append((start-at).total_seconds()/60)
    out = {}
    for key, counts in sorted(aggregate.items()):
        out[key] = dict(counts)
        for period in ("before", "after"):
            if ages[key, period]:
                out[key][period + "_median_minutes"] = round(median(ages[key, period]), 2)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for option in ("archive-root", "ledger", "pulse-manifest"):
        parser.add_argument("--" + option, type=Path, required=True)
    for option in ("private-sha", "ledger-sha256", "as-of"):
        parser.add_argument("--" + option, required=True)
    args = parser.parse_args()
    first = datetime(2026, 12, 22, tzinfo=timezone.utc)
    until = first + timedelta(days=7)
    now = stamp(args.as_of)
    if not now or now < until - timedelta(days=1):
        raise ValueError("Invalid as-of clock")
    with args.ledger.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != args.ledger_sha256:
            raise ValueError("Ledger digest mismatch")
    archive = Archives(root=args.archive_root, commit=args.private_sha,
                       pulse_manifest=json.loads(args.pulse_manifest.read_bytes()))
    ledger = json.loads(args.ledger.read_bytes())
    summary = compare(archive, ledger, first, until, now)
    inventory = pilot_inventory(archive, first, min(until, now))
    print(json.dumps({"coverage": summary, "pilot": inventory}, allow_nan=False, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit("Closing replay unavailable. Verify private input pins and completeness.") from None
