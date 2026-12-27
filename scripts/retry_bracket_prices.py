"""Price unpriced, persisted bracket picks: stored Slovak odds first, then the current PropLine tennis board."""
from collections import Counter
from datetime import datetime, timezone
import json
import os

from tbt.services import bracket as b
from tbt.services.match_winner_quote import representative_h2h
from tbt.services.propline_live import PropLineClient, _events, _match_board_with_diagnostics, supplemental_keys


def upcoming(snapshot, now):
    rows = {}
    for entry in snapshot.get("tournaments", []):
        edition = entry["id"]
        for match in b.draw_matches(b.display_draws(entry)):
            eid, pair = match.get("event_id"), b._pair(match)
            if not eid or not pair or match.get("winner_id"):
                continue
            key = b._record_key(eid, pair)
            record = entry.get("predictions", {}).get(key, {})
            scheduled = b._instant(record.get("scheduled_at"))
            receipt = b._persistence_instant(record)
            if (not scheduled or scheduled <= now or not receipt or receipt >= scheduled
                    or b._effective_outcome(record, key, edition) != "pending"):
                continue
            p1, p2 = match["players"]
            rows[eid] = ({"event_id": eid, "scheduled_at": scheduled.isoformat(),
                          "player1": p1, "player2": p2}, record)
    return rows


def add_slovak(rows, offer, now):
    """Both sides from one Slovak bookmaker, the best one for the predicted player. No provider call."""
    from pulse_sk_offer import BOOKS, SOURCE, match_events
    added = 0
    for eid, linked in match_events(offer, [row for row, _ in rows]).items():
        row, record = next((row, record) for row, record in rows if str(row["event_id"]) == eid)
        ids = [str(row[side]["id"]) for side in ("player1", "player2")]
        found = []
        for event, order in linked:
            event_start = b._instant(event.get("scheduled_at"))
            row_start = b._instant(row.get("scheduled_at"))
            seen = b._instant(event.get("captured_at"))
            updated = b._instant(event.get("source_updated_at"))
            if (not event.get("winner") or not event_start or not row_start or not seen or not updated
                    or not updated <= seen <= now < min(event_start, row_start)):
                continue
            prices = {ids[order[int(slot)]]: odds for slot, odds in event["winner"].items()}
            quote = {"captured_at": now.isoformat(), "prices": prices, "odds_source": SOURCE,
                     "odds_bookmaker": BOOKS[event["book"]], "odds_price_basis": "single_classical_book",
                     "odds_price_at": updated.isoformat(), "odds_price_latest_at": updated.isoformat()}
            # Same gate as the reader, before assigning, counting or saving.
            if b._source_window(quote, now) and prices.get(record["predicted_winner_id"]):
                found.append(quote)
        if found:
            record["prematch_quote"] = max(found, key=lambda quote: quote["prices"][record["predicted_winner_id"]])
            added += 1
    return added


def stored_offer(now):
    """The last private Slovak collection; without it the PropLine retry still runs."""
    try:
        from pulse_sk_offer import load_offer
        from tennis_state import State
        return load_offer(State("pulse-sk"), now)
    except Exception as error:
        print(json.dumps({"slovak_offer": type(error).__name__}))
        return []


def retry(snapshot, client, clock, offer=()):
    rows = upcoming(snapshot, clock())
    # A stored quote is never overwritten; only tips without any quote are retried.
    missing = [row for row, record in rows.values()
               if not b.prediction_price(record) and not record.get("prematch_quote")]
    priced = sum(bool(b.prediction_price(record)) for _, record in rows.values())
    report = Counter(upcoming_tips=len(rows), previously_priced=priced,
                     retained_unverified=len(rows) - priced - len(missing), added=0)
    if missing and offer:
        report["added_slovak"] = report["added"] = add_slovak(
            [rows[row["event_id"]] for row in missing], offer, clock())
        missing = [row for row in missing if not rows[row["event_id"]][1].get("prematch_quote")]
    if not missing:
        return report
    board = _events(client.get("/sports/tennis/odds", {"markets": "h2h"}))
    now = clock()
    matched, _ = _match_board_with_diagnostics(missing, board, now)
    report["board_events"] = len(board)
    report["matched"] = len(matched)
    for row, event in matched:
        eid = row["event_id"]
        record = rows[eid][1]
        scheduled = b._instant(row["scheduled_at"])
        start = b._instant(event.get("commence_time"))
        if not start or now >= min(start, scheduled) or event.get("completed") or event.get("in_play"):
            continue
        quote, reason = representative_h2h(event, row, captured_at=now, provider_event_id=event["id"])
        if not quote:
            report[reason] += 1
            continue
        meta = quote["provenance"]
        # Same gate as the reader, before assigning, counting or saving.
        if not b._source_window(meta, min(now, start, scheduled)):
            report["no_verified_source_time"] += 1
            continue
        prices = {row[side]["id"]: meta["odds_market_median"][side] for side in ("player1", "player2")}
        record["prematch_quote"] = {"captured_at": now.isoformat(), "prices": prices, **meta}
        report["added"] += 1
    return report


def main():
    clock = lambda: datetime.now(timezone.utc)
    snapshot, revision = b.load_bracket_snapshot(with_revision=True)
    # PROPL serves the predictions, so it is only the last resort here.
    keys = [key for _, key in supplemental_keys(os.environ)] + [os.environ.get("PROPL", "").strip()]
    keys = [key for key in keys if key]
    if not keys:
        raise SystemExit("No PropLine key")
    client = PropLineClient(keys[0], max_calls=len(keys), min_remaining=250, fallback_keys=keys[1:])
    report = retry(snapshot, client, clock, stored_offer(clock()))
    if report["added"]:
        b.save_bracket_snapshot(snapshot, revision=revision)
    rows = upcoming(b.load_bracket_snapshot(), clock())
    print(json.dumps({**report, "calls": client.calls, "verified_upcoming": len(rows),
                      "verified_both": sum(bool(b.prediction_price(r)) for _, r in rows.values()),
                      "next": [{"start": row["scheduled_at"], "event": row["event_id"],
                                "odds": b.prediction_price(r)} for row, r in
                               sorted(rows.values(), key=lambda item: item[0]["scheduled_at"])[:8]]}))


if __name__ == "__main__":
    main()
