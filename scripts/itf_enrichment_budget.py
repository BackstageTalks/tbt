"""Per-run paid ITF allowance subordinate to the existing provider budget."""
from __future__ import annotations

from contextlib import contextmanager
import os

from tbt.providers.shared_budget import ITF_CANDIDATE
from tbt.providers.budget import RequestBudgetExceeded
from tbt.tour_scope import match_is_itf_like


class ItfEnrichmentCapReached(Exception):
    """The additive ITF queue cannot spend additional requests this run."""


def itf_enrichment_max() -> int:
    try:
        cap = int(os.getenv("BLINQ_ITF_ENRICH_MAX", "1500"))
    except ValueError as exc:
        raise ValueError("BLINQ_ITF_ENRICH_MAX must be an integer in 0..12000") from exc
    if not 0 <= cap <= 12000:
        raise ValueError("BLINQ_ITF_ENRICH_MAX must be an integer in 0..12000")
    return cap


def split_enrichment_priority(candidates):
    """Stable partition: keep all original non-ITF priorities ahead of ITF."""
    regular, itf = [], []
    for match in candidates:
        (itf if match_is_itf_like(match) else regular).append(match)
    return regular, itf


class ItfEnrichmentBudget:
    """Place a stricter ceiling on real calls, including any provider retries."""

    def __init__(self, maximum: int):
        self.maximum = maximum
        self.requests = 0

    @contextmanager
    def for_candidate(self, provider, match):
        if not match_is_itf_like(match):
            yield
            return
        before = provider.request_count
        remaining = self.maximum - self.requests
        if remaining <= 0:
            raise ItfEnrichmentCapReached
        original_limit = provider.request_limit
        itf_limit = before + remaining
        # A tie belongs to the original limit, including its ordinary stop path.
        is_stricter = original_limit is None or itf_limit < original_limit
        if is_stricter:
            provider.request_limit = itf_limit
        token = ITF_CANDIDATE.set(True)
        try:
            yield
        except RequestBudgetExceeded as exc:
            if (is_stricter and provider.request_count >= itf_limit
                    and str(exc) == "Per-run request limit exhausted"):
                raise ItfEnrichmentCapReached from exc
            raise
        finally:
            ITF_CANDIDATE.reset(token)
            self.requests += provider.request_count - before
            provider.request_limit = original_limit
