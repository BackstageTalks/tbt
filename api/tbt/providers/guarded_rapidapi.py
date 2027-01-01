"""Mandatory fail-closed adapter for one-off HTTP calls to RapidAPI providers.

Use this for probes that do not fit RapidTennisClient's fixed endpoint schema.
It shares the SAME provider-day atomic reservation ledger and minimum 300-call
headroom as the canonical TennisAPI client. No direct request is permitted.
"""
from __future__ import annotations

import os
from datetime import timedelta
import time
from urllib.parse import urlsplit

import httpx

from .api_usage_ledger import UsageSpool, payload_outcome
from .budget import RequestBudgetExceeded
from .rapidapi import (
    DEFAULT_PROVIDER_REQUEST_RESERVE,
    _enforce_provider_day_hard_stop,
    _provider_request_reserve,
)
from .shared_budget import SharedBudgetUnavailable, from_environment


class CitoReservedWindowBudget:
    """Prepay an immutable provider-window reservation, then meter attempts.

    The caller must supply the actual private atomic tag create/readback.
    No token/callback is issued when reservation fails or is ambiguous.
    A closed or exhausted token cannot be reused.
    """
    def __init__(self, cap, reset, clock, reserve_window):
        if type(cap) is not int or cap not in (2,6) or reset-clock()<=timedelta(minutes=2):
            raise SharedBudgetUnavailable("Invalid Cito free window allocation")
        if reserve_window() is not True:
            raise SharedBudgetUnavailable("Cito free window reservation unavailable")
        self.cap,self.reset,self.clock=cap,reset,clock
        self.spent=0
        self.closed=False

    def __call__(self):
        if self.closed or self.spent>=self.cap or self.clock()>=self.reset-timedelta(minutes=2):
            raise RequestBudgetExceeded("Cito prepaid allowance exhausted or expired")
        self.spent+=1

    def close(self):
        self.closed=True


class GuardedRapidApiHttp:
    # Separately subscribed free plans whose whole daily allowance is below the
    # paid-provider headroom may use a smaller, explicit per-host reserve.
    SMALL_PLAN_HOSTS = {"tennis-api-atp-wta-itf.p.rapidapi.com",
                        "tennis-atp-wta-itf-live-scores-and-point-by-point-stats.p.rapidapi.com"}
    CITO_HOST = "tennis-atp-wta-itf-live-scores-and-point-by-point-stats.p.rapidapi.com"

    def __init__(self, key: str, host: str, *, budget=None, timeout: float = 20.0,
                 provider_reserve: int | None = None):
        self.key = str(key or "").strip()
        self.host = str(host or "").strip().lower()
        if not self.key or not self.host.endswith(".p.rapidapi.com"):
            raise ValueError("A RapidAPI subscription key and approved host are required")
        if provider_reserve is not None and (
                self.host not in self.SMALL_PLAN_HOSTS or not 0 <= int(provider_reserve) <= 50):
            raise ValueError("Custom provider reserve only for approved small-plan hosts")
        if self.host == self.CITO_HOST and (not isinstance(budget,CitoReservedWindowBudget) or provider_reserve != 0):
            raise SharedBudgetUnavailable("Cito requires an explicit separately metered free-plan window reservation")
        self.provider_reserve = provider_reserve
        self.budget = budget if budget is not None else from_environment()
        if self.budget is None:
            raise SharedBudgetUnavailable("Paid RapidAPI calls require an atomic shared budget")
        self.client = (httpx.Client(timeout=timeout, trust_env=False, follow_redirects=False)
                       if self.host == self.CITO_HOST else httpx.Client(timeout=timeout))
        self._usage_spool = UsageSpool.from_environment()
        self.attempts = 0
        self.remaining = None
        self._last_request_at = 0.0

    def close(self):
        try:
            self.client.close()
        finally:
            self.budget.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def get(self, url: str, *, params=None, timeout: float | None = None):
        parts = urlsplit(url)
        if (parts.scheme != "https" or parts.netloc.lower() != self.host
                or not parts.path.startswith("/")):
            raise ValueError("Paid RapidAPI request outside configured HTTPS provider host")
        _enforce_provider_day_hard_stop()
        reserve = (self.provider_reserve if self.provider_reserve is not None
                   else _provider_request_reserve())
        if self.remaining is not None and self.remaining <= reserve:
            raise RequestBudgetExceeded("Provider remaining reserve reached")
        # Never spend without an atomic ETag-backed reservation, including
        # manual research, provider probes and retries.
        self.budget()
        # Upstream plan is limited to 6 requests/second.
        interval = 0.25 - (time.monotonic() - self._last_request_at)
        if interval > 0:
            time.sleep(interval)
        self._last_request_at = time.monotonic()
        self.attempts += 1
        options = {"params": params}
        if timeout is not None:
            options["timeout"] = timeout
        spool = self._usage_spool
        usage_id = spool.begin(parts.path, self.host) if spool else None
        status = remaining = None
        outcome = "transport"
        try:
            response = self.client.get(
                url,
                headers={
                    "X-RapidAPI-Key": self.key,
                    "X-RapidAPI-Host": self.host,
                    "Accept": "application/json",
                },
                **options,
            )
            status = response.status_code
            from .quota_sample import observe
            if self.host == "tennis-api-atp-wta-itf.p.rapidapi.com":
                # Follow the collector's first-match order for duplicate credentials.
                from .quota_sample import MATCHSTAT
                account = next((slot for slot in MATCHSTAT if self.key == os.getenv(
                    "MATCHSTAT_RAPIDAPI_KEY" if slot == "Main" else "RAPIDAPI_KEY_" + slot,
                    "").strip()), None)
                observe(self.host, response, account=account)
            else:
                observe(self.host, response)
            remaining = response.headers.get("x-ratelimit-requests-remaining")
            if status == 204:
                outcome = "empty"
            elif not 200 <= status < 300:
                outcome = "http"
            elif spool is not None:
                if not response.content:
                    outcome = "empty"
                else:
                    try:
                        # The ephemeral identity uses the complete request URL
                        # so distinct URLs cannot share an unchanged witness.
                        outcome = spool.detect_unchanged(
                            self.host, url, params, response.content,
                            payload_outcome(parts.path, response.json()),
                        )
                    except ValueError:
                        outcome = "invalid_json"
        except httpx.TimeoutException:
            if self.host == "tennis-api-atp-wta-itf.p.rapidapi.com":
                from .quota_sample import matchstat_timeout
                matchstat_timeout(self.key)
            raise
        finally:
            if spool is not None:
                spool.finish(usage_id, status=status, outcome=outcome, remaining=remaining,
                             missing_header=(remaining is None) if status is not None else None)
        if self.host == self.CITO_HOST and status != 200:
            # Preserve the actual HTTP outcome even if a failed request omits
            # billing headers. This token is permanently closed on non-200.
            self.budget.close()
            return response
        try:
            if remaining is None or not str(remaining).strip().isdigit():
                raise ValueError("Missing or invalid provider quota")
            self.remaining = int(remaining)
        except (ValueError, TypeError) as exc:
            if self.host == self.CITO_HOST:
                self.budget.close()
            raise RequestBudgetExceeded(
                "Provider remaining-call header unavailable or malformed"
            ) from exc
        # Current billable attempt has already happened. Never allow another
        # request once the provider has reached the safety reserve.
        if self.remaining <= reserve and self.provider_reserve is None:
            raise RequestBudgetExceeded("Provider remaining reserve reached")
        # Small-plan hosts: keep the already-paid payload; the pre-request
        # check above blocks any further call once the reserve is reached.
        return response
