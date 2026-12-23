"""Night top-up for the automatic CDB fill: calendar days never collected.

When every eligible statistics request is done, the run loads a bounded block
of missing match days through the ordinary native history importer. The new
matches then feed the statistics queue of the following runs.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta, timezone
import re
import unicodedata

from tbt.data.match_facts import KEY as FACTS_KEY, facts_from_event

BACKFILL_START = date(2016, 1, 1)
BACKFILL_END = date(2022, 5, 19)  # Later days are recorded as collected.
DAYS_PER_RUN = 80
REQUEST_RESERVE = 600  # Kept from the statistics queue; a day costs about six calls.
RESCAN_FIRST = date(2025, 1, 1)
THIN_FIRST = date(2026, 10, 4)  # Older days are recorded as collected.
THIN_ROWS = 100  # A day with fewer stored matches is read once more; an ordinary day has 150 to 400.
THIN_AGE = 3  # Days; late results of younger days still arrive by the ordinary refresh.
PROBE_DAYS = 10  # Stop the run if this many days bring no new match.


def next_block(completed_days, *, start=BACKFILL_START, end=BACKFILL_END, limit=DAYS_PER_RUN):
    """Newest missing days first; returns None when the period is complete."""
    done, days, day = set(completed_days), [], end
    while day >= start and len(days) < limit:
        if day.isoformat() not in done:
            days.append(day)
        day -= timedelta(days=1)
    return (days[-1], days[0]) if days else None


def next_rescan(progress, today, *, oldest=BACKFILL_START, limit=DAYS_PER_RUN):
    """Days collected before the event facts were kept, newest first."""
    done = set(progress.get("fact_days", []))
    collected = set(progress.get("completed_days", []))
    days, day = [], today - timedelta(days=1)
    while day >= oldest and len(days) < limit:
        name = day.isoformat()
        if name not in done and (day > BACKFILL_END or name in collected):
            days.append(day)
        day -= timedelta(days=1)
    return days


def thin_block(matches, progress, today, *, limit=DAYS_PER_RUN):
    """Longest run (the newest of equal ones) of recent days that hold almost no matches and were never collected."""
    rows = Counter(match.scheduled_at.astimezone(timezone.utc).date() for match in matches
                   if not str(match.match_id).startswith("hist-js:"))
    done, best, days, day = set(progress.get("completed_days", [])), [], [], today - timedelta(days=THIN_AGE)
    while day >= THIN_FIRST:
        if day.isoformat() not in done and rows[day] < THIN_ROWS:
            days = days + [day] if len(days) < limit else [day]
            best = days if len(days) > len(best) else best
        else:
            days = []
        day -= timedelta(days=1)
    return (best[-1], best[0]) if best else None


def next_task(progress, today, matches=()):
    """Lost recent days first, then recent rescans: both serve current players. Then new days, then the rest."""
    thin = thin_block(matches, progress, today) if matches else None
    if thin:
        return "collect", thin
    recent = next_rescan(progress, today, oldest=RESCAN_FIRST)
    if recent:
        return "rescan", recent
    block = next_block(progress.get("completed_days", []))
    if block:
        return "collect", block
    older = next_rescan(progress, today)
    return ("rescan", older) if older else (None, None)


def add_missing(existing, incoming):
    """Fill only empty score values and facts of the same event; True when changed."""
    if (existing.scheduled_at != incoming.scheduled_at or existing.winner_id != incoming.winner_id
            or {existing.player1_id, existing.player2_id} != {incoming.player1_id, incoming.player2_id}):
        return False
    if existing.player1_id != incoming.player1_id:
        incoming = incoming.swapped()
    stats, payload = existing.stats or {}, existing.provider_payload or {}
    # A score is taken whole or not at all, never mixed from two sources.
    has_score = any(value is not None and "set" in name for name, value in stats.items())
    added = {} if has_score else {name: value for name, value in (incoming.stats or {}).items()
                                  if value is not None and stats.get(name) is None}
    sets = [(incoming.stats or {}).get(f"{side}_sets_won") for side in ("p1", "p2")]
    if None not in sets and sets[0] != sets[1] and (
            (sets[0] > sets[1]) != (existing.winner_id == existing.player1_id)):
        return False  # The provider's score contradicts its own winner.
    kept = payload.get(FACTS_KEY) or {}
    new_facts = {**(facts_from_event(incoming.provider_payload) or {}), **kept}
    if new_facts == kept:
        new_facts = None
    if not added and not new_facts:
        return False
    existing.stats = {**stats, **added}
    if new_facts:
        existing.provider_payload = {**payload, FACTS_KEY: new_facts}
    return True


def rescan_days(provider, matches, days, progress, *, provider_id, years, counts):
    """Re-read collected days; fill empty scores and facts, never replace or add a match.

    ``years`` and ``counts`` are updated in place, so a quota stop loses nothing.
    """
    by_event, repeated = {}, set()
    for match in matches:
        event = str(provider_id(match) or "")
        if event:
            (repeated.add(event) if event in by_event else by_event.__setitem__(event, match))
    done = set(progress.get("fact_days", []))
    counts.update(days=0, events=0, filled=0, unknown=0)
    try:
        for day in days:
            rows = [row for tour in ("atp", "wta")
                    for row in provider.matches_for_day(tour, day, historical=True)]
            for row in rows:
                event = str(provider_id(row) or "")
                known = None if event in repeated else by_event.get(event)
                counts["events"] += 1
                if known is None:
                    counts["unknown"] += 1
                elif row.is_completed and add_missing(known, row):
                    counts["filled"] += 1
                    years.add(known.scheduled_at.astimezone(timezone.utc).year)
            done.add(day.isoformat())
            counts["days"] += 1
    finally:
        progress["fact_days"] = sorted(done)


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
