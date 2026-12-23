"""C-039.C: bounded, identity-checked settlement evidence, not training input."""
from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import math
import random
import re
import time

from tbt.errors import ProviderError
from tbt.providers.budget import RequestBudgetExceeded
from tbt.providers.statistics import NoSupportedStatisticsError, parse_statistics
from tbt.services.engine import event_id, _match_void_reason

MAX_EVENTS = 200
MAX_SECONDS = 180  # the morning offer must not wait for a slow provider
# Owner 2026-12-22 (#2545): VOID only after repeated checks. One failed lookup is
# not enough, so automatic VOID stays off until repeats are recorded.
AUTO_VOID = False
BACKFILL_AFTER = timedelta(hours=36)
VOID_AFTER = timedelta(hours=72)
FINAL = {"finished", "completed", "ended", "ft"}
CANCELLED = {"canceled", "cancelled"}
STATS = {
    "aces": {"p1_aces", "p2_aces"},
    "most_aces": {"p1_aces", "p2_aces"},
    "double_faults": {"p1_double_faults", "p2_double_faults"},
}
MARKETS = {"match_winner", "sets", "games", *STATS}


def _time(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (ValueError, TypeError, OverflowError):
        return None


def _pending(publication, scheduled):
    if not isinstance(publication, dict):
        return False
    issued = _time(publication.get("issued_at"))
    if not issued or issued >= scheduled:
        return False
    if publication.get("publication_status") not in (None, "published"):
        return False
    if publication.get("excluded_reason") not in (None, "", "projection_result_unavailable"):
        return False
    result = publication.get("result")
    return result is None or result == {} or (
        isinstance(result, dict) and result.get("status") in {"pending", "unresolved"}
        and result.get("correct") is None
    )


def _pending_publications(row, scheduled):
    if _pending(row, scheduled):
        yield row, "match_winner"
    for pub in row.get("market_publications") or []:
        if isinstance(pub, dict) and pub.get("market") in MARKETS and _pending(pub, scheduled):
            yield pub, pub["market"]


def _players(row):
    return {str((row.get(side) or {}).get("id") or "") for side in ("player1", "player2")}


def _publication_identity(row, pub, market, scheduled):
    original = _time(row.get("original_scheduled_at")) or scheduled
    return (str(row.get("event_id") or ""), original, tuple(sorted(_players(row))), market,
            _time(pub.get("issued_at")), str(pub.get("publication_key") or ""),
            tuple(str(pub.get(field) or "") for field in
                  ("section", "selection_id", "player_id", "market_line", "ou_side", "price_contract")))


@dataclass
class SettlementAttempts:
    reasons: dict = field(default_factory=dict)
    failures: dict = field(default_factory=dict)
    cancelled: dict = field(default_factory=dict)  # provider says so for this exact event and pair


class EventCancelled(ValueError):
    """The provider lists the exact event and pair as cancelled."""


def deferred_attempts(ledger, now):
    return SettlementAttempts({key: "settlement_backfill_deferred" for key in pending_events(ledger, now)})


def pending_events(ledger, now):
    """Deduplicate eligible issued events; conflicting duplicate identities fail closed."""
    candidates, conflicted = {}, set()
    for row in ledger:
        if not isinstance(row, dict):
            continue
        scheduled = _time(row.get("scheduled_at"))
        key = str(row.get("event_id") or "")
        if not scheduled or not key or now - scheduled <= BACKFILL_AFTER:
            continue
        pubs = defaultdict(set)
        offer_priority = 2
        for pub, market in _pending_publications(row, scheduled):
            pubs[market].add(_publication_identity(row, pub, market, scheduled))
            if (pub is not row and pub.get("publication_status") == "published"
                    and isinstance(pub.get("issued_snapshot"), dict)
                    and pub["issued_snapshot"]):
                top_value_winner = market == "match_winner" and pub.get("section") in {
                    "top_daily", "value",
                }
                offer_priority = min(offer_priority, 0 if top_value_winner else 1)
        markets = set(pubs)
        if not markets:
            continue
        expected = _players(row)
        if key in candidates:
            entry = candidates[key]
            if entry["players"] != expected or entry["scheduled"] != scheduled:
                conflicted.add(key)
            entry["markets"].update(markets)
            entry["offer_priority"] = min(entry["offer_priority"], offer_priority)
            for market, identities in pubs.items():
                entry["publications"][market].update(identities)
        else:
            candidates[key] = {"row": row, "scheduled": scheduled, "players": expected,
                               "markets": markets, "publications": pubs,
                               "offer_priority": offer_priority}
    for key in conflicted:
        candidates[key]["conflicting"] = True
    return dict(sorted(candidates.items(), key=lambda item: (item[1]["scheduled"], item[0])))


def _identity(match, key, expected, now):
    return (event_id(match) == key and len(expected) == 2 and "" not in expected
            and {str(match.player1_id), str(match.player2_id)} == expected
            and bool(match.is_completed) and match.scheduled_at <= now)


def _needs_stats(match, markets):
    required = set().union(*(STATS.get(m, set()) for m in markets))
    if _match_void_reason(match):
        return set()
    missing = set()
    for field in required:
        value = (match.stats or {}).get(field)
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or not math.isfinite(value) or value < 0):
            missing.add(field)
    return missing


