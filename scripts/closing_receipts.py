"""Append-only private CLV evidence. No network calls to odds providers."""
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
import gzip
import hashlib
import json
import math
import tempfile


def stamp(value):
    try:
        dt = datetime.fromisoformat(str(value))
        return dt if dt.tzinfo else None
    except ValueError:
        return None


def price(value):
    return type(value) in (float, int) and math.isfinite(value) and 1 < value < 1000


def same_contract(r, x, q):
    if not price(q.get("odds")) or x.get("odds_price_basis") == "classical_median":
        return False
    if q.get("provider") == "rapidapi":
        return (x["market"] == "match_winner" and q.get("market") == "h2h"
                and x.get("provider_id") == q.get("provider_id") == 1
                and x.get("odds_source") in (None, "primary", "rapidapi", "tennisapi_provider_1")
                and not x.get("odds_bookmaker")
                and str(r["event_id"]) == str(q.get("event_id"))
                and str(q.get("home_id")) == str(r["player1"]["id"])
                and str(q.get("away_id")) == str(r["player2"]["id"])
                and str(x["selection_id"]) in (str(q["home_id"]), str(q["away_id"]))
                and str(q.get("selection_id")) == str(x["selection_id"]))
    if not (x.get("odds_source") == q.get("provider") == "propline"
            and x.get("odds_bookmaker") and x["odds_bookmaker"] == q.get("bookmaker")
            and x.get("odds_provider_event_id")
            and str(x["odds_provider_event_id"]) == str(q.get("event_id"))
            and {r["player1"]["name"], r["player2"]["name"]} == {q.get("home"), q.get("away")}):
        return False
    player = next((r[k]["name"] for k in ("player1", "player2")
                   if str(r[k]["id"]) == str(x.get("selection_id"))), None)
    if x["market"] == "match_winner":
        return bool(player and q.get("market") == "h2h" and q.get("selection") == player)
    if x.get("market_line") is None or x["market_line"] != q.get("line"):
        return False
    side = str(q.get("selection")).lower()
    if side not in ("over", "under"):
        return False
    if x["market"] == "sets":
        return q.get("market") == "total_sets" and str(x["selection_id"]).startswith("sets:" + side + ":")
    return (x["market"] == "aces" and x.get("price_contract") == "player_total_ou"
            and q.get("market") == "player_aces" and player and q.get("subject") == player
            and x.get("ou_side") == side)


def receipts(ledger, report):
    slot = stamp(report["slot"])
    if not slot:
        raise ValueError("Invalid snapshot slot")
    index = defaultdict(list)
    for quote in report["rows"]:
        index[str(quote.get("event_id"))].append(quote)
    rows = []
    seen = set()
    for r in ledger:
        start = stamp(r.get("scheduled_at"))
        if not start or not slot - timedelta(days=1) < start <= slot + timedelta(days=2):
            continue
        for x in r.get("market_publications") or []:
            issued = stamp(x.get("issued_at"))
            if x.get("publication_status") != "published" or not issued or issued >= start:
                continue
            if issued >= slot + timedelta(minutes=30):
                continue
            if x["publication_key"] in seen:
                raise ValueError("Duplicate publication")
            seen.add(x["publication_key"])
            opening = x.get("odds")
            last = {}
            latest = {}
            original = stamp(r.get("original_scheduled_at")) or start
            if price(opening) and r.get("event_id") and x.get("selection_id"):
                for eid in {str(r["event_id"]), str(x.get("odds_provider_event_id"))}:
                    for q in index.get(eid, []):
                        at = stamp(q.get("captured_at"))
                        if (at and issued < at < min(original, start) and slot <= at < slot + timedelta(minutes=30)
                                and stamp(q.get("scheduled_at")) == start
                                and same_contract(r, x, q)):
                            latest.setdefault(at, set()).add(q["odds"])
                            if 300 <= (start - at).total_seconds() <= 600:
                                last.setdefault(at, set()).add(q["odds"])
            seen_at = max(latest, default=None)
            observed = next(iter(latest[seen_at])) if seen_at and len(latest[seen_at]) == 1 else None
            at = max(last, default=None)
            close = next(iter(last[at])) if at and len(last[at]) == 1 else None
            rows.append(dict(publication_hash=hashlib.sha256(x["publication_key"].encode()).hexdigest(),
                             issued_at=issued.isoformat(), scheduled_at=start.isoformat(),
                             market=x["market"], section=x["section"], issued_odds=opening if price(opening) else None,
                             last_observed_odds=observed, last_observed_at=seen_at.isoformat() if observed else None,
                             closing_odds=close, received_at=at.isoformat() if close else None,
                             clv_pct=100 * (opening / close - 1) if close else None,
                             status="observed" if close else "ambiguous" if at else
                             "no_issued_price" if not price(opening) else "no_matching_quote"))
    return rows


def confirmed_offer():
    from issued_replay_aggregate import assets, command, digest, FINAL_OFFER, MANIFEST, REPO, TAG
    before = assets()
    with tempfile.TemporaryDirectory() as tmp:
        docs = {}
        for name in (MANIFEST, FINAL_OFFER):
            command(["release", "download", TAG, "--repo", REPO, "--pattern", name, "--dir", tmp])
            path = Path(tmp) / name
            _, size, sha = before[name]
            if path.stat().st_size != size or digest(path) != sha:
                raise ValueError("Private offer digest mismatch")
            docs[name] = json.loads(path.read_bytes())
        meta = docs[MANIFEST]["files"][FINAL_OFFER]
        if assets() != before or meta["sha256"] != sha or meta["bytes"] != size:
            raise ValueError("Offer generation mismatch")
        if docs[FINAL_OFFER].get("confirmed_only") is not True:
            raise ValueError("Unconfirmed offer")
        return [r for key, rows in docs[FINAL_OFFER].items() if key.endswith("_picks") for r in rows]


def append(report, root):
    from odds_snapshot import DATA_REPOSITORY, locked_put
    ledger = confirmed_offer()
    rows = receipts(ledger, report)
    payload = dict(schema=1, slot=report["slot"], source=root + ".json.gz", rows=rows)
    raw = gzip.compress(json.dumps(payload, allow_nan=False, separators=(",", ":")).encode(), mtime=0)
    if not locked_put(DATA_REPOSITORY, root.replace("/v1/", "/v1/clv/") + ".json.gz", raw):
        raise RuntimeError("CLV receipt already exists")
    print(json.dumps({"clv_rows": len(rows), "observed": sum(r["clv_pct"] is not None for r in rows)}))
