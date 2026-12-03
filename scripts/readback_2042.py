from collections import Counter
from datetime import datetime, timezone
from tbt.services import bracket as b

now = datetime.now(timezone.utc)
snap = b.load_bracket_snapshot()
print("READBACK", now.isoformat(), snap.get("date"))
future = []
for edition, archive in snap.get("prediction_history", {}).items():
    records = archive["predictions"]
    if "soma bay" in archive.get("name", "").lower():
        summary = b.prediction_summary({"id": edition}, [], records=records)
        priced = [r for k,r in records.items() if b._effective_outcome(r,k,edition) in ("correct","incorrect") and (r.get("odds") or r.get("historical_odds"))]
        gains = sum((r.get("odds") or r["historical_odds"])-1 if r["outcome"]=="correct" else -1 for r in priced)
        print("SOMA",edition,archive["name"], summary["evaluated"],summary["yield_sample"],summary["yield_units"],"backfilled_total",sum(bool(r.get("historical_odds")) for r in records.values()),"backfilled_settled",sum(bool(r.get("historical_odds")) for r in priced),"independent_net",round(gains,4))
for entry in snap["tournaments"]:
    records=b._entry_records(entry,snap.get("prediction_history"))
    for m in b.draw_matches(b.display_draws(entry)):
        eid=m.get("event_id")
        if not eid or m.get("winner_id"): continue
        pair=b._pair(m)
        if not pair:continue
        k=b._record_key(eid,pair)
        r=records.get(k,{})
        obs=entry.get("observed_matches",{}).get(eid)
        dt=b._instant(m.get("scheduled_at") or (obs[3].get("scheduled_at") if obs else None) or r.get("scheduled_at"))
        if not dt or dt<=now:continue
        receipt=b._persistence_instant(r)
        tip=bool(receipt and receipt<dt and b._valid_prediction(r,k,entry["id"]))
        price=r.get("odds") or r.get("historical_odds")
        future.append((dt.isoformat(),eid,entry["name"]," / ".join(p["name"] for p in m["players"]),tip,price,receipt.isoformat() if receipt else None))
future=sorted({v[1]:v for v in future}.values())
print("UPCOMING",len(future),"verified",sum(v[4] for v in future),"both",sum(bool(v[4] and v[5]) for v in future))
for v in future[:10]:print("NEXT",*v)

for entry in snap["tournaments"]:
    edition = entry["id"]
    records = b._entry_records(entry,snap.get("prediction_history"))
    summary=b.prediction_summary(entry,[],records=records)
    if summary["yield_sample"]:
        profits=[]
        for k,r in records.items():
            outcome=b._effective_outcome(r,k,edition)
            price=r.get("odds") or r.get("historical_odds")
            if outcome in ("correct","incorrect") and price and price>1:
                profits.append(price-1 if outcome=="correct" else -1)
        assert len(profits)==summary["yield_sample"] and round(sum(profits),4)==summary["yield_units"]
        print("YIELD",entry["name"],len(profits),summary["yield_units"],round(100*sum(profits)/len(profits),2))
