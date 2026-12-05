"""One bounded recovery probe for post-match extras publication."""


def extras_yield_guard_enabled(*, mode, publish, hourly_phase):
    """Reuse the paid-yield stop for every scheduled or manual CDB extras write."""
    return mode == "extras" and (publish or hourly_phase == "fallback")


def _cohort(match):
    # Provider coverage can differ between tours and tournament weeks.
    day = match.scheduled_at.date()
    return str(match.tour or "").lower(), day.isocalendar()[:2]


class HourlyExtrasQueue:
    def __init__(self, candidates, target):
        self.candidates = candidates
        self.target = target
        self.sampled = set()
        self.blocked = set()
        self.calls_at_rotation = 0
        self.gains_at_rotation = 0
        self.stopped = False

    def __iter__(self):
        # Keep the existing newest-season/verified-identity order.
        for match in self.candidates:
            if self.stopped:
                break
            cohort = _cohort(match)
            if cohort in self.blocked:
                continue
            self.sampled.add(cohort)
            yield match

    def observe(self, calls, gains):
        sample_calls = calls - self.calls_at_rotation
        sample_gains = gains - self.gains_at_rotation
        if sample_calls < 100 or sample_gains >= sample_calls * self.target:
            return
        if self.blocked:
            self.stopped = True
            return
        # Exclude every sampled tour/week for this run. The next eligible
        # rows form one fresh sample inside the original shared allowance.
        self.blocked = set(self.sampled)
        self.calls_at_rotation = calls
        self.gains_at_rotation = gains
