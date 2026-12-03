"""Bounded provider discovery for the bracket's separate prediction ledger.

This does not select published offers, infer predictions, settle the main KPI,
or write storage. It reuses the worker's provider client/cache and records only
real response receipts in its ephemeral bracket collector.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import re

from tbt.providers.budget import RequestBudgetExceeded
from tbt.services.bracket import BRATISLAVA, OFFER_FIELDS, display_draws, draw_matches, native_id, tournament_key
from tbt.services.bracket_observations import collect_bracket_events


def _instant(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.astimezone(timezone.utc) if parsed.utcoffset() is not None else None
    except (TypeError, ValueError, OverflowError):
        return None


def _targets(feed, previous, now):
    today = now.astimezone(BRATISLAVA).date()
    days, future, pending = {}, set(), set()
    for field in OFFER_FIELDS:
        for row in feed.get(field) or []:
            if not isinstance(row, dict):
                continue
            fixture = row.get("fixture") if isinstance(row.get("fixture"), dict) else row
            eid = native_id(row.get("event_id") or fixture.get("event_id") or fixture.get("match_id") or row.get("id"))
            scheduled = _instant(fixture.get("scheduled_at") or row.get("scheduled_at") or row.get("start_time"))
            if eid and scheduled and scheduled > now and scheduled.astimezone(BRATISLAVA).date() == today:
                days.setdefault(today.isoformat(), set()).add(eid)
                future.add(eid)
    # History is authoritative; active copies cannot multiply a target or
    # revive a settled archived contract. A missing schedule is not invented.
    history = previous.get("prediction_history") or {}
    seen = set()
    archives = list(history.items()) if isinstance(history, dict) else []
    active = [(str(entry.get("id") or ""), entry) for entry in previous.get("tournaments") or []
              if isinstance(entry, dict)]
    # A qualifying match can be present in the draw without ever appearing
    # in the daily offer. Discover it before the next feed rollover as well.
    for edition, entry in active:
        records = (history.get(edition) or {}).get("predictions") or entry.get("predictions") or {}
        recorded_ids = {r.get("event_id") for r in records.values() if isinstance(r, dict)}
        for match in draw_matches(display_draws(entry)):
            eid = native_id(match.get("event_id"))
            if not eid or eid in recorded_ids or match.get("winner_id") or match.get("pending_slot"):
                continue
            scheduled = _instant(match.get("scheduled_at"))
            if scheduled and not now < scheduled <= now + timedelta(days=1):
                continue
            if not scheduled and entry.get("last_seen") != today.isoformat():
                continue
            day = scheduled.astimezone(BRATISLAVA).date() if scheduled else today
            days.setdefault(day.isoformat(), set()).add(eid)
            future.add(eid)
    for edition, archive in archives + active:
        if not isinstance(archive, dict) or not isinstance(archive.get("predictions"), dict):
            continue
        for key, record in archive["predictions"].items():
            identity = (edition, key)
            if identity in seen:
                continue
            seen.add(identity)
            if not isinstance(record, dict) or record.get("outcome") != "pending":
                continue
            eid = native_id(record.get("event_id"))
            scheduled = _instant(record.get("scheduled_at"))
            frozen = _instant(record.get("frozen_at"))
            if (not eid or not scheduled or not frozen or frozen > now
                    or scheduled < now - timedelta(days=7) or scheduled.astimezone(BRATISLAVA).date() > today):
                continue
            days.setdefault(scheduled.astimezone(BRATISLAVA).date().isoformat(), set()).add(eid)
            pending.add(eid)
    return days, future, pending


def _fresh(events, eid, *, require_names=False):
    event = events.get(eid)
    if not isinstance(event, dict) or native_id(event.get("id")) != eid:
        return False
    tournament = event.get("tournament")
    if (not isinstance(tournament, dict) or not isinstance(tournament.get("uniqueTournament"), dict)
            or not isinstance(event.get("season"), dict) or not tournament_key(event)):
        return False
    players = [event.get(side) for side in ("homeTeam", "awayTeam")]
    if any(not isinstance(player, dict) for player in players):
        return False
    pair = [native_id(player.get("id")) for player in players]
    if not all(pair) or pair[0] == pair[1]:
        return False
    if require_names and any(not isinstance(player.get("name"), str) or not player["name"].strip() for player in players):
        return False
    get_observed = getattr(events, "get_observed_at", None)
    observed = get_observed(eid) if callable(get_observed) else None
    return isinstance(observed, datetime) and observed.utcoffset() is not None


def _category_id(row):
    if not isinstance(row, dict):
        return ""
    nested = row.get("category") if isinstance(row.get("category"), dict) else {}
    return native_id(row.get("id") or row.get("categoryId") or row.get("category_id")
                     or nested.get("id") or nested.get("categoryId") or nested.get("category_id"))


def _state(previous, now):
    source = previous.get("discovery_state") or {}
    source = source if isinstance(source, dict) else {}
    cursors = source.get("category_cursors") or {}
    cursors = cursors if isinstance(cursors, dict) else {}
    today = now.astimezone(BRATISLAVA).date()
    lower = (now - timedelta(days=7)).astimezone(BRATISLAVA).date()
    clean = {}
    for day, cursor in cursors.items():
        try:
            parsed = date.fromisoformat(day)
        except (TypeError, ValueError):
            continue
        if lower <= parsed <= today + timedelta(days=1) and native_id(cursor):
            clean[day] = native_id(cursor)
    last_day = str(source.get("day_cursor") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", last_day):
        last_day = ""
    return {"day_cursor": last_day, "category_cursors": clean}


def discover_bracket_events(feed, previous, events, now, provider, can_request, max_category_requests=2):
    """Observe at most one calendar and two category responses per worker tick.

    Mutates only ``events`` and ``previous['discovery_state']``. The latter is
    persisted by the existing bracket CAS writer. Cursors advance only when a
    provider method is actually attempted, including errors, never on a skip.
    """
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("Bracket discovery requires an aware clock")
    now = now.astimezone(timezone.utc)
    days, future, pending = _targets(feed, previous, now)
    target_ids = future | pending
    def fresh(eid):
        return _fresh(events, eid, require_names=eid in future)
    reused = {eid for eid in target_ids if fresh(eid)}
    missing = {day: ids - reused for day, ids in days.items() if ids - reused}
    report = {"status": "no_targets", "targets": len(target_ids), "future_targets": len(future),
              "pending_targets": len(pending), "target_days": len(days), "reused": len(reused),
              "days_attempted": 0, "calendar_attempts": 0, "category_attempts": 0,
              "observed": 0, "matched": len(reused), "conflicts": 0, "invalid_rows": 0,
              "budget_skipped": False, "errors": {}}
    if not target_ids:
        return report
    if not missing:
        report["status"] = "already_observed"
        return report
    calendar, category_events = getattr(provider, "calendar_categories", None), getattr(provider, "category_events", None)
    if not callable(calendar) or not callable(category_events):
        report["status"] = "unavailable"
        return report
    limit = min(2, max(0, max_category_requests)) if type(max_category_requests) is int else 0
    if limit == 0:
        report.update(status="budget_skipped", budget_skipped=True)
        return report

    def failure(error):
        name = type(error).__name__
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", name):
            name = "ProviderFailure"
        report["errors"][name] = report["errors"].get(name, 0) + 1
        paused = isinstance(error, RequestBudgetExceeded) or name in {"SharedBudgetExhausted", "SharedBudgetUnavailable"}
        report["status"] = "budget_paused" if paused else "error"
        report["budget_skipped"] = paused
        return paused

    def permitted():
        try:
            if can_request():
                return True
        except Exception as error:
            failure(error)
            return False
        report.update(status="budget_skipped", budget_skipped=True)
        return False

    state = _state(previous, now)
    ordered_days = sorted(missing)
    chosen = next((day for day in ordered_days if day > state["day_cursor"]), ordered_days[0])
    if not permitted():
        return report
    state["day_cursor"] = chosen
    previous["discovery_state"] = state
    report["days_attempted"] = report["calendar_attempts"] = 1
    day = date.fromisoformat(chosen)
    try:
        categories = calendar(day)
        if not isinstance(categories, list):
            raise ValueError("Invalid calendar response")
    except Exception as error:
        failure(error)
        return report
    category_ids = sorted({_category_id(row) for row in categories} - {""}, key=int)
    last = int(state["category_cursors"].get(chosen) or 0)
    offset = next((i for i, cid in enumerate(category_ids) if int(cid) > last), 0)
    initial_fresh = {str(eid) for eid in events if fresh(str(eid))}
    batch = []
    report["status"] = "partial"
    for cid in (category_ids[offset:] + category_ids[:offset])[:limit]:
        if all(fresh(eid) for eid in missing[chosen]):
            break
        if not permitted():
            break
        state["category_cursors"][chosen] = cid
        report["category_attempts"] += 1
        try:
            rows = category_events(int(cid), day)
            if not isinstance(rows, list):
                raise ValueError("Invalid category response")
            # Reusing earlier rows keeps their original receipt. Comparing the
            # entire batch also quarantines contradictions across categories.
            batch.extend(rows)
            collected = collect_bracket_events(events, batch)
            report["conflicts"] = collected["conflicts"]
            report["invalid_rows"] = collected["invalid_rows"]
        except Exception as error:
            if failure(error):
                break
    observed_ids = {native_id(row.get("id")) for row in batch if isinstance(row, dict)} - {""}
    report["observed"] = sum(fresh(eid) for eid in observed_ids - initial_fresh)
    report["matched"] = sum(fresh(eid) for eid in target_ids)
    if report["status"] not in {"budget_paused", "budget_skipped"}:
        report["status"] = ("complete" if report["matched"] == len(target_ids)
                            else "error" if report["errors"] and not report["observed"] else "partial")
    return report
