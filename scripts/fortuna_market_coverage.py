#!/usr/bin/env python3
"""Aggregate Fortuna market availability from already captured source evidence.

No new bookmaker/provider requests. Counts describe verified target-window
details, not the complete bookmaker offer. Unopened or unverified links are
unknown, never negative observations. Only aggregate outputs are public.
"""
import argparse
import base64
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile

import fortuna_aces_capture as capture
from archive_fortuna_aces import (
    ARCHIVE_BRANCH, DATA_REPO, ArchiveError, _day, _get_json, _read_existing,
    _run, _timestamp,
)

LEVELS = ("ATP", "WTA", "Challenger", "WTA125", "ITF", "OTHER_OR_UNKNOWN")
MAIN = ("ATP", "WTA")
MARKER_PATH = "research/fortuna-aces/market-coverage/first-main-tour-priced-aces.json"


def tour(url):
    if not capture.is_detail_url(url):
        return None
    slug = capture.norm(capture._source_path(url)[2]).replace("_", "-")
    if "challenger" in slug:
        return "Challenger"
    if re.match(r"^wta-?125(?:-|$)", slug):
        return "WTA125"
    if slug == "itf" or slug.startswith("itf-"):
        return "ITF"
    if slug == "atp" or slug.startswith("atp-"):
        return "ATP"
    if slug == "wta" or slug.startswith("wta-"):
        return "WTA"
    return "OTHER_OR_UNKNOWN"


def market_type(label):
    label = capture.norm(label)
    if capture.ACES_LABEL.search(label):
        return "aces"
    if re.search(r"\b(dvojchyb\w*|double faults?)\b", label):
        return "double_faults"
    if re.search(r"\b(tajbrejk\w*|tiebreak\w*)\b", label):
        return "tiebreak"
    if re.search(r"\b(handicap\w*)\b", label):
        return "handicap"
    if re.search(r"\b(set\w*)\b", label):
        return "sets"
    if re.search(r"\b(gem\w*|games?)\b", label):
        return "games"
    if re.search(r"\b(vitaz\w*|winner|vysledok)\b", label):
        return "winner"
    return "other_or_unknown"


def has_open_price(card):
    if not card["expanded"]:
        return False
    for value in card["outcomes"]:
        try:
            raw = json.loads(value)
            price = raw["odds"]
            if (raw.get("displayType") == "OPEN" and not isinstance(price, bool)
                    and capture.MARKET_ID.fullmatch(raw.get("marketId", ""))
                    and isinstance(raw.get("id"), str) and raw["id"]
                    and math.isfinite(float(price)) and 1.01 <= float(price) <= 100):
                return True
        except (TypeError, ValueError, KeyError, OverflowError, AttributeError):
            continue
    return False


def verified_detail(event, target_day):
    if event.get("provider") != "fortuna_sk":
        raise ValueError("provider mismatch")
    url = event["source_url"]
    level = tour(url)
    if level is None:
        raise ValueError("invalid or simulated URL")
    captured = _timestamp(event["captured_at"])
    html = capture.decode_source_html(event)
    replayed = capture.parse_detail(html, url, captured)
    if replayed != event:
        raise ValueError("captured detail mismatch")
    scheduled = _timestamp(event["scheduled_at"])
    start, end = capture._bounds(target_day)
    if not captured < scheduled or not start <= scheduled < end:
        raise ValueError("outside verified target window")
    parser = capture._Detail()
    parser.feed(html)
    parser.close()
    observed = {market_type(c["label"]) for c in parser.cards}
    priced = {market_type(c["label"]) for c in parser.cards if has_open_price(c)}
    exact_pairs = sum(len(m["verified_pairs"]) for m in replayed["aces_markets"]
                      if m["kind"] == "player_aces_ou")
    return event["event_id"], url, level, observed, priced, exact_pairs


