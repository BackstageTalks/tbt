"""Audit projected ITF match-tiebreak repairs on a local copy of a holdout."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path

import pyarrow.parquet as pq

from offline_archive_backfill import _score_from_archived_event
from tbt.models.point_rules import rules_for, score_audit
from tbt.schemas import MatchRecord


def audit(history, holdout):
    with holdout.open(encoding="utf-8", newline="") as source:
        ids = {row["match_id"] for row in csv.DictReader(source)}
    counts = Counter()
    proposals = []
    table = pq.read_table(history, filters=[("match_id", "in", list(ids))])
    for row in table.to_pylist():
        row["stats"] = json.loads(row.pop("stats_json") or "{}")
        row["provider_payload"] = json.loads(row.pop("provider_context_json") or "{}")
        match = MatchRecord(**row)
        rules = rules_for(match)
        if not rules or not rules.match_tiebreak or score_audit(match, 3, rules)[0] != "incomplete":
            continue
        changes, _, reason = _score_from_archived_event(match)
        counts[reason] += 1
        if changes:
            proposals.append({"match_id": match.match_id, "before": {k: match.stats.get(k) for k in changes},
                              "after": changes})
    return {"writes": False, "candidates": sum(counts.values()), "reasons": counts, "proposals": proposals}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("history", type=Path)
    parser.add_argument("holdout", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.history, args.holdout), indent=2))
