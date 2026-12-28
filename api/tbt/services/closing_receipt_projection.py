"""Private-to-member receipt projection, NOT a new endpoint or storage backend.

Only call after the existing verified-user, final results/category/member/issued
day gates and match-detail history grant. The caller must supply a server-side
authorized window and loader backed by an independently pinned private
projection; neither the loader nor its expected digest may be client inputs.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import re
from types import MappingProxyType
from zoneinfo import ZoneInfo

UTC = timezone.utc
ZONE = ZoneInfo("Europe/Bratislava")
MAX_RECORDS = 10000
MAX_BYTES = 2_000_000
SECTIONS = frozenset(("top_daily", "prime", "locks", "value"))
HEX = re.compile(r"[0-9a-f]{64}")
FIELDS = frozenset(("strict_true_clv", "closing_odds", "closing_at", "clv_pct",
                    "movement_pp", "movement_at", "movement_basis"))


def stamp(value):
    try:
        if not isinstance(value, (str, datetime)):
            return None
        dt = datetime.fromisoformat(value) if isinstance(value, str) else value
        return dt.astimezone(UTC) if dt.tzinfo is not None and dt.utcoffset() is not None else None
    except (ValueError, TypeError, OverflowError):
        return None


def price(value):
    return type(value) in (float, int) and math.isfinite(value) and 1 < value < 1000


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def betting_day(dt):
    return (dt.astimezone(ZONE) - timedelta(hours=6)).date().isoformat()


def binding(row, pub):
    """Use exact authorized immutable issue contract, not event-only joins."""
    if not isinstance(row, dict) or not isinstance(pub, dict):
        return None
    key, event, selection = (pub.get("publication_key"), row.get("event_id"), pub.get("selection_id"))
    ids = [(row.get(side) or {}).get("id") for side in ("player1", "player2")
           if isinstance(row.get(side), dict)]
    issue = stamp(pub.get("issued_at"))
    proof = pub.get("issued_snapshot") if isinstance(pub.get("issued_snapshot"), dict) else {}
    capture = stamp(proof.get("market_captured_at"))
    price_at = stamp(pub.get("odds_price_at")) if pub.get("odds_price_at") is not None else capture
    # The published named bookmaker/route must agree with the independently
    # frozen issue snapshot, not merely a mutable top-level ledger alias.
    scopes=[proof]+[proof[k] for k in ("betting","two_way_match_winner") if isinstance(proof.get(k),dict)]
    frozen_contract=True
    for field in ("odds_source","odds_bookmaker","odds_provider_event_id"):
        vals=[scope[field] for scope in scopes if scope.get(field) not in (None,"")]
        if not vals or any(str(v)!=str(pub.get(field)) for v in vals):
            frozen_contract=False
    scheduled = stamp(row.get("scheduled_at"))
    original = stamp(row.get("original_scheduled_at")) if row.get("original_scheduled_at") else scheduled
    # Match winner is the first scoped public projection. Do not infer price
    # from projection/Most Aces or other statistical markets.
    if (not isinstance(key, str) or not key or len(key) > 1024
            or type(event) not in (str,int) or not str(event)
            or len(ids) != 2 or not all(type(v) in (str,int) and str(v) for v in ids)
            or str(ids[0]) == str(ids[1]) or str(selection) not in map(str, ids)
            or pub.get("market") != "match_winner" or pub.get("section") not in SECTIONS
            or not frozen_contract or str(proof.get("event_id"))!=str(event)
            or str(proof.get("selection_id"))!=str(selection) or proof.get("market")!=pub.get("market")
            or proof.get("section")!=pub.get("section") or proof.get("odds")!=pub.get("odds")
            or pub.get("publication_status") != "published" or pub.get("excluded_reason")
            or not price(pub.get("odds")) or not issue or not scheduled or not original
            or not capture or not price_at or not price_at <= capture <= issue
            or not issue < min(scheduled, original)
            or pub.get("betting_day") != betting_day(issue)
            or pub.get("odds_price_basis") == "classical_median"
            or not isinstance(pub.get("odds_bookmaker"), str) or not pub["odds_bookmaker"].strip()
            or pub.get("odds_source") not in ("propline", "pulse_sk")
            or type(pub.get("odds_provider_event_id")) not in (str,int)
            or not str(pub["odds_provider_event_id"])):
        return None
    return digest([key, str(event), list(map(str, ids)), str(selection), pub["market"],
                   pub["section"], pub["betting_day"], float(pub["odds"]),
                   issue.isoformat(), scheduled.isoformat(), original.isoformat(), capture.isoformat(), price_at.isoformat(),
                   pub["odds_source"], pub["odds_bookmaker"], str(pub["odds_provider_event_id"])])


def metrics(row, pub, receipt, now):
    """Validate a strict, independently replayed receipt and minimize output."""
    issue, scheduled = stamp(pub.get("issued_at")), stamp(row.get("scheduled_at"))
    original = stamp(row.get("original_scheduled_at")) if row.get("original_scheduled_at") else scheduled
    actual, close, observed = (stamp(receipt.get(k)) for k in ("actual_started_at", "received_at", "observed_at"))
    opening, closing = pub.get("odds"), receipt.get("closing_odds")
    if (not binding(row, pub) or not all((actual, close, observed, issue, scheduled, original))
            or not issue < close < min(actual, scheduled, original)
            or not timedelta(0) < actual-close <= timedelta(minutes=60)
            or not actual <= observed <= now or receipt.get("lead_minutes") != -120
            or receipt.get("clock_basis") != "strict_actual"
            or receipt.get("contract_scope") != "same_book_contract"
            or receipt.get("closing_quality") != "closing"
            or receipt.get("provider") != pub.get("odds_source")
            or receipt.get("publication_hash") != hashlib.sha256(pub["publication_key"].encode()).hexdigest()
            or str(receipt.get("selection_id")) != str(pub["selection_id"])
            or receipt.get("market") != pub["market"] or receipt.get("section") != pub["section"]
            or stamp(receipt.get("issued_at")) != issue or stamp(receipt.get("scheduled_at")) != scheduled
            or receipt.get("issued_odds") != opening or not price(closing)):
        return None
    clv = 100 * (opening/closing-1)
    if type(receipt.get("clv_pct")) not in (int, float) or not math.isclose(receipt["clv_pct"], clv, abs_tol=1e-8, rel_tol=0):
        return None
    out = {"strict_true_clv": True, "closing_odds": closing, "closing_at": close.isoformat(), "clv_pct": clv}
    move, move_at, basis = receipt.get("movement_pp"), stamp(receipt.get("movement_at")), receipt.get("movement_basis")
    if (type(move) in (int, float) and math.isfinite(move) and -100 <= move <= 100
            and move_at and issue <= move_at < min(actual, scheduled, original)
            and move_at <= observed and actual-move_at <= timedelta(minutes=60) and basis in ("pinnacle", "common_median")):
        out.update(movement_pp=move, movement_at=move_at.isoformat(), movement_basis=basis)
    return out


class ProjectionIndex:
    """Immutable minimized index from independently authorized private bytes.

    The expected SHA-256 must come from a trusted private manifest; a digest
    supplied by an HTTP client is not authority. No provider/archive read here.
    """
    def __init__(self, raw, *, expected_sha256):
        if (type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES
                or not isinstance(expected_sha256,str) or not HEX.fullmatch(expected_sha256)
                or hashlib.sha256(raw).hexdigest() != expected_sha256):
            raise ValueError("Invalid private projection pin")
        def unique(items):
            result = {}
            for k,v in items:
                if k in result: raise ValueError("Duplicate projection key")
                result[k]=v
            return result
        doc = json.loads(raw, object_pairs_hook=unique)
        if not isinstance(doc,dict) or set(doc)!={"schema","records"} or doc["schema"]!=1 or not isinstance(doc["records"],list) or len(doc["records"]) > MAX_RECORDS:
            raise ValueError("Invalid private projection schema")
        rows = {}
        for record in doc["records"]:
            if (not isinstance(record,dict) or set(record)!={"binding","actual_started_at","observed_at","metrics"}
                    or not isinstance(record["binding"],str) or not HEX.fullmatch(record["binding"])
                    or record["binding"] in rows or not stamp(record["actual_started_at"])
                    or not stamp(record["observed_at"]) or not isinstance(record["metrics"],dict)
                    or set(record["metrics"])-FIELDS or not {"strict_true_clv","closing_odds","closing_at","clv_pct"} <= set(record["metrics"])):
                raise ValueError("Invalid strict projection record")
            rows[record["binding"]] = MappingProxyType({**record, "metrics":MappingProxyType(dict(record["metrics"]))})
        self.rows=MappingProxyType(rows)

    def lookup(self, row, pub, now):
        record = self.rows.get(binding(row,pub))
        if record is None: return None
        m=record["metrics"]
        issue, scheduled = stamp(pub["issued_at"]), stamp(row["scheduled_at"])
        original = stamp(row.get("original_scheduled_at")) or scheduled
        close, actual, observed = stamp(m.get("closing_at")), stamp(record["actual_started_at"]), stamp(record["observed_at"])
        if (m.get("strict_true_clv") is not True or not price(m.get("closing_odds"))
                or not close or not issue < close < min(scheduled, original, actual)
                or not timedelta(0) < actual-close <= timedelta(minutes=60) or not actual <= observed <= now):
            return None
        clv=100*(pub["odds"]/m["closing_odds"]-1)
        if type(m.get("clv_pct")) not in (int,float) or not math.isclose(m["clv_pct"],clv,abs_tol=1e-8,rel_tol=0):
            return None
        out={"strict_true_clv":True,"closing_odds":m["closing_odds"],"closing_at":close.isoformat(),"clv_pct":clv}
        move, at, basis=m.get("movement_pp"),stamp(m.get("movement_at")),m.get("movement_basis")
        if (type(move) in (float,int) and math.isfinite(move) and -100<=move<=100
                and at and issue<=at<min(actual,scheduled,original) and at<=observed and actual-at <= timedelta(minutes=60)
                and basis in ("pinnacle","common_median")):
            out.update(movement_pp=move,movement_at=at.isoformat(),movement_basis=basis)
        return out


def attach_authorized_results(rows, *, enabled, authenticated, email_verified,
                              suspended, detail_access, results_allowed, window_start,
                              window_end, now, load_private_index):
    """Response-only projection. Apply AFTER all existing Results access gates.

    No raw archive, identifiers or proof metadata are attached. Unauthenticated,
    locked, out-of-window or missing/unverified sources do not read or expose
    evidence. The flag disabled path returns the identical object.
    """
    if enabled != "true":
        return rows
    def clean():
        # A receipt embedded in an input row is never an authority.
        clean_rows=[]
        for row in rows:
            if not isinstance(row,dict):
                clean_rows.append(row);continue
            item={k:v for k,v in row.items() if k!="tennis_receipt"}
            if isinstance(row.get("market_publications"),list):
                item["market_publications"]=[{k:v for k,v in pub.items() if k!="tennis_receipt"}
                    if isinstance(pub,dict) else pub for pub in row["market_publications"]]
            clean_rows.append(item)
        return clean_rows
    if not isinstance(rows,list): return rows
    out=clean()
    sections = detail_access.get("sections") if isinstance(detail_access,dict) else None
    if (authenticated is not True or email_verified is not True or suspended is not False
            or results_allowed is not True or not isinstance(detail_access,dict)
            or detail_access.get("allowed") is not True
            or not isinstance(sections,dict) or sections.get("history") is not True):
        return out
    lower, upper, now = stamp(window_start), stamp(window_end), stamp(now)
    if not lower or not upper or not now or not lower<upper: return out
    eligible=[]
    counts=Counter()
    for row in out:
        if not isinstance(row,dict): continue
        scheduled=stamp(row.get("scheduled_at"))
        if not scheduled or not lower<=scheduled<upper or scheduled>=now: continue
        pubs=row.get("market_publications")
        if not isinstance(pubs,list): continue
        for pub in pubs:
            if isinstance(pub,dict) and isinstance(pub.get("publication_key"),str) and pub["publication_key"]:
                counts[pub["publication_key"]]+=1
            key=binding(row,pub)
            if key: eligible.append((row,pub,key))
    eligible=[(r,p,k) for r,p,k in eligible if counts[p["publication_key"]]==1]
    if not eligible:return out
    try:
        index=load_private_index()
        if not isinstance(index,ProjectionIndex): return out
        for row,pub,_ in eligible:
            receipt=index.lookup(row,pub,now)
            if receipt: pub["tennis_receipt"]=receipt
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError,OverflowError):
        return clean()
    return out


def load_configured_projection(*, env=None, service_factory=None):
    """Private, read-only Azure blob via existing configured storage connection.

    No list/create/upload/anonymous URL. The independently approved SHA pin is
    server configuration, not request data. The blob is only the minimized
    projection (not a raw receipt archive), in a fixed private namespace.
    """
    import os
    env = os.environ if env is None else env
    pin = env.get("BLINQ_CLOSING_RECEIPT_PROJECTION_SHA256")
    if env.get("BLINQ_CLOSING_RECEIPT_PROJECTION_ENABLED") != "true" or not isinstance(pin,str) or not HEX.fullmatch(pin):
        return None
    from .media_storage import _connection_string, _container_name
    conn = _connection_string()
    if not conn: return None
    try:
        if service_factory is None:
            from azure.storage.blob import BlobServiceClient
            service_factory = BlobServiceClient.from_connection_string
        # The Results route should not serially wait on a remote archive.
        # One bounded, private minimized blob; no retry or network fallback.
        with service_factory(conn, connection_timeout=2, read_timeout=3, retry_total=0) as service:
            container=service.get_container_client(_container_name())
            meta=container.get_container_properties(timeout=3)
            if "public_access" not in meta or meta.get("public_access") not in (None, ""):
                return None
            blob=container.get_blob_client("private/closing-receipt-projection/v1/"+pin+".json")
            raw=blob.download_blob(offset=0,length=MAX_BYTES+1,max_concurrency=1,timeout=3).readall()
        return ProjectionIndex(raw,expected_sha256=pin)
    except Exception:
        # Storage errors fail closed, never spill a private path/token or
        # block the original authorized Results response.
        return None
