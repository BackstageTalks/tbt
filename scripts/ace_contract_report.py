"""Private, read-only ace grading. Require an exact frozen contract for Slovak ROI."""
from collections import Counter, defaultdict
from pathlib import Path
import json
import math
import sys
import hashlib

from issued_replay_evidence import frozen_snapshot, stamp, TZ
from tbt.services.ace_ou_evidence import exact_ace_contract


def price(pub, snapshot, issued):
    proof = snapshot.get("ace_ou_probability_evidence") or {}
    quote = proof.get("quote") or {}
    source = quote.get("source")
    captured = stamp(quote.get("captured_at"))
    generated = stamp(snapshot.get("feed_generated_at"))
    odds = quote.get("decimal_odds")
    contract = exact_ace_contract(pub)
    projection = snapshot.get("projection") or {}
    if (not snapshot.get("selection_id") or not snapshot.get("event_id")
            or str(snapshot.get("selection_id")) != str(pub.get("selection_id"))
            or source not in ("pulse_sk", "fortuna_sk") or source != pub.get("odds_source")
            or pub.get("provider_id") != {"pulse_sk": 5, "fortuna_sk": 4}[source]
            or not pub.get("odds_bookmaker") or not pub.get("odds_provider_event_id")
            or pub.get("odds_contract_version") != "ace_df_real_api_v1"
            or pub.get("price_status") != "priced_projection"
            or not captured or not generated or not captured <= generated <= issued
            or captured != stamp(pub.get("captured_at")) or captured != stamp(snapshot.get("market_captured_at"))
            or type(odds) not in (int, float) or not 1.5 <= odds <= 100 or odds == 2
            or odds != pub.get("odds") or odds != snapshot.get("odds")
            or not contract or contract[1] not in ("over", "under") or contract[2] is None
            or contract[1:] != (proof.get("side"), proof.get("line"))
            or contract[1:] != (projection.get("ou_side"), projection.get("market_line"))
            or str(proof.get("event_id")) != str(snapshot.get("event_id"))
            or str(proof.get("selection_id")) != str(snapshot.get("selection_id"))
            or stamp(proof.get("scheduled_at")) != stamp(snapshot.get("scheduled_at"))):
        return None
    return odds


def grade(pub):
    result = pub.get("result") or {}
    if result.get("status") == "void":
        return "void"
    n = result.get("actual_count")
    other = result.get("opponent_actual_count") if pub["market"] == "most_aces" else pub.get("market_line")
    if type(n) not in (int,float) or not float(n).is_integer() or n < 0 or type(other) not in (int,float) or not math.isfinite(other) or other < 0:
        return "unknown"
    if pub["market"] == "most_aces" and not float(other).is_integer():
        return "unknown"
    if n == other:
        return "push"
    if pub["market"] == "aces" and pub.get("ou_side") not in ("over", "under"):
        return "unknown"
    won = n > other if pub["market"] == "most_aces" or pub["ou_side"] == "over" else n < other
    return int(won) if result.get("correct") is won else "conflict"


def report(rows):
    counts, bands = Counter(), defaultdict(list)
    keys = Counter(pub.get("publication_key") for row in rows for pub in row.get("market_publications") or [])
    returns = []
    for row in rows:
        for pub in row.get("market_publications") or []:
            market = pub.get("market")
            if market not in ("aces", "most_aces") or pub.get("publication_status") != "published":
                continue
            at = stamp(pub.get("issued_at"))
            if not at or not 330 <= at.astimezone(TZ).hour*60 + at.astimezone(TZ).minute < 720:
                continue
            snap = frozen_snapshot(row, pub)
            start = stamp((snap or {}).get("scheduled_at"))
            if not start or at >= start or not pub.get("publication_key") or keys[pub["publication_key"]] != 1:
                counts["incomplete_or_duplicate"] += 1
                continue
            y = grade(pub)
            if isinstance(y, str):
                counts[market + "/" + y] += 1
                continue
            p = ((snap.get("ace_ou_probability_evidence") or {}).get("probabilities") or {}).get("win")
            if market == "most_aces":
                p = (snap.get("projection") or {}).get("projection_confidence")
            odds = price(pub, snap, at)
            if odds is not None:
                returns.append((y, odds*y - 1))
            else:
                counts[market + "/no_verified_sk_contract"] += 1
            if type(p) not in (int,float) or not 0 <= p <= 1:
                counts["missing_probability"] += 1
                continue
            band = next(b for b in (80,70,65,60,0) if p >= b/100)
            bands[f"{market}/{band}"].append((p,y))
    return {"counts": counts, "sk_settled": len(returns),
            "sk_hit": sum(y for y,_ in returns)/len(returns) if returns else None,
            "sk_roi": sum(unit for _,unit in returns)/len(returns) if returns else None,
            "bands": {key: dict(n=len(v), prediction=sum(p for p,y in v)/len(v), hit=sum(y for p,y in v)/len(v))
                      for key,v in bands.items()}}


if __name__ == "__main__":
    root = Path(sys.argv[1])
    raw = (root / "ledger.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != json.loads((root / "_tbt_bundle_manifest.json").read_bytes())["files"]["ledger.json"]["sha256"]:
        raise ValueError("unverified ledger")
    print(json.dumps(report(json.loads(raw)), sort_keys=True))