def checked_scan(report, scan):
    if not isinstance(scan, dict) or (
        scan.get("schema") != 1 or scan.get("kind") != "fortuna-scan"
        or scan.get("day") != report.get("target_betting_day")
        or scan.get("completed_at") != report.get("completed_at")
        or scan.get("catalog_count") != report.get("candidate_urls")
        or scan.get("opened_count") != report.get("detail_requests")
    ):
        return None
    urls, opened = scan.get("urls"), scan.get("scanned_urls")
    if not isinstance(urls, list) or not isinstance(opened, list):
        return None
    if (any(not isinstance(u, str) or tour(u) is None for u in urls + opened)
            or len(set(urls)) != len(urls) or len(set(opened)) != len(opened)
            or len(urls) != scan["catalog_count"] or len(opened) != scan["opened_count"]
            or not set(opened) <= set(urls)):
        return None
    return set(urls), set(opened)


def build(report, scan=None):
    if report.get("schema") != 2 or report.get("source") != capture.SOURCE:
        raise ValueError("invalid capture report")
    day = date.fromisoformat(_day(report.get("target_betting_day")))
    events = report.get("events_in_target_window")
    if not isinstance(events, list):
        raise ValueError("invalid capture events")
    accepted, conflicting, rejected = {}, set(), 0
    for event in events:
        try:
            ident, url, level, observed, priced, exact_pairs = verified_detail(event, day)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, ArchiveError):
            rejected += 1
            continue
        row = (url, level, observed, priced, exact_pairs)
        if ident in accepted and accepted[ident] != row:
            conflicting.add(ident)
        else:
            accepted.setdefault(ident, row)
    for ident in conflicting:
        accepted.pop(ident, None)
    matched_urls = {r[0] for r in accepted.values()}
    inventory = checked_scan(report, scan)
    levels = {}
    for level in LEVELS:
        rows = [r for r in accepted.values() if r[1] == level]
        observed, priced = Counter(), Counter()
        for _, _, a, b, _ in rows:
            observed.update(a)
            priced.update(b)
        missing = None
        opened_unknown = None
        if inventory is not None:
            urls, opened = inventory
            missing = sum(tour(u) == level for u in urls - opened)
            opened_unknown = sum(tour(u) == level for u in opened - matched_urls)
        levels[level] = {
            "verified_target_matches": len(rows),
            "matches_with_odds": sum(bool(r[3]) for r in rows),
            "market_types": {k: {"observed_matches": observed[k], "priced_matches": priced[k]}
                             for k in sorted(set(observed) | set(priced))},
            "aces_market_matches": observed["aces"],
            "aces_priced_matches": priced["aces"],
            "aces_exact_pair_matches": sum(r[4] > 0 for r in rows),
            "aces_exact_pairs": sum(r[4] for r in rows),
            "unopened_candidate_urls": missing,
            "opened_without_verified_target_evidence": opened_unknown,
        }
    first_candidate = any(levels[l]["aces_market_matches"] for l in MAIN)
    priced_candidate = any(levels[l]["aces_priced_matches"] for l in MAIN)
    status = ("PARTIAL_OR_UNKNOWN" if report.get("coverage_truncated") is not False
              or report.get("status") == "source_unavailable" or inventory is None
              or rejected or conflicting else "VERIFIED_CAPTURE")
    return {
        "schema": 1, "target_betting_day": day.isoformat(),
        "capture_completed_at": report.get("completed_at"),
        "status": status, "levels": levels,
        "rejected_details": rejected, "conflicting_event_ids": len(conflicting),
        "main_tour_aces_observed": first_candidate,
        "main_tour_priced_aces_observed": priced_candidate,
        "extra_provider_requests": 0,
        "note": "Counts are verified captured target-window details, not exhaustive offer coverage.",
    }


def valid_marker(raw):
    marker = json.loads(raw)
    if (marker.get("schema") != 1 or marker.get("basis") != "priced_aces"
            or not isinstance(marker.get("levels"), list)
            or not marker["levels"] or any(x not in MAIN for x in marker["levels"])):
        raise ArchiveError("invalid_first_seen_marker")
    _day(marker["first_observed_betting_day"])
    _timestamp(marker["first_observed_at"])
    return marker


