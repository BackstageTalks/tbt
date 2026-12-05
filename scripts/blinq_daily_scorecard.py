#!/usr/bin/env python3
"""Aggregate-only daily projection of the private, manifest-bound scorecard.

No provider calls, release writes, serving imports or KPI changes. The
full C-031 report stays in memory; only criterion statuses and explicitly
approved aggregate performance are written to local report files.
"""
import argparse
from collections import Counter
from datetime import datetime
import json
import math
from pathlib import Path

from scripts import blinq_scorecard as s

SECTIONS = {"top_daily": "TOP", "value": "VALUE", "prime": "LOCKS"}
WINDOWS = {"7d": 7, "30d": 30, "all": None}


def category(rows, invalid, section, as_of, *, incomplete=False):
    counts, matches, conflicting = Counter(), {}, set()
    for row in rows:
        if row["section"] != section or row["market"] != "match_winner":
            continue
        pub = row["pub"]
        res = s.obj(pub.get("result"))
        status = res.get("status")
        if status in ("void", "void_unresolved"):
            counts["void"] += 1
            continue
        correct = res.get("correct")
        if type(correct) is not bool:
            counts["pending_or_ungraded"] += 1
            continue
        if status not in (None, "hit", "miss") or (
            status == "hit" and not correct or status == "miss" and correct
        ):
            counts["invalid_outcome"] += 1
            continue
        settled = s.clock(res.get("settled_at"))
        if settled is None or settled < row["issued"]:
            counts["invalid_outcome"] += 1
            continue
        if settled > as_of:
            counts["pending_or_ungraded"] += 1
            continue
        price = s.odds(pub.get("odds"))
        snapshot = s.obj(pub.get("issued_snapshot"))
        if snapshot and s.odds(snapshot.get("odds")) != price:
            price = None
        # Identical matches in a category must not be counted twice, nor
        # can we silently choose among different published contracts.
        key = (row["canonical"], row["market"])
        sig = (row["selection"], row["day"], correct, price)
        if key in matches and matches[key] != sig:
            conflicting.add(key)
        else:
            matches.setdefault(key, sig)
    for key in conflicting:
        matches.pop(key, None)
    invalid_n = invalid[section] + len(conflicting) + counts["invalid_outcome"]
    decided = list(matches.values())
    n = len(decided)
    wins = sum(r[2] for r in decided)
    priced = [r for r in decided if r[3] is not None]
    status = "NOT_MEASURED" if invalid_n or incomplete else "MEASURED" if n else "INSUFFICIENT_SAMPLE"
    # Flat one-unit stake per decided singles contract. Void bets are
    # excluded from both numerator and denominator. No imputed prices.
    roi = (
        math.fsum(r[3] - 1 if r[2] else -1 for r in priced) / n
        if status == "MEASURED" and len(priced) == n else None
    )
    return {
        "status": status, "n": n, "wins": wins,
        "hit_rate": wins / n if status == "MEASURED" else None,
        "wilson95": s.wilson(wins, n) if status == "MEASURED" else None,
        "roi": roi, "roi_priced_n": len(priced),
        "void": counts["void"],
        "pending_or_ungraded": counts["pending_or_ungraded"],
        "invalid": invalid_n,
    }


def build_daily(artifacts, as_of, end):
    ledger = artifacts["ledger"][0]
    if ledger is None:
        raise ValueError("Verified ledger and manifest required")
    if as_of.tzinfo is None or end > as_of.astimezone(s.ZONE).date():
        raise ValueError("Invalid daily report cutoff")
    # The daily report can count a malformed row in a verified JSON list
    # without weakening the strict C-031 decision gate.
    criterion_artifacts = artifacts
    if any(not isinstance(row, dict) for row in ledger):
        criterion_artifacts = {
            **artifacts, "ledger": (None, artifacts["ledger"][1], "invalid ledger shape"),
        }
    original = s.build(criterion_artifacts, as_of, end)
    performance = {label: {} for label in SECTIONS.values()}
    unscoped_invalid, scoped_invalid = Counter(), Counter()
    for window, days in WINDOWS.items():
        # Collect publication diagnostics once. Keep windows with a category-
        # and date-attributable defect incomplete without repeating its count.
        quality = unscoped_invalid if days is None else Counter()
        defects = scoped_invalid if days is None else Counter()
        rows, invalid = s.issued_rows(
            ledger, end, as_of, window_days=days, unscoped=quality, scoped=defects,
        )
        for section, label in SECTIONS.items():
            performance[label][window] = category(
                rows, invalid, section, as_of, incomplete=bool(defects[section]),
            )
    scoped_labels = Counter()
    for section, count in scoped_invalid.items():
        scoped_labels[SECTIONS.get(section, "OTHER")] += count
    # Strict projection: no underlying publication identities, probabilities,
    # price rows, sources, hashes, or private criterion detail in this artifact.
    report = {
        "schema": 1, "betting_day": end.isoformat(),
        "as_of": as_of.astimezone(s.UTC).isoformat(),
        "window_basis": "inclusive_frozen_betting_days_settled_as_of_cutoff",
        "scope": "published_match_winner_singles_per_category",
        "roi_basis": "unit_stake_decided_contracts_all_prices_required",
        "criteria": [{"id": item["id"], "status": item["status"]} for item in original["criteria"]],
        "performance": performance,
        "data_quality": {
            "unscoped_invalid": sum(unscoped_invalid.values()),
            "unscoped_invalid_by_reason": dict(sorted(unscoped_invalid.items())),
            "scoped_invalid": sum(scoped_invalid.values()),
            "scoped_invalid_by_category": dict(sorted(scoped_labels.items())),
        },
    }
    return report


