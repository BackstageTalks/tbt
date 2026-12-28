"""Pure quote policy for Match Winner; no network or persistence."""
from datetime import datetime, timedelta, timezone
from statistics import median
import math
import os
import re
import unicodedata

# Normalize both provider keys and display names. Never classify DFS as a book.
NON_CLASSICAL_BOOKS = (
    "polymarket", "kalshi", "betfairexchange", "betfairex", "exchange",
    "betdaq", "smarkets", "matchbook", "novig", "prophetx", "betopenly",
    "sporttrade", "prizepicks", "underdog", "sleeper", "dabble",
)
MAX_DISPERSION = .20
MAX_PRICE_AGE = timedelta(hours=3)
PROVENANCE_FIELDS = (
    "odds_source", "odds_bookmaker", "odds_bookmakers", "odds_bookmaker_count",
    "odds_market_median", "odds_market_dispersion", "odds_price_at", "odds_price_latest_at",
    "odds_provider_event_id", "odds_price_basis", "odds_reference_median",
    "odds_source_id",
)


def _name(value):
    value = unicodedata.normalize("NFKD", str(value or ""))
    return " ".join(re.findall(r"[a-z0-9]+", "".join(
        c for c in value if not unicodedata.combining(c)).casefold()))


def _book(value):
    return _name(value).replace(" ", "")


def aware_time(value):
    try:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if value > 10**12:
                value /= 1000
            dt = datetime.fromtimestamp(value, tz=timezone.utc)
        else:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo is not None else None
    except (ValueError, TypeError, OverflowError, OSError):
        return None


SOURCE_TIME_FIELDS = ("last_seen_at", "lastSeenAt", "book_updated_at", "bookUpdatedAt",
                      "updated_at", "updatedAt", "last_change_at")


def quote_time(row):
    for field in SOURCE_TIME_FIELDS:
        dt = aware_time(row.get(field))
        if dt is not None:
            return dt
    return None


def oldest_time(values):
    times = list(values)
    return min(times).isoformat() if times and all(t is not None for t in times) else None


def newest_time(values):
    times = list(values)
    return max(times).isoformat() if times and all(t is not None for t in times) else None


def decimal(value):
    if isinstance(value, bool):
        return None
    try:
        n = float(value)
        if not math.isfinite(n):
            return None
        if n <= -100:
            n = 1 + 100 / abs(n)
        elif n >= 100:
            n = 1 + n / 100
        return round(n, 6) if 1.01 <= n <= 30 else None
    except (TypeError, ValueError, OverflowError):
        return None


def _available(row):
    return ("suspended" not in row or row["suspended"] is False) and row.get("active") is not False


def source_time_status(observations, now):
    """Invalid/future overrides missing, which overrides age when sides are partial."""
    stamps = [aware_time(value) for value in observations]
    if any((value is not None and stamp is None) or (stamp is not None and stamp > now)
           for value, stamp in zip(observations, stamps)):
        return "future_or_invalid"
    if not stamps or None in stamps:
        return "missing"
    fresh = [now - stamp <= MAX_PRICE_AGE for stamp in stamps]
    if all(fresh):
        return "all_fresh"
    return "mixed_stale_fresh" if any(fresh) else "all_stale"


def _pair(book, row, observations=None):
    # Provider player IDs are in a different namespace; names are matched exactly
    # against the already linked fixture, never against home/away array positions.
    players = [row.get(key) or {} for key in ("player1", "player2")]
    names = [_name(p.get("name")) for p in players]
    if not all(names) or names[0] == names[1] or not _available(book):
        return None
    pairs = []
    pair_times = []
    for market in book.get("markets") or []:
        if not isinstance(market, dict) or market.get("key") != "h2h" or not _available(market):
            continue
        sides = {}
        times = []
        invalid = False
        for outcome in market.get("outcomes") or []:
            if not isinstance(outcome, dict) or not _available(outcome):
                continue
            label = _name(outcome.get("name") or outcome.get("description"))
            price = decimal(outcome.get("price"))
            if price is None:
                continue
            if label not in names:
                invalid = True
                break
            i = names.index(label)
            if i in sides:
                invalid = True
                break
            if observations is not None:
                times.append(next((level[field] for level in (outcome, market, book)
                                   for field in SOURCE_TIME_FIELDS if level.get(field) is not None), None))
            sides[i] = (price, quote_time(outcome) or quote_time(market) or quote_time(book))
        if not invalid and set(sides) == {0, 1}:
            pairs.append((sides[0], sides[1]))
            pair_times.extend(times)
    if observations is not None and len(pairs) == 1:
        observations.extend(pair_times)
    return pairs[0] if len(pairs) == 1 else None


