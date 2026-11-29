"""Receipt times for provider events collected during one status-worker pass.

The sidecar is deliberately ephemeral: loading an old event payload must never
make it fresh. Only the worker's live collector creates observations; raw event
payloads stay unchanged and repeated use of the same response keeps its first
receipt time.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import json
import re


class ObservedBracketEvents(dict):
    def __init__(self, clock):
        super().__init__()
        self._clock = clock
        self._observations = {}
        self._conflicted_ids = set()
        started = clock()
        self._capture_started_at = (started.astimezone(timezone.utc)
                                    if isinstance(started, datetime) and started.utcoffset() is not None
                                    else None)

    @property
    def capture_started_at(self):
        """Conservative lower bound before any HTTP response in this batch."""
        return self._capture_started_at

    @staticmethod
    def _fingerprint(value):
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)

    def __setitem__(self, key, value):
        key = str(key)
        if key in self._conflicted_ids:
            return
        captured = deepcopy(value)
        previous = self._observations.pop(key, None)
        super().__setitem__(key, captured)
        if (not re.fullmatch(r"[1-9][0-9]{0,17}", key)
                or not isinstance(captured, dict)
                or str(captured.get("id") or "") != key):
            return
        try:
            fingerprint = self._fingerprint(captured)
            if previous is not None and previous[1] == fingerprint:
                self._observations[key] = previous
                return
            observed = self._clock()
            if (not isinstance(observed, datetime) or observed.utcoffset() is None
                    or self.capture_started_at is None or observed < self.capture_started_at):
                return
            self._observations[key] = (observed.astimezone(timezone.utc), fingerprint)
        except (TypeError, ValueError, OverflowError):
            # An invalid timestamp/payload can still be inspected by the status
            # worker, but cannot attest that a frozen pick preceded the start.
            return

    def update(self, other=(), /, **kwargs):
        rows = ((key, other[key]) for key in other.keys()) if hasattr(other, "keys") else other
        for key, value in rows:
            self[key] = value
        for key, value in kwargs.items():
            self[key] = value

    def get_observed_at(self, event_id):
        key = str(event_id)
        observation = self._observations.get(key)
        if observation is None or key not in self:
            return None
        try:
            if self._fingerprint(self[key]) != observation[1]:
                return None
        except (TypeError, ValueError, OverflowError):
            return None
        return observation[0]

    def __ior__(self, other):
        self.update(other)
        return self

    def discard_conflict(self, event_id):
        """An ambiguous response cannot become certain on a later reuse."""
        key = str(event_id)
        self._conflicted_ids.add(key)
        self._observations.pop(key, None)
        super().pop(key, None)


def collect_bracket_events(events, rows):
    """Collect a single real response without choosing between conflicting IDs.

    Identical duplicates keep the first receipt. Conflicting duplicates remove
    both the payload and provenance, and the production collector quarantines
    the event for its entire lifetime. Never manufacture an ID or observation.
    """
    unique, conflicts = {}, set()
    invalid = 0
    if not isinstance(rows, (list, tuple)):
        return {"observed": 0, "conflicts": 0, "invalid_rows": 1}
    for row in rows:
        if not isinstance(row, dict):
            invalid += 1
            continue
        eid = str(row.get("id") or "")
        if not re.fullmatch(r"[1-9][0-9]{0,17}", eid):
            invalid += 1
            continue
        try:
            fingerprint = ObservedBracketEvents._fingerprint(row)
        except (TypeError, ValueError, OverflowError):
            invalid += 1
            conflicts.add(eid)
            continue
        if eid in unique and unique[eid][1] != fingerprint:
            conflicts.add(eid)
        else:
            unique[eid] = (row, fingerprint)
    for eid in conflicts:
        discard = getattr(events, "discard_conflict", None)
        if callable(discard):
            discard(eid)
        else:
            events.pop(eid, None)
    observed = 0
    for eid, (row, _) in unique.items():
        if eid not in conflicts:
            events[eid] = row
            observed += int(eid in events)
    return {"observed": observed, "conflicts": len(conflicts), "invalid_rows": invalid}