def _detail(provider, payload, key, entry, now):
    raw = payload.get("event", payload) if isinstance(payload, dict) else {}
    if not isinstance(raw, dict):
        raise ValueError("invalid_event_detail")
    if str(raw.get("id") or raw.get("eventId") or "") != key:
        raise ValueError("provider_event_id_mismatch")
    status = raw.get("status")
    state = str(status.get("type") or "").strip().lower() if isinstance(status, dict) else ""
    if state not in FINAL | CANCELLED:
        # The state comes from outside: keep the printed reason short and plain.
        raise ValueError("status_" + (re.sub(r"[^a-z]", "", state)[:20] or "missing"))
    home = str((raw.get("homeTeam") or {}).get("id") or "")
    away = str((raw.get("awayTeam") or {}).get("id") or "")
    if not home or home == away or {home, away} != entry["players"]:
        raise ValueError("provider_player_identity_mismatch")
    if state in CANCELLED:
        raise EventCancelled("cancelled")
    tour = str(entry["row"].get("tour") or "").lower()
    if not tour:
        raise ValueError("missing_tour")
    match = provider.normalize_match(raw, tour=tour, historical=True)
    if not _identity(match, key, entry["players"], now):
        raise ValueError("normalized_identity_or_result_unavailable")
    return match, home


def _detail_missing(match, markets):
    if match is None:
        return set(markets)
    if _match_void_reason(match):
        return set()
    out = set()
    for market, field in (("sets", "total_sets"), ("games", "total_games")):
        if market in markets:
            value = (match.stats or {}).get(field)
            if (isinstance(value, bool) or not isinstance(value, (int, float))
                    or not math.isfinite(value) or value <= 0):
                out.add(market)
    return out


LOOKUP_ERRORS = (ProviderError, NoSupportedStatisticsError, ValueError, TypeError, KeyError, AttributeError)
UNAVAILABLE = "provider_result_or_statistics_unavailable"


KNOWN_REASONS = {
    "invalid_event_detail", "provider_event_id_mismatch", "provider_player_identity_mismatch",
    "missing_tour", "normalized_identity_or_result_unavailable", "cancelled",
}


def _failure_reason(exc):
    """A bounded label for the log: no payload text, names or URLs."""
    text = str(exc)
    if isinstance(exc, ProviderError):
        code = re.search(r"HTTP (\d{3})", text)
        return "http_" + code.group(1) if code else "provider_error"
    if text in KNOWN_REASONS or re.fullmatch(r"status_[a-z]{1,20}", text):
        return text
    return "invalid_" + type(exc).__name__.lower()


def _has_winner(row):
    result = row.get("result")
    return isinstance(result, dict) and bool(str(result.get("winner_id") or "").strip())


def _is_rate_limit(exc):
    return isinstance(exc, ProviderError) and "HTTP 429" in str(exc)


def _lookup_order(pending, now):
    """Confirmed TOP/VALUE winners, other frozen publications, then the background.

    Each group keeps its time order but starts at another event every day. The
    event cap or the time limit can cut any group, so events without a result
    must not take the first places every morning.
    """
    groups = defaultdict(list)
    for item in pending.items():
        groups[item[1]["offer_priority"]].append(item)
    day, ordered = now.date().isoformat(), []
    for priority in sorted(groups):
        group = groups[priority]
        start = random.Random(f"{day}:{priority}").randrange(len(group))
        ordered += group[start:] + group[:start]
    return ordered


def collect(provider, ledger, matches, now, limit=MAX_EVENTS, max_seconds=MAX_SECONDS):
    """One attempt per call: retry waits could hold the offer past the time limit.

    A failed event is simply asked again on a later morning.
    """
    retries = getattr(provider, "retry_attempts", None)
    if retries is not None:
        provider.retry_attempts = 1
    try:
        return _collect(provider, ledger, matches, now, limit, max_seconds)
    finally:
        if retries is not None:
            provider.retry_attempts = retries


