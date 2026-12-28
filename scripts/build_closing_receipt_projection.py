"""Offline-only private projection builder, depends on A2 #2756.

No CLI or storage writer. Caller provides pinned archive/identity sources,
strict mature actual-start chain and exact canonical ledger records. The
returned bytes may be retained privately only on a separately approved path.
"""
from datetime import datetime
import hashlib
import json

from _bootstrap import ROOT  # noqa:F401
from tbt.services.closing_receipt_projection import binding, metrics, MAX_BYTES, MAX_RECORDS


def build(ledger, evidence, *, now):
    # Lazy import: #2756 remains HOLD; no source access or runtime dependency
    # when the existing authorization path has its switch off.
    from closing_observations import Evidence
    from issued_replay_evidence import frozen_snapshot
    from pulse_sk_clv import ArchiveEvidence, IssuedIdentityEvidence, verified_actual
    if (not isinstance(now,datetime) or now.tzinfo is None or
            not isinstance(evidence,Evidence) or
            not isinstance(evidence.historical_actual,ArchiveEvidence) or
            not isinstance(evidence.issued_identity,IssuedIdentityEvidence)):
        raise ValueError("Independent strict closing evidence required")
    from collections import Counter
    if not isinstance(ledger,list):raise ValueError("Invalid private ledger")
    owners=Counter(pub["publication_key"] for row in ledger if isinstance(row,dict)
                   and isinstance(row.get("market_publications"),list)
                   for pub in row["market_publications"] if isinstance(pub,dict)
                   and isinstance(pub.get("publication_key"),str) and pub["publication_key"])
    records={}
    for row in ledger:
        if not isinstance(row,dict) or not isinstance(row.get("market_publications"),list):continue
        for pub in row.get("market_publications") or []:
            key=binding(row,pub)
            if not key: continue
            if owners[pub["publication_key"]]!=1:continue
            proof=frozen_snapshot(row,pub)
            actual=verified_actual(row,pub,proof,evidence.historical_actual,now,evidence.issued_identity) if proof else None
            if not actual:continue
            receipt=evidence.quote(hashlib.sha256(pub["publication_key"].encode()).hexdigest(),row,pub,now,-120)
            if receipt.get("actual_started_at")!=actual.isoformat():continue
            public=metrics(row,pub,receipt,now)
            if public:
                records[key]={"binding":key,"actual_started_at":actual.isoformat(),
                              "observed_at":receipt["observed_at"],"metrics":public}
    if len(records)>MAX_RECORDS:raise ValueError("Projection exceeds bounded scope")
    raw=json.dumps({"schema":1,"records":[records[key] for key in sorted(records)]},
                   sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    if len(raw)>MAX_BYTES:raise ValueError("Projection exceeds bounded size")
    return raw