def record_first(report, *, runner=None):
    if not report["main_tour_priced_aces_observed"]:
        return "NOT_OBSERVED"
    runner = runner or _run
    meta = _get_json(["gh", "api", f"repos/{DATA_REPO}"], runner)
    if meta.get("full_name") != DATA_REPO or meta.get("private") is not True:
        raise ArchiveError("private_destination_not_verified")
    previous = _read_existing(DATA_REPO, MARKER_PATH, runner)
    if previous is not None:
        valid_marker(previous)
        return "ALREADY_RECORDED"
    marker = {"schema": 1, "basis": "priced_aces",
              "first_observed_betting_day": report["target_betting_day"],
              "first_observed_at": _timestamp(report["capture_completed_at"]).isoformat(),
              "levels": [l for l in MAIN if report["levels"][l]["aces_priced_matches"]]}
    raw = (json.dumps(marker, sort_keys=True) + "\n").encode()
    payload = {"message": "research: Fortuna first verified priced main-tour aces [skip ci]",
               "branch": ARCHIVE_BRANCH, "content": base64.b64encode(raw).decode("ascii")}
    with tempfile.TemporaryDirectory(prefix="blinq-fortuna-market-coverage-") as directory:
        body = Path(directory) / "create.json"
        body.write_text(json.dumps(payload), encoding="utf-8")
        body.chmod(0o600)
        try:
            runner(["gh", "api", "--method", "PUT",
                    f"repos/{DATA_REPO}/contents/{MARKER_PATH}", "--input", str(body)])
        except (OSError, subprocess.SubprocessError):
            pass  # Resolve an ambiguous create by read-back, never retry PUT.
    existing = _read_existing(DATA_REPO, MARKER_PATH, runner)
    if existing is None:
        raise ArchiveError("first_seen_marker_not_verified")
    valid_marker(existing)
    return "FIRST_OBSERVED" if existing == raw else "ALREADY_RECORDED"


def markdown(report):
    lines = [f"### Fortuna captured markets — {report['target_betting_day']}",
             f"Evidence: {report['status']}; extra provider requests: 0.",
             "", "| Level | Verified matches | With odds | Market types observed | Aces markets | Aces priced | Exact O/U pairs | Unopened links |",
             "|---|---:|---:|---|---:|---:|---:|---:|"]
    for level, row in report["levels"].items():
        kinds = ", ".join(sorted(row["market_types"])) or "—"
        missing = row["unopened_candidate_urls"]
        lines.append(f"| {level} | {row['verified_target_matches']} | {row['matches_with_odds']} | "
                     f"{kinds} | {row['aces_market_matches']} | {row['aces_priced_matches']} | "
                     f"{row['aces_exact_pairs']} | "
                     f"{missing if missing is not None else 'unknown'} |")
    lines += ["", "Unopened / unverified links are unknown, not evidence that a market is absent.",
              f"First priced main-tour aces marker: {report.get('first_seen_status', 'NOT_CHECKED')}."]
    if report.get("first_seen_status") == "FIRST_OBSERVED":
        lines += ["", "**⚠ FIRST VERIFIED MAIN-TOUR PRICED ACES MARKET OBSERVED.** "
                  "At least one open price was verified; this is not a prediction or price-selection change."]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--scan", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--record-first", action="store_true")
    args = parser.parse_args(argv)
    try:
        raw = json.loads(args.report.read_text(encoding="utf-8"))
        scan = json.loads(args.scan.read_text(encoding="utf-8")) if args.scan and args.scan.is_file() else None
        report = build(raw, scan)
        report["first_seen_status"] = "DRY_RUN"
        if args.record_first:
            try:
                report["first_seen_status"] = record_first(report)
            except (OSError, ValueError, TypeError, KeyError, ArchiveError):
                report["first_seen_status"] = "MARKER_UNVERIFIED"
                print("::warning::Fortuna first-seen marker could not be verified; no first-seen claim.")
        if report["first_seen_status"] == "FIRST_OBSERVED":
            print("::warning::First verified priced main-tour Fortuna aces market observed.")
        args.out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2, allow_nan=False)
            handle.write("\n")
        with args.summary.open("a", encoding="utf-8") as handle:
            handle.write(markdown(report))
        return 0
    except (OSError, ValueError, TypeError, KeyError, ArchiveError):
        parser.exit(2, "Fortuna market coverage unavailable; no negative coverage claim\n")


if __name__ == "__main__":
    raise SystemExit(main())
