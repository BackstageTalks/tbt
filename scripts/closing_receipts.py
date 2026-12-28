"""Append-only private CLV evidence. No network calls to odds providers."""
from collections import defaultdict
import base64
import os
import re
import time
from datetime import datetime, timedelta, timezone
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
    if q.get("provider") == "pulse_sk":
        from pulse_sk_clv import contract, same_pulse_contract
        from issued_replay_evidence import frozen_snapshot
        proof = frozen_snapshot(r, x)
        return bool(proof and same_pulse_contract(contract(r, x, proof), q))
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


class UnconfirmedOffer(ValueError):
    """Coherent release awaiting publication confirmation."""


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
            raise UnconfirmedOffer("Unconfirmed offer")
        return [r for key, rows in docs[FINAL_OFFER].items() if key.endswith("_picks") for r in rows]


ROOT = "data/odds-snapshot/v1"
UTC = timezone.utc


def plan(ledger, now, *, extended=False):
    """Overlap external ticks. Immutable paths deduplicate repeated work."""
    batches = defaultdict(dict)
    for r in ledger:
        start = stamp(r.get("scheduled_at"))
        if not start:
            continue
        start = start.astimezone(UTC)
        for x in r.get("market_publications") or []:
            issued = stamp(x.get("issued_at"))
            if x.get("publication_status") != "published" or not issued or issued >= start:
                continue
            key = hashlib.sha256(x["publication_key"].encode()).hexdigest()
            for lead in ((10, 2, 0, -120) if extended else (10, 2, 0)):
                target = start - timedelta(minutes=lead)
                # Reconcile the fallback after the source has finished writing.
                due = target if lead else start + timedelta(minutes=35)
                if now - timedelta(minutes=45) <= due <= now + timedelta(minutes=16):
                    batches[due, lead][key] = (r, x)
    return batches


def receipt(key, r, x, lead, quotes, now, *, actual_start_receipts=None):
    start = stamp(r["scheduled_at"])
    issued = stamp(x["issued_at"])
    opening = x.get("odds")
    cutoff = min(start, stamp(r.get("original_scheduled_at")) or start,
                 stamp(r.get("actual_start")) or start)
    target = start - timedelta(minutes=lead)
    candidates = defaultdict(set)
    if price(opening) and r.get("event_id") and x.get("selection_id"):
        for q in quotes:
            at = stamp(q.get("captured_at"))
            if q.get("provider") == "pulse_sk":
                from pulse_sk_clv import verified_actual
                from issued_replay_evidence import frozen_snapshot
                proof = frozen_snapshot(r, x)
                actual = verified_actual(r, x, proof, actual_start_receipts, now) if proof else None
                completed = stamp(q.get("completed_at"))
                if not actual or not at or not completed or not at <= completed < min(actual, cutoff) or completed > min(now, target):
                    continue
            if (at and issued < at < cutoff and at <= min(now, target)
                    and stamp(q.get("scheduled_at")) == start and same_contract(r, x, q)):
                candidates[at].add(q["odds"])
    at = max(candidates, default=None)
    close = next(iter(candidates[at])) if at and len(candidates[at]) == 1 else None
    quality = "no_issued_price" if not price(opening) else "missing"
    if at:
        quality = "ambiguous"
    if close:
        quality = "last_known"
        for minutes in (2, 10):
            lag = (start - at).total_seconds() - 60 * minutes
            if 0 <= lag < 60:
                quality = f"t_minus_{minutes}"
                break
    return dict(publication_hash=key, market=x["market"], section=x["section"],
                issued_at=issued.isoformat(), issued_odds=opening if price(opening) else None,
                scheduled_at=start.isoformat(), target_at=target.isoformat(), lead_minutes=lead,
                observed_at=now.isoformat(), received_at=at.isoformat() if close else None,
                closing_odds=close, closing_quality=quality,
                clock_basis="scheduled_start_observation", scheduled_proxy_clv_pct=100 * (opening / close - 1) if close else None, clv_pct=None)


def boards(first, last, cache):
    from issued_replay_aggregate import get, PREFIX, private_head
    sha = private_head()
    day = first.astimezone(UTC).date()
    index = defaultdict(list)
    while day <= last.astimezone(UTC).date():
        folder = ROOT + day.strftime("/%Y/%m/%d")
        files = get(f"{PREFIX}/contents/{folder}?ref={sha}", missing=True)
        for entry in files or []:
            name = entry["name"]
            if not re.fullmatch(r"(?:[01]\d|2[0-3])(?:00|30)(?:\.timed-\d{6})?\.json\.gz", name):
                continue
            slot = datetime.strptime(str(day) + name[:4], "%Y-%m-%d%H%M").replace(tzinfo=UTC)
            if slot > last or slot + timedelta(minutes=30) <= first:
                continue
            digest = entry["sha"]
            if digest not in cache:
                doc = get(f"{PREFIX}/contents/{folder}/{name}?ref={sha}")
                raw = base64.b64decode(doc["content"])
                if hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest() != digest:
                    raise ValueError("Board digest mismatch")
                board = json.loads(gzip.decompress(raw))
                if stamp(board["slot"]) != slot:
                    raise ValueError("Wrong board slot")
                cache[digest] = board["rows"]
            for q in cache[digest]:
                at = stamp(q.get("captured_at"))
                if at and slot <= at < slot + timedelta(minutes=30):
                    index[str(q.get("event_id"))].append(q)
        day += timedelta(days=1)
    return sha, index