def _collect(provider, ledger, matches, now, limit, max_seconds):
    """Bound stale events and collect settlement-only evidence with the guarded client.

    The cap counts contacted events (including failed transport). attempted_events
    counts distinct events with a returned guarded API call, not budget refusals.
    At most two endpoint lookups per event (up to 400 lookups before client retries).
    """
    if not isinstance(limit, int) or not 0 <= limit <= MAX_EVENTS:
        raise ValueError("invalid settlement limit")
    pending = pending_events(ledger, now)
    by_key = defaultdict(list)
    for match in matches:
        key = event_id(match)
        if key in pending and match.is_completed:
            by_key[key].append(match)
    evidence, diag = {}, SettlementAttempts()
    reasons = diag.reasons
    attempted = contacted = budget_refused = 0
    before = provider.request_count
    budget_stopped = False
    why = {"issued": Counter(), "background": Counter()}

    def note(entry, reason):
        why["issued" if entry["offer_priority"] < 2 else "background"][reason] += 1

    def record(entry, markets, reason):
        for market in markets:
            for publication in entry["publications"][market]:
                diag.failures[publication] = reason

    deadline = time.monotonic() + max_seconds
    time_stopped = rate_limited = False
    for key, entry in _lookup_order(pending, now):
        local = by_key.get(key, [])
        if entry.get("conflicting") or (local and (
            not all(_identity(m, key, entry["players"], now) for m in local)
            or len({(m.winner_id, m.scheduled_at) for m in local}) != 1
        )):
            reasons[key] = "conflicting_identity_or_final_results"
            continue
        match = deepcopy(local[0]) if local else None
        markets = entry["markets"]
        detail_needed = _detail_missing(match, markets)
        if match is not None:
            evidence[key] = match
        if match is not None and not detail_needed and not _needs_stats(match, markets):
            reasons[key] = "stored_final_result_or_market_stats_unavailable"
            continue
        if budget_stopped or contacted >= limit:
            reasons[key] = "shared_budget_exhausted" if budget_stopped else "event_cap_reached"
            continue
        if rate_limited:
            reasons[key] = "provider_rate_limited"
            continue
        if time.monotonic() >= deadline:
            time_stopped = True
            reasons[key] = "time_limit_reached"
            continue
        if len(entry["players"]) != 2 or "" in entry["players"]:
            reasons[key] = "unverified_player_identity"
            continue
        if not re.fullmatch(r"[1-9][0-9]{0,20}", key):
            reasons[key] = "unverified_provider_event_id"
            continue
        event_before = provider.request_count
        returned_call = False
        try:
            payload = provider._get(f"/api/tennis/event/{key}", enrichment=True)
            returned_call = provider.request_count > event_before
            verified, home = _detail(provider, payload, key, entry, now)
            if match is not None:
                if (verified.winner_id, verified.scheduled_at) != (match.winner_id, match.scheduled_at):
                    reasons[key] = "conflicting_provider_final_result"
                    if returned_call:
                        record(entry, detail_needed, reasons[key])
                    continue
                # These match totals are orientation independent. Preserve
                # existing values and the exact local winner.
                still_missing = _detail_missing(verified, detail_needed)
                for market, field in (("sets", "total_sets"), ("games", "total_games")):
                    if market in detail_needed and market not in still_missing:
                        value = (verified.stats or {}).get(field)
                        if (match.stats or {}).get(field) is None and value is not None:
                            match.stats = {**(match.stats or {}), field: value}
            else:
                match = verified
                evidence[key] = match
            unresolved_detail = _detail_missing(match, markets)
            if returned_call:
                record(entry, unresolved_detail, UNAVAILABLE)
                if unresolved_detail:
                    note(entry, "score_missing")
            needed = _needs_stats(match, markets)
            if needed and time.monotonic() >= deadline:
                time_stopped = True
                reasons[key] = "time_limit_reached"
            elif needed:
                stats_before = provider.request_count
                stats_markets = {m for m in markets if STATS.get(m, set()) & needed}
                try:
                    raw_stats = provider.event_statistics(key)
                    stats_contacted = provider.request_count > stats_before
                    returned_call |= stats_contacted
                    stats = parse_statistics(raw_stats, home_is_player1=home == str(match.player1_id),
                                             only_fields=needed)
                    match.stats = {**(match.stats or {}),
                                   **{k: v for k, v in stats.items() if k in needed and v is not None}}
                    missing = _needs_stats(match, markets)
                    if stats_contacted:
                        record(entry, {m for m in stats_markets if STATS[m] & missing}, UNAVAILABLE)
                        if missing:
                            note(entry, "statistics_missing")
                except RequestBudgetExceeded:
                    raise
                except LOOKUP_ERRORS as exc:
                    if _is_rate_limit(exc):
                        rate_limited = True
                        reasons[key] = "provider_rate_limited"
                    elif provider.request_count > stats_before:
                        record(entry, stats_markets, UNAVAILABLE)
                        note(entry, "statistics_" + _failure_reason(exc))
                    else:
                        reasons[key] = "settlement_backfill_deferred"
            reasons.setdefault(key, UNAVAILABLE if any(
                pub in diag.failures for pubs in entry["publications"].values() for pub in pubs
            ) else "verified_final_result")
        except RequestBudgetExceeded:
            budget_stopped = True
            budget_refused += 1
            reasons[key] = "shared_budget_exhausted"
        except LOOKUP_ERRORS as exc:
            if _is_rate_limit(exc):
                rate_limited = True
                reasons[key] = "provider_rate_limited"
            elif isinstance(exc, EventCancelled) and match is None and not _has_winner(entry["row"]):
                # A stored final result always wins over a cancelled listing.
                for market in markets:
                    for publication in entry["publications"][market]:
                        diag.cancelled[publication] = "cancelled"
                note(entry, "cancelled")
                reasons[key] = "provider_cancelled"
            elif provider.request_count > event_before:
                record(entry, detail_needed, UNAVAILABLE)
                note(entry, _failure_reason(exc))
                reasons[key] = UNAVAILABLE
            else:
                reasons[key] = "settlement_backfill_deferred"
        finally:
            contacted += int(provider.request_count > event_before)
            attempted += int(returned_call)
    return evidence, diag, {
        "eligible_events": len(pending), "attempted_events": attempted, "contacted_events": contacted,
        "budget_refused": budget_refused, "verified_final_events": len(evidence),
        "budget_stopped": budget_stopped, "time_stopped": time_stopped,
        "rate_limited": rate_limited, "requests_used": provider.request_count - before,
        "reasons": dict(Counter(reasons.values())),
        "why_unresolved": {group: dict(counts) for group, counts in why.items()},
    }