def representative_h2h(payload, row, *, captured_at, provider_event_id, observations=None):
    """Median per side from complete classical book pairs. Return (quote, reason).

    Dispersion = max/min - 1 per side; both sides must meet the 20% limit.
    A single classic book is compared to the all-book median on both sides.
    Unknown / no classical book => no quote. Median is a reference price, not
    guaranteed executable at any single bookmaker.
    """
    if not isinstance(payload, dict) or not _available(payload):
        return None, "invalid_payload"
    books, conflicting = {}, set()
    for book in payload.get("bookmakers") or []:
        if not isinstance(book, dict):
            continue
        key = _book(book.get("key") or book.get("title") or book.get("name"))
        if not key:
            continue
        pair = _pair(book, row, observations)
        if pair is None:
            continue
        # A timestamp after acquisition cannot be evidence of a pre-match quote.
        if any(t is not None and t > captured_at for _, t in pair):
            continue
        label = str(book.get("title") or book.get("key") or book.get("name"))[:90]
        classic = not any(tag in key or tag in _book(label) for tag in NON_CLASSICAL_BOOKS)
        item = (label, pair, classic)
        if key in books and books[key] != item:
            conflicting.add(key)
        books[key] = item
    for key in conflicting:
        books.pop(key, None)
    all_books = list(books.values())
    classical = [b for b in all_books if b[2]]
    if not classical:
        return None, "no_classical_bookmaker"
    prices = [[b[1][i][0] for b in classical] for i in (0, 1)]
    med = [median(p) for p in prices]
    all_med = [median([b[1][i][0] for b in all_books]) for i in (0, 1)]
    spread = [max(p) / min(p) - 1 for p in prices]
    if len(classical) == 1 and any(abs(m / a - 1) > MAX_DISPERSION + 1e-12 for m, a in zip(med, all_med)):
        return None, "single_book_market_deviation"
    if any(s > MAX_DISPERSION + 1e-12 for s in spread):
        return None, "classical_bookmaker_dispersion"
    labels = sorted(b[0] for b in classical)
    names = [(row.get(s) or {}).get("name") for s in ("player1", "player2")]
    meta = {
        "odds_source": "propline", "odds_bookmaker": labels[0] if len(labels) == 1 else None,
        "odds_bookmakers": labels, "odds_bookmaker_count": len(labels),
        "odds_market_median": {"player1": med[0], "player2": med[1]},
        "odds_market_dispersion": {"player1": spread[0], "player2": spread[1]},
        "odds_reference_median": {"player1": all_med[0], "player2": all_med[1]},
        "odds_price_at": oldest_time(t for b in classical for _, t in b[1]),
        "odds_price_latest_at": newest_time(t for b in classical for _, t in b[1]),
        "odds_price_basis": "classical_median" if len(labels) > 1 else "single_classical_book",
        "odds_provider_event_id": str(provider_event_id),
    }
    result = {"payload": {"markets": [{"name": "Match Winner", "choices": [
                {"choiceName": name, "decimalOdds": price} for name, price in zip(names, med)
            ]}]}, "provider_id": 2, "source": "propline",
            "bookmaker": labels[0] if len(labels) == 1 else "median",
            "provider_event_id": str(provider_event_id),
            "captured_at": captured_at.isoformat(), "provenance": meta}
    if any(os.getenv(name, "").strip().lower() == "true" for name in ("TBT_BLEND_TWO_WAVE", "TBT_ACCA_TRIPLE")):
        # Side channel for the winner selector and the ACCA ticket only. Never copy a book list to
        # the public card, VALUE, the source report or ledger diagnostics.
        result["winner_pairs"] = [
            {"players": [str((row.get(s) or {}).get("id") or "") for s in ("player1", "player2")],
             "prices": [p for p, _ in pair], "book": book, "provider_event": str(provider_event_id),
             "scheduled_at": row.get("scheduled_at"), "captured_at": captured_at.isoformat(),
             "price_at": oldest_time(t for _, t in pair)}
            for book, pair, _ in classical
        ]
    return result, None


