"""Ask last for matches of events the provider has no statistics for.

Coverage is decided per event: in stored responses of ITF qualifying, 91 % of
tournament days were either complete or completely empty. The verdict comes from
the markers already saved in the CDB plus the answers of the running queue. It
only changes the order: a deferred match keeps no new marker. Once nothing better
is left, a small sample is asked; only that event day follows if the sample finds
statistics (23 Dec 2026: 1,087 of 1,087 such requests came back empty).
"""
from __future__ import annotations

from collections import Counter, defaultdict, deque
from datetime import datetime, timedelta, timezone

from tbt.tour_scope import match_is_itf_like

DAY_MISSES = 2  # Empty answers without one hit before the rest of an event day is deferred.
EVENT_MISSES = 3  # The same for the whole event.
MONTH_MISSES = 40  # The same for a whole level in one month.
PROBE = 20  # Deferred matches asked per run while none of them has statistics.
SETTLED_AFTER = timedelta(days=7)  # Fresh matches may still receive statistics.
EMPTY = "empty_whole_match_statistics"
# Internal generator marker: no match, no provider request, no cohort accounting.
TARGET_FALLBACK_BOUNDARY = object()


def priority_year(now, configured=None):
    """The match UTC year, independent of import time; roll forward automatically."""
    if configured in (None, ""):
        return now.astimezone(timezone.utc).year
    if not isinstance(configured, str) or not configured.isascii() or not configured.isdigit():
        raise ValueError("BLINQ_CDB_PRIORITY_YEAR must be a four-digit year")
    year = int(configured)
    if len(configured) != 4 or not 1900 <= year <= 2100:
        raise ValueError("BLINQ_CDB_PRIORITY_YEAR must be a four-digit year")
    return year


def selected_priority_year(now, phase, *, explicit_backfill, followup, configured=None):
    if phase not in {"day", "night"} or explicit_backfill or followup:
        return None
    return priority_year(now, configured)


def utc_year(match):
    return match.scheduled_at.astimezone(timezone.utc).year


def _answer(match):
    """True for statistics, False for a verified empty answer, None otherwise."""
    marker = (match.provider_payload or {}).get("_tbt_statistics")
    if not isinstance(marker, dict):
        return None
    if marker.get("reason") == EMPTY:
        return False
    return True if marker.get("status") in {"available", "ok"} else None


def _too_early(match):
    """An empty answer from the first days after a match is no evidence, the provider may still have added it."""
    try:
        checked = datetime.fromisoformat(match.provider_payload["_tbt_statistics"]["fetched_at"].replace("Z", "+00:00"))
        return checked < match.scheduled_at + SETTLED_AFTER
    except (KeyError, AttributeError, ValueError, TypeError):
        return False


def _groups(match):
    qualifying = "qualif" in f"{match.tournament} {match.round_name}".lower()
    event = str(match.tournament_id or match.tournament)
    level = str(match.tournament_level or "").lower()
    return ((("day", str(match.tour), event, qualifying, match.scheduled_at.date()), DAY_MISSES),
            (("event", str(match.tour), event, qualifying), EVENT_MISSES),
            (("month", str(match.tour), level, qualifying, match.scheduled_at.strftime("%Y-%m")), MONTH_MISSES))


