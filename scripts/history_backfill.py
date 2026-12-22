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


def _surname(name):
    text = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower()
    parts = re.sub(r"[^a-z ]", " ", text).split()
    return parts[-1] if parts else ""


def _key(match):
    pair = frozenset((_surname(match.player1_name), _surname(match.player2_name)))
    if len(pair) != 2 or "" in pair:
        return None
    return str(match.tour).lower(), tuple(match.scheduled_at.isocalendar()[:2]), pair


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
    cannot recognise them and would store the same match twice.
    """

    def __init__(self, matches, *, elsewhere=(), provider_id=lambda _match: None):
        # An event already stored under another year is never added again.
        self.known = {str(value) for match in elsewhere
                      for value in (match.match_id, provider_id(match)) if value}
        self.provider_id = provider_id
        self.known_skipped = 0
        self.keys = {key for match in matches if str(match.match_id).startswith("hist-js:")
                     and (key := _key(match)) is not None}
        self.skipped = 0

    def __call__(self, rows):
        fresh = [match for match in rows
                 if not {str(match.match_id), str(self.provider_id(match))} & self.known]
        self.known_skipped += len(rows) - len(fresh)
        kept = [match for match in fresh if _key(match) not in self.keys]
        self.skipped += len(fresh) - len(kept)
        return kept
