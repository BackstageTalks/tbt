"""Offline aggregate CLV for issued Pulse SK contracts. No provider or GitHub calls.

Input archives are the original schema-1 research boards plus independently
verified collection completion times, not filesystem mtimes. The start of a
collection is a lower bound, its completion an upper bound. Without both,
the quote is not usable. Output is aggregate only.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import json
from pathlib import Path
import random

from _bootstrap import ROOT  # noqa: F401
from tbt.services.actual_start_receipts import aware, compatible_row, verified_for_row
from tbt.services.actual_start_archive import ArchiveEvidence
from issued_identity_sidecar import IssuedIdentityEvidence
from closing_receipts import price, stamp
from issued_replay_evidence import frozen_snapshot

BOOKS = {"nike-sk": "Niké", "tipsport": "Tipsport", "fortuna-sk": "Fortuna SK"}
CATEGORIES = ("TOP", "VALUE", "LOCKS", "SETS", "GAMES")


def category(x):
    return {"top_daily": "TOP", "value": "VALUE", "locks": "LOCKS", "prime": "LOCKS",
            "sets": "SETS", "games": "GAMES"}.get(x.get("section"))


def archive_quotes(board, completed_at):
    """Only unique, full-time two-way contracts; historical IDs are book-local."""
    start, end = stamp(board.get("captured_at")), stamp(completed_at)
    if board.get("schema") != 1 or not start or not end or end < start:
        return
    if board.get("price") != ["market", "period", "outcome", "line", "name", "odds"]:
        return
    for section, market, outcomes in (("vitaz", "MATCH_RESULT", {"HOME", "AWAY"}),
                                      ("sety", "TOTAL_SETS", {"OVER", "UNDER"}),
                                      ("gemy", "TOTAL_GAMES", {"OVER", "UNDER"})):
        for event in board.get("sections", {}).get(section, []):
            book = BOOKS.get(event.get("book"))
            scheduled, updated = stamp(event.get("scheduled_at")), stamp(event.get("updated_at"))
            names = event.get("players")
            if (not book or not event.get("event_id") or not scheduled or end >= scheduled
                    or not updated or not timedelta(0) <= start - updated <= timedelta(hours=1)
                    or not isinstance(names, list) or len(names) != 2 or names[0] == names[1]
                    or not all(isinstance(n, str) and n.strip() for n in names)):
                continue
            pairs = defaultdict(list)
            for raw in event.get("prices", []):
                if not isinstance(raw, list) or len(raw) != 6:
                    continue
                m, period, side, line, _, odds = raw
                if m != market or period != "FULL_TIME":
                    continue
                if (market == "MATCH_RESULT" and line is not None
                        or market != "MATCH_RESULT" and (type(line) not in (int,float)
                            or not 0.5 <= line <= 60.5 or line % 1 != 0.5)):
                    continue
                pairs[line].append((side, odds))
            for line, items in pairs.items():
                if len(items) != 2 or {side for side, _ in items} != outcomes:
                    continue
                if not all(price(odds) for _, odds in items):
                    continue
                for side, odds in items:
                    yield dict(provider="pulse_sk", bookmaker=book, event_id=str(event["event_id"]),
                               home=names[0], away=names[1], market=market, line=line, selection=side,
                               odds=odds, captured_at=start, completed_at=end, scheduled_at=scheduled)


def contract(row, pub, proof):
    """The selected side and bookmaker must come from the frozen publication."""
    betting = proof.get("betting") or {}
    winner = proof.get("two_way_match_winner") or {}
    def field(key):
        values = [d[key] for d in (betting, winner, proof) if d.get(key) is not None]
        return values[0] if values and all(v == values[0] for v in values) and pub.get(key, values[0]) in (None,values[0]) else None
    if field("odds_source") != "pulse_sk" or field("odds_bookmaker") not in BOOKS.values():
        return None
    if any(d.get("odds_price_basis") == "classical_median" or
           d.get("odds_bookmaker_count", 1) != 1 for d in (betting,winner,proof,pub)):
        return None
    event = field("odds_provider_event_id")
    players = proof.get("players") or {}
    p1, p2 = (players.get(k) or {} for k in ("player1", "player2"))
    if not event or not all(p.get("name") and p.get("id") for p in (p1,p2)) or p1["name"] == p2["name"]:
        return None
    market = pub.get("market")
    if market == "match_winner":
        selected = [p["name"] for p in (p1,p2) if str(p["id"]) == str(pub.get("selection_id"))]
        if len(selected) != 1:
            return None
        side, line = selected[0], None
    elif market in ("sets", "games"):
        line = pub.get("market_line")
        selection = str(proof.get("selection_id") or "")
        if selection != str(pub.get("selection_id") or ""):
            return None
        parts = selection.split(":")
        if len(parts) != 3 or parts[0] != market or parts[1] not in ("over", "under"):
            return None
        if type(line) not in (int, float) or not 0.5 <= line <= 60.5 or line % 1 != 0.5:
            return None
        try:
            if float(parts[2]) != line:
                return None
        except ValueError:
            return None
        for scope in (pub, proof, betting):
            if scope.get("ou_side") not in (None, parts[1]) or scope.get("market_line") not in (None, line):
                return None
        side = parts[1].upper()
    else:
        return None
    return dict(provider="pulse_sk", bookmaker=field("odds_bookmaker"), event_id=str(event),
                players=(p1["name"], p2["name"]), market={"match_winner":"MATCH_RESULT","sets":"TOTAL_SETS",
                "games":"TOTAL_GAMES"}[market], line=line, side=side)


def same_pulse_contract(c, q):
    if not c or any(c[k] != q.get(k) for k in ("provider","bookmaker","event_id","market","line")):
        return False
    # Bookmaker home/away may reverse the native order. Resolve the winner
    # against this quote's own sides, after checking the exact unordered pair.
    if set(c["players"]) != {q.get("home"), q.get("away")}:
        return False
    if c["market"] == "MATCH_RESULT":
        return q.get("selection") in ("HOME","AWAY") and q[
            "home" if q["selection"] == "HOME" else "away"] == c["side"]
    return c["side"] == q.get("selection")


def verified_actual(row, pub, proof, receipts, now, issued_identity=None):
    """Require independent private receipt matching the entire frozen native fixture.

    A ledger result scalar has no identity/source proof on its own. If the
    ledger also reports explicit clock aliases, all must agree with the receipt.
    """
    players = proof.get("players") or {}
    event = proof.get("event_id")
    if not event or str(row.get("event_id")) != str(event):
        return None
    frozen = dict(event_id=event, player1=players.get("player1"), player2=players.get("player2"),
                  tournament_id=proof.get("tournament_id"), season_id=proof.get("season_id"),
                  seasonId=proof.get("seasonId"), tournamentId=proof.get("tournamentId"),
                  scheduled_at=proof.get("scheduled_at"), date=proof.get("date"))
    # Archive evidence alone proves a native clock, not independent issuance.
    if isinstance(receipts, ArchiveEvidence):
        if not isinstance(issued_identity, IssuedIdentityEvidence) or not issued_identity.verified(row,pub,proof):
            return None
        receipt = receipts.verified(frozen,now)
    else:
        receipt = verified_for_row(receipts, frozen, now)
    if not receipt or not compatible_row(row, receipt):
        return None
    actual = aware(receipt["actual_started_at"])
    result = pub.get("result") or {}
    for scope in (result, row):
        for alias in ("actual_started_at", "actual_start_at", "actual_start"):
            if scope.get(alias) not in (None, "") and aware(scope[alias]) != actual:
                return None
    return actual


def measure(ledger, archives, now, actual_start_receipts=None, issued_identity=None):
    index = defaultdict(list)
    for board, end in archives:
        for q in archive_quotes(board, end):
            index[q["bookmaker"],q["event_id"]].append(q)
    excluded = Counter()
    groups = {c: [] for c in CATEGORIES}
    seen = defaultdict(list)
    for row in ledger:
        for pub in row.get("market_publications") or []:
            cat = category(pub)
            if cat and pub.get("publication_status") == "published":
                seen[pub.get("publication_key")].append((row,pub,cat))
    for key, records in seen.items():
        if not key or len(records) != 1:
            excluded["duplicate_or_missing_key"] += len(records)
            continue
        row,pub,cat = records[0]
        if pub.get("excluded_reason"):
            excluded["excluded_publication"] += 1
            continue
        proof = frozen_snapshot(row,pub)
        if not proof:
            excluded["unproven_publication"] += 1
            continue
        if isinstance(actual_start_receipts, ArchiveEvidence) and (not isinstance(issued_identity, IssuedIdentityEvidence) or not issued_identity.verified(row,pub,proof)):
            excluded["missing_independent_issued_identity_sidecar"] += 1
            continue
        issued = stamp(pub.get("issued_at"))
        result = pub.get("result") or {}
        actual = verified_actual(row, pub, proof, actual_start_receipts, now, issued_identity)
        scheduled = stamp(proof.get("scheduled_at"))
        updated_schedule = stamp(result.get("scheduled_at")) if result.get("scheduled_at") not in (None, "") else scheduled
        opening = pub.get("odds")
        if not actual or not scheduled or updated_schedule != scheduled or not issued or not issued < min(actual,scheduled) or actual > now:
            excluded["missing_or_invalid_actual_start"] += 1
            continue
        c = contract(row,pub,proof)
        if not c or not price(opening) or proof.get("odds") != opening:
            excluded["unverified_book_or_contract"] += 1
            continue
        # Only the original schedule and the original pair are comparable.
        quotes = [q for q in index[c["bookmaker"],c["event_id"]] if same_pulse_contract(c,q)
                  and issued < q["captured_at"] <= q["completed_at"] < min(actual, scheduled)
                  and q["scheduled_at"] == updated_schedule]
        if not quotes:
            excluded["no_comparable_close"] += 1
            continue
        # Overlapping capture intervals or conflicting same-time prices cannot establish last quote.
        last = max(q["captured_at"] for q in quotes)
        possible = [q for q in quotes if q["completed_at"] >= last]
        if len({q["odds"] for q in possible}) != 1:
            excluded["ambiguous_close"] += 1
            continue
        close = possible[0]["odds"]
        settled = stamp(result.get("corrected_at") or result.get("settled_at"))
        profit = None
        if settled and actual <= settled <= now and result.get("status") not in ("void","push"):
            if result.get("correct") is True:
                profit = opening - 1
            elif result.get("correct") is False:
                profit = -1
        groups[cat].append((str(row["event_id"]), 100*(opening/close-1),profit))
    archive_only = isinstance(actual_start_receipts, ArchiveEvidence)
    measured = archive_only and any(groups.values())
    return {"evidence_basis": ("strict_verified_pre_actual_and_scheduled_cutoff" if measured else "immutable_actual_start_archive_identity_sidecar_required") if archive_only
            else "runtime_receipt_diagnostic_not_historical_clv",
            "measurement_status": ("MEASURED" if measured else "NOT_MEASURED") if archive_only else "DIAGNOSTIC_ONLY",
            "groups":{c:summarize(rows) for c,rows in groups.items()},"exclusions":dict(excluded)}


def summarize(rows):
    n = len(rows)
    clusters = defaultdict(list)
    for event, clv, _ in rows:
        clusters[event].append(clv)
    values = list(clusters.values())
    ci = None
    if len(values) >= 2:
        rng = random.Random(42)
        samples = []
        for _ in range(2000):
            chosen = rng.choices(values,k=len(values))
            samples.append(sum(map(sum,chosen))/sum(map(len,chosen)))
        samples.sort()
        ci = [samples[50], samples[1949]]
    decided = [profit for _,_,profit in rows if profit is not None]
    return dict(n=n, match_clusters=len(values), mean_clv_pct=sum(r[1] for r in rows)/n if n else None,
                positive_rate=sum(r[1]>0 for r in rows)/n if n else None, cluster_95_pct=ci,
                settled_n=len(decided), roi_pct=100*sum(decided)/len(decided) if decided else None)


class _PrivateArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("Invalid private Pulse audit arguments")


def cli():
    p = _PrivateArgumentParser(prog="pulse-sk-clv", description=__doc__, allow_abbrev=False)
    p.add_argument("--ledger",type=Path,required=True)
    p.add_argument("--archives",type=Path,required=True,
                   help="JSON list of {path, sha256, completed_at}; caller verifies completion receipt")
    source = p.add_mutually_exclusive_group()
    source.add_argument("--actual-start-receipts", type=Path,
                        help="private runtime transfer buffer, diagnostic only (not historical CLV)")
    source.add_argument("--actual-start-archive", type=Path,
                        help="independently verified private actual-start archive manifest")
    p.add_argument("--actual-start-archive-sha256")
    p.add_argument("--actual-start-archive-commit")
    p.add_argument("--issued-identity-sidecar", type=Path)
    p.add_argument("--issued-identity-sidecar-sha256")
    p.add_argument("--issued-identity-sidecar-commit")
    args = p.parse_args()
    ledger = json.loads(args.ledger.read_bytes())
    archives = []
    for item in json.loads(args.archives.read_bytes()):
        raw = Path(item["path"]).read_bytes()
        if hashlib.sha256(raw).hexdigest() != item["sha256"]:
            raise ValueError("Archive digest mismatch")
        archives.append((json.loads(gzip.decompress(raw)),item["completed_at"]))
    receipts = json.loads(args.actual_start_receipts.read_bytes()) if args.actual_start_receipts else None
    if isinstance(receipts, dict) and "actual_start_receipts" in receipts:
        receipts = receipts["actual_start_receipts"]
    if args.actual_start_archive:
        from actual_start_archive import load_pinned_archive
        receipts = load_pinned_archive(args.actual_start_archive,
                                      manifest_sha256=args.actual_start_archive_sha256,
                                      private_commit=args.actual_start_archive_commit)
    elif args.actual_start_archive_sha256 or args.actual_start_archive_commit:
        raise ValueError("Archive pins require the actual-start archive manifest")
    identity_args = (args.issued_identity_sidecar, args.issued_identity_sidecar_sha256, args.issued_identity_sidecar_commit)
    if any(identity_args) and (not all(identity_args) or not args.actual_start_archive):
        raise ValueError("Identity sidecar needs all independent pins and the actual-start archive")
    identity=IssuedIdentityEvidence(identity_args[0].read_bytes(), sha256=identity_args[1], private_commit=identity_args[2]) if all(identity_args) else None
    print(json.dumps(measure(ledger, archives, datetime.now(timezone.utc), receipts, identity), allow_nan=False))


if __name__ == "__main__":
    try:
        cli()
    except Exception:
        raise SystemExit("Pulse SK offline audit unavailable") from None