def diagnosed_h2h(payload, row, *, captured_at, provider_event_id, report):
    observations = []
    quote, reason = representative_h2h(payload, row, captured_at=captured_at,
                                       provider_event_id=provider_event_id, observations=observations)
    if observations:
        status = source_time_status(observations, captured_at)
        counts = report["source_time_status"]
        counts[status] = counts.get(status, 0) + 1
    if quote is None:
        report["no_usable_market"] += 1
    return quote, reason


def provenance(market, provider_id):
    fields = {key: market.get(key) for key in PROVENANCE_FIELDS}
    fields["odds_source"] = "primary" if provider_id == 1 else "propline" if provider_id == 2 else "pulse_sk" if provider_id == 5 else None
    return fields


def shadow_record(row, reference=None):
    """Pure diagnostics: no selection changes. Independent reference if supplied."""
    if os.getenv("BLINQ_ODDS_MARKET_GUARD_SHADOW", "").strip().lower() != "true":
        return None
    bet = row.get("betting") or {}
    if bet.get("market") != "match_winner":
        return None
    selected = str(bet.get("selection_id") or "")
    sides = [s for s in ("player1", "player2") if selected and str((row.get(s) or {}).get("id") or "") == selected]
    source = bet.get("odds_source") or ("primary" if bet.get("provider_id") == 1 else "propline" if bet.get("provider_id") == 2 else None)
    # A refresh replaces the original PropLine capture. Do not compare its
    # new price with the superseded median from initial market discovery.
    # Independent primary references and later observations remain intact.
    if source == "propline" and isinstance(reference, dict) and isinstance(bet.get("odds_market_median"), dict):
        captured = aware_time(bet.get("captured_at"))
        reference_at = aware_time(reference.get("captured_at"))
        if captured is not None and reference_at is not None and reference_at < captured:
            reference = None
    ref = reference if isinstance(reference, dict) else bet.get("odds_market_median")
    price = bet.get("odds")
    ref_price = None
    if isinstance(ref, dict) and len(sides) == 1:
        if isinstance(ref.get("by_player_id"), dict):
            ref_price = ref["by_player_id"].get(selected)
        else:
            ref_price = ref.get(sides[0])
    same_capture = isinstance(reference, dict) and reference.get("captured_at") == bet.get("captured_at")
    basis = ("same_quote_classical_median" if reference is None or (source == "propline" and same_capture)
             else "propline_observation")
    comparable = (isinstance(price, (float, int)) and isinstance(ref_price, (float, int))
                  and math.isfinite(price) and math.isfinite(ref_price) and price > 1 and ref_price > 1)
    deviation = price / ref_price - 1 if comparable else None
    return {"event_id": row.get("event_id"), "selection_id": selected,
            "odds_source": source, "odds": price, "reference": ref_price,
            "reference_basis": basis,
            "price_captured_at": bet.get("captured_at"),
            "reference_captured_at": (reference or {}).get("captured_at") if reference is not None else bet.get("captured_at"),
            "deviation": deviation, "would_block_top": deviation is not None and abs(deviation) > .20 + 1e-12,
            "comparable": comparable}


def public_shadow_counts(records):
    counts = {"observed": 0, "comparable": 0, "would_block_top": 0}
    for record in records:
        if record is None:
            continue
        counts["observed"] += 1
        for field in ("comparable", "would_block_top"):
            if record.get(field) is True:
                counts[field] += 1
    return counts


