"""Anchor the service-point split to the frozen candidate after adjusting its mean."""
from functools import lru_cache
from math import isfinite

from .point_rules import STANDARD
from .point_simulation import _winner_only

# Model 7.2.3, the serving champion since 23 December 2026. Change both together
# whenever another model starts serving, otherwise the shadow stops.
CANDIDATE = "blinq-candidate-frozen-51211851463-1"
MODEL_SHA = "fa4f0d0758804b133b04b4c0a791b0b7a224a70970de838a2accbc35ccac7c5b"
# Stored cards name their own anchor, so earlier ones stay readable.
READABLE = frozenset({CANDIDATE, "blinq-candidate-frozen-45525499354-1"})


@lru_cache(maxsize=8192)
def anchored_rates(mean, candidate, best_of, deciding, rules=STANDARD):
    if not isfinite(mean) or not .01 < mean < .99 or not 0 < candidate < 1:
        raise ValueError("Invalid service mean or candidate probability")
    if candidate == .5:
        return mean, mean
    target = max(candidate, 1 - candidate)
    lo, hi = 0., min(mean - .010001, .989999 - mean)
    for _ in range(22):
        delta = (lo + hi) / 2
        points = (mean + delta, mean - delta)
        estimated = _winner_only(points, best_of, deciding, rules)
        if abs(estimated - target) < .00005:
            break
        if estimated < target:
            lo = delta
        else:
            hi = delta
    if abs(estimated - target) > .005:
        raise ValueError("Candidate outside feasible fixed-sum range")
    return points if candidate > .5 else points[::-1]


def calibrated_mean(mean, offset):
    return max(.45, min(.80, mean + offset))