def markdown(report):
    def percent(v):
        return "—" if v is None else f"{100 * v:.2f}%"
    lines = [
        f"### BlinQ scorecard — {report['betting_day']}",
        "",
        "| Category | Window | n | Hit rate | Wilson 95% CI | ROI | Status |",
        "|---|---|---:|---:|---:|---:|---|",
    ]
    for label, windows in report["performance"].items():
        for window, v in windows.items():
            interval = v["wilson95"]
            ci = "—" if interval is None else " – ".join(percent(x) for x in interval)
            lines.append(
                f"| {label} | {window} | {v['n']} | {percent(v['hit_rate'])} | "
                f"{ci} | {percent(v['roi'])} | {v['status']} |"
            )
    quality = report["data_quality"]
    lines += [
        "",
        f"Unscoped invalid ledger entries (reported once): {quality['unscoped_invalid']}.",
        f"Category-attributable invalid ledger entries (reported once): {quality['scoped_invalid']}.",
    ]
    counts = Counter(item["status"] for item in report["criteria"])
    lines += ["", "C-031 criteria: " + " / ".join(
        f"{k}={counts[k]}" for k in ("PASS", "FAIL", "INSUFFICIENT_SAMPLE", "NOT_MEASURED")
    ), "", "Windows use frozen betting days; results must be settled by the cutoff. "
        "Void and pending bets are excluded. ROI is unavailable if any decided price is missing.",
        ""]
    return "\n".join(lines)


def public_markdown(report):
    """Render only the C-043 public aggregate allowlist with fixed labels."""
    def percent(value, *, bounded=False):
        if value is None:
            return "—"
        if (not s.number(value) or bounded and not 0 <= value <= 1
                or not s.number(100 * value)):
            raise ValueError("Invalid public scorecard metric")
        return f"{100 * value:.2f}%"

    lines = [
        "### BlinQ scorecard",
        "",
        "| Category | Window | n | Hit rate | Wilson 95% CI | ROI |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for label in SECTIONS.values():
        for window in WINDOWS:
            metric = report["performance"][label][window]
            n = metric["n"]
            if not s.nat(n):
                raise ValueError("Invalid public scorecard sample size")
            if n < 5:
                # Small cohorts stay in the private report only. Do not expose
                # their exact count or any statistics in the public CI summary.
                lines.append(f"| {label} | {window} | — | — | — | — |")
                continue
            interval = metric["wilson95"]
            if interval is None:
                ci = "—"
            else:
                if not isinstance(interval, list) or len(interval) != 2 or None in interval:
                    raise ValueError("Invalid public scorecard interval")
                ci = " – ".join(percent(bound, bounded=True) for bound in interval)
            lines.append(
                f"| {label} | {window} | {n} | {percent(metric['hit_rate'], bounded=True)} | "
                f"{ci} | {percent(metric['roi'])} |"
            )
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--as-of")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True, help="Detailed local Markdown report")
    parser.add_argument("--public-summary", type=Path, help="Separate allowlisted aggregate Markdown report")
    args = parser.parse_args(argv)
    try:
        now = s.clock(args.as_of) if args.as_of else datetime.now(s.UTC)
        if now is None:
            raise ValueError("Timezone-aware cutoff required")
        day = now.astimezone(s.ZONE).date()
        report = build_daily(s.load_artifacts(vars(args), allow_malformed_ledger_rows=True), now, day)
        args.out_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        s.private_write(args.out_dir / f"scorecard-{day.isoformat()}.json",
                        json.dumps(report, indent=2, allow_nan=False) + "\n")
        with args.summary.open("a", encoding="utf-8") as handle:
            handle.write(markdown(report))
        if args.public_summary is not None:
            s.private_write(args.public_summary, public_markdown(report))
        return 0
    except (OSError, ValueError, TypeError, OverflowError, KeyError):
        parser.exit(2, "Daily scorecard unavailable: invalid or incomplete local input/output\n")


if __name__ == "__main__":
    raise SystemExit(main())