def frozen_winner_events(ledger, prior_feed):
    frozen = set()
    for row in ledger or []:
        if not isinstance(row, dict):
            continue
        if any(p.get("market") == "match_winner" and (p.get("issued_at") or p.get("prepared_at") or p.get("publication_prepared_at") or p.get("prepared_evidence") or p.get("prepared_snapshot") or p.get("publication_status") == "published")
               for p in row.get("market_publications", []) if isinstance(p, dict)):
            frozen.add(str(row.get("event_id") or ""))
    for key in ("top_daily_picks", "value_picks", "prime_picks"):
        frozen.update(str(row.get("event_id") or "") for row in (prior_feed or {}).get(key, []) if isinstance(row, dict))
    return frozen


def refresh_stale_h2h(client, predictions, ledger, prior_feed, *, now, attach, extract, max_calls=150, clock=None,
                      winner_pairs=None):
    """Refresh only new, known PropLine IDs with stale prices, before candidate creation.

    Reuses the same client and its remaining/day reserve. Never touches issued or
    prepared records (including prior visible rows). No refresh for primary.
    Caller owns deployment/recovery; this routine never writes a ledger.
    """
    frozen = frozen_winner_events(ledger, prior_feed)
    report = {"eligible": 0, "attempts": 0, "refreshed": 0, "removed_stale": 0, "reasons": {},
              "source_time_status": {}, "no_usable_market": 0}
    out = []
    initial_calls = client.calls
    def reason(name):
        report["reasons"][name] = report["reasons"].get(name, 0) + 1
    for row in predictions:
        bet = row.get("betting") or {}
        event = str(row.get("event_id") or "")
        prop_id = str(bet.get("odds_provider_event_id") or "")
        if (bet.get("market") != "match_winner" or bet.get("provider_id") != 2 or not prop_id.isdigit()
                or event in frozen):
            out.append(row)
            continue
        # An unknown provider timestamp is not presented as fresh evidence;
        # use acquisition age only for scheduling a refresh.
        stamp = aware_time(bet.get("odds_price_at")) or aware_time(bet.get("captured_at"))
        if stamp is not None and timedelta(0) <= now - stamp <= MAX_PRICE_AGE:
            out.append(row)
            continue
        report["eligible"] += 1
        start = aware_time(row.get("scheduled_at"))
        new = None
        if start is None or start <= now:
            reason("not_future")
        elif client.calls - initial_calls >= min(150, max(0, max_calls)) or client.calls >= client.max_calls or (client.remaining is not None and client.remaining <= client.min_remaining):
            reason("budget_or_reserve")
        else:
            try:
                payload = client.get(f"/sports/tennis/events/{prop_id}/odds", {"markets": "h2h"})
                captured = clock() if clock is not None else datetime.now(timezone.utc)
                quote, why = diagnosed_h2h(payload, row, captured_at=captured, provider_event_id=prop_id, report=report)
                p1, p2 = [(row.get(s) or {}).get("name") for s in ("player1", "player2")]
                market = extract(quote["payload"], p1, p2) if quote and captured < start else None
                fresh = aware_time(quote["provenance"].get("odds_price_at")) if quote else None
                if market and fresh is not None and timedelta(0) <= captured - fresh <= MAX_PRICE_AGE:
                    market.update(quote["provenance"])
                    new = attach(row, market, captured_at=captured, provider_id=2, betting_day=bet.get("betting_day"))
                    if winner_pairs is not None:
                        winner_pairs[event] = quote.get("winner_pairs", ())
                    report["refreshed"] += 1
                else:
                    if captured >= start:
                        reason("collected_after_start")
                    elif why:
                        reason(why)
                    elif not market:
                        reason("no_winner_market")
                    elif fresh is None:
                        reason("source_timestamp_missing")
                    else:
                        reason("source_stale")
            except (RuntimeError, ValueError, OSError):
                reason("refresh_error")
        if new is None:
            # Only the NEW candidate loses its stale quote; never write history.
            new = dict(row)
            new.pop("betting", None)
            new.pop("match_winner_market", None)
            report["removed_stale"] += 1
        out.append(new)
    report["attempts"] = client.calls - initial_calls
    return out, report