def capture(due, lead, batch, cache):
    from odds_snapshot import DATA_REPOSITORY, remote_sha, put_new
    start = due + timedelta(minutes=lead) if lead else due - timedelta(minutes=35)
    target = start - timedelta(minutes=lead)
    fingerprint = hashlib.sha256("".join(sorted(batch)).encode()).hexdigest()[:20]
    path = f"{ROOT}/clv/{start:%Y/%m/%d/%H%M%S}-{lead}-{fingerprint}.json.gz"
    if remote_sha(DATA_REPOSITORY, path).returncode == 0:
        return
    first = min(stamp(x["issued_at"]) for r, x in batch.values())
    sha, index = boards(first, target, cache) if first < target else (None, {})
    now = datetime.now(UTC)
    rows = []
    for key, (r, x) in batch.items():
        ids = {str(r.get("event_id")), str(x.get("odds_provider_event_id"))}
        quotes = (q for eid in ids for q in index.get(eid, []))
        rows.append(receipt(key, r, x, lead, quotes, now))
    # The board can arrive after the initial clock read. Reconcile both
    # deadlines from actual receipt times without overwriting earlier evidence.
    if lead == 0:
        for record in rows:
            key = record["publication_hash"]
            r, x = batch[key]
            ids = {str(r.get("event_id")), str(x.get("odds_provider_event_id"))}
            quotes = [q for eid in ids for q in index.get(eid, [])]
            record["checkpoints"] = [receipt(key, r, x, minutes, quotes, now) for minutes in (10, 2)]
    raw = gzip.compress(json.dumps(dict(schema=3, board_commit=sha, rows=rows),
                                   allow_nan=False, separators=(",", ":")).encode(), mtime=0)
    if put_new(DATA_REPOSITORY, path, raw):
        print(json.dumps({"clv_rows": len(rows), "lead_minutes": lead,
                          "observed": sum(r["scheduled_proxy_clv_pct"] is not None for r in rows)}))


def capture_extended(due, batch, cache):
    """Additional final observation, separate schema/path; never rewrite v3."""
    from actual_start_archive import verify_private_destination
    from closing_archives import Archives
    from closing_observations import Evidence
    from odds_snapshot import DATA_REPOSITORY, remote_sha, put_new
    if os.getenv("BLINQ_CLOSING_ARCHIVE_V2_ENABLED") != "true":
        return
    start = due - timedelta(hours=2)
    fingerprint = hashlib.sha256("".join(sorted(batch)).encode()).hexdigest()[:20]
    path = f"{ROOT}/clv/extended/v1/{start:%Y/%m/%d/%H%M%S}-final120-{fingerprint}.json.gz"
    if not verify_private_destination():
        raise ValueError("Private destination unavailable")
    if remote_sha(DATA_REPOSITORY, path).returncode == 0:
        return
    first = min(stamp(x["issued_at"]) for r, x in batch.values())
    if not first < start or start-first > timedelta(days=7):
        raise ValueError("Extended source scope unavailable")
    now = datetime.now(UTC)
    source = Archives(cache)
    series = Evidence(source, first, start, now, {start})
    rows = [series.quote(key, r, x, now, -120) for key, (r, x) in sorted(batch.items())]
    raw = gzip.compress(json.dumps(dict(schema=4, board_commit=source.sha, rows=rows),
                                   allow_nan=False, separators=(",", ":"), sort_keys=True).encode(), mtime=0)
    if not verify_private_destination():
        raise ValueError("Private destination unavailable")
    if put_new(DATA_REPOSITORY, path, raw):
        print(json.dumps({"extended_clv_rows": len(rows),
                          "within_sixty": sum(r["closing_odds"] is not None for r in rows),
                          "strict_measured": sum(r["clv_pct"] is not None for r in rows),
                          "movement": sum(r["movement_pp"] is not None for r in rows)}))


def wait_for_offer():
    from issued_replay_aggregate import UnresolvedTransaction
    for attempt in range(5):
        try:
            return confirmed_offer()
        except (UnconfirmedOffer, UnresolvedTransaction) as exc:
            # A swap lasts minutes. One that never ends must stay a red run.
            if attempt == 4 and isinstance(exc, UnresolvedTransaction):
                raise
            if attempt < 4:
                time.sleep(60)
    reason = "Skipped closing capture: offer still unconfirmed after 5 checks."
    print(reason)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            print(reason, file=summary)
    return None


def main():
    if os.getenv("GITHUB_REF") != "refs/heads/main" or os.getenv("GITHUB_REPOSITORY") != "BackstageTalks/tbt":
        raise RuntimeError("Main branch only")
    offer = wait_for_offer()
    if offer is None:
        return
    extended = os.getenv("BLINQ_CLOSING_ARCHIVE_V2_ENABLED") == "true"
    batches = plan(offer, datetime.now(UTC), extended=extended)
    cache = {}
    failed = 0
    for (due, lead), batch in sorted(batches.items()):
        time.sleep(max(0, (due - datetime.now(UTC)).total_seconds()))
        try:
            if lead == -120:
                capture_extended(due, batch, cache)
            else:
                capture(due, lead, batch, cache)
        except Exception as exc:
            print("Closing receipt failed:", type(exc).__name__)
            failed += 1
    if failed:
        raise RuntimeError("Incomplete closing capture; next clock tick retries")


if __name__ == "__main__":
    main()

