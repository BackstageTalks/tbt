"""C-039.C: bounded, identity-checked settlement evidence, not training input."""
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import math
import re

from tbt.errors import ProviderError
from tbt.providers.budget import RequestBudgetExceeded
from tbt.providers.statistics import NoSupportedStatisticsError, parse_statistics
from tbt.services.engine import event_id, _match_void_reason

MAX_EVENTS = 200
BACKFILL_AFTER = timedelta(hours=36)
VOID_AFTER = timedelta(hours=72)
FINAL = {"finished", "completed", "ended", "ft"}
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
        markets = {market for _, market in _pending_publications(row, scheduled)}
        if not markets:
            continue
        expected = _players(row)
        if key in candidates:
            entry = candidates[key]
            if entry["players"] != expected or entry["scheduled"] != scheduled:
                conflicted.add(key)
            entry["markets"].update(markets)
        else:
            candidates[key] = {"row": row, "scheduled": scheduled,
                               "players": expected, "markets": markets}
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


def _detail(provider, key, entry, now):
    if not re.fullmatch(r"[1-9][0-9]{0,20}", key):
        raise ValueError("unverified_provider_event_id")
    payload = provider._get(f"/api/tennis/event/{key}", enrichment=True)
    raw = payload.get("event", payload) if isinstance(payload, dict) else {}
    if not isinstance(raw, dict):
        raise ValueError("invalid_event_detail")
    if str(raw.get("id") or raw.get("eventId") or "") != key:
        raise ValueError("provider_event_id_mismatch")
    status = raw.get("status")
    if not isinstance(status, dict) or str(status.get("type") or "").lower() not in FINAL:
        raise ValueError("no_verified_final_result")
    home = str((raw.get("homeTeam") or {}).get("id") or "")
    away = str((raw.get("awayTeam") or {}).get("id") or "")
    if not home or home == away or {home, away} != entry["players"]:
        raise ValueError("provider_player_identity_mismatch")
    tour = str(entry["row"].get("tour") or "").lower()
    if not tour:
        raise ValueError("missing_tour")
    match = provider.normalize_match(raw, tour=tour, historical=True)
    if not _identity(match, key, entry["players"], now):
        raise ValueError("normalized_identity_or_result_unavailable")
    return match, home


def collect(provider, ledger, matches, now, limit=MAX_EVENTS):
    """Collect at most 200 distinct stale events using the existing paid-budget client.

    Local exact completed matches win. Returned matches are copies for settlement
    only. No CDB write, retraining, publication change, or direct HTTP bypass.
    """
    if not isinstance(limit, int) or not 0 <= limit <= MAX_EVENTS:
        raise ValueError("invalid settlement limit")
    pending = pending_events(ledger, now)
    by_key = defaultdict(list)
    for match in matches:
        key = event_id(match)
        if key in pending and match.is_completed:
            by_key[key].append(match)
    evidence, reasons = {}, {}
    attempted = 0
    budget_refused = 0
    before = provider.request_count
    budget_stopped = False
    for key, entry in pending.items():
        local = by_key.get(key, [])
        if entry.get("conflicting") or (local and (
            not all(_identity(m, key, entry["players"], now) for m in local)
            or len({(m.winner_id, m.scheduled_at) for m in local}) != 1
        )):
            reasons[key] = "conflicting_identity_or_final_results"
            continue
        match = deepcopy(local[0]) if local else None
        if match is not None:
            evidence[key] = match
        if match is not None and not _needs_stats(match, entry["markets"]):
            reasons[key] = "stored_final_result_or_market_stats_unavailable"
            continue
        if budget_stopped or attempted >= limit:
            reasons[key] = "shared_budget_exhausted" if budget_stopped else "event_cap_reached"
            continue
        if len(entry["players"]) != 2 or "" in entry["players"]:
            reasons[key] = "unverified_player_identity"
            continue
        if not re.fullmatch(r"[1-9][0-9]{0,20}", key):
            reasons[key] = "unverified_provider_event_id"
            continue
        # Only count events for which a guarded HTTP attempt really started.
        # A refusal before spending quota does not consume an event attempt.
        event_requests_before = provider.request_count
        try:
            verified, home = _detail(provider, key, entry, now)
            if match is not None:
                if (verified.winner_id, verified.scheduled_at) != (match.winner_id, match.scheduled_at):
                    reasons[key] = "conflicting_provider_final_result"
                    continue
            else:
                match = verified
                evidence[key] = match
            needed = _needs_stats(match, entry["markets"])
            if needed:
                stats = parse_statistics(provider.event_statistics(key),
                                         home_is_player1=home == str(match.player1_id),
                                         only_fields=needed)
                # Supplement missing stats only; never overwrite a verified value.
                match.stats = {**(match.stats or {}),
                               **{k: v for k, v in stats.items() if k in needed and v is not None}}
            missing = _needs_stats(match, entry["markets"])
            # Structured set/game totals come from the verified event detail.
            if not _match_void_reason(match):
                for market, field in (("sets", "total_sets"), ("games", "total_games")):
                    if market in entry["markets"]:
                        value = (match.stats or {}).get(field)
                        if (isinstance(value, bool) or not isinstance(value, (int, float))
                                or not math.isfinite(value) or value <= 0):
                            missing.add(field)
            reasons[key] = ("provider_result_or_statistics_unavailable"
                            if missing and provider.request_count > event_requests_before
                            else "verified_final_result")
        except RequestBudgetExceeded:
            budget_stopped = True
            budget_refused += 1
            reasons[key] = "shared_budget_exhausted"
        except (ProviderError, NoSupportedStatisticsError, ValueError, TypeError, KeyError, AttributeError):
            reasons[key] = ("provider_result_or_statistics_unavailable"
                            if provider.request_count > event_requests_before
                            else "settlement_backfill_deferred")
        finally:
            if provider.request_count > event_requests_before:
                attempted += 1
    return evidence, reasons, {
        "eligible_events": len(pending), "attempted_events": attempted,
        "budget_refused": budget_refused,
        "verified_final_events": len(evidence), "budget_stopped": budget_stopped,
        "requests_used": provider.request_count - before,
        "reasons": dict(Counter(reasons.values())),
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


def void_unresolved(records, now, reasons, *, morning_refresh=False):
    """Only morning reconciliation may void verified failures, never deferred work."""
    if not morning_refresh:
        return 0
    count = 0
    for row in records:
        scheduled = _time(row.get("scheduled_at"))
        key = str(row.get("event_id") or "")
        reason = reasons.get(key)
        # Explicit failed-evidence classes only. Cap/budget/deferred/unknown
        # and a successful result are not failed settlement attempts.
        eligible_failure = isinstance(reason, str) and (
            reason == "provider_result_or_statistics_unavailable"
            or reason.startswith(("conflicting_", "unverified_"))
        )
        if not scheduled or now - scheduled < VOID_AFTER or not eligible_failure:
            continue
        for pub, _ in _pending_publications(row, scheduled):
            result = {
                "status": "void", "reason": "void_unresolved",
                "unresolved_reason": reasons[key], "correct": None,
                "settled_at": now.isoformat(), "scheduled_at": scheduled.isoformat(),
            }
            if pub is not row:
                result.update(staked_units=0.0, return_units=0.0, profit_units=0.0)
            pub["result"] = result
            if pub.get("excluded_reason") == "projection_result_unavailable":
                pub.pop("excluded_reason")
            count += 1
    return count
