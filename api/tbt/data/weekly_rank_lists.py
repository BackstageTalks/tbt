"""Continue the pinned ATP/WTA ranking archives with the stored weekly lists.

The archives end on 8 June 2026 (ATP) and 21 September 2026 (WTA). A list older
than 14 days counts as unknown, so without this step every ranking input is
zero. `scripts/rank_weekly.py` stores each later Monday list privately.

Rules: archive rows are never rewritten, both sources must agree on the last
shared date, and a player whose identity is not certain stays without a rank.
The rank-history classes still read only lists dated strictly before the match.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
import re
from typing import Any, Iterable

COLUMNS = ["player_id", "name", "country", "rank", "points"]
TOURS = ("atp", "wta")
MIN_ROWS = 200
MIN_SHARED = 100       # players needed to compare both sources
MIN_AGREEMENT = .95    # of them within two places on the shared date


def parse_list(payload: Any) -> tuple[str, date, list[list]]:
    """Validate one stored list; anything unclear is refused."""
    if (not isinstance(payload, dict) or payload.get("schema") != 1
            or payload.get("tour") not in TOURS or payload.get("columns") != COLUMNS):
        raise ValueError("Unknown weekly ranking list format")
    rows = payload.get("rows")
    if not isinstance(rows, list) or len(rows) < MIN_ROWS:
        raise ValueError("Incomplete weekly ranking list")
    for row in rows:
        if (not isinstance(row, list) or len(row) != 5 or type(row[0]) is not int
                or not isinstance(row[1], str) or type(row[3]) is not int or row[3] < 1
                or not (row[4] is None or type(row[4]) is int)):
            raise ValueError("Invalid weekly ranking row")
    if len({row[0] for row in rows}) != len(rows):
        raise ValueError("Duplicate player in weekly ranking list")
    return payload["tour"], date.fromisoformat(payload["date"]), rows


def _clean(name: str) -> str:
    return re.sub(r"\([^)]*\)", " ", name)  # "Name (RUS)"


def _value_on(history, key, day):
    days = history._dates.get(key) or []
    for index in range(len(days) - 1, -1, -1):
        if days[index] <= day:
            return (history._ranks[key][index], history._points[key][index]) if days[index] == day else None
    return None


def extend_history(history, tour: str, lists: Iterable[tuple[date, list[list]]], norm) -> dict:
    """Append newer lists to ``history`` in place and report what happened."""
    lists = sorted(lists, key=lambda item: item[0])
    archive_end = max((days[-1] for days in history._dates.values() if days), default=None)
    report = {"archive_end": str(archive_end) if archive_end else None, "lists_added": 0,
              "rows_added": 0, "latest_date": str(archive_end) if archive_end else None}
    if archive_end is None or not lists:
        return {**report, "status": "no_lists"}
    shared = next((rows for day, rows in lists if day == archive_end), None)
    if shared is None:
        return {**report, "status": "no_shared_date"}

    prefix = "name:" if tour == "wta" else ""
    ids_by_name = getattr(history, "_ids_by_name", {})

    def keys_of(name):
        ids = ids_by_name.get(name, ())
        if len(ids) > 1:
            return []  # two archive players share this name
        return [f"{prefix}{name}", *(f"id:{sid}" for sid in ids)]

    on_day = {}
    for key in history._dates:
        if key.startswith(prefix) and not (tour == "wta" and key.startswith("id:")):
            value = _value_on(history, key, archive_end)
            if value:
                on_day[key[len(prefix):]] = value
    listed = {row[0]: (norm(_clean(row[1])), row[3], row[4]) for row in shared}
    compared = [(rank, on_day[name][0]) for name, rank, _ in listed.values() if name in on_day]
    agree = sum(abs(a - b) <= 2 for a, b in compared) / len(compared) if compared else 0.
    report.update(shared_players=len(compared), agreement=round(agree, 4))
    if len(compared) < MIN_SHARED or agree < MIN_AGREEMENT:
        return {**report, "status": "sources_disagree"}

    by_points = defaultdict(list)
    for name, (rank, points) in on_day.items():
        if points:
            by_points[points].append((name, rank))
    taken = {name for name, _, _ in listed.values() if name in on_day}
    archive_name, refused = {}, set()
    for player, (name, rank, points) in listed.items():
        if name in on_day:
            if abs(on_day[name][0] - rank) > 10 and on_day[name][1] != points:
                refused.add(player)  # same name, another person
            else:
                archive_name[player] = name
            continue
        # "Cori Gauff" / "Coco Gauff": same place, same points, a shared name part.
        parts = {part for part in name.split() if len(part) > 2}
        same = [other for other, place in by_points.get(points, ())
                if abs(place - rank) <= 2 and other not in taken and parts & set(other.split())]
        if len(same) == 1:
            archive_name[player] = same[0]

    names = defaultdict(set)
    for day, rows in lists:
        for row in rows:
            names[norm(_clean(row[1]))].add(row[0])
    claimed = Counter(archive_name.values())
    archived = set(history._dates)  # before any weekly list adds newcomers
    for day, rows in lists:
        if day <= archive_end:
            continue
        for player, raw, _, rank, points in rows:
            name = norm(_clean(raw))
            if player in refused or not name or name == "unknown player":
                continue
            old = archive_name.get(player)
            if old is not None and claimed[old] > 1:
                continue
            keys = keys_of(old) if old is not None else []
            if len(names[name]) == 1 and name != old:
                # A name alone proves nothing: an archive player missing from the
                # shared list may be a namesake, so this rank stays unknown.
                if f"{prefix}{name}" not in archived:
                    keys = keys + [key for key in keys_of(name) if key not in keys]
            best = [history._career_best[key][-1] for key in keys if history._career_best.get(key)]
            for key in keys:
                days = history._dates.setdefault(key, [])
                if days and days[-1] >= day:
                    continue
                days.append(day)
                history._ranks.setdefault(key, []).append(rank)
                history._points.setdefault(key, []).append(points if points and points > 0 else None)
                history._career_best.setdefault(key, []).append(min([rank, *best]))
                report["rows_added"] += 1
        report["lists_added"] += 1
        report["latest_date"] = str(day)
    return {**report, "status": "extended", "renamed_players": sum(
        listed[p][0] != n for p, n in archive_name.items()), "refused_players": len(refused)}
