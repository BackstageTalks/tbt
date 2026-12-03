"""Audit exact issued offer start times without looking up matches or changing them."""
from __future__ import annotations

import argparse
from datetime import date, datetime, time
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

from _bootstrap import ROOT  # noqa: F401; registers the application imports
from tbt.services.publication import (
    _market_commitment_from_feed_row, _market_commitment_from_publication,
    _market_ledger_index, _market_row_section,
)

ZONE = ZoneInfo("Europe/Bratislava")
KEYS = ("top_daily_picks", "value_picks", "ace_picks")


def _stamp(value):
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt if dt.utcoffset() is not None else None
    except (ValueError, OverflowError):
        return None


def _selection_boundary(betting_day):
    if not isinstance(betting_day, str):
        raise ValueError("Invalid offer start-check day")
    day = date.fromisoformat(betting_day)
    if day.isoformat() != betting_day:
        raise ValueError("Invalid offer start-check day")
    return datetime.combine(day, time(6, 1), ZONE)


def _exact_record(row, key, index):
    section = _market_row_section(key, row)
    commit = _market_commitment_from_feed_row(row, section)
    source = index.get(commit[0], {})
    candidates = [p for p in (source.get("market_publications") or [])
                  if isinstance(p, dict) and p.get("publication_status") == "published"
                  and _market_commitment_from_publication(commit[0], p) == commit]
    return candidates[0] if len(candidates) == 1 else None


def audit_confirmed_offer(snapshot, ledger):
    """Return report and separate private event IDs; never log the latter."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != 1
            or snapshot.get("confirmed_only") is not True or not isinstance(ledger, list)):
        raise ValueError("Offer start check requires a confirmed snapshot and ledger")
    boundary = _selection_boundary(snapshot.get("betting_day"))
    report = {"betting_day": snapshot["betting_day"], "checked": 0, "missing_start": 0,
              "missing_issued_at": 0, "started_by_issuance": 0, "before_selection_0601": 0}
    private = {k: set() for k in ("missing_start", "missing_issued_at",
                               "started_by_issuance", "before_selection_0601")}
    index = _market_ledger_index(ledger)

    def finding(key, event):
        report[key] += 1
        if event:
            private[key].add(event)

    for key in KEYS:
        rows = snapshot.get(key)
        if not isinstance(rows, list):
            raise ValueError("Missing offer start-check section")
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("Malformed offer start-check row")
            if key == "ace_picks" and _market_row_section(key, row) != "ace":
                continue  # ESÁ, not VIAC ES or DVOJCHYBY.
            report["checked"] += 1
            event = str(row.get("event_id") or "")
            try:
                pub = _exact_record(row, key, index)
            except ValueError:
                pub = None
            issued = _stamp((pub or {}).get("issued_at"))
            start = _stamp(row.get("scheduled_at"))
            frozen = (pub or {}).get("issued_snapshot")
            if isinstance(frozen, dict) and "scheduled_at" in frozen:
                snapshot_start = _stamp(frozen["scheduled_at"])
                if snapshot_start is None or start != snapshot_start:
                    start = None  # The two pieces of immutable evidence must agree.
            if issued is None:
                finding("missing_issued_at", event)
            if start is None:
                finding("missing_start", event)
                continue
            if issued is not None and start <= issued:
                finding("started_by_issuance", event)
            if start < boundary:
                finding("before_selection_0601", event)
    report["status"] = (
        "VIOLATION" if report["started_by_issuance"] or report["before_selection_0601"]
        else "INCOMPLETE" if report["missing_start"] or report["missing_issued_at"]
        else "VERIFIED"
    )
    return report, {k: sorted(ids) for k, ids in private.items()}


def emit_offer_start_check(snapshot, ledger, *, private_report=None):
    report, private = audit_confirmed_offer(snapshot, ledger)
    if private_report is not None:
        fd = os.open(private_report, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"betting_day": report["betting_day"], "affected_event_ids": private}, handle)
    print(json.dumps({"offer_start_check": report}, sort_keys=True), flush=True)
    if report["status"] == "VIOLATION":
        from morning_recovery import alert
        alert("offer_start_check", "issued pick at or after start, or scheduled before 06:01")
        raise RuntimeError("Offer start check found an issuance violation")
    if report["status"] != "VERIFIED":
        # Flag OFF keeps main behaviour: report, alert, continue confirmation.
        # Only C-011 early publication makes incomplete evidence fail closed.
        from morning_clock import early_publication_enabled
        from morning_recovery import alert
        alert("offer_start_check", "incomplete issuance evidence (missing start or issued_at)")
        if early_publication_enabled():
            raise RuntimeError("Offer start check lacks complete issuance evidence")
    return report


def guard_telegram_starts(rows, *, betting_day, now):
    """Check exact reserved selections again immediately before a Telegram POST."""
    boundary = _selection_boundary(betting_day)
    if not isinstance(rows, list) or not rows or now.utcoffset() is None:
        raise RuntimeError("Missing Telegram offer start evidence")
    for row in rows:
        scheduled = _stamp(row.get("scheduled_at")) if isinstance(row, dict) else None
        if (scheduled is None or scheduled <= now or scheduled < boundary
                or scheduled.astimezone(ZONE).date() != boundary.date()):
            raise RuntimeError("Telegram offer blocked by start-time guard")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--private-report", type=Path,
                        help="Exclusive local output of affected event IDs; never publish this file.")
    args = parser.parse_args()
    # Read-only offline entrypoint for a previously checksum-verified pair.
    emit_offer_start_check(
        json.loads(args.snapshot.read_text()), json.loads(args.ledger.read_text()),
        private_report=args.private_report,
    )
