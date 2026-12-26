"""Ask last for matches of events the provider has no statistics for.

Coverage is decided per event: in stored responses of ITF qualifying, 91 % of
tournament days were either complete or completely empty. The verdict comes from
the markers already saved in the CDB plus the answers of the running queue. It
only changes the order: a deferred match keeps no new marker. Once nothing better
is left, a small sample is asked; only that event day follows if the sample finds
statistics (23 Dec 2026: 1,087 of 1,087 such requests came back empty).
"""
from __future__ import annotations

from collections import defaultdict, deque
from datetime import timedelta

DAY_MISSES = 2  # Empty answers without one hit before the rest of an event day is deferred.
EVENT_MISSES = 3  # The same for the whole event.
MONTH_MISSES = 40  # The same for a whole level in one month.
PROBE = 20  # Deferred matches asked per run while none of them has statistics.
SETTLED_AFTER = timedelta(days=7)  # Fresh matches may still receive statistics.
EMPTY = "empty_whole_match_statistics"


def _answer(match):
    """True for statistics, False for a verified empty answer, None otherwise."""
    marker = (match.provider_payload or {}).get("_tbt_statistics")
    if not isinstance(marker, dict):
        return None
    if marker.get("reason") == EMPTY:
        return False
    return True if marker.get("status") in {"available", "ok"} else None


def _groups(match):
    qualifying = "qualif" in f"{match.tournament} {match.round_name}".lower()
    event = str(match.tournament_id or match.tournament)
    level = str(match.tournament_level or "").lower()
    return ((("day", str(match.tour), event, qualifying, match.scheduled_at.date()), DAY_MISSES),
            (("event", str(match.tour), event, qualifying), EVENT_MISSES),
            (("month", str(match.tour), level, qualifying, match.scheduled_at.strftime("%Y-%m")), MONTH_MISSES))


class EmptyEventOrder:
    def __init__(self, candidates, stored, now):
        self.candidates = candidates
        self.settled_before = now - SETTLED_AFTER
        self.hits, self.misses = defaultdict(int), defaultdict(int)
        self.deferred = 0
        self.deferred_asked = 0
        self.not_asked = 0
        self.ordinary_scan_complete = False
        for match in stored:
            self._learn(match)

    def _learn(self, match):
        answer = _answer(match)
        if answer is None or match.scheduled_at > self.settled_before:
            return
        for key, _limit in _groups(match):
            (self.hits if answer else self.misses)[key] += 1

    def _hopeless(self, match):
        return match.scheduled_at <= self.settled_before and any(
            not self.hits[key] and self.misses[key] >= limit for key, limit in _groups(match))

    def __iter__(self):
        later = []
        for match in self.candidates:
            if self._hopeless(match):
                later.append(match)
                self.deferred += 1
                continue
            yield match
            self._learn(match)
        self.ordinary_scan_complete = True
        # Spread the fixed discovery budget across event days. A positive
        # response only releases its own tour/event/draw/day, never a month.
        groups = defaultdict(deque)
        for match in later:
            groups[_groups(match)[0][0]].append(match)
        pending = deque(groups.values())
        recovered = []
        for _ in range(PROBE):
            if not pending:
                break
            rows = pending.popleft()
            match = rows.popleft()
            before = _answer(match)
            self.deferred_asked += 1
            yield match
            if before is not True and _answer(match) is True:
                recovered.append(rows)
            elif rows:
                pending.append(rows)
        self.not_asked = sum(map(len, pending))
        for rows in recovered:
            for match in rows:
                self.deferred_asked += 1
                yield match
