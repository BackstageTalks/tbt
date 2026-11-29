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