class EmptyEventOrder:
    def __init__(self, candidates, stored, now, *, diverse_night_probe=False, stop_empty_day=False,
                 preferred_year=None, target_regular_floor=None):
        self.target_regular_floor = target_regular_floor
        self.target_discovery_before_fallback = False
        self.is_deferred_trial = False
        self._probe_all_empty = True
        self._probe_prefix_min = None
        self.candidates = candidates
        self.settled_before = now - SETTLED_AFTER
        self.hits, self.misses = defaultdict(int), defaultdict(int)
        self.policy = None
        self.cooling = set()
        self.cooldown_held = 0
        self.stop_empty_day = stop_empty_day
        self.skipped_same_day = 0
        self.empty_prefix_stop = False
        self.deferred = 0
        self.deferred_asked = 0
        self.probe_yielded = 0
        self.recovered_yielded = 0
        self.not_asked = 0
        self.ordinary_scan_complete = False
        self.diverse_night_probe = diverse_night_probe
        self.preferred_year = preferred_year
        # These are yielded discoveries, not paid attempts or persisted gains.
        self.discovery_yielded_by_cohort = Counter()
        # Reporting only: never materialize or advance a lazy candidate iterator.
        self._cohort_counts = defaultdict(Counter)
        self.eligible_cohort_counts_complete = isinstance(candidates, (list, tuple))
        self.probe_pool_classification_complete = False
        if self.eligible_cohort_counts_complete:
            for match in candidates:
                self._count_cohort(match, "eligible")
        for match in stored:
            self._learn(match)
            if stop_empty_day and match.scheduled_at <= self.settled_before and _answer(match) is False:
                marker = match.provider_payload["_tbt_statistics"]
                try:
                    checked = datetime.fromisoformat(marker["fetched_at"].replace("Z", "+00:00"))
                    if (checked >= match.scheduled_at + SETTLED_AFTER
                            and timedelta(0) <= now - checked < timedelta(days=14)):
                        self.cooling.add(_groups(match)[0][0])
                except (KeyError, AttributeError, ValueError, TypeError):
                    pass

    def _learn(self, match):
        answer = _answer(match)
        if answer is None or match.scheduled_at > self.settled_before or (answer is False and _too_early(match)):
            return
        for key, _limit in _groups(match):
            (self.hits if answer else self.misses)[key] += 1

    def has_day_hit(self, match):
        return bool(self.hits.get(_groups(match)[0][0]))

    def _hopeless(self, match):
        return match.scheduled_at <= self.settled_before and any(
            not self.hits[key] and self.misses[key] >= limit for key, limit in _groups(match))

    @staticmethod
    def _probe_cohort(match):
        return (str(match.tour or "unknown").lower(), utc_year(match))

    def _count_cohort(self, match, field):
        tour, year = self._probe_cohort(match)
        tour = tour if tour in {"atp", "wta"} else "unknown"
        lane = "itf" if match_is_itf_like(match) else "regular"
        self._cohort_counts[f"{year}:{tour}:{lane}"][field] += 1

    def cohort_diagnostics(self):
        """Aggregate candidate counts, not requests, gains or complete provider coverage."""
        fields = ("eligible", "scanned", "deferred", "cooled",
                  "prior_empty_probe_eligible", "discovery_yielded", "recovered_yielded")
        return {
            "eligible_complete": self.eligible_cohort_counts_complete,
            "ordinary_scan_complete": self.ordinary_scan_complete,
            "target_discovery_before_fallback": self.target_discovery_before_fallback,
            "probe_pool_classification_complete": self.probe_pool_classification_complete,
            "by_utc_year_tour_lane": {
                key: {field: counts[field] for field in fields}
                for key, counts in sorted(self._cohort_counts.items())
            },
        }

    def _probe_rotations(self, groups):
        if not self.diverse_night_probe:
            # One cohort: exactly the previous event-day round robin.
            return [deque([deque(groups.values())])] if groups else []
        # The source candidate iterator prioritizes players/year. Its first
        # deferred 20 can therefore all belong to one old tour/year even
        # while other cohorts remain unexplored. Rotate across available
        # tour/year cohorts first, then event days within each. Regular
        # events retain precedence over ITF and newer years start each cycle.
        cohorts = defaultdict(list)
        for rows in groups.values():
            match = rows[0]
            tour, year = self._probe_cohort(match)
            key = (year != self.preferred_year, bool(match_is_itf_like(match)), -year, tour)
            cohorts[key].append(rows)
        preferred_regular, regular, preferred_itf, itf = deque(), deque(), deque(), deque()
        for key in sorted(cohorts):
            # Prefer less-tested event days, then events/months, within each
            # cohort; stable ties retain the original ordinary priority.
            # Past legitimate misses are still honored by _hopeless.
            def evidence(rows):
                return tuple(self.misses[group] for group, _ in _groups(rows[0]))
            cohort = deque(sorted(cohorts[key], key=evidence))
            # All regular cohorts must precede every ITF cohort. A denied or
            # exhausted ITF allowance may skip or terminate the caller's loop,
            # so never spend discovery slots on ITF while regular work remains.
            # Within each scope, prefer the selected season and rotate tours.
            target = ((preferred_itf if not key[0] else itf) if key[1]
                      else (preferred_regular if not key[0] else regular))
            target.append(cohort)
        return [preferred_regular, regular, preferred_itf, itf]

    def _target_regular(self, match):
        return (self.target_regular_floor is not None
                and not match_is_itf_like(match)
                and utc_year(match) >= self.target_regular_floor)

    def __iter__(self):
        later = []
        fallback = False
        for match in self.candidates:
            if match is TARGET_FALLBACK_BOUNDARY:
                if self.target_regular_floor is None or fallback:
                    raise ValueError("Unexpected target fallback boundary")
                fallback = True
                if later:
                    self.target_discovery_before_fallback = True
                    yield from self._discover(later, PROBE)
                    later = []
                continue
            if self.target_regular_floor is not None:
                target = self._target_regular(match)
                if target and fallback:
                    raise ValueError("Target regular queue must precede fallback")
                if not target and not fallback:
                    # Lazy paid-order generators must emit an explicit marker
                    # BEFORE they suspend at a fallback candidate. Lists have
                    # no request-counter suspension and may infer the boundary.
                    if not isinstance(self.candidates, (list, tuple)):
                        raise ValueError("Missing target fallback boundary")
                    fallback = True
                    if later:
                        self.target_discovery_before_fallback = True
                        yield from self._discover(later, PROBE)
                        later = []
            if not self.eligible_cohort_counts_complete:
                self._count_cohort(match, "eligible")
            self._count_cohort(match, "scanned")
            if self._hopeless(match):
                later.append(match)
                self.deferred += 1
                self._count_cohort(match, "deferred")
                continue
            self.is_deferred_trial = False
            yield match
            self._learn(match)
        self.ordinary_scan_complete = True
        # Share the same run-wide discovery allowance with the earlier lane.
        # An empty prefix stop is honored for the entire run, not reset.
        remaining = 0 if self.empty_prefix_stop else max(0, PROBE - self.probe_yielded)
        yield from self._discover(later, remaining)

    def _discover(self, later, allowance):
        # Spread the fixed discovery budget across event days. A positive
        # response only releases its own tour/event/draw/day, never a month.
        groups = defaultdict(deque)
        previous_cooling = self.cooldown_held
        previous_siblings = self.skipped_same_day
        for match in later:
            day = _groups(match)[0][0]
            if self.policy and day in self.cooling and self.misses[day] >= 3 and not self.hits[day]:
                self.cooldown_held += 1
                self._count_cohort(match, "cooled")
                continue
            groups[day].append(match)
            self._count_cohort(match, "prior_empty_probe_eligible")
        if self.ordinary_scan_complete:
            self.probe_pool_classification_complete = True
            self.eligible_cohort_counts_complete = True
        rotations = self._probe_rotations(groups)
        recovered = []
        # Sample at least a quarter of the discovery allowance and cover
        # the first regular cohort rotation before stopping on pure misses.
        if any(rotations) and self._probe_prefix_min is None:
            self._probe_prefix_min = max(PROBE // 4, len(next(r for r in rotations if r)))
        # The first tranche may have exactly enough empty days to satisfy the
        # prefix but no remaining rotations. A later tranche must not reset it.
        if (allowance and any(rotations) and self.stop_empty_day
                and self._probe_all_empty and self._probe_prefix_min is not None
                and self.probe_yielded >= self._probe_prefix_min):
            self.empty_prefix_stop = True
            allowance = 0
        for _ in range(allowance):
            rotation = next((rotation for rotation in rotations if rotation), None)
            if rotation is None:
                break
            cohort = rotation.popleft()
            rows = cohort.popleft()
            match = rows.popleft()
            before = _answer(match)
            old_empty = (dict(match.provider_payload["_tbt_statistics"])
                         if before is False else None)
            self.deferred_asked += 1
            self.probe_yielded += 1
            self._count_cohort(match, "discovery_yielded")
            if self.diverse_night_probe:
                tour, year = self._probe_cohort(match)
                self.discovery_yielded_by_cohort[f"{tour}:{year}"] += 1
            self.is_deferred_trial = True
            yield match
            answer = _answer(match)
            # A skipped lookup can leave an old empty marker unchanged.
            fresh_empty = answer is False and old_empty != match.provider_payload["_tbt_statistics"]
            self._probe_all_empty = self._probe_all_empty and fresh_empty
            if before is not True and answer is True:
                recovered.append(rows)
            elif rows and self.stop_empty_day and fresh_empty:
                # The day was already deferred. Leave its siblings untouched
                # for a future run instead of spending more discovery slots.
                self.skipped_same_day += len(rows)
            elif rows:
                cohort.append(rows)
            if cohort:
                rotation.append(cohort)
            if (self.stop_empty_day and self._probe_all_empty
                    and self._probe_prefix_min <= self.probe_yielded < PROBE
                    and any(rotations)):
                self.empty_prefix_stop = True
                break
        self.not_asked += (self.cooldown_held - previous_cooling) + (self.skipped_same_day - previous_siblings) + sum(len(rows) for rotation in rotations
                             for cohort in rotation for rows in cohort)
        for rows in recovered:
            for match in rows:
                self.deferred_asked += 1
                self.recovered_yielded += 1
                self._count_cohort(match, "recovered_yielded")
                self.is_deferred_trial = True
                yield match
