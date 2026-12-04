"""Read-only retrospective over the checksum-bound publication ledger."""
import argparse
from collections import Counter
from datetime import date
import hashlib
import json
from pathlib import Path

from offer_start_check import ZONE, _stamp

MARKETS = {("top_daily", "match_winner"), ("value", "match_winner"), ("ace", "aces")}


def audit(ledger, since, through):
    counts = Counter()
    findings = []
    for row in ledger:
        for pub in row.get("market_publications") or []:
            contract = pub.get("section"), pub.get("market")
            if contract not in MARKETS or pub.get("publication_status") != "published":
                continue
            issued = _stamp(pub.get("issued_at"))
            if issued is None:
                raise ValueError("Published contract without a reliable issuance timestamp")
            if not since <= issued.astimezone(ZONE).date() <= through:
                continue
            frozen = pub.get("issued_snapshot") or {}
            exact = all(str(frozen.get(k) or "") == str(v or "") and v
                        for k, v in (("event_id", row.get("event_id")), ("section", contract[0]),
                                     ("market", contract[1]), ("selection_id", pub.get("selection_id"))))
            start = _stamp(frozen.get("scheduled_at")) if exact else None
            status = "unknown" if start is None else "started_by_issuance" if start <= issued else "before_start"
            counts[contract[0], status] += 1
            if status != "before_start":
                findings.append(dict(status=status, event_id=row["event_id"], selection_id=pub["selection_id"],
                                     section=contract[0], issued_at=issued.astimezone(ZONE).isoformat(),
                                     start=start.isoformat() if start else None))
    return counts, sorted(findings, key=lambda x: (x["issued_at"], x["event_id"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--since", required=True, type=date.fromisoformat)
    parser.add_argument("--through", required=True, type=date.fromisoformat)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    raw = args.ledger.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != json.loads(args.manifest.read_bytes())["files"]["ledger.json"]["sha256"]:
        raise SystemExit("Ledger checksum mismatch")
    counts, findings = audit(json.loads(raw), args.since, args.through)
    report = {"sha256": digest, "since": str(args.since), "through": str(args.through),
              "counts": {s: {k: counts[s, k] for k in ("before_start", "started_by_issuance", "unknown")}
                         for s, _ in sorted(MARKETS)}, "findings": findings}
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report["counts"]))
