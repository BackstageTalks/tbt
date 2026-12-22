"""Night top-up for the automatic CDB fill: calendar days never collected.

When every eligible statistics request is done, the run loads a bounded block
of missing match days through the ordinary native history importer. The new
matches then feed the statistics queue of the following runs.
"""
from __future__ import annotations

from datetime import date, timedelta, timezone
import re
import unicodedata

BACKFILL_START = date(2021, 1, 1)
BACKFILL_END = date(2022, 5, 19)  # Later days are recorded as collected.
DAYS_PER_RUN = 40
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
    return (str(match.tour).lower(), tuple(match.scheduled_at.isocalendar()[:2]),
            frozenset(name[-1] for name in names))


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
    cannot recognise them and would store the same match twice. Legacy rows of
    this period are one-week futures dated on the Monday, so one ISO week holds
    the whole event. A pair that agrees by surname only is kept for review.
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

    def __call__(self, rows):
        fresh = [match for match in rows
                 if not {str(match.match_id), str(self.provider_id(match))} & self.known]
        self.known_skipped += len(rows) - len(fresh)
        kept = []
        for match in fresh:
            candidates = self.legacy.get(_key(match), ())
            if not candidates:
                kept.append(match)
            elif any(_same_match(match, legacy) for legacy in candidates):
                self.skipped += 1
            else:
                self.review.append({"match_id": str(match.match_id),
                                    "event_id": str(self.provider_id(match) or ""),
                                    "day": match.scheduled_at.date().isoformat(),
                                    "legacy_ids": [str(row.match_id) for row in candidates]})
        return kept
