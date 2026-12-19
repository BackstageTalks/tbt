"""Aggregate exact-source CLV. Pure in-memory analysis; never performs I/O."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from math import isfinite
from statistics import mean
import unicodedata

MIN_DECIDED = 30
CLOSE_WINDOW = timedelta(minutes=90)
T24_WINDOW = timedelta(hours=2)
SCHEDULE_FALLBACK_BUFFER = timedelta(minutes=5)
PROVIDERS = {"propline", "the_odds"}
SECTIONS = {"top_daily", "prime", "value", "ace"}
TOURS = {"atp", "wta", "atp_challenger", "wta_125", "itf", "itf_men", "itf_women"}
CHANGE_DAY = date(2026, 12, 1)
NON_TRADABLE_FLAGS = ("live", "in_play", "is_live", "isLive", "suspended")


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _rows(value):
    return value if isinstance(value, (tuple, list)) else ()


def _label(value):
    return value.strip() if isinstance(value, str) else ""


def _name(value):
    # Exact canonical names, NOT transliteration, initials, positional joins,
    # aliases, token sorting, or inferred opposing side.
    return " ".join(unicodedata.normalize("NFC", _label(value)).casefold().split())


def _id(value):
    return str(value) if type(value) is int else _label(value)


def _time(value):
    try:
        dt = value if isinstance(value, datetime) else datetime.fromisoformat(_label(value).replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo is not None and dt.utcoffset() is not None else None
    except (ValueError, TypeError, OverflowError):
        return None


def _decimal(value):
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
        return out if isfinite(out) and 1 < out <= 100 else None
    except (TypeError, ValueError, OverflowError):
        return None


def _line(value):
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
        return out if isfinite(out) and 0 <= out <= 100 and (out * 2).is_integer() else None
    except (TypeError, ValueError, OverflowError):
        return None


def _provider(value):
    raw = _label(value).lower().replace("-", "_")
    return "the_odds" if raw in {"the_odds", "the_odds_api"} else raw


def _participants(evidence, market, selected):
    pairs = []
    for side in ("player1", "player2"):
        player = _mapping(_mapping(evidence.get("players")).get(side))
        player_id = _id(player.get("id"))
        name = _name(player.get("name")) or _name(market.get(f"{side}_name"))
        if not player_id or not name:
            return None
        pairs.append((player_id, name))
    if pairs[0][0] == pairs[1][0] or pairs[0][1] == pairs[1][1]:
        return None
    if pairs[0][0] == selected:
        return pairs[0][1], pairs[1][1], "player1"
    if pairs[1][0] == selected:
        return pairs[1][1], pairs[0][1], "player2"
    return None


def _candidate(row):
    evidence = _mapping(row.get("evidence"))
    book = _label(row.get("book"))
    provider = _provider(row.get("provider"))
    provider_event = _id(row.get("provider_event_id"))
    event, selection = _id(row.get("event_id")), _id(row.get("selection_id"))
    if not event or not selection:
        return None, "missing_issued_identity"
    if provider not in PROVIDERS:
        return None, "source_not_archived"
    if not book or book.casefold() in {"median", "consensus", "classical_median"} or not provider_event:
        return None, "missing_exact_book_or_event"
    market = _mapping(evidence.get("two_way_match_winner"))
    bet = _mapping(evidence.get("betting"))
    selected_odds, other = _decimal(row.get("odds")), _decimal(row.get("other_odds"))
    captured, issued, scheduled = (_time(row.get(key)) for key in ("market_captured", "issued", "scheduled"))
    actual = _time(row.get("actual_start"))
    if row.get("actual_start") is not None and actual is None:
        return None, "invalid_actual_start"
    if not (captured and issued and scheduled and captured <= issued < (actual or scheduled) and selected_odds):
        return None, "invalid_issued_clock_or_price"
    for item in (evidence, bet, market):
        caps = item.get("market_captured_at") if item is evidence else item.get("captured_at")
        if ((caps is not None and _time(caps) != captured)
                or (item.get("odds_source") and _provider(item["odds_source"]) != provider)
                or (item.get("odds_bookmaker") and _label(item["odds_bookmaker"]) != book)
                or (item.get("odds_provider_event_id") and _id(item["odds_provider_event_id"]) != provider_event)
                or item.get("odds_price_basis") == "classical_median"
                or (item.get("selection_id") and _id(item["selection_id"]) != selection)):
            return None, "conflicting_issued_provenance"
    canonical_scheduled = _time(evidence.get("scheduled_at"))
    if ((evidence.get("event_id") and _id(evidence["event_id"]) != event)
            or (evidence.get("odds") is not None and _decimal(evidence["odds"]) != selected_odds)
            or (bet.get("odds") is not None and _decimal(bet["odds"]) != selected_odds)
            or (evidence.get("scheduled_at") is not None and
                (canonical_scheduled is None or scheduled > canonical_scheduled))):
        return None, "conflicting_issued_provenance"
    sides = _participants(evidence, market, selection)
    if not sides:
        return None, "missing_immutable_participants"
    name, opponent, slot = sides
    if ((evidence.get("selection") and row.get("market") == "match_winner"
         and _name(evidence["selection"]) != name) or
        (bet.get("selection") and row.get("market") == "match_winner" and _name(bet["selection"]) != name)):
        return None, "conflicting_issued_provenance"
    if row.get("market") == "match_winner":
        a, b = (_decimal(market.get(key + "_odds")) for key in (slot, "player2" if slot == "player1" else "player1"))
        if a != selected_odds or b is None or (other is not None and other != b):
            return None, "conflicting_or_missing_issued_pair"
        market_key, line, side = "h2h", None, None
        other = b
    elif row.get("section") == "ace" and row.get("market") in {"aces", "player_aces"}:
        ace = _mapping(evidence.get("ace_ou_probability_evidence"))
        projection = _mapping(evidence.get("projection"))
        if ace and (ace.get("selection_id") != selection or ace.get("event_id") != event):
            return None, "conflicting_issued_provenance"
        side = _label(ace.get("side") or projection.get("ou_side")).lower()
        line = _line(ace.get("line", projection.get("market_line")))
        if side not in {"over", "under"} or line is None or (not ace and projection.get("price_contract") != "player_total_ou"):
            return None, "unsupported_exact_market"
        market_key = "player_aces"
    else:
        return None, "unsupported_exact_market"
    return (provider, provider_event, book, market_key, line, side, name, opponent,
            selected_odds, other, captured, issued, scheduled, actual, canonical_scheduled or scheduled), None


def _tradable(node):
    return (
        all(node[key] is False for key in NON_TRADABLE_FLAGS if key in node)
        and ("active" not in node or node["active"] is True)
    )


def _archive_format(*nodes):
    formats = [_label(node["odds_format"]).casefold() for node in nodes if "odds_format" in node]
    if not formats:
        return "legacy_decimal"
    if any(value not in {"decimal", "american"} or value != formats[0] for value in formats):
        return None
    return formats[0]


def _archive_price(value, odds_format):
    if odds_format != "american":
        price = _decimal(value)
        # Untagged 100 is ambiguous (+100 US or 100 decimal); old decimal
        # archives below the unambiguous American range remain comparable.
        return None if odds_format == "legacy_decimal" and price == 100 else price
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
        if not isfinite(number) or not number.is_integer() or not 100 <= abs(number) <= 1_000_000:
            return None
        return _decimal(1 + (number / 100 if number > 0 else 100 / -number))
    except (TypeError, ValueError, OverflowError):
        return None


def _market_pair(market, market_key, line, side, name, opponent, odds_format):
    outcomes = _rows(market.get("outcomes"))
    quote = []
    if market_key == "h2h":
        if len(outcomes) != 2:
            return None
        for outcome in outcomes:
            node = _mapping(outcome)
            if not _tradable(node):
                return None
            quote.append((_name(node.get("name")), _archive_price(node.get("price"), odds_format)))
        keys = (name, opponent)
    else:
        for outcome in outcomes:
            node = _mapping(outcome)
            if _line(node.get("point")) == line and _name(node.get("description")) == name:
                if not _tradable(node):
                    return None
                quote.append((_label(node.get("name")).lower(), _archive_price(node.get("price"), odds_format)))
        keys = (side, "under" if side == "over" else "over")
    pair = dict(quote)
    if len(quote) != 2 or set(pair) != set(keys) or any(v is None for v in pair.values()):
        return None
    return pair[keys[0]], pair[keys[1]]


def _archives(snapshots):
    index, inventory = defaultdict(list), Counter()
    for entry in snapshots:
        if not isinstance(entry, (tuple, list)) or len(entry) != 2:
            inventory["invalid_archive"] += 1
            continue
        source, archive = entry
        archive = _mapping(archive)
        declared = _provider(archive.get("source"))
        if (not isinstance(source, str) or source not in PROVIDERS or type(archive.get("schema")) is not int
                or archive["schema"] != 1 or (declared and declared != source)
                or (source == "the_odds" and declared != source)):
            inventory["invalid_archive"] += 1
            continue
        inventory[source + "_archives"] += 1
        for event in _rows(archive.get("events")):
            event = _mapping(event)
            event_id = _id(event.get("event_id"))
            if not event_id:
                continue
            observed = _time(event.get("observed_at"))
            recorded = _time(event.get("request_started_at", event.get("captured_at", archive.get("captured_at"))))
            archive_finished = _time(archive.get("_archive_finished_at"))
            # Current collectors stamp before sending their HTTP requests.
            # Only an explicit per-event observation is exact. Otherwise a
            # loader-verified archive finish bounds a real observation interval.
            if (("observed_at" in event and observed is None)
                    or (any(key in event for key in ("request_started_at", "captured_at")) and recorded is None)):
                inventory[source + "_event_capture_missing"] += 1
                continue
            if observed is not None:
                if ((recorded and observed < recorded) or
                        (archive_finished and observed > archive_finished)):
                    inventory[source + "_event_capture_missing"] += 1
                    continue
                earliest = latest = observed
            elif recorded and archive_finished and recorded <= archive_finished:
                earliest, latest = recorded, archive_finished
            else:
                inventory[source + "_event_capture_missing"] += 1
                continue
            kickoff = _time(event.get("commence_time"))
            pair = {_name(event.get("home_team")), _name(event.get("away_team"))}
            if not kickoff or len(pair) != 2 or "" in pair or not _tradable(event):
                continue
            for book in _rows(event.get("bookmakers")):
                book = _mapping(book)
                exact = tuple(set(_label(book.get(field)) for field in ("key", "title", "name")) - {""})
                if not exact or not _tradable(book):
                    continue
                for market in _rows(book.get("markets")):
                    market = _mapping(market)
                    if market.get("key") not in {"h2h", "player_aces"} or not _tradable(market):
                        continue
                    odds_format = _archive_format(archive, event, book, market)
                    if odds_format is None:
                        continue
                    # A physical provider/market timestamp is required in
                    # addition to the archive's acquisition clock.
                    updated = _time(market.get("last_update") or market.get("last_seen_at") or market.get("updated_at"))
                    if updated is None or updated > latest:
                        inventory[source + "_market_clock_unverified"] += 1
                        continue
                    for alias in exact:
                        book_id = _label(book.get("key")) or alias
                        index[(source, event_id, alias, market["key"])].append(
                            (earliest, latest, kickoff, pair, book_id, market, odds_format)
                        )
    return index, inventory


def _fair(price, other):
    return (1 / price) / (1 / price + 1 / other) if other else None


def _price_move(before, after):
    return 100 * (before / after - 1)


def _last_close(series):
    exact = [row for row in series if row[2] == "exact_event_capture"]
    if exact:
        last_time = max(row[0] for row in exact)
        prices = {row[3] for row in exact if row[0] == last_time}
        return (next(iter(prices)), "exact_event_capture") if len(prices) == 1 else None
    if not series:
        return None
    # Certify last across intervals. If competing intervals overlap, only an
    # identical price pair is invariant to their unknown true ordering.
    latest_lower = max(row[0] for row in series)
    prices = {row[3] for row in series if row[1] >= latest_lower}
    return (next(iter(prices)), "archive_finish_bound") if len(prices) == 1 else None


def _measures(contract, index):
    (provider, eid, book, key, line, side, name, opponent, price, other,
     captured, issued, scheduled, actual, canonical_scheduled) = contract
    starts = actual or scheduled
    cutoff = starts if actual is not None else starts - SCHEDULE_FALLBACK_BUFFER
    close, earlier, source_books = [], [], set()
    target = canonical_scheduled - timedelta(hours=24)
    for lower, upper, kickoff, participants, book_id, market, odds_format in index.get((provider, eid, book, key), ()):
        if kickoff not in {scheduled, actual, canonical_scheduled} or participants != {name, opponent} or upper >= cutoff:
            continue
        pair = _market_pair(market, key, line, side, name, opponent, odds_format)
        if pair is None:
            continue
        if issued < lower and starts - lower <= CLOSE_WINDOW:
            close.append((lower, upper, "exact_event_capture" if lower == upper else "archive_finish_bound", pair))
            source_books.add(book_id)
        # T24 cannot infer an event capture clock from a whole archive interval.
        if lower == upper and upper < captured and abs(lower - target) <= T24_WINDOW:
            earlier.append((lower, pair))
            source_books.add(book_id)
    if len(source_books) > 1:
        return {}, "ambiguous_book_identity", False
    previous = None
    if earlier:
        first = min((seen for seen, _ in earlier), key=lambda t: (abs(t - target), t))
        prices = {prices for seen, prices in earlier if seen == first}
        if len(prices) == 1:
            previous = next(iter(prices))
    data = {"t24_to_issue_pct": _price_move(previous[0], price)} if previous else {}
    late = _last_close(close)
    if late is None:
        return data, "ambiguous_close" if close else "no_comparable_close", bool(previous)
    prices, timing = late
    data.update({
        "clv_pct": _price_move(price, prices[0]),
        "fair_clv_pp": 100 * (_fair(*prices) - _fair(price, other)) if other else None,
        "t24_to_close_pct": _price_move(previous[0], prices[0]) if previous else None,
        "clock": "verified_actual_start" if actual else "scheduled_start_buffered",
        "capture_quality": timing,
    })
    return data, None, bool(previous)


def _tour(value):
    key = _label(value).lower().replace("-", "_").replace(" ", "_")
    key = {"challenger": "atp_challenger", "itf_m": "itf_men", "itf_w": "itf_women",
           "wta125": "wta_125"}.get(key, key)
    return key if key in TOURS else "other"


def _band(price):
    if price is None or price < 1.4:
        return "below_1_40_or_unpriced"
    return "1_40_to_1_59" if price < 1.6 else "1_60_to_1_79" if price < 1.8 else "1_80_to_2_19" if price < 2.2 else "2_20_plus"


def _role(row, contract):
    evidence = _mapping(row.get("evidence"))
    tag = evidence.get("selection_tier")
    if row.get("section") == "top_daily" and tag in ("emergency", "emergency_fill", "fallback"):
        return "explicit_top_fallback"
    if contract is None or contract[9] is None or contract[3] != "h2h":
        return "unverified"
    return "market_favorite" if contract[8] < contract[9] else "market_even" if contract[8] == contract[9] else "market_outsider"


def _period(value):
    try:
        raw = _label(value)
        dt = date.fromisoformat(raw)
        if dt.isoformat() != raw:
            return "unknown_day"
        return "before_2026_12_01" if dt < CHANGE_DAY else "on_after_2026_12_01"
    except ValueError:
        return "unknown_day"


def _group_summary(group):
    decided = [(measure, result) for measure, result in group if result in ("win", "loss")]
    metrics = {}
    for key in ("clv_pct", "fair_clv_pp", "t24_to_issue_pct", "t24_to_close_pct"):
        values = [m[key] for m, _ in decided if m.get(key) is not None]
        n = len(values)
        measure = {"decided": n, "mean": round(mean(values), 5) if n >= MIN_DECIDED else None}
        if key != "fair_clv_pp":
            measure["positive_rate"] = round(sum(value > 0 for value in values) / n, 5) if n >= MIN_DECIDED else None
        if key.startswith("t24_"):
            measure["negative_rate"] = round(sum(value < 0 for value in values) / n, 5) if n >= MIN_DECIDED else None
            measure["unchanged_rate"] = round(sum(value == 0 for value in values) / n, 5) if n >= MIN_DECIDED else None
        metrics[key] = measure
    for positive, label in ((True, "positive_clv"), (False, "nonpositive_clv")):
        results = [r for m, r in decided if m.get("clv_pct") is not None and (m["clv_pct"] > 0) == positive]
        n = len(results)
        metrics[label] = {"decided": n, "hit_rate": round(results.count("win") / n, 5) if n >= MIN_DECIDED else None}
    return {
        "issued_n": len(group),
        "decided_n": len(decided),
        "close_n": sum(m.get("clv_pct") is not None for m, _ in group),
        "verified_actual_start_n": sum(m.get("clock") == "verified_actual_start" for m, _ in group),
        "scheduled_start_buffered_n": sum(m.get("clock") == "scheduled_start_buffered" for m, _ in group),
        "exact_event_capture_n": sum(m.get("capture_quality") == "exact_event_capture" for m, _ in group),
        "archive_finish_bound_n": sum(m.get("capture_quality") == "archive_finish_bound" for m, _ in group),
        "metrics": metrics,
    }


def _fresh_at(contract, index, minutes):
    """Diagnostic only. Require actual start and an exact market clock."""
    (provider, eid, book, key, line, side, name, opponent, _, _,
     _, issued, scheduled, actual, canonical) = contract
    if actual is None:
        return "unknown_start"
    target = actual - timedelta(minutes=minutes)
    if issued >= target:
        return "not_yet_issued"
    quotes = defaultdict(set)
    books = set()
    for lo, hi, kickoff, players, bid, market, fmt in index.get((provider, eid, book, key), ()):
        if not (issued < lo == hi <= target and kickoff in {scheduled, actual, canonical}
                and players == {name, opponent}):
            continue
        updated = _time(market.get("last_update") or market.get("last_seen_at") or market.get("updated_at"))
        if updated is None or not target - timedelta(minutes=2) <= updated <= hi:
            continue
        pair = _market_pair(market, key, line, side, name, opponent, fmt)
        if pair is not None:
            books.add(bid)
            quotes[hi].add(pair)
    if not quotes:
        return "no_fresh_evidence"
    return "fresh" if len(books) == len(quotes[max(quotes)]) == 1 else "ambiguous"


def summarize_clv(issued_rows, snapshots=()):
    """Return bounded aggregate coverage and decided-only metrics; no rows/IDs."""
    index, inventory = _archives(snapshots or ())
    coverage = {lead: Counter() for lead in (10, 2)}
    groups = defaultdict(list)
    gaps, t24 = Counter(), Counter()
    kept = set()
    for row in issued_rows:
        if not isinstance(row, dict) or not isinstance(row.get("section"), str) or row["section"] not in SECTIONS:
            gaps["invalid_issued_row"] += 1
            continue
        evidence = _mapping(row.get("evidence"))
        ace = _mapping(evidence.get("ace_ou_probability_evidence"))
        projection = _mapping(evidence.get("projection"))
        identity = (
            _label(row.get("day")), row["section"], _id(row.get("event_id")), _id(row.get("selection_id")),
            _label(row.get("market")), _line(ace.get("line", projection.get("market_line"))),
            _label(ace.get("side") or projection.get("ou_side")).lower(),
        )
        if identity in kept:
            gaps["duplicate_issued_identity"] += 1
            continue
        kept.add(identity)
        contract, reason = _candidate(row)
        values = {}
        if _provider(row.get("provider")) == "propline":
            for lead, counts in coverage.items():
                counts["issued"] += 1
                counts[_fresh_at(contract, index, lead) if contract else "unverified_contract"] += 1
        if contract is not None:
            values, reason, has_t24 = _measures(contract, index)
            t24["matched_physical" if has_t24 else "no_comparable_physical_t24"] += 1
        if reason:
            gaps[reason] += 1
        result = row.get("outcome")
        result = result if result in ("win", "loss", "void", "pending") else "pending"
        entry = (values, result)
        for group, label in (
            ("section", row["section"]), ("tour", _tour(row.get("tour"))),
            ("odds_band", _band(_decimal(row.get("odds")))), ("tier", _role(row, contract)),
            ("period", _period(row.get("day"))), ("source", contract[0] if contract else "unverified"),
        ):
            groups[group, label].append(entry)
        groups["overall", "all"].append(entry)
    by = defaultdict(dict)
    for (group, label), entries in sorted(groups.items()):
        by[group][label] = _group_summary(entries)
    return {
        "propline_freshness_120s": {f"T-{lead}": dict(c) for lead, c in coverage.items()},
        "method": {
            "minimum_decided": MIN_DECIDED, "closing_near_start_minutes": 90,
            "scheduled_fallback_buffer_minutes": 5, "t24_tolerance_hours": 2,
            "archive_finish_bound_allowed": True,
            "native_t24_arrays_used": False, "closing_is_observed_proxy": True,
        },
        "overall": by.pop("overall", {}).get("all", _group_summary([])),
        "groups": dict(by), "gaps": dict(sorted(gaps.items())),
        "archive_inventory": dict(sorted(inventory.items())), "t24": dict(sorted(t24.items())),
    }
