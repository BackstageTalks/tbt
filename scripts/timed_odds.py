"""Move existing provider-1 detail capacity to confirmed match winner deadlines."""
from datetime import datetime, timedelta, timezone
from itertools import groupby
import gzip
import json
import time

from closing_receipts import stamp, price


def targets(offer, identities, slot, now):
    from odds_snapshot import slot_open
    planned = set()
    for r in offer:
        eid = str(r.get("event_id") or "")
        ident = identities.get(eid)
        if not ident or stamp(r.get("scheduled_at")) != ident[1]:
            continue
        if tuple(str((r.get(k) or {}).get("id")) for k in ("player1", "player2")) != ident[2:4]:
            continue
        for x in r.get("market_publications") or []:
            issued = stamp(x.get("issued_at"))
            if not (x.get("publication_status") == "published" and issued and issued <= now
                    and x.get("market") == "match_winner" and price(x.get("odds"))
                    and x.get("provider_id") == 1 and not x.get("odds_bookmaker")
                    and x.get("odds_source") in (None, "primary", "rapidapi", "tennisapi_provider_1")
                    and x.get("odds_price_basis") != "classical_median"
                    and str(x.get("selection_id")) in ident[2:4]):
                continue
            for lead in (2, 10):
                target = ident[1] - timedelta(minutes=lead)
                # Allow time to receive a response strictly by the cutoff.
                due = target - timedelta(seconds=45)
                if now <= target and slot_open(slot, max(now, due)):
                    planned.add((due, ident))
    return sorted(planned)


def serve(slot, pending, client, root, repo, *, clock=lambda: datetime.now(timezone.utc), sleep=time.sleep):
    from odds_snapshot import MAX_RAPID_CALLS, available, native_id, rapid_rows, slot_open, put_new
    from odds_snapshot import require_archive_capacity
    used = recorded = 0
    for due, group in groupby(pending, key=lambda item: item[0]):
        sleep(max(0, (due - clock()).total_seconds()))
        # A timed group can run almost half an hour after the initial check.
        if client.request_count >= MAX_RAPID_CALLS:
            break
        require_archive_capacity()
        rows = []
        for _, ident in group:
            now = clock()
            if now > due + timedelta(seconds=45) or not slot_open(slot, now):
                continue
            if client.request_count >= MAX_RAPID_CALLS:
                break
            used += 1
            payload, at = client.event_odds_observed(ident[0], 1, force=True)
            if not (now <= at <= due + timedelta(seconds=45) and slot <= at < slot + timedelta(minutes=30)
                    and isinstance(payload, dict) and native_id(payload.get("eventId")) == ident[0]
                    and available(payload) and isinstance(payload.get("markets"), list)):
                continue
            for market in payload["markets"]:
                if isinstance(market, dict) and str(market.get("marketId")) == "1":
                    rows.extend(rapid_rows(market, ident, at, "timed_detail"))
        if rows:
            data = dict(schema=1, slot=slot.isoformat(), rows=rows)
            raw = gzip.compress(json.dumps(data, allow_nan=False).encode(), mtime=0)
            if put_new(repo, root + due.strftime(".timed-%H%M%S.json.gz"), raw):
                recorded += len(rows)
    print(json.dumps(dict(timed_planned=len(pending), timed_calls=used, timed_rows=recorded)))
