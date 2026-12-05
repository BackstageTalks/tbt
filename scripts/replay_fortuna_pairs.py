"""Offline diagnostic replay. Pass local research/fortuna-aces/DAY/fortuna-*.json files.

Print one aggregate JSON object per capture; captures for the same day may overlap.
Missing counters are null. No source prices, player names or URLs are printed.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import json
import math
from pathlib import Path
import re
import sys
import zlib

from archive_fortuna_aces import ArchiveError, _report_bytes, _timestamp
from fortuna_aces_capture import (
    LINE, MARKET_ID, _Detail, decode_source_html, is_detail_url, market_kind,
    norm, parse_detail,
)


def market_reasons(card, players):
    label = norm(card["label"])
    if sum(bool(re.search(r"(?<!\w)" + re.escape(norm(p)) + r"(?!\w)", label))
           for p in players) != 1:
        return {"player_unmatched_or_ambiguous"}
    if not card["expanded"]:
        return {"collapsed_market"}
    groups = defaultdict(list)
    for value in card["outcomes"]:
        try:
            row = json.loads(value)
            if not isinstance(row, dict) or not MARKET_ID.fullmatch(str(row.get("marketId", ""))):
                return {"invalid_market_data"}
            groups[row["marketId"]].append(row)
        except (TypeError, ValueError):
            return {"invalid_market_data"}
    reasons = set()
    for rows in groups.values():
        sides = {}
        for row in rows:
            match = LINE.fullmatch(norm(row.get("longName")))
            price = row.get("odds")
            try:
                price_value = float(price)
            except (TypeError, ValueError, OverflowError):
                price_value = math.nan
            if (not match or isinstance(price, bool) or not 1.01 <= price_value <= 100
                    or row.get("displayType") != "OPEN" or not isinstance(row.get("id"), str)
                    or not row["id"].strip()):
                reasons.add("invalid_or_closed_outcome")
                break
            side = "over" if match[1] in ("+", "over", "viac ako") else "under"
            line = float(match[2].replace(",", "."))
            if side in sides or not 0.5 <= line <= 99.5 or line % 1 != 0.5:
                reasons.add("invalid_or_duplicate_selection")
                break
            sides[side] = line
        else:
            if len(sides) == 1:
                reasons.add("one_sided")
            elif len(set(sides.values())) > 1:
                reasons.add("different_lines")
            else:
                reasons.add("other_pair_rejection")
    return reasons or {"empty_market"}


def replay_event(event):
    html = decode_source_html(event)
    try:
        captured = _timestamp(event.get("captured_at"))
    except ArchiveError:
        return "missing_capture_time", 0
    parsed = parse_detail(html, event["source_url"], captured)
    if datetime.fromisoformat(parsed["scheduled_at"]) <= captured:
        return "already_started", 0
    count = sum(len(m["verified_pairs"]) for m in parsed["aces_markets"])
    if count:
        return "complete", count
    page = _Detail()
    page.feed(html)
    page.close()
    reasons = set()
    for card in page.cards:
        if market_kind(card["label"]) == "player_aces_ou":
            reasons.update(market_reasons(card, page.players))
    return (",".join(sorted(reasons)) or "no_recognized_player_aces_market"), 0


def replay(path):
    raw, day, _ = _report_bytes(path)
    report = json.loads(raw)
    outcomes = Counter()
    pairs = 0
    for event in report["events_in_target_window"]:
        try:
            reason, count = replay_event(event)
        except (KeyError, ValueError, TypeError, OSError, EOFError, AttributeError, zlib.error):
            reason, count = "unreplayable_evidence", 0
        outcomes[reason] += 1
        pairs += count
    errors = Counter()
    for error in report.get("errors", []):
        if is_detail_url(error.get("url")):
            errors[error.get("reason") or "unspecified_detail_error"] += 1
    fields = ("candidate_urls", "detail_requests", "detail_cap_skipped", "detail_stop_skipped",
              "already_started_events", "outside_target_events", "finished_events",
              "no_aces_without_start_events", "exact_aces_pairs")
    return {"day": day, "file": path.name, **{k: report.get(k) for k in fields},
            "detail_error_records": dict(sorted(errors.items())),
            "retained_details": len(report["events_in_target_window"]),
            "replayed_details_by_reason": dict(sorted(outcomes.items())), "replayed_pairs": pairs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, nargs="+")
    failed = False
    for path in parser.parse_args().reports:
        try:
            print(json.dumps(replay(path), sort_keys=True))
        except (ValueError, ArchiveError, AttributeError, TypeError) as exc:
            print(f"{path.name}: invalid or unavailable report ({type(exc).__name__})", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
