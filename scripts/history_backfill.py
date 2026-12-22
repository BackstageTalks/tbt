"""Night top-up for the automatic CDB fill: calendar days never collected.

When every eligible statistics request is done, the run loads a bounded block
of missing match days through the ordinary native history importer. The new
matches then feed the statistics queue of the following runs.
"""
from __future__ import annotations

from datetime import date, timedelta, timezone
import re
import unicodedata

BACKFILL_START = date(2016, 1, 1)
BACKFILL_END = date(2022, 5, 19)  # Later days are recorded as collected.
DAYS_PER_RUN = 80
REQUEST_RESERVE = 600  # Kept from the statistics queue; a day costs about six calls.
PROBE_DAYS = 10  # Stop the run if this many days bring no new match.


def next_block(completed_days, *, start=BACKFILL_START, end=BACKFILL_END, limit=DAYS_PER_RUN):
    """Newest missing days first; returns None when the period is complete."""
    done, days, day = set(completed_days), [], end
    while day >= start and len(days) < limit:
        if day.isoformat() not in done:
            days.append(day)
        day -= timedelta(days=1)
    return (days[-1], days[0]) if days else None


def _tokens(name):
    text = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z ]", " ", text).split()


def _key(match):
    names = [_tokens(match.player1_name), _tokens(match.player2_name)]
    if not all(names) or names[0][-1] == names[1][-1]:
        return None
    return str(match.tour).lower(), frozenset(name[-1] for name in names)


_COMMON = frozenset("atp wta itf challenger singles men women main draw qualifying open cup "
                    "tournament championships the de la of m w".split())


def _event_words(match):
    return {word for word in _tokens(match.tournament) if word not in _COMMON}


def _players(match):
    """Given names and win flag by surname, independent of player order and ID namespace."""
    return {tokens[-1]: (tokens[:-1], str(match.winner_id) == str(player))
            for tokens, player in ((_tokens(match.player1_name), match.player1_id),
                                   (_tokens(match.player2_name), match.player2_id))}


def _same_match(left, right):
    """Same winner and compatible given names; a shared surname alone is not proof."""
    a, b = _players(left), _players(right)
    return all(a[surname][1] == b[surname][1] and (
        not a[surname][0] or not b[surname][0]
        or set(a[surname][0]) & set(b[surname][0])
        or a[surname][0][0][0] == b[surname][0][0][0]) for surname in a)


def split_years(matches, block):
    """Rows of the affected years, and the rest, which the merge need not rescan."""
    years = {(block[0] - timedelta(days=2)).year, (block[1] + timedelta(days=2)).year}
    near, rest = [], []
    for match in matches:
        (near if match.scheduled_at.astimezone(timezone.utc).year in years else rest).append(match)
    return near, rest


class LegacyTwinFilter:
    """Skip a native match the CDB already holds as a legacy hist-js row.

    Legacy rows carry another player ID namespace, so the canonical merge
    cannot recognise them and would store the same match twice. They are dated
    on the first day of the event: qualifying is played before it and a long
    event runs into a second week. Inside the same ISO week, compatible names
    and the same winner are enough. Outside it the event name must agree too.
    A pair that stays undecided is listed for review and not stored.
    """

    def __init__(self, matches, *, elsewhere=(), provider_id=lambda _match: None):
        # An event already stored under another year is never added again.
        self.known = {str(value) for match in elsewhere
                      for value in (match.match_id, provider_id(match)) if value}
        self.provider_id = provider_id
        self.known_skipped = 0
        self.legacy = {}
        for match in matches:
            if str(match.match_id).startswith("hist-js:") and (key := _key(match)) is not None:
                self.legacy.setdefault(key, []).append(match)
        self.skipped = 0
        self.review = []
        self.links = {}  # legacy row without statistics -> [event ID, same player order]

    def _verdict(self, match):
        undecided = []
        for legacy in self.legacy.get(_key(match), ()):
            days = (match.scheduled_at.date() - legacy.scheduled_at.date()).days
            if not -9 <= days <= 14:
                continue
            same_week = match.scheduled_at.isocalendar()[:2] == legacy.scheduled_at.isocalendar()[:2]
            # One-week events return to the same venue the week after, where the
            # same players may meet again. Only qualifying and events of two
            # weeks can lie outside the ISO week of the legacy date.
            level = str(legacy.tournament_level).lower()
            long_event = "slam" in level or "1000" in level
            if not same_week and ("futures" in level or not (
                    (-9 if "slam" in level else -4) <= days <= (14 if long_event else 0))):
                continue
            same = _same_match(match, legacy)
            if same and (same_week or _event_words(match) & _event_words(legacy)):
                return legacy, []
            if same_week or same:
                undecided.append(legacy)
        return None, undecided

    def __call__(self, rows):
        fresh = [match for match in rows
                 if not {str(match.match_id), str(self.provider_id(match))} & self.known]
        self.known_skipped += len(rows) - len(fresh)
        kept = []
        for match in fresh:
            twin, undecided = self._verdict(match)
            event = str(self.provider_id(match) or "")
            if twin is not None:
                self.skipped += 1
                if event and (twin.stats or {}).get("p1_service_points_won") is None:
                    first = _tokens(match.player1_name)[-1] == _tokens(twin.player1_name)[-1]
                    self.links[str(twin.match_id)] = [event, int(first)]
            elif undecided:
                self.review.append({"match_id": str(match.match_id), "event_id": event,
                                    "day": match.scheduled_at.date().isoformat(),
                                    "legacy_ids": [str(row.match_id) for row in undecided]})
            else:
                kept.append(match)
        return kept
