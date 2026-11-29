"""Replay frozen private PropLine selections against local ledger and result copies."""
import argparse
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import pyarrow.parquet as pq
from propline_aces_shadow import _settle_research
from tbt.schemas import MatchRecord


def replay(shadow, ledger, history):
    rows = defaultdict(list)
    for row in ledger:
        rows[row.get("id")].append(row)
    captures = deepcopy(shadow["captures"])
    pair_ids = set()
    for capture in captures:
        for q in capture["quotes"]:
            if q["status"] != "shadow_pick":
                continue
            pair_ids.add(q["player_id"])
            if len(rows[q["match_id"]]) == 1:
                row = rows[q["match_id"]][0]
                pair = [str((row.get(k) or {}).get("id") or "") for k in ("player1","player2")]
                if q["player_id"] in pair and all(pair):
                    q.setdefault("tennis_event_id",str(row.get("event_id") or ""))
                    q.setdefault("fixture_player_ids",pair)
    matches = []
    for x in pq.read_table(history,filters=[[("player1_id","in",list(pair_ids))],[("player2_id","in",list(pair_ids))]]).to_pylist():
        x["stats"]=json.loads(x.pop("stats_json") or "{}")
        x["provider_payload"]=json.loads(x.pop("provider_context_json") or "{}")
        matches.append(MatchRecord(**x))
    return _settle_research(captures,shadow["settlements"],matches,now=datetime.now(timezone.utc))


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("shadow","ledger","history"): p.add_argument(name,type=Path)
    args=p.parse_args()
    print(json.dumps(replay(json.loads(args.shadow.read_bytes()),json.loads(args.ledger.read_bytes()),args.history),indent=2))
