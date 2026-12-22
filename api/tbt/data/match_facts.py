"""Post-match facts carried by the daily event list, kept in provider home/away order.

The list is paid for once per day, so everything a later model may need is kept:
set durations, raw set and tie-break scores (also of unfinished matches), seeds,
first server, status code, end time, court label and tournament points. These are
observations of a finished match: they may only feed features of later matches.
"""
from __future__ import annotations

import re
from typing import Any

KEY = "_tbt_match_facts"
_PERIODS = range(1, 6)
_TEXT = re.compile(r"[^\w .,'()/&+-]")


def _int(value: Any, low: int, high: int) -> int | None:
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        value = int(value)
    return value if type(value) is int and low <= value <= high else None


def _text(value: Any, limit: int = 40) -> str | None:
    text = _TEXT.sub("", value).strip()[:limit] if isinstance(value, str) else ""
    return text or None


def _seed(value: Any) -> int | str | None:
    number = _int(value, 1, 128)
    if number is not None:
        return number
    text = _text(value, 6)  # Q, WC, LL, PR, ALT
    return text.upper() if text and text.isalpha() else None


def _pairs(home: Any, away: Any, suffix: str, high: int) -> list | None:
    if not isinstance(home, dict) or not isinstance(away, dict):
        return None
    pairs = [[_int(side.get(f"period{n}{suffix}"), 0, high) for side in (home, away)] for n in _PERIODS]
    while pairs and pairs[-1] == [None, None]:
        pairs.pop()
    return pairs or None


def facts_from_event(raw: Any) -> dict[str, Any] | None:
    """Bounded facts of one finished event; None when nothing useful is present."""
    if not isinstance(raw, dict) or not isinstance(raw.get("status"), dict):
        return None
    status = raw["status"]
    if status.get("type") != "finished":
        return None
    clock = raw.get("time") if isinstance(raw.get("time"), dict) else {}
    seconds = [_int(clock.get(f"period{n}"), 1, 8 * 3600) for n in _PERIODS]
    while seconds and seconds[-1] is None:
        seconds.pop()
    tournament = raw.get("tournament") if isinstance(raw.get("tournament"), dict) else {}
    unique = tournament.get("uniqueTournament") if isinstance(tournament.get("uniqueTournament"), dict) else {}
    season = raw.get("season") if isinstance(raw.get("season"), dict) else {}
    found = {
        "set_seconds": seconds or None,
        "set_games": _pairs(raw.get("homeScore"), raw.get("awayScore"), "", 99),
        "tiebreak_points": _pairs(raw.get("homeScore"), raw.get("awayScore"), "TieBreak", 99),
        "home_seed": _seed(raw.get("homeTeamSeed")),
        "away_seed": _seed(raw.get("awayTeamSeed")),
        "first_to_serve": _int(raw.get("firstToServe"), 1, 2),
        "status_code": _int(status.get("code"), 0, 999),
        "status_text": _text(status.get("description")),
        "end_timestamp": _int(raw.get("endTimestamp"), 1, 4_102_444_800),
        "ground_type": _text(raw.get("groundType") or unique.get("groundType")),
        "tournament_points": _int(unique.get("tennisPoints"), 1, 5000),
        "season_id": _int(season.get("id"), 1, 10**9),
    }
    found = {name: value for name, value in found.items() if value is not None}
    return {"schema": 1, **found} if set(found) - {"status_code", "status_text"} else None


def _valid(name: str, value: Any) -> bool:
    if name in {"set_games", "tiebreak_points"}:
        return (isinstance(value, list) and 0 < len(value) <= 5 and all(
            isinstance(pair, list) and len(pair) == 2
            and all(n is None or _int(n, 0, 99) is not None for n in pair) for pair in value))
    if name == "set_seconds":
        return (isinstance(value, list) and 0 < len(value) <= 5
                and all(n is None or _int(n, 1, 8 * 3600) is not None for n in value))
    if name in {"home_seed", "away_seed"}:
        return _seed(value) == value
    if name in {"status_text", "ground_type"}:
        return _text(value) == value
    return name in {"first_to_serve", "status_code", "end_timestamp", "tournament_points",
                    "season_id"} and type(value) is int and value >= 0


def compact_facts(raw: Any) -> dict[str, Any] | None:
    """Keep a stored marker, otherwise derive it from the raw event."""
    marker = raw.get(KEY) if isinstance(raw, dict) else None
    if isinstance(marker, dict) and marker.get("schema") == 1:
        clean = {name: value for name, value in marker.items() if _valid(name, value)}
        return {"schema": 1, **clean} if clean else None
    return facts_from_event(raw)
