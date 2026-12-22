"""Dated copies of the provider's current ATP/WTA singles ranking lists.

The pinned ranking archives end on a fixed date. Once they are older than the
14-day limit of the rank-history classes, every rank input silently becomes
"unknown" at serving. The provider's current list is already downloaded for
player cards; this module keeps one dated copy per ISO week so the same rank
features can continue after the archive ends.

Point-in-time rule: a snapshot carries the UTC day it was fetched, is never
rewritten afterwards, and the rank-history classes only use source dates
strictly before the match day. Per-player fallback lookups are not stored: they
can return another ranking type and are refreshed irregularly.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timezone
from typing import Any, Callable, Iterable

SCHEMA = 1
SOURCE = "provider_tour_ranking_list"
MIN_ROWS = 200  # A truncated list must not replace a complete weekly list.
KEEP_WEEKS = 26  # Twelve-week momentum plus its 21-day lookup margin.
TOURS = ("atp", "wta")


def _positive(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


def add_weekly_snapshot(
    snapshots: Any, tour: str, profiles: Iterable[dict[str, Any]], fetched_at: datetime
) -> tuple[dict[str, list[dict[str, Any]]], str]:
    """Return updated snapshots and what happened; the first list of a week wins."""
    if tour not in TOURS:
        raise ValueError("tour must be atp or wta")
    if fetched_at.tzinfo is None:
        raise ValueError("fetched_at must be timezone-aware")
    source = snapshots if isinstance(snapshots, dict) else {}
    result = {
        key: [row for row in source.get(key) or [] if isinstance(row, dict)]
        for key in TOURS
    }
    day = fetched_at.astimezone(timezone.utc).date()
    week = day.isocalendar()[:2]
    for row in result[tour]:
        previous = _day(row)
        if previous is not None and previous.isocalendar()[:2] == week:
            return result, "week_already_stored"

    players: dict[str, list] = {}
    conflicts = set()
    for profile in profiles:
        player_id = str(profile.get("id") or "").strip()
        name = str(profile.get("name") or "").strip()
        rank = _positive(profile.get("rank"))
        if not player_id or not name or rank is None:
            continue
        value = [name, rank, _positive(profile.get("ranking_points")),
                 _positive(profile.get("best_rank"))]
        if player_id in players and players[player_id] != value:
            conflicts.add(player_id)
        players[player_id] = value
    for player_id in conflicts:
        players.pop(player_id)
    if len(players) < MIN_ROWS:
        return result, "rejected_incomplete_list"
    result[tour].append({
        "schema": SCHEMA, "source": SOURCE, "date": day.isoformat(), "players": players,
    })
    result[tour].sort(key=lambda row: str(row.get("date")))
    result[tour] = result[tour][-KEEP_WEEKS:]
    return result, "stored"


def _day(snapshot: dict[str, Any]) -> date | None:
    try:
        return date.fromisoformat(str(snapshot.get("date")))
    except ValueError:
        return None


def snapshot_rows(
    snapshots: Any, tour: str, name_key: Callable[[object], str]
) -> list[dict[str, Any]]:
    """Flatten valid snapshots; a name shared by two players is left unusable."""
    rows: list[dict[str, Any]] = []
    source = snapshots.get(tour) if isinstance(snapshots, dict) else None
    for snapshot in source or []:
        if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA
                or snapshot.get("source") != SOURCE
                or not isinstance(snapshot.get("players"), dict)):
            continue
        day = _day(snapshot)
        if day is None:
            continue
        valid = [
            (str(player_id), *value) for player_id, value in snapshot["players"].items()
            if isinstance(value, list) and len(value) == 4
            and name_key(value[0]) and _positive(value[1]) is not None
        ]
        names = Counter(name_key(row[1]) for row in valid)
        for player_id, name, rank, points, best in valid:
            rows.append({
                "date": day, "player_id": player_id, "name": name,
                "name_is_unique": names[name_key(name)] == 1,
                "rank": rank, "points": _positive(points), "best_rank": _positive(best),
            })
    return rows


def extend_history(history: Any, rows: Iterable[tuple[str, dict[str, Any]]]) -> int:
    """Append rows strictly newer than the whole archive; never rewrite it."""
    archive_end = max((days[-1] for days in history._dates.values() if days), default=None)
    added = 0
    for key, row in sorted(rows, key=lambda item: item[1]["date"]):
        if archive_end is not None and row["date"] <= archive_end:
            continue
        days = history._dates.setdefault(key, [])
        if days and days[-1] >= row["date"]:
            continue
        bests = history._career_best.setdefault(key, [])
        known = [value for value in (row["rank"], row["best_rank"], bests[-1] if bests else None)
                 if value is not None]
        days.append(row["date"])
        history._ranks.setdefault(key, []).append(row["rank"])
        history._points.setdefault(key, []).append(row["points"])
        bests.append(min(known))
        added += 1
    return added
