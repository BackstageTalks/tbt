"""Offline-only strict ace O/U matching over frozen observations.

No network, output rows, price attachment, issuer hooks, model fitting or CDB
writes. Origin adapters take original archived native evidence, not normalized
quote tables. The daily input gate is deliberately separate from diagnostics.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re

from ace_pairing_freeze import decision_clock
import fortuna_aces_capture as fc
import fortuna_aces_quotes as fq
import propline_evening_quotes as pq
from propline_evening_odds import _norm, _price as american_price

REASONS = ("ambiguous_identity", "missing_side", "different_line", "late_capture",
           "scan_truncated", "qualified", "issued")
MARKET = "player_aces_ou"
SHA = re.compile(r"[0-9a-f]{64}\Z")
DECIMAL = re.compile(r"[0-9]{1,2}(?:[.,][0-9]{1,12})?\Z")


def line(value):
    """No float rounding, integer pushes, N+ or guessed decimal boundaries."""
    value = str(value).strip()
    if not DECIMAL.fullmatch(value):
        return None
    d = Decimal(value.replace(",", "."))
    return d.quantize(Decimal("0.1")) if d % 1 == Decimal(".5") else None


def stamp(value):
    return pq._stamp(value)


def fixture_id(row):
    return str(row.get("event_id") or "").strip()


def link_fixture(event, rows):
    """Two verified distinct participants + scheduled time, never a slug guess."""
    found = []
    for row in rows:
        if not fixture_id(row):
            continue
        mapping = pq._event_identity(event, row)
        if mapping is None or str(row["player1"]["id"]) == str(row["player2"]["id"]):
            continue
        found.append((row, mapping))
    return found


def _catalog_matches(urls, catalog_bindings, planned):
    urls = list(dict.fromkeys(u for u in urls if fc.is_detail_url(u)))
    url_set = set(urls)
    links = defaultdict(list)
    for binding in catalog_bindings:
        if isinstance(binding, dict) and binding.get("source_url") in url_set:
            links[binding["source_url"]].append(link_fixture(binding, planned))
    matches = {url: fixture_id(m[0][0][0]) for url, m in links.items()
               if len(m) == 1 and len(m[0]) == 1}
    counts = Counter(matches.values())
    return urls, {u: m for u, m in matches.items() if counts[m] == 1}


def plan_fortuna_details(urls, catalog_bindings, planned, *, limit):
    """Prioritize discovered links with a one-to-one verified catalogue binding.

    Bindings are previously captured structured catalogue metadata, not URLs
    synthesized from names. Unmatched/conflicting links get the old diverse
    ordering. Return omitted canonical IDs internally, never public URLs/IDs.
    """
    if type(limit) is not int or not 1 <= limit <= fc.MAX_EVENTS:
        raise ValueError("invalid existing detail budget")
    urls, matches = _catalog_matches(urls, catalog_bindings, planned)
    priority = [u for u in urls if u in matches]
    selected = priority[:limit]
    if len(selected) < limit:
        selected += fc.select_diverse_urls([u for u in urls if u not in priority],
                                           limit - len(selected))
    return selected, {matches[u] for u in priority if u not in selected}


def _fortuna_native(event):
    html = fc.decode_source_html(event)
    parsed = fc.parse_detail(html, event["source_url"], stamp(event.get("captured_at")))
    if any(parsed.get(k) != event.get(k) for k in fq._REPLAY_FIELDS):
        raise ValueError("changed Fortuna evidence")
    page = fc._Detail()
    page.feed(html)
    page.close()
    for i, card in enumerate(page.cards):
        if not card["expanded"] or fc.market_kind(card["label"]) != MARKET:
            continue
        label = fc.norm(card["label"])
        players = [p for p in parsed["players"]
                   if re.search(r"(?<!\w)" + re.escape(fc.norm(p)) + r"(?!\w)", label)]
        if len(players) != 1:
            yield None, "", "", None, None, False
            continue
        groups = defaultdict(list)
        for value in card["outcomes"]:
            raw = json.loads(value)
            if not isinstance(raw, dict):
                raise ValueError("invalid Fortuna outcome")
            mid = raw.get("marketId")
            if not isinstance(mid, str) or not fc.MARKET_ID.fullmatch(mid):
                raise ValueError("invalid Fortuna market identity")
            groups[mid].append(raw)
        for mid, raw_group in groups.items():
            ids = [r.get("id") for r in raw_group]
            group_ok = (len(raw_group) <= 2 and
                        all(isinstance(ident, str) and ident.strip() for ident in ids)
                        and len(set(ids)) == len(ids))
            for raw in raw_group:
                selection = fc.LINE.fullmatch(fc.norm(raw.get("longName")))
                if not selection:
                    continue
                side = "over" if selection[1] in ("+", "viac ako", "over") else "under"
                yield (players[0], ("fortuna_sk", "fortuna_sk"), (i, mid), side,
                       line(selection[2]), group_ok and raw.get("displayType") == "OPEN"
                       and fq._price(raw.get("odds")) is not None)


def _propline_native(event):
    raw = event["provider_raw_event"]
    ident = str(event.get("event_id") or "")
    original = json.dumps(raw, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":")).encode("utf-8")
    if (not ident.isdecimal() or str(raw.get("id") or "") != ident
            or event.get("players") != [raw.get("home_team"), raw.get("away_team")]
            or event.get("source_url") not in {pq.SOURCE_URL, pq.event_odds_url(ident)}
            or stamp(raw.get("commence_time") or raw.get("start_time")) != stamp(event["scheduled_at"])
            or hashlib.sha256(original).hexdigest() != event.get("source_sha256")):
        raise ValueError("changed PropLine evidence")
    books = raw.get("bookmakers") or []
    names = [str(b.get("key") or b.get("title") or "").strip().casefold() for b in books]
    counts = Counter(names)
    captured = stamp(event["captured_at"])
    for book, name in zip(books, names):
        if not name or counts[name] != 1 or name in pq.FANTASY:
            continue
        for i, market in enumerate(book.get("markets") or []):
            if market.get("key") != "player_aces":
                continue
            update = market.get("last_update")
            updated = stamp(update)
            time_ok = update in (None, "") or updated is not None and updated <= captured
            for raw_outcome in market.get("outcomes") or []:
                side = str(raw_outcome.get("name") or "").strip().casefold()
                if side not in ("over", "under"):
                    continue
                player = raw_outcome.get("description")
                slots = [p for p in event["players"] if _norm(p) == _norm(player)]
                yield (slots[0] if len(slots) == 1 else None, ("propline", name), i, side,
                       line(raw_outcome.get("point")), time_ok and
                       american_price(raw_outcome.get("price")) is not None)


def _scan(event, fixture, mapping, contract, counts, *, can_qualify):
    match_id = fixture_id(fixture)
    player_id, target_line = contract
    adapter = {"fortuna_sk": _fortuna_native, "propline": _propline_native}[event["provider"]]
    try:
        native = list(adapter(event))  # never accept a partially decoded record
    except (AttributeError, KeyError, TypeError, ValueError, OSError, EOFError, OverflowError):
        return False

    by_key = defaultdict(lambda: defaultdict(list))
    for player, source, native_market, side, exact, usable in native:
        matches = [j for j, p in enumerate(event["players"]) if pq._same_person(player, p)]
        if len(matches) != 1:
            counts["ambiguous_identity"].add(match_id)
            continue
        selected = fixture["player" + str(mapping[matches[0]] + 1)]
        if str(selected["id"]) != player_id or exact is None:
            continue
        # The source contains provider AND bookmaker. The same canonical key
        # cannot borrow a side from another bookmaker, native market or capture.
        key = (match_id, player_id, MARKET, exact, source, stamp(event["captured_at"]))
        by_key[key][native_market].append((side, usable))
    if not by_key:
        counts["missing_side"].add(match_id)
        return True
    qualified = False
    sides_by_group = defaultdict(set)
    for key, native_groups in by_key.items():
        exact = key[3]
        valid_groups = 0
        for group, sides in native_groups.items():
            observed = {side for side, valid in sides if valid}
            sides_by_group[key[4], group].update((exact, s) for s in observed)
            if len(sides) == 2 and observed == {"over", "under"}:
                valid_groups += 1
        if exact == target_line:
            if len(native_groups) == 1 and valid_groups == 1:
                qualified = True
            else:
                counts["missing_side"].add(match_id)
        elif valid_groups:
            counts["different_line"].add(match_id)
    for observations in sides_by_group.values():
        overs = {d for d, s in observations if s == "over"}
        unders = {d for d, s in observations if s == "under"}
        if overs and unders and (target_line in (overs ^ unders) or not (overs & unders)):
            counts["different_line"].add(match_id)
    if qualified and can_qualify:
        counts["qualified"].add(match_id)
    return True


def _report_gate(provider, report, *, day, as_of):
    """Re-use, never weaken, the operational completeness/freshness checks."""
    module = {"propline": pq, "fortuna_sk": fq}[provider]
    try:
        return {id(e) for e in module.validated_events(report, betting_day=day, now=as_of)}
    except (AttributeError, KeyError, TypeError, ValueError, OSError, EOFError, OverflowError):
        return set()


def _fortuna_scan_inventory(scan, report, *, day):
    """Prove detail-budget omission separately from missing identity evidence."""
    if not isinstance(scan, dict) or scan.get("day", day) != day:
        return None
    if scan.get("completed_at") and report.get("completed_at") != scan["completed_at"]:
        return None
    urls, opened, limit = scan.get("urls"), scan.get("scanned_urls"), scan.get("limit")
    if (type(limit) is not int or not 1 <= limit <= fc.MAX_EVENTS
            or not isinstance(urls, list) or not isinstance(opened, list)
            or not all(fc.is_detail_url(url) for url in urls + opened)
            or len(urls) != len(set(urls)) or len(opened) != len(set(opened))
            or not set(opened) <= set(urls) or len(opened) > limit
            or type(report.get("detail_requests")) is not int
            or type(report.get("candidate_urls")) is not int
            or len(opened) != report.get("detail_requests")
            or len(urls) != report.get("candidate_urls")):
        return None
    default_order = fc.select_diverse_urls(urls, limit)
    proven = opened == default_order[:len(opened)]
    # An unvisited URL is attributed to the cap only once every historically
    # scheduled detail slot is filled. A short run retains explicit unknowns.
    outside_cap = len(urls) - len(default_order) if proven and len(opened) == len(default_order) else None
    inside_not_opened = len(default_order) - len(opened) if proven else None
    errors = report.get("errors") or []
    within = set(default_order) - set(opened)
    logged_deadline = any(isinstance(err, dict) and isinstance(err.get("url"), str) and err["url"] in within
                          and err.get("reason") == "capture_time_budget_exceeded"
                          for err in errors)
    return urls, set(opened), {
        "discovered_urls": len(urls), "opened_details": len(opened),
        "not_opened": len(urls) - len(opened), "detail_limit": limit,
        "historical_order_verified": proven, "excluded_by_detail_cap": outside_cap,
        "not_opened_inside_cap": inside_not_opened,
        "detail_deadline_observed": bool(proven and logged_deadline),
    }


def audit_day(bundle):
    """Exact daily shadow result; input archive receipt is independently verified upstream."""
    day = date.fromisoformat(bundle["day"]).isoformat()
    as_of = stamp(bundle["as_of"])
    if as_of is None or not decision_clock(day, as_of):
        raise ValueError("missing betting-day decision timestamp")
    counts = {reason: set() for reason in REASONS}
    planned = bundle["planned"]
    if not isinstance(planned, list) or not all(isinstance(row, dict) for row in planned):
        raise ValueError("invalid frozen offer")
    candidate_ids = Counter(fixture_id(row) for row in planned)
    contracts = {}
    for row in planned:
        if (row.get("market") != "aces" or row.get("issued_at") or row.get("published_at")
                or row.get("publication_status") == "published"):
            continue
        match_id = fixture_id(row)
        start = stamp(row.get("scheduled_at"))
        if not match_id or not start or candidate_ids[match_id] != 1:
            if match_id:
                counts["ambiguous_identity"].add(match_id)
            continue
        if start <= as_of:
            counts["late_capture"].add(match_id)
            continue
        if pq._betting_day(start) != day:
            continue
        try:
            contract = fq._model_contract(row)
        except (AttributeError, TypeError, ValueError, OverflowError):
            contract = None
        if contract:
            normalized = line(contract.get("market_line"))
            ids = [str((row.get(slot) or {}).get("id") or "") for slot in ("player1", "player2")]
            player = str(contract.get("selection_id") or "")
            if normalized is not None and player and ids.count(player) == 1:
                contracts[match_id] = (player, normalized)
            else:
                counts["ambiguous_identity"].add(match_id)

    incomplete = set()
    exact_scan = False
    priority_replay = None
    scan_budget = None
    for provider in ("propline", "fortuna_sk"):
        record = bundle.get("sources", {}).get(provider)
        if not isinstance(record, dict):
            incomplete.add(provider)
            continue
        report = record.get("report")
        if not isinstance(report, dict):
            incomplete.add(provider)
            continue
        validated = _report_gate(provider, report, day=day, as_of=as_of)
        try:
            complete = (pq if provider == "propline" else fq)._valid_report(
                report, betting_day=day, now=as_of)
        except (AttributeError, KeyError, TypeError, ValueError):
            complete = False
        if not complete:
            incomplete.add(provider)
        events = report.get("events_in_target_window")
        if not isinstance(events, list) or not all(isinstance(e, dict) for e in events):
            incomplete.add(provider)
            continue
        native_ids = Counter(str(e.get("event_id") or "") for e in events)
        links = [(event, link_fixture(event, planned)) for event in events]
        reverse = Counter(fixture_id(row) for _, matches in links for row, _ in matches)
        for event, matches in links:
            for fixture, mapping in matches:
                match = fixture_id(fixture)
                if match not in contracts:
                    continue
                if len(matches) != 1 or reverse[match] != 1 or native_ids[str(event.get("event_id") or "")] != 1:
                    counts["ambiguous_identity"].add(match)
                    continue
                captured = stamp(event.get("captured_at"))
                source_start = stamp(event.get("scheduled_at"))
                canonical_start = stamp(fixture.get("scheduled_at"))
                if not captured or captured > as_of or captured >= min(source_start, canonical_start):
                    counts["late_capture"].add(match)
                    continue
                if event.get("provider") != provider or not _scan(
                        event, fixture, mapping, contracts[match], counts,
                        can_qualify=id(event) in validated):
                    incomplete.add(provider)
        if provider == "fortuna_sk" and "detail_scan" in record:
            scan = record["detail_scan"]
            inventory = _fortuna_scan_inventory(scan, report, day=day)
            if inventory is not None:
                urls, scanned, scan_budget = inventory
                # A legacy archive's `bindings` are parsed from opened
                # DETAILS, so feeding them into catalogue prioritization
                # would use hindsight. Only a separate, archived pre-detail
                # `catalog_bindings` input can support the counterfactual.
                catalog = scan.get("catalog_bindings")
                exact_scan = (scanned == set(urls) and report.get("coverage_truncated") is not True)
                if isinstance(catalog, list) and catalog:
                    _, matches = _catalog_matches(urls, catalog, planned)
                    if report.get("coverage_truncated") is True and set(urls) - scanned <= matches.keys():
                        exact_scan = True
                    prioritized, _ = plan_fortuna_details(urls, catalog, planned, limit=scan["limit"])
                    priority_replay = {
                        "planned_matches_with_unique_catalog_binding": len(set(matches.values())),
                        "planned_matches_scanned_original": len(scanned & matches.keys()),
                        "planned_matches_at_same_limit_with_priority": len(set(prioritized) & matches.keys()),
                    }
                    if report.get("coverage_truncated") is True:
                        counts["scan_truncated"].update(
                            match for url, match in matches.items()
                            if url not in scanned and match in contracts)
    # Caller supplies a read-back verified immutable daily ledger extract,
    # already restricted to ESÁ. This code never synthesizes issued from picks.
    issued = bundle.get("issued", {})
    issued_known = (isinstance(issued, dict)
                    and bool(SHA.fullmatch(str(issued.get("verified_ledger_sha256", ""))))
                    and isinstance(issued.get("match_ids"), list)
                    and all(isinstance(i, str) and i.strip() for i in issued["match_ids"]))
    if issued_known:
        counts["issued"].update(issued["match_ids"])
    result = {k: len(v) for k, v in counts.items()}
    result["issued"] = result["issued"] if issued_known else None
    result.update(day=day, qualification_complete=not incomplete,
                  incomplete_sources=sorted(incomplete), incremental_provider_requests=0,
                  scan_truncated_exact=exact_scan, fortuna_priority_replay=priority_replay,
                  fortuna_detail_budget=scan_budget)
    if not result["scan_truncated_exact"]:
        result["scan_truncated"] = None
    return result


def summarize(week, *, first_day):
    """Seven specific daily slots, never treat absent/incomplete evidence as zero."""
    first = date.fromisoformat(first_day)
    days = [(first + timedelta(days=i)).isoformat() for i in range(7)]
    by_day = {item["day"]: item for item in week}
    if len(week) != len(by_day) or set(by_day) - set(days):
        raise ValueError("duplicate or out-of-window betting day")
    daily = [by_day.get(day, {"day": day, "status": "missing_frozen_evidence"}) for day in days]
    confirmed = sum(row.get("qualified", 0) >= 3 for row in daily)
    unknown = sum(not row.get("qualification_complete") and row.get("qualified", 0) < 3
                  for row in daily)
    return {"days": daily, "days_ge_3_confirmed": confirmed, "days_unknown": unknown,
            "days_ge_3_exact": None if unknown else confirmed, "incremental_provider_requests": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first-day", required=True)
    parser.add_argument("frozen_inputs", nargs="*", type=Path)
    args = parser.parse_args()
    daily = [audit_day(json.loads(path.read_text(encoding="utf-8"))) for path in args.frozen_inputs]
    print(json.dumps(summarize(daily, first_day=args.first_day), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
