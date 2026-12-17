"""The four Admin home KPI scalars for every entitled member (#2422).

The member feed already reads every KPI input fresh on each request. Only the
global calculation is expensive, so its four scalars are reused in this process
while the *content* of those freshly read inputs is identical and no row has
left a rolling window. No writer has to cooperate or invalidate anything: a
correction, exclusion, deploy or rollback changes the content and so the key.

Formulas are untouched: this calls the same functions, in the same order, as
the Admin branch of the feed. Only scalars are retained, never result rows,
account data or credentials.
"""
from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import marshal
import math
from threading import Lock

from .dashboard_kpis import WINDOW_DAYS, _result_datetime, selected_dashboard_cards
from .entitlements import _daily_rows
from .match_status import _RUNTIME_RESULT_SOURCE_KEYS, runtime_settled_results
from .result_exclusions import apply_result_exclusions

SHARED_PLANS = frozenset({"rookie", "pro", "elite", "legend", "goat"})
# Every top-level feed field the calculation reads. A regression test fails if
# the calculation ever starts reading a field that is missing here.
KEY_FIELDS = (
    "results", *_RUNTIME_RESULT_SOURCE_KEYS, "performance_windows",
    "dashboard_model_success", "test_result_exclusions_active", "generated_at",
)
_MAX_ENTRIES = 8
_ENTRIES: OrderedDict[bytes, tuple] = OrderedDict()
_ENTRIES_LOCK = Lock()
_COMPUTE_LOCK = Lock()


def enabled(ui_config: dict | None) -> bool:
    """Published Admin switch; absent or malformed means today's behaviour."""
    dashboard = ui_config.get("dashboard") if isinstance(ui_config, dict) else None
    return isinstance(dashboard, dict) and dashboard.get("shared_home_kpis") is True


def _calculate(feed, statuses, excluded, exclusions_available, ui_config, now):
    source = dict(feed)
    source["results"] = runtime_settled_results(feed, statuses)
    source = apply_result_exclusions(source, excluded)
    if not exclusions_available:
        source["results"] = []
    cards = selected_dashboard_cards(source, ui_config, now=now)
    return cards, _valid_until(source.get("results"), now)


def _valid_until(rows, now):
    """Last instant with the same windows; a row still counts at its boundary."""
    windows = [timedelta(days=days) for days in WINDOW_DAYS]
    earliest = None
    for row in rows or []:
        scheduled = _result_datetime(row.get("scheduled_at")) if isinstance(row, dict) else None
        if scheduled is None:
            continue
        for window in windows:
            try:
                leaves = scheduled + window
            except OverflowError:
                continue
            if leaves >= now and (earliest is None or leaves < earliest):
                earliest = leaves
    return earliest


def _digest(value) -> bytes:
    # Version 2 has no reference flags, so equal content gives equal bytes.
    return sha256(marshal.dumps(value, 2)).digest()


def _slim(rows):
    """Issued rows without player profile data, which no KPI step reads.

    Results identity uses a player's id and name only. Photos, ratings and
    model metadata dominate the row size but cannot influence a KPI. A test
    records every player field read by merge and calculation.
    """
    slim = []
    for row in rows:
        if isinstance(row, dict):
            row = dict(row)
            for side in ("player1", "player2"):
                player = row.get(side)
                if isinstance(player, dict):
                    row[side] = [player.get("id"), player.get("name")]
        slim.append(row)
    return slim


def results_token(issued_results, archive) -> bytes | None:
    """Identify merged Results by their only two inputs, before merging.

    merge_settled_results() derives `results` from the issued rows and the
    archive alone. The issued rows are digested from their current content on
    every request, never recognised by object identity, and are not retained.
    The archive is identified by its stored text, which cannot change after it
    was read. None means "unknown": the caller digests the merged rows.
    """
    stored = getattr(archive, "content_digest", None)
    if not callable(stored) or not isinstance(issued_results, list):
        return None
    try:
        return _digest(_slim(issued_results)) + stored()
    except (TypeError, ValueError):
        return None


def _content_key(feed, statuses, excluded, exclusions_available, ui_config, token):
    dashboard = ui_config.get("dashboard") if isinstance(ui_config, dict) else None
    parts = [[field, field in feed, feed.get(field)] for field in KEY_FIELDS
             if field != "results" or token is None]
    return _digest([token, parts, statuses, sorted(excluded),
                    bool(exclusions_available), dashboard])


def _lookup(key, now):
    with _ENTRIES_LOCK:
        entry = _ENTRIES.get(key)
        if entry is None:
            return None
        computed_at, until, cards = entry
        if now < computed_at or (until is not None and now > until):
            return None
        _ENTRIES.move_to_end(key)
    return deepcopy(cards)


def shared_dashboard_cards(feed, statuses, excluded, exclusions_available,
                           ui_config, *, token: bytes | None = None,
                           now: datetime | None = None) -> list[dict]:
    """Exactly the Admin cards for these inputs at this moment."""
    moment = now or datetime.now(timezone.utc)
    inputs = (feed, statuses, excluded, exclusions_available, ui_config)
    try:
        key = _content_key(*inputs, token)
    except (TypeError, ValueError):
        # Content that cannot be fingerprinted is calculated, never guessed.
        return _calculate(*inputs, moment)[0]
    cards = _lookup(key, moment)
    if cards is not None:
        return cards
    with _COMPUTE_LOCK:
        # Waiting may have crossed a window boundary; use a current clock.
        moment = now or datetime.now(timezone.utc)
        cards = _lookup(key, moment)
        if cards is not None:
            return cards
        cards, until = _calculate(*inputs, moment)
        with _ENTRIES_LOCK:
            _ENTRIES[key] = (moment, until, deepcopy(cards))
            _ENTRIES.move_to_end(key)
            while len(_ENTRIES) > _MAX_ENTRIES:
                _ENTRIES.popitem(last=False)
    return cards


def with_today_values(cards: list[dict], feed: dict, daily_pick_count) -> list[dict]:
    """Add the two TODAY scalars the Admin home page derives from its full offer."""
    out = []
    for card in cards:
        if card.get("metric") == "today_picks":
            card = {**card, "value": daily_pick_count}
        elif card.get("metric") == "avg_odds" and card.get("period") == "today":
            card = {**card, "value": _today_average_odds(feed)}
        out.append(card)
    return out


def _today_average_odds(feed):
    # Mirrors dashboardDailyRows()/offerSurfaceEligible() in web/app.js.
    quotes = []
    for row in _daily_rows(feed):
        surface = str(row.get("surface") or row.get("court_surface") or "").strip().lower()
        if not surface or surface == "unknown":
            continue
        quote = row.get("odds")
        if quote is None:
            quote = (row.get("betting") or {}).get("odds")
        try:
            quote = float(quote)
        except (TypeError, ValueError):
            continue
        if math.isfinite(quote) and quote > 1:
            quotes.append(quote)
    return sum(quotes) / len(quotes) if quotes else None