def settlement_history(history, evidence):
    """Replace only the same proven final result, keeping conflicts visible."""
    grouped = defaultdict(list)
    for match in history:
        if event_id(match) in evidence:
            grouped[event_id(match)].append(match)
    replaced = {
        key for key, match in evidence.items()
        if all((m.winner_id, m.scheduled_at) == (match.winner_id, match.scheduled_at)
               and {m.player1_id, m.player2_id} == {match.player1_id, match.player2_id}
               for m in grouped[key] if m.is_completed)
    }
    return [m for m in history if not (event_id(m) in replaced and m.is_completed)] + [
        evidence[key] for key in replaced
    ]


def void_cancelled(records, now, attempts, *, morning_refresh=False):
    """Void still-pending publications of events the provider lists as cancelled.

    This is a confirmed state, not a failed lookup, so AUTO_VOID does not apply.
    """
    if not isinstance(attempts, SettlementAttempts):
        return 0
    return _void(records, now, attempts.cancelled, "cancelled", morning_refresh)


def void_unresolved(records, now, attempts, *, morning_refresh=False):
    """Void only still-pending publications with matching failed lookup evidence."""
    if not isinstance(attempts, SettlementAttempts):
        return 0
    return _void(records, now, attempts.failures, "void_unresolved", morning_refresh)


def _void(records, now, evidence, void_reason, morning_refresh):
    if not morning_refresh:
        return 0
    count = 0
    for row in records:
        scheduled = _time(row.get("scheduled_at"))
        if not scheduled or now - scheduled < VOID_AFTER or row.get("settlement_quarantine"):
            continue
        if void_reason == "cancelled" and _has_winner(row):
            continue  # The ledger already proves the event was played.
        for pub, market in _pending_publications(row, scheduled):
            reason = evidence.get(_publication_identity(row, pub, market, scheduled))
            if reason is None:
                continue
            result = {
                "status": "void", "reason": void_reason, "correct": None,
                "settled_at": now.isoformat(), "scheduled_at": scheduled.isoformat(),
            }
            if void_reason == "void_unresolved":
                result["unresolved_reason"] = reason
            if pub is not row:
                result.update(staked_units=0.0, return_units=0.0, profit_units=0.0)
            pub["result"] = result
            if pub.get("excluded_reason") == "projection_result_unavailable":
                pub.pop("excluded_reason", None)
            count += 1
            if void_reason == "cancelled" and not row.get("result"):
                # A fact about the event, as with a normal result. It does not
                # make an unissued match-winner pick issued.
                row["result"] = {key: value for key, value in result.items() if not key.endswith("_units")}
    return count
