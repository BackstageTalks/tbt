"""Measure forecast coverage and the neutral fallback on a frozen candidate holdout."""
import argparse
from collections import defaultdict,Counter
import csv
from datetime import datetime
import json
import math
from pathlib import Path
from types import SimpleNamespace
import pyarrow.parquet as pq
from forecast_shadow import location
from tbt.models.forecast_features import forecast_features


def metrics(rows):
    if not rows:return {"n":0}
    return dict(n=len(rows),accuracy=sum((p>=.5)==bool(y) for p,y in rows)/len(rows),
                logloss=-sum(math.log(max(1e-15,p if y else 1-p)) for p,y in rows)/len(rows),
                brier=sum((p-y)**2 for p,y in rows)/len(rows))


def evaluate(holdout,history,masters,forecasts):
    with holdout.open(encoding="utf8") as f: issued={r["match_id"]:r for r in csv.DictReader(f)}
    ts={r["tournament_key"]:r for r in json.loads((masters/"tournament_master.json").read_bytes())["tournaments"]}
    vs={r["venue_key"]:r for r in json.loads((masters/"venue_master.json").read_bytes())["venues"]}
    matched=set()
    groups=defaultdict(list)
    eligible=Counter()
    with_forecast=Counter()
    for row in pq.read_table(history,filters=[("match_id","in",list(issued))]).to_pylist():
        mid=row["match_id"]
        if mid in matched:raise ValueError("Ambiguous canonical match")
        matched.add(mid)
        m=SimpleNamespace(**row)
        status,_=location(m,ts,vs)
        eligible[status]+=1
        record=forecasts.get(mid,{})
        cutoff=record.get("decision_at")
        if status=="outdoor" and cutoff and forecast_features(record,m.scheduled_at,datetime.fromisoformat(cutoff)):
            with_forecast[status]+=1
        labels=("all",status,"level/"+row["tournament_level"],"surface/"+row["surface"])
        for label in labels:
            groups[label].append((float(issued[mid]["p"]),int(issued[mid]["target"])))
    if matched!=set(issued):raise ValueError("Incomplete holdout")
    baseline={k:metrics(v) for k,v in groups.items()}
    return {"venue_status":eligible,"verified_forecasts":sum(with_forecast.values()),
            "candidate":baseline,"neutral_fallback":baseline if not with_forecast else None}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("holdout","history","masters"):p.add_argument(arg,type=Path)
    p.add_argument("--forecasts",type=Path)
    args=p.parse_args()
    print(json.dumps(evaluate(args.holdout,args.history,args.masters,
                              json.loads(args.forecasts.read_bytes()) if args.forecasts else {}),indent=2))
