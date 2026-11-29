"""Read a JSONL export of pre-run match records and their archived event responses."""
import argparse
from collections import Counter
import json
from datetime import datetime
from pathlib import Path

from tbt.errors import ProviderError
from tbt.schemas import MatchRecord
from tbt.services.statistics_gapfill import event_id, identity_quarantined, recent_score_identity_conflict
from tbt.services.statistics_enrichment import _parse_verified_statistics, _same_canonical_stat, conflict_family


def replay(row):
    record = row["match"]
    match = MatchRecord(**{**record, "scheduled_at": datetime.fromisoformat(record["scheduled_at"])})
    event = row["detail"].get("event", row["detail"])
    eid = event_id(match)
    home = str((event.get("homeTeam") or {}).get("id") or "")
    away = str((event.get("awayTeam") or {}).get("id") or "")
    if (not match.is_completed or identity_quarantined(match) or recent_score_identity_conflict(match)
            or not eid or eid != str(event.get("id")) or not home or not away or home == away
            or {home, away} != {match.player1_id, match.player2_id}
            or event.get("status", {}).get("type") != "finished"):
        return {}, "identity_or_status"
    payload = row["statistics"]
    claimed = payload.get("eventId", payload.get("event_id"))
    if claimed is not None and str(claimed) != eid:
        return {}, "identity_or_status"
    try:
        values, conflicts = _parse_verified_statistics(payload, home == match.player1_id)
    except ProviderError:
        return {}, "rejected_statistics_envelope"
    existing = match.stats or {}
    conflicts.update(k for k, v in values.items() if existing.get(k) is not None
                     and not _same_canonical_stat(k, existing[k], v))
    blocked = set().union(*(conflict_family(k) for k in conflicts))
    return {k: v for k, v in values.items() if existing.get(k) is None and k not in blocked}, "verified"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jsonl", type=Path)
    args = parser.parse_args()
    counts, status, seen = Counter(), Counter(), set()
    examples = []
    with args.jsonl.open(encoding="utf-8") as source:
        for line in source:
            row = json.loads(line)
            mid = row["match"]["match_id"]
            if mid in seen:
                raise ValueError("Ambiguous duplicate match in replay export")
            seen.add(mid)
            added, reason = replay(row)
            counts.update(added.keys())
            status[reason] += 1
            if added and len(examples) < 3:
                examples.append({"match_id": mid, "null_to_value": added})
    print(json.dumps({"matches":len(seen), "status":status, "added_fields":sum(counts.values()),
                      "by_field":counts, "examples":examples}, indent=2))


if __name__ == "__main__":
    main()
