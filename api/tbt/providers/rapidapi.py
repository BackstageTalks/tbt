from __future__ import annotations

import logging
import math
import os
import time
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Iterable
from zoneinfo import ZoneInfo

import httpx

from tbt.services.hourly_http_metrics import usable_payload

from ..config import Settings, settings
from ..errors import ConfigurationError, ProviderError
from .api_usage_ledger import UsageSpool, payload_outcome
from .budget import RequestBudgetExceeded
from .quota_clock import rollover_pause, rollover_pause_message
from .score import parse_event_score
from ..schemas import MatchRecord
from ..tour_scope import (doubles_scope, is_match_winner_offer_scope, is_united_cup, team_cup_tour,
                          native_itf_event_identity, match_is_native_itf_singles)
from ..match_format import exact_best_of_from_score_stats, explicit_best_of_from_event, infer_best_of
from ..utils import (
    deterministic_id,
    dig,
    first_present,
    normalize_surface,
    agreed_setting,
    event_hall_witnesses,
    surface_is_indoor,
    normalize_rate,
    parse_datetime,
    safe_int,
)

logger = logging.getLogger(__name__)

DEFAULT_PROVIDER_REQUEST_RESERVE = 500


def _enforce_provider_day_hard_stop() -> None:
    """Guard the provider's fixed UTC rollover before any paid request."""
    if rollover_pause(datetime.now(timezone.utc)):
        raise RequestBudgetExceeded(rollover_pause_message())


def _provider_request_reserve() -> int:
    raw = os.getenv(
        "BLINQ_PROVIDER_REQUEST_RESERVE",
        str(DEFAULT_PROVIDER_REQUEST_RESERVE),
    ).strip()
    try:
        reserve = int(raw)
    except ValueError as exc:
        raise ConfigurationError(
            "BLINQ_PROVIDER_REQUEST_RESERVE must be an integer"
        ) from exc
    # Never let a workflow variable weaken the production 300-request safety margin.
    if reserve < DEFAULT_PROVIDER_REQUEST_RESERVE or reserve >= 15000:
        raise ConfigurationError(
            f"BLINQ_PROVIDER_REQUEST_RESERVE must be in "
            f"{DEFAULT_PROVIDER_REQUEST_RESERVE}..14999"
        )
    return reserve


def _require_provider_remaining_header() -> bool:
    # On production Azure and paid GitHub runners, absence of the provider's
    # remaining-call header is a STOP, not permission to send more requests.
    # Tests/local mocks may omit the header; their shared quota contracts
    # are independently exercised with explicitly enabled header checks.
    if os.getenv("FUNCTIONS_WORKER_RUNTIME", "").strip():
        return True
    if (os.getenv("GITHUB_ACTIONS", "").strip().lower() == "true"
            and os.getenv("RAPIDAPI_KEY", "").strip()):
        return True
    return os.getenv(
        "BLINQ_REQUIRE_PROVIDER_RATE_LIMIT_HEADER", ""
    ).strip().lower() in {"1", "true", "yes", "on"}


def _merge_matches(*groups):
    """Import the history merge helper only for data/training flows.

    The Azure web/API runtime uses this provider for lightweight operations
    such as tournament image proxying and intentionally does not ship the
    pandas/pyarrow training stack. Keeping the history module lazy prevents
    a production import-time dependency on pandas while preserving identical
    merge semantics for history/refresh jobs, which install requirements-train.
    """
    from ..data.history_snapshot import merge_matches

    return merge_matches(*groups)


class RapidTennisClient:
    """Tennis provider adapter.

    Canonical match identity is intentionally independent of:
    - provider event ID,
    - tournament/provider table ID,
    - home/away ordering.

    This allows an upcoming fixture and its later historical representation
    to resolve to the same match_id while preventing duplicate rows caused
    by tournament remapping.

    Historical ranking values are deliberately ignored unless a provider
    guarantees point-in-time semantics. This avoids current-ranking leakage
    into historical training data.
    """

    def __init__(self, cfg: Settings = settings, *, request_budget=None) -> None:
        if not cfg.rapidapi_key:
            raise ConfigurationError(
                "RAPIDAPI_KEY is required"
            )

        self.cfg = cfg
        # Preserve existing local caps and additionally enforce the shared,
        # server-side quota when a GitHub job supplies its budget credentials.
        # Missing/incomplete credentials fail closed rather than silently
        # bypassing a partially configured shared budget.
        from .shared_budget import GLOBAL_CEILING, from_environment
        shared_reservation = from_environment()
        self._shared_reservation = shared_reservation
        if shared_reservation is not None and request_budget is not None:
            def combined_reservation(client, cfg, *, enrichment=False):
                request_budget(client, cfg, enrichment=enrichment)
                shared_reservation(client, cfg, enrichment=enrichment)
            self.request_budget = combined_reservation
        else:
            self.request_budget = shared_reservation or request_budget
        # No real environment-sourced RapidAPI credential may bypass the
        # ETag-protected ledger, including ad-hoc and historical jobs.
        # Explicit synthetic credentials used by offline unit tests are not
        # treated as a paid provider credential.
        real_key = os.getenv("RAPIDAPI_KEY", "").strip()
        if (real_key and cfg.rapidapi_key == real_key
                and self.request_budget is None):
            from .shared_budget import SharedBudgetUnavailable
            raise SharedBudgetUnavailable(
                "Unmetered RapidAPI key use forbidden: shared budget required"
            )
        self.client = httpx.Client(
            timeout=cfg.request_timeout_seconds
        )
        self._last_request_at = 0.0
        raw_max_rps = os.getenv("BLINQ_RAPIDAPI_MAX_RPS", "").strip()
        if raw_max_rps:
            try:
                max_rps = float(raw_max_rps)
            except ValueError as exc:
                raise ConfigurationError(
                    "BLINQ_RAPIDAPI_MAX_RPS must be a number in (0, 6]"
                ) from exc
            if not math.isfinite(max_rps) or max_rps <= 0 or max_rps > 6:
                raise ConfigurationError(
                    "BLINQ_RAPIDAPI_MAX_RPS must be a number in (0, 6]"
                )
            self._min_request_interval = 1.0 / max_rps
        else:
            # Preserve the historical ~1.5 rps default for runtime/live callers.
            self._min_request_interval = 0.66
        self.request_count = 0
        self.http_metrics = None
        self._usage_spool = UsageSpool.from_environment()
        # Per-client ceiling may never advertise more than the shared provider-day cap.
        self.request_limit = GLOBAL_CEILING
        # Latency-sensitive workers may opt out of retries without affecting batch jobs.
        self.retry_attempts = 5
        self.rate_limit_remaining = None
        self.missing_rate_limit_headers = 0
        self._category_cache: dict[str, list[dict[str, Any]]] = {}
        self._schedule_cache_received: dict[object, float] = {}
        self._prematch_odds_authority: dict[str, dict] = {}
        self._verified_raw_cache = None
        if os.getenv("BLINQ_TENNIS_RAW_CACHE_V2_VERIFIED") == "1":
            if self._shared_reservation is None or not real_key or cfg.rapidapi_key != real_key:
                raise ConfigurationError("Verified remote cache needs the existing shared provider guard")
            from ..services.tennis_remote_cache_client import HttpRawResponseCache
            self._verified_raw_cache = HttpRawResponseCache(
                os.getenv("BLINQ_TENNIS_RAW_CACHE_URL", ""),
                os.getenv("BLINQ_SHARED_API_BUDGET_TOKEN", ""),
            )
        self.calendar_batch_metrics = {"requests": 0, "days_cached": 0, "invalid_responses": 0}
        self._event_cache: dict[tuple[str, int], list[dict[str, Any]]] = {}
        # Provider payloads occasionally contain an impossible self-match
        # (home.id == away.id). Keep an explicit diagnostic quarantine so one
        # corrupt event cannot abort an otherwise valid historical day.
        self.historical_event_quarantine: list[dict[str, Any]] = []


    MAX_MISSING_RATE_LIMIT_HEADERS = 2

    def _tolerate_missing_remaining_header(self) -> bool:
        """A single response without the provider's remaining header no longer
        aborts a whole collection (T24 4. 12.: stopped at 71/15 000).

        Tolerated ONLY while the shared budget ledger reserves every request
        (AGENTS.md: the runtime shared budget is the source of truth) and the
        last known provider remaining count, if any, is above the reserve.
        More than MAX_MISSING_RATE_LIMIT_HEADERS consecutive misses still stop.
        """
        # Only a real shared-ledger reservation counts; a local-only budget
        # (e.g. LocalRequestBudget) does not prove global quota (review P1).
        if getattr(self, "_shared_reservation", None) is None:
            return False
        reserve = safe_int(os.getenv("BLINQ_PROVIDER_REQUEST_RESERVE", "500")) or 500
        last = getattr(self, "rate_limit_remaining", None)
        if last is not None and last <= reserve:
            return False
        self.missing_rate_limit_headers = getattr(self, "missing_rate_limit_headers", 0) + 1
        if self.missing_rate_limit_headers > self.MAX_MISSING_RATE_LIMIT_HEADERS:
            return False
        # Debit the tolerated request so the pre-request reserve guard keeps
        # working from a conservative remaining count (review P2).
        if last is not None:
            self.rate_limit_remaining = last - 1
        return True

    def close(self) -> None:
        self.client.close()
        shared = getattr(self, "_shared_reservation", None)
        if shared is not None:
            shared.close()
        cache = getattr(self, "_verified_raw_cache", None)
        if cache is not None:
            cache.close()

    def configure_runtime_fast_fail(
        self,
        *,
        timeout_seconds: float = 4.0,
        attempts: int = 1,
    ) -> None:
        """Bound latency for user-facing/serverless runtime workers.

        Batch ingestion keeps the normal retry policy. Runtime workers instead
        fail fast so a slow provider cannot outlive the HTTP gateway deadline.
        """
        timeout_seconds = max(1.0, min(15.0, float(timeout_seconds)))
        self.client.timeout = httpx.Timeout(timeout_seconds)
        self.retry_attempts = max(1, min(3, int(attempts)))

    @property
    def headers(self) -> dict[str, str]:
        return {
            "X-RapidAPI-Key": self.cfg.rapidapi_key,
            "X-RapidAPI-Host": self.cfg.rapidapi_host,
            "Accept": "application/json",
            "User-Agent": "TBT-v200/2.0",
        }

    def _throttle(self) -> None:
        elapsed = (
            time.monotonic()
            - self._last_request_at
        )
        # Some bounded runtime tests/workers construct the client via __new__
        # and intentionally skip __init__. Preserve the legacy throttle there.
        interval = getattr(self, "_min_request_interval", 0.66)

        if elapsed < interval:
            time.sleep(
                interval - elapsed
            )

    @staticmethod
    def _retry_after_seconds(value: Any) -> float | None:
        """Parse Retry-After as seconds or an HTTP-date."""
        if value is None:
            return None

        text = str(value).strip()
        if not text:
            return None

        try:
            seconds = float(text)
        except ValueError:
            seconds = None

        if seconds is not None:
            if not math.isfinite(seconds) or seconds < 0:
                return None
            return seconds

        try:
            retry_at = parsedate_to_datetime(text)
        except (TypeError, ValueError, OverflowError):
            return None

        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)

        delay = (
            retry_at.astimezone(timezone.utc)
            - datetime.now(timezone.utc)
        ).total_seconds()

        return max(delay, 0.0)

    def _record_usage_cache(self, path, payload) -> None:
        spool = getattr(self, "_usage_spool", None)
        if spool is not None:
            spool.cache(path, self.cfg.rapidapi_host, payload)

    def _get(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        enrichment: bool = False,
        optional_not_found: bool = False,
        with_receipt: bool = False,
    ) -> Any:
        url = (
            f"{self.cfg.rapidapi_base_url}"
            f"{path}"
        )

        last_error: Exception | None = None
        attempts = max(1, min(5, int(self.retry_attempts)))

        for attempt in range(attempts):
            self._throttle()
            _enforce_provider_day_hard_stop()
            # Scheduled history autofill must not borrow tomorrow's quota if the
            # runner was delayed. Normal production/runtime callers have no cutoff.
            cutoff_raw = os.getenv("BLINQ_API_AUTOFILL_STOP_AT_UTC", "").strip()
            if cutoff_raw:
                try:
                    cutoff = datetime.fromisoformat(cutoff_raw.replace("Z", "+00:00"))
                except ValueError as exc:
                    raise ConfigurationError("Invalid hourly autofill UTC cutoff") from exc
                if cutoff.tzinfo is None:
                    raise ConfigurationError("Hourly autofill cutoff requires timezone")
                if datetime.now(timezone.utc) >= cutoff.astimezone(timezone.utc):
                    raise RequestBudgetExceeded("Hourly autofill UTC cutoff reached")

            # Reserve outside the retry block: budget/storage failures fail closed.
            if self.request_limit is not None and self.request_count >= self.request_limit:
                raise RequestBudgetExceeded("Per-run request limit exhausted")
            provider_reserve = _provider_request_reserve()
            if (self.rate_limit_remaining is not None
                    and self.rate_limit_remaining <= provider_reserve):
                raise RequestBudgetExceeded(
                    f"Provider reserve reached; keeping {provider_reserve} requests unused"
                )
            if "/odds/" in path and getattr(self, "odds_attempt_limit", None) is not None:
                used = getattr(self, "odds_attempt_count", 0)
                if used >= self.odds_attempt_limit:
                    raise RequestBudgetExceeded("Recovery odds request cap reached")
                self.odds_attempt_count = used + 1
            if self.request_budget is not None:
                self.request_budget(self.client, self.cfg, enrichment=enrichment)

            status = None
            result = "transport"
            usage_outcome = "transport"
            remaining = None
            spool = getattr(self, "_usage_spool", None)
            usage_id = spool.begin(path, self.cfg.rapidapi_host) if spool else None
            try:
                self._last_request_at = time.monotonic()
                self.request_count += 1
                response = self.client.get(
                    url,
                    headers=self.headers,
                    params=params or {},
                )

                received_at = time.time() if with_receipt else None
                status = response.status_code
                from .quota_sample import observe, record_history_header
                observe(self.cfg.rapidapi_host, response)
                result = "empty" if status in {200, 204} else "http"
                usage_outcome = ("empty" if status == 204 else
                                 "unknown" if 200 <= status < 300 else "http")
                remaining = response.headers.get("x-ratelimit-requests-remaining")
                if remaining is not None:
                    self.missing_rate_limit_headers = 0
                    self.rate_limit_remaining = safe_int(remaining)
                    record_history_header(self, provider_reserve)
                    if self.rate_limit_remaining is None and _require_provider_remaining_header():
                        raise RequestBudgetExceeded("Invalid provider remaining header")
                elif _require_provider_remaining_header() and not self._tolerate_missing_remaining_header():
                    raise RequestBudgetExceeded(
                        "Provider rate-limit remaining header missing"
                    )

                if response.status_code in {204} or (optional_not_found and response.status_code == 404):
                    usage_outcome = "empty"
                    return ({}, received_at) if with_receipt else {}

                if response.status_code == 429:
                    if os.getenv("BLINQ_CDB_FILL_AUTO") == "1":
                        raise RequestBudgetExceeded("TennisAPI returned HTTP 429")
                    if attempt + 1 >= attempts:
                        raise ProviderError(f"RapidAPI HTTP 429 for {path}")
                    delay = self._retry_after_seconds(
                        response.headers.get("Retry-After")
                    )
                    delay = delay if delay is not None else 2 + attempt * 2

                    # Honor the entire server delay, including long HTTP-date
                    # delays. Chunking keeps waits interruptible without retrying.
                    remaining_delay = max(delay, 1.0)
                    while remaining_delay > 0:
                        pause = min(remaining_delay, 60.0)
                        time.sleep(pause)
                        remaining_delay -= pause
                    continue

                if response.status_code >= 500:
                    if attempt + 1 >= attempts:
                        raise ProviderError(f"RapidAPI HTTP {response.status_code} for {path}")
                    time.sleep(
                        min(
                            2**attempt,
                            15,
                        )
                    )
                    continue

                if 400 <= response.status_code < 500:
                    raise ProviderError(
                        f"RapidAPI HTTP {response.status_code} for {path}: "
                        f"{response.text[:300]}"
                    )

                response.raise_for_status()

                if not response.content:
                    usage_outcome = "empty"
                    return ({}, received_at) if with_receipt else {}

                result = usage_outcome = "invalid_json"
                payload = response.json()
                if spool is not None:
                    usage_outcome = spool.detect_unchanged(
                        self.cfg.rapidapi_host, path, params, response.content, payload_outcome(path, payload),
                    )
                if getattr(self, "http_metrics", None) is not None:
                    result = "data" if usable_payload(path, payload) else "empty"
                return (payload, received_at) if with_receipt else payload

            except (
                httpx.HTTPError,
                ValueError,
            ) as exc:
                last_error = exc
                if attempt + 1 < attempts:
                    time.sleep(min(2**attempt, 10))
            except RequestBudgetExceeded:
                if getattr(self, "http_metrics", None) is not None:
                    self.http_metrics.rejections["provider_remaining_header"] += 1
                raise
            finally:
                if spool is not None:
                    spool.finish(usage_id, status=status, outcome=usage_outcome, remaining=remaining,
                                 missing_header=(remaining is None) if status is not None else None)
                if getattr(self, "http_metrics", None) is not None:
                    self.http_metrics.record(path, status, result)

        raise ProviderError(
            f"RapidAPI request failed: "
            f"{path}: {last_error}"
        )

    def _verified_json(self, path, *, kind, enrichment=False, final_detail=None,
                       required_fields=(), force=False):
        """Cache lookup precedes the existing throttled and reserved HTTP loader."""
        loaded = False

        def load():
            nonlocal loaded
            loaded = True
            return self._get(path, enrichment=enrichment, with_receipt=True)

        cache = getattr(self, "_verified_raw_cache", None)
        if cache is None or force:
            return load()
        payload, received = cache.get_or_load_verified(
            provider="tennisapi1", host=self.cfg.rapidapi_host, endpoint=path, kind=kind,
            parser_version="raw-v2", final_detail=final_detail,
            required_fields=required_fields, loader=load,
        )
        if not loaded:
            self._record_usage_cache(path, payload)
        return payload, received

    def _schedule_json(self, path, *, with_receipt=False):
        if getattr(self, "_verified_raw_cache", None) is None:
            if with_receipt:
                return self._get(path, with_receipt=True)
            return self._get(path), None  # Old behavior and callers remain unchanged.
        return self._verified_json(path, kind="schedule_v2")

    def _cached_schedule(self, entries, key):
        if key not in entries:
            return None
        if getattr(self, "_verified_raw_cache", None) is not None:
            stamp = self._schedule_cache_received.get(key)
            if stamp is None or not 0 <= time.time() - stamp < 3600:
                return None
        return entries[key]

    def _get_bytes(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        enrichment: bool = True,
    ) -> tuple[bytes, str] | None:
        """Fetch a binary provider asset such as a player image.

        204/404 are treated as an unavailable optional asset. Other provider
        errors still fail closed. The same throttle and request accounting used
        by JSON endpoints applies here.
        """
        url = f"{self.cfg.rapidapi_base_url}{path}"
        last_error: Exception | None = None

        for attempt in range(max(1, min(5, int(self.retry_attempts)))):
            self._throttle()
            _enforce_provider_day_hard_stop()
            if self.request_limit is not None and self.request_count >= self.request_limit:
                raise RequestBudgetExceeded("Per-run request limit exhausted")
            provider_reserve = _provider_request_reserve()
            if (self.rate_limit_remaining is not None
                    and self.rate_limit_remaining <= provider_reserve):
                raise RequestBudgetExceeded(
                    f"Provider reserve reached; keeping {provider_reserve} requests unused"
                )
            if self.request_budget is not None:
                self.request_budget(self.client, self.cfg, enrichment=enrichment)

            headers = dict(self.headers)
            headers["Accept"] = "image/avif,image/webp,image/png,image/jpeg,image/*,*/*;q=0.8"
            status = None
            result = "transport"
            usage_outcome = "transport"
            remaining = None
            spool = getattr(self, "_usage_spool", None)
            usage_id = spool.begin(path, self.cfg.rapidapi_host) if spool else None
            try:
                self._last_request_at = time.monotonic()
                self.request_count += 1
                response = self.client.get(
                    url,
                    headers=headers,
                    params=params or {},
                    follow_redirects=True,
                )
                status = response.status_code
                from .quota_sample import observe, record_history_header
                observe(self.cfg.rapidapi_host, response)
                result = "empty" if status in {200, 204} else "http"
                usage_outcome = ("empty" if status == 204 else
                                 "unknown" if 200 <= status < 300 else "http")
                remaining = response.headers.get("x-ratelimit-requests-remaining")
                if remaining is not None:
                    self.missing_rate_limit_headers = 0
                    self.rate_limit_remaining = safe_int(remaining)
                    record_history_header(self, provider_reserve)
                    if self.rate_limit_remaining is None and _require_provider_remaining_header():
                        raise RequestBudgetExceeded("Invalid provider remaining header")
                elif _require_provider_remaining_header() and not self._tolerate_missing_remaining_header():
                    raise RequestBudgetExceeded(
                        "Provider rate-limit remaining header missing"
                    )

                if response.status_code in {204, 404}:
                    usage_outcome = "empty"
                    return None
                if response.status_code == 429:
                    if os.getenv("BLINQ_CDB_FILL_AUTO") == "1":
                        raise RequestBudgetExceeded("TennisAPI returned HTTP 429")
                    delay = self._retry_after_seconds(response.headers.get("Retry-After"))
                    delay = delay if delay is not None else 2 + attempt * 2
                    remaining_delay = max(delay, 1.0)
                    while remaining_delay > 0:
                        pause = min(remaining_delay, 60.0)
                        time.sleep(pause)
                        remaining_delay -= pause
                    continue
                if response.status_code >= 500:
                    time.sleep(min(2**attempt, 15))
                    continue
                if 400 <= response.status_code < 500:
                    raise ProviderError(
                        f"RapidAPI HTTP {response.status_code} for {path}: "
                        f"{response.text[:300]}"
                    )
                response.raise_for_status()
                if not response.content:
                    usage_outcome = "empty"
                    return None
                result = usage_outcome = "data"
                if spool is not None:
                    usage_outcome = spool.detect_unchanged(
                        self.cfg.rapidapi_host, path, params, response.content, usage_outcome,
                    )
                return response.content, str(response.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
            except httpx.HTTPError as exc:
                last_error = exc
                time.sleep(min(2**attempt, 10))
            except RequestBudgetExceeded:
                if getattr(self, "http_metrics", None) is not None:
                    self.http_metrics.rejections["provider_remaining_header"] += 1
                raise
            finally:
                if spool is not None:
                    spool.finish(usage_id, status=status, outcome=usage_outcome, remaining=remaining,
                                 missing_header=(remaining is None) if status is not None else None)
                if getattr(self, "http_metrics", None) is not None:
                    self.http_metrics.record(path, status, result)

        raise ProviderError(f"RapidAPI binary request failed: {path}: {last_error}")

    def player_image(self, player_id: str | int) -> tuple[bytes, str] | None:
        """Current presentation image for a player/team id."""
        return self._get_bytes(f"/api/tennis/player/{player_id}/image", enrichment=True)

    def tournament_logo(self, tournament_id: str | int) -> tuple[bytes, str] | None:
        """Current presentation logo for a tournament id.

        Prefer TennisApi's dark logo on the BlinQ dark UI. If a tournament does
        not expose a dark variant (204/404), fall back to the regular logo.
        Tournament artwork is presentation-only metadata and must never enter
        model features.
        """
        dark = self._get_bytes(
            f"/api/tennis/tournament/{tournament_id}/image/dark",
            enrichment=True,
        )
        if dark is not None:
            return dark
        return self._get_bytes(
            f"/api/tennis/tournament/{tournament_id}/image",
            enrichment=True,
        )

    def rankings(self, tour: str) -> list[dict[str, Any]]:
        """Current ATP/WTA ranking snapshot for presentation/enrichment only.

        The provider does not expose a historical as-of parameter here, so callers
        must never use these rows retrospectively in backtests or training history.
        """
        tour = str(tour or "").strip().lower()
        if tour not in {"atp", "wta"}:
            raise ValueError("tour must be atp or wta")
        payload = self._get(
            f"/api/tennis/rankings/{tour}/",
            enrichment=True,
        )
        return self._data(payload)

    def player_rankings(self, player_id: str | int) -> Any:
        """Current ranking record(s) for one provider player/team id."""
        return self._get(
            f"/api/tennis/player/{player_id}/rankings",
            enrichment=True,
        )

    def _get_optional_json(self, path: str) -> Any:
        """Optional JSON shares the paid budget, cutoff, retries and provider headers.

        Only this explicitly optional route treats 404 as absence. Ordinary _get
        callers still receive a provider error for 404; 204 is an empty response.
        """
        return self._get(path, enrichment=True, optional_not_found=True)

    def player_details(self, player_id: str | int) -> Any:
        """Current player profile metadata for presentation only.

        TennisApi exposes getTennisPlayerDetails under the player resource.
        A compatibility fallback is retained because older RapidAPI revisions
        used a /details suffix.
        """
        for path in (
            f"/api/tennis/player/{player_id}",
            f"/api/tennis/player/{player_id}/details",
        ):
            payload = self._get_optional_json(path)
            if payload:
                return payload
        return {}

    def head_to_head_history(self, custom_id: str) -> Any:
        """Direct H2H history for a provider match customId.

        The primary path matches TennisApi's getHeadToHeadHistory contract.
        The event alias is kept as a compatibility fallback for provider
        revisions. 204/404 simply fall back to reconstructed point-in-time H2H.
        """
        token = str(custom_id or "").strip()
        if not token or len(token) > 64:
            return {}
        for path in (
            f"/api/tennis/match/{token}/h2h",
            f"/api/tennis/event/{token}/h2h",
        ):
            payload = self._get_optional_json(path)
            if payload:
                return payload
        return {}

    @staticmethod
    def _research_positive_int(value: str | int, label: str, *, allow_zero: bool = False) -> int:
        """Strict path segment validation for optional provider research routes."""
        if (isinstance(value, bool)
                or not isinstance(value, (str, int))
                or (isinstance(value, str)
                    and (not value.isascii() or not value.isdecimal()))):
            raise ValueError(f"{label} must be an integer")
        result = int(value)
        if result < (0 if allow_zero else 1):
            raise ValueError(f"{label} must be non-negative" if allow_zero
                             else f"{label} must be positive")
        return result

    def team_year_statistics(self, team_id: str | int, year: int) -> Any:
        """Research-only provider team-year aggregates, not canonical match stats.

        Do not expose these as a pre-match feature without verifying the
        covered period and point-in-time availability. No CDB writes.
        """
        team = self._research_positive_int(team_id, "team_id")
        season_year = self._research_positive_int(year, "year")
        if season_year > datetime.now(timezone.utc).year:
            raise ValueError("year must not be in the future")
        return self._get(
            f"/api/tennis/team/{team}/year-statistics/{season_year}",
            enrichment=True,
        )

    def tournament_season_last_matches(
        self, tournament_id: str | int, season_id: str | int, page: int = 0,
    ) -> Any:
        """Research-only season match page; no automatic CDB import.

        The source must be independently matched to exact player/event
        identities before any canonical supplementation.
        """
        tournament = self._research_positive_int(tournament_id, "tournament_id")
        season = self._research_positive_int(season_id, "season_id")
        offset = self._research_positive_int(page, "page", allow_zero=True)
        return self._get(
            f"/api/tennis/tournament/{tournament}/season/{season}/events/last/{offset}",
            enrichment=True,
        )

    def calendar_days_with_events(self, season_id: str | int, year: int) -> Any:
        """Research-only calendar days for one source-native season/year.

        A provider 204 (mapped by the guarded client to {}) does not prove a
        season is empty. Never use it to skip the established daily CDB path.
        """
        season = self._research_positive_int(season_id, "season_id")
        calendar_year = self._research_positive_int(year, "year")
        if calendar_year > 9999:
            raise ValueError("year must be a valid calendar year")
        return self._get(
            f"/api/calendar/season/{season}/{calendar_year}/days-with-events",
            enrichment=True,
        )

    def tournament_venue_events(
        self, tournament_id: str | int, season_id: str | int,
        venue_id: str | int, page: int = 0,
    ) -> Any:
        """Research-only event listing for one source-native tournament venue.

        Results may be doubles, canceled, or partial venue-only coverage.
        Never interpret this listing as complete ATP/WTA singles CDB history.
        """
        tournament = self._research_positive_int(tournament_id, "tournament_id")
        season = self._research_positive_int(season_id, "season_id")
        venue = self._research_positive_int(venue_id, "venue_id")
        page_num = self._research_positive_int(page, "page", allow_zero=True)
        return self._get(
            f"/api/tennis/tournament/{tournament}/season/{season}"
            f"/venue/{venue}/events/all/{page_num}",
            enrichment=True,
        )

    def tournament_events_on_date(
        self, tournament_id: str | int, scheduled_date: date,
    ) -> Any:
        """Research-only tournament calendar cross-check; no canonical writes."""
        tournament = self._research_positive_int(tournament_id, "tournament_id")
        if type(scheduled_date) is not date:
            raise ValueError("scheduled_date must be a date, not a datetime or string")
        return self._get(
            f"/api/tennis/tournament/{tournament}"
            f"/scheduled-events/{scheduled_date.isoformat()}",
            enrichment=True,
        )

    def tournaments_by_category(self, category_id: str | int) -> Any:
        """Research-only tournament catalog. Grand Slam native category is -100."""
        if isinstance(category_id, bool):
            raise ValueError("category_id must be source-native integer")
        if category_id == -100 or category_id == "-100":
            category = -100
        else:
            category = self._research_positive_int(category_id, "category_id")
        return self._get(
            f"/api/tennis/tournament/all/category/{category}",
            enrichment=True,
        )

    def player_recent_tournaments(self, player_id: str | int) -> Any:
        """Research-only tournament participation, not match-level statistics."""
        player = self._research_positive_int(player_id, "player_id")
        return self._get(
            f"/api/tennis/player/{player}/tournaments/last",
            enrichment=True,
        )

    def player_singles_results(self, player_id: str | int, page: int = 0) -> Any:
        """Research-only singles match history. No CDB or training mutations."""
        player = self._research_positive_int(player_id, "player_id")
        offset = self._research_positive_int(page, "page", allow_zero=True)
        return self._get(
            f"/api/tennis/player/{player}/events/singles/last/{offset}",
            enrichment=True,
        )

    def previous_player_matches(self, player_id: str | int, page: int = 0) -> Any:
        """Previous matches for one player, newest first.

        TennisApi documents this route as events/previous/{page}; the old\n        events/last/{page} route does not provide usable quota headers. These rows
        are presentation/research enrichment only; the predictive model continues
        to use the immutable point-in-time history replay used by training.
        """
        page = max(0, int(page))
        return self._get(
            f"/api/tennis/player/{player_id}/events/previous/{page}",
            enrichment=True,
        )

    def upcoming_player_matches(self, player_id: str | int, page: int = 0) -> Any:
        """Upcoming player matches when TennisApi has any (204 is normal)."""
        page = max(0, int(page))
        return self._get(
            f"/api/tennis/player/{player_id}/events/next/{page}",
            enrichment=True,
        )

    def near_player_matches_for_status(self, player_id: str | int) -> Any:
        """One documented near-match lookup for bounded status settlement.

        Unlike the general presentation helper, an HTTP 404 must propagate so
        the hourly worker can distinguish a missing player/route from no match.
        """
        return self._get(
            f"/api/tennis/player/{player_id}/events/near",
            enrichment=True,
        )

    def player_near_matches(self, player_id: str | int) -> Any:
        """Nearest previous/next player events from TennisApi."""
        for path in (
            f"/api/tennis/player/{player_id}/events/near",
            f"/api/tennis/player/{player_id}/near-events",
        ):
            payload = self._get_optional_json(path)
            if payload:
                return payload
        return {}

    def live_events(self) -> list[dict[str, Any]]:
        """Current live tennis events; runtime-only, never training data."""
        payload=self._get("/api/tennis/events/live",enrichment=True)
        if isinstance(payload,dict) and isinstance(payload.get("events"),list): return [x for x in payload["events"] if isinstance(x,dict)]
        if isinstance(payload,list): return [x for x in payload if isinstance(x,dict)]
        rows=self._data(payload)
        if rows:return rows
        if isinstance(payload,dict) and not payload.get("error") and payload.get("success") is not False:return []
        raise ProviderError("Unrecognised live events response")


    def events_with_odds_for_status_day(self, day: date) -> Any:
        """All provider tennis events for one date, used for exact status settlement.

        One daily response can resolve many published picks by exact event ID,
        avoiding fragile player-near windows. Availability remains plan/provider
        dependent, so callers must keep their existing fallback path.
        """
        return self._get(
            f"/api/tennis/events/odds/{day.day}/{day.month}/{day.year}",
            enrichment=True,
        )

    def events_for_status_day(
        self,
        day: date,
        target_event_ids: set[str] | None = None,
        max_category_requests: int = 8,
    ) -> Any:
        """Bounded daily schedule/results lookup for runtime settlement.

        The odds-by-date endpoint is a pre-match market surface and may drop
        events after markets close. Calendar categories plus category/date
        events remain the provider's schedule/results contract, so use those
        for post-start settlement. Stop early once every requested event ID is
        found and cap category calls so this optimization cannot inflate the
        shared daily quota beyond the existing near fallback budget.
        """
        targets = {str(value) for value in (target_event_ids or set()) if str(value)}
        found: list[dict[str, Any]] = []
        observed_at: list[float | None] = []
        found_ids: set[str] = set()
        category_limit = max(0, min(12, int(max_category_requests)))
        category_calls = 0
        for category in self.calendar_categories(day):
            category_id = self._category_id(category)
            if category_id is None:
                continue
            if category_calls >= category_limit:
                break
            category_calls += 1
            category_rows = self.category_events(category_id, day, status_receipt=True)
            received = getattr(self, "_status_category_received", {}).get((day.isoformat(), int(category_id)))
            for event in category_rows:
                if not isinstance(event, dict):
                    continue
                found.append(event)
                observed_at.append(received)
                event_id = first_present(event, "id", "eventId", "event_id")
                if event_id not in (None, ""):
                    found_ids.add(str(event_id))
            if targets and targets.issubset(found_ids):
                break
        return {"events": found, "_clv_category_observed_at": observed_at}

    def tournament_cup_trees(self, tournament_id: str, season_id: str) -> Any:
        return self._get(
            f"/api/tennis/tournament/{tournament_id}/season/{season_id}/cup-trees",
            optional_not_found=True,
        )

    def event_statistics(self, event_id: str | int) -> Any:
        """Post-match event statistics; coverage is provider/event dependent."""
        return self._get(
            f"/api/tennis/event/{event_id}/statistics",
            enrichment=True,
        )

    def event_point_by_point(self, event_id: str | int) -> Any:
        """Post-match point-by-point payload (may be empty/204).

        This fetch does not attach raw points to canonical history or compute
        pre-match features. It uses the existing guarded enrichment budget.
        """
        return self._get(
            f"/api/tennis/event/{event_id}/point-by-point",
            enrichment=True,
        )

    def event_markets_snapshot(self, event_id: str | int) -> dict[str, Any]:
        """Provider-1 supported lines, explicitly *not* an as-of odds history."""
        from .tennisapi_extra import normalize_market_snapshot

        return normalize_market_snapshot(
            self.event_odds(event_id, provider_id=1),
            event_id=event_id,
        )

    def event_odds(self, event_id: str | int, provider_id: int = 1) -> Any:
        """Pre-match event markets for a concrete TennisApi odds provider."""
        provider_id = int(provider_id)
        if provider_id < 1:
            raise ValueError("provider_id must be >= 1")
        return self._get(
            f"/api/tennis/event/{event_id}/odds/{provider_id}/all",
            enrichment=True,
        )

    def event_odds_observed(self, event_id: str | int, provider_id: int = 1, *, expected_players=None, force=False):
        """Return real receipt separately; never retimestamp an odds-cache hit."""
        provider_id = int(provider_id)
        if provider_id < 1:
            raise ValueError("provider_id must be >= 1")
        path = f"/api/tennis/event/{event_id}/odds/{provider_id}/all"
        authority = getattr(self, "_prematch_odds_authority", {}).get(str(event_id))
        from ..services.tennis_verified_cache_policy import prematch_context
        proof = prematch_context(authority, event_id, now=time.time())
        eligible = (getattr(self, "_verified_raw_cache", None) is not None and not force and proof is not None
                    and isinstance(expected_players, (tuple, list)) and len(expected_players) == 2
                    and tuple(map(str, expected_players)) == (proof[0].home, proof[0].away))
        if eligible:
            payload, received = self._verified_json(
                path, kind="prematch_odds_v2", enrichment=True, final_detail=authority)
        else:
            payload, received = self._get(path, enrichment=True, with_receipt=True)
        return payload, datetime.fromtimestamp(received, timezone.utc)

    def _remember_prematch_authority(self, rows, received):
        if received is None or getattr(self, "_verified_raw_cache", None) is None:
            return
        scope = getattr(self, "_prematch_odds_authority", None)
        if scope is None:
            return
        from ..services.tennis_verified_cache_policy import prematch_context
        current = time.time()
        for row in rows:
            event = row.get("event", row)
            if not isinstance(event, dict) or event.get("id") is None:
                continue
            event_id = str(event["id"])
            selected = {name: event[name] for name in (
                "id", "status", "homeTeam", "awayTeam", "startTimestamp", "actual_started_at",
                "actualStartTimestamp") if name in event}
            context = {"detail": {"event": selected}, "observed_at": received}
            if prematch_context(context, event_id, now=current) is not None:
                previous = scope.get(event_id)
                # Same or older contradictory observations must never replace
                # newer status evidence or revive a started event.
                if not previous or previous["observed_at"] < received:
                    scope[event_id] = context
            else:
                previous = scope.get(event_id)
                if previous is not None and received >= previous["observed_at"]:
                    scope[event_id] = {"detail": {"event": selected}, "observed_at": received}

    @staticmethod
    def _data(
        payload: Any,
    ) -> list[dict[str, Any]]:
        if isinstance(
            payload,
            list,
        ):
            return [
                row
                for row in payload
                if isinstance(
                    row,
                    dict,
                )
            ]

        if not isinstance(
            payload,
            dict,
        ):
            return []

        for key in (
            "data",
            "result",
            "results",
            "events",
            "categories",
            "rankings",
            "fixtures",
            "matches",
        ):
            value = payload.get(
                key
            )

            if isinstance(
                value,
                list,
            ):
                return [
                    row
                    for row in value
                    if isinstance(
                        row,
                        dict,
                    )
                ]

        return []

    @classmethod
    def _named_list(
        cls,
        payload: Any,
        key: str,
    ) -> list[dict[str, Any]]:
        """Find a list under *key* even when TennisApi wraps it in data/result."""
        if isinstance(payload, list):
            return [
                row
                for row in payload
                if isinstance(row, dict)
            ]

        if not isinstance(payload, dict):
            return []

        value = payload.get(key)
        if isinstance(value, list):
            return [
                row
                for row in value
                if isinstance(row, dict)
            ]

        for nested in payload.values():
            if isinstance(nested, dict):
                rows = cls._named_list(
                    nested,
                    key,
                )
                if rows:
                    return rows

        return []

    @staticmethod
    def _has_next(
        payload: Any,
    ) -> bool:
        if not isinstance(
            payload,
            dict,
        ):
            return False

        return bool(
            payload.get(
                "hasNextPage"
            )
            or payload.get(
                "has_next_page"
            )
            or dig(
                payload,
                "meta",
                "hasNextPage",
            )
        )

    def _paged(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        page_size: int = 200,
    ) -> list[dict[str, Any]]:
        params = dict(
            params or {}
        )

        params.setdefault(
            "pageSize",
            page_size,
        )

        page = 1

        rows: list[
            dict[str, Any]
        ] = []

        while True:
            params[
                "pageNo"
            ] = page

            payload = self._get(
                path,
                params,
            )

            chunk = self._data(
                payload
            )

            rows.extend(
                chunk
            )

            if (
                not self._has_next(
                    payload
                )
                or not chunk
            ):
                break

            page += 1

            if page > 200:
                raise ProviderError(
                    "Pagination safety "
                    f"limit exceeded for {path}"
                )

        return rows

    CATEGORY_ATP = 3
    CATEGORY_WTA = 6
    CATEGORY_CHALLENGER = 72
    CATEGORY_ITF_WOMEN = 213
    CATEGORY_ITF_MEN = 785
    CATEGORY_WTA125 = 871
    CATEGORY_GRAND_SLAM = -100

    _ATP_CATEGORY_IDS = {
        CATEGORY_ATP,
        CATEGORY_CHALLENGER,
        CATEGORY_ITF_MEN,
    }
    _WTA_CATEGORY_IDS = {
        CATEGORY_WTA,
        CATEGORY_ITF_WOMEN,
        CATEGORY_WTA125,
    }

    @staticmethod
    def _day_token(day: date) -> str:
        # TennisApi explicitly documents non-zero-padded dates.
        return f"{day.day}/{day.month}/{day.year}"

    @staticmethod
    def _category_id(category: dict[str, Any]) -> int | None:
        nested = (
            category.get("category")
            if isinstance(category.get("category"), dict)
            else {}
        )

        value = (
            first_present(
                category,
                "id",
                "categoryId",
                "category_id",
            )
            or first_present(
                nested,
                "id",
                "categoryId",
                "category_id",
            )
        )

        try:
            return int(value)
        except (TypeError, ValueError):
            return None


    @classmethod
    def _category_tour(
        cls,
        category: dict[str, Any],
    ) -> str | None:
        category_id = cls._category_id(category)
        name = " ".join(str(first_present(category, key) or "") for key in ("name", "slug", "title")).casefold()
        cup = team_cup_tour(name)
        if cup is not None:
            return cup

        if category_id in cls._ATP_CATEGORY_IDS:
            return "atp"
        if category_id in cls._WTA_CATEGORY_IDS:
            return "wta"
        if category_id == cls.CATEGORY_GRAND_SLAM:
            # Grand Slam is shared by men and women; classify each event later.
            return None

        text = " ".join(
            str(first_present(category, key) or "")
            for key in ("name", "slug", "title")
        ).lower()

        if any(token in text for token in ("wta", "women", "female")):
            return "wta"
        if any(
            token in text
            for token in ("atp", "challenger", "itf men", " men", "male")
        ):
            return "atp"
        return None

    @staticmethod
    def _event_text(raw: dict[str, Any]) -> str:
        tournament = (
            raw.get("tournament")
            if isinstance(raw.get("tournament"), dict)
            else {}
        )
        unique = (
            tournament.get("uniqueTournament")
            if isinstance(tournament.get("uniqueTournament"), dict)
            else {}
        )
        category = (
            tournament.get("category")
            if isinstance(tournament.get("category"), dict)
            else {}
        )
        rank = tournament.get("rank") if isinstance(tournament.get("rank"), dict) else {}
        fields = [
            raw.get("name"),
            raw.get("eventName"),
            raw.get("gender"),
            tournament.get("name"),
            tournament.get("slug"),
            unique.get("name"),
            unique.get("slug"),
            category.get("name"),
            category.get("slug"),
            rank.get("name"),
            rank.get("slug"),
            raw.get("tournamentLevel"),
            raw.get("rankName"),
        ]
        return " ".join(str(value or "") for value in fields).lower()

    @classmethod
    def _event_tour(
        cls,
        raw: dict[str, Any],
        source_category_id: int | None,
        source_category_name: str = "",
    ) -> str | None:
        cup = team_cup_tour(cls._event_text(raw), source_category_name)
        if cup is not None:
            return cup
        if is_united_cup(cls._event_text(raw), source_category_name):
            return cls._united_cup_tour(raw)
        if source_category_id in cls._ATP_CATEGORY_IDS:
            return "atp"
        if source_category_id in cls._WTA_CATEGORY_IDS:
            return "wta"

        text = (
            cls._event_text(raw)
            + " "
            + str(source_category_name or "").lower()
        )

        if any(token in text for token in ("wta", "women", "woman", "female")):
            return "wta"
        if any(token in text for token in ("atp", " men", "men's", "male")):
            return "atp"

        if source_category_id == cls.CATEGORY_GRAND_SLAM:
            # TennisApi typically labels the women's draw explicitly while the
            # men's draw may use the bare tournament name. Only use this fallback
            # after all explicit gender/tour markers have been checked.
            return "atp"

        return None

    @classmethod
    def _united_cup_tour(cls, raw: dict[str, Any], player_tours: dict[str, str] | None = None) -> str | None:
        """Both players must prove the same tour: provider gender first, then our own history."""
        tours = []
        for key in ("homeTeam", "awayTeam"):
            side = raw.get(key) if isinstance(raw.get(key), dict) else {}
            gender = str(side.get("gender") or "").strip().casefold()
            tours.append({"m": "atp", "male": "atp", "f": "wta", "female": "wta"}.get(gender)
                         if gender else (player_tours or {}).get(str(side.get("id") or "")))
        return tours[0] if tours[0] == tours[1] else None

    @classmethod
    def _is_singles_event(cls, raw: dict[str, Any]) -> bool:
        text = cls._event_text(raw)
        if any(
            token in text
            for token in ("doubles", "double", "mixed doubles", "mixed double")
        ):
            return False

        for side_key in ("homeTeam", "awayTeam", "player1", "player2"):
            side = raw.get(side_key)
            if not isinstance(side, dict):
                continue
            members = first_present(side, "players", "members", "subTeams")
            if isinstance(members, list) and len(members) > 1:
                return False
            name = str(side.get("name") or "")
            if "/" in name:
                return False

        return True

    @classmethod
    def _cup_singles_players(cls, raw: dict[str, Any]):
        """Only explicit individual participants, never country IDs or rosters."""
        if not cls._is_singles_event(raw):
            return None
        kind = str(first_present(raw, "matchType", "eventType") or "").casefold()
        if kind in {"team", "tie", "doubles", "double", "mixed doubles"}:
            return None
        # A country-vs-country card may carry nominees without being a rubber.
        # Require an explicit singles marker when the outer sides are teams.
        if kind not in {"singles", "single"} and any(
            isinstance(raw.get(key), dict) and (
                raw[key].get("national") is True
                or str(raw[key].get("type") or "").casefold() in {"team", "country", "national", "2"}
            ) for key in ("homeTeam", "awayTeam")
        ):
            return None
        united = is_united_cup(cls._event_text(raw), raw.get("_tbt_source_category_name"))
        players = []
        for number, team_key in ((1, "homeTeam"), (2, "awayTeam")):
            side = first_present(raw, f"player{number}", f"participant{number}", f"player_{number}")
            if not isinstance(side, dict):
                explicit_id = first_present(raw, f"player{number}Id", f"player{number}_id", f"participant{number}Id")
                explicit_name = first_present(raw, f"player{number}Name", f"player{number}_name", f"participant{number}Name")
                if explicit_id and explicit_name:
                    side = {"id": explicit_id, "name": explicit_name}
            if not isinstance(side, dict):
                side = raw.get(team_key)
                # Tennis event sides can be named homeTeam/awayTeam even for
                # individuals. Require positive player evidence for cup ties.
                if not isinstance(side, dict) or not (
                    isinstance(side.get("playerTeamInfo"), dict)
                    or str(side.get("type") or "").casefold() in {"player", "individual"}
                    or (united and str(side.get("type")) == "1")
                ):
                    return None
            if side.get("national") is True or str(side.get("type") or "").casefold() in {"team", "country", "national", "2"}:
                return None
            if any(isinstance(side.get(k), list) and len(side[k]) > 1
                   for k in ("players", "members", "subTeams")):
                return None
            # Isolate the selected participant from top-level team aliases.
            identity = cls._player({f"player{number}": side}, number)
            if not identity[0] or not identity[1] or "/" in identity[1]:
                return None
            players.append(identity)
        if players[0][0] == players[1][0]:
            return None
        return tuple(players)

    def prefetch_calendar_categories(self, days: Iterable[date]) -> int:
        """Use a validated up-to-five-day monthly calendar as a cache only.

        This never marks a match/day complete. Each ATP/WTA match is still fetched
        and normalized via the established provider-native category/day route.
        """
        requested = list(days)
        if (not 2 <= len(requested) <= 5
                or any(not isinstance(day, date) or isinstance(day, datetime)
                       for day in requested)
                or len(set(requested)) != len(requested)
                or len({(day.year, day.month) for day in requested}) != 1):
            raise ValueError("Need 2..5 distinct dates within one month")
        if not hasattr(self, "calendar_batch_metrics"):
            self.calendar_batch_metrics = {
                "requests": 0, "days_cached": 0, "invalid_responses": 0}
        pending = sorted(day for day in requested
                         if self._cached_schedule(self._category_cache, day.isoformat()) is None)
        if len(pending) < 2:
            return 0
        month, year = pending[0].month, pending[0].year
        self.calendar_batch_metrics["requests"] += 1
        path = f"/api/tennis/calendar/{month}/{year}/categories"
        params = {"days": ",".join(str(day.day) for day in pending)}
        verified = getattr(self, "_verified_raw_cache", None) is not None
        if verified:
            payload, received = self._get(path, params=params, with_receipt=True)
        else:
            payload = self._get(path, params=params)
            received = None
        if (not isinstance(payload, dict) or payload.get("error")
                or payload.get("success") is False):
            self.calendar_batch_metrics["invalid_responses"] += 1
            return 0
        staged = {}
        for day in pending:
            raw = payload.get(day.isoformat())
            if raw is None:
                self.calendar_batch_metrics["invalid_responses"] += 1
                return 0
            try:
                categories = self._response_rows(raw, "categories")
            except ProviderError:
                self.calendar_batch_metrics["invalid_responses"] += 1
                return 0
            ids = [self._category_id(row) for row in categories]
            if (any(ident is None for ident in ids)
                    or len(ids) != len(set(ids))):
                self.calendar_batch_metrics["invalid_responses"] += 1
                return 0
            staged[day.isoformat()] = categories
        self._category_cache.update(staged)
        if received is not None:
            self._schedule_cache_received.update({key: received for key, rows in staged.items() if rows})
        self.calendar_batch_metrics["days_cached"] += len(staged)
        return len(staged)

    def calendar_categories(self, day: date) -> list[dict[str, Any]]:
        key = day.isoformat()
        token = self._day_token(day)
        path = f"/api/tennis/calendar/{token}/categories"
        cached = self._cached_schedule(self._category_cache, key)
        if cached is not None:
            self._record_usage_cache(path, cached)
            return cached

        payload, received = self._schedule_json(path)
        rows = self._response_rows(payload, "categories")

        if rows or received is None:
            self._category_cache[key] = rows
        if rows and received is not None:
            self._schedule_cache_received[key] = received
        return rows

    def category_events(
        self,
        category_id: int,
        day: date,
        *, status_receipt: bool = False,
    ) -> list[dict[str, Any]]:
        cache_key = (day.isoformat(), int(category_id))
        token = self._day_token(day)
        path = f"/api/tennis/category/{category_id}/events/{token}"
        cached = self._cached_schedule(self._event_cache, cache_key)
        if cached is not None:
            self._record_usage_cache(path, cached)
            return cached

        payload, received = (self._schedule_json(path, with_receipt=True) if status_receipt
                             else self._schedule_json(path))
        category_observed_at = received
        rows = self._response_rows(payload, "events")
        self._remember_prematch_authority(rows, received)

        if rows or received is None or getattr(self, "_verified_raw_cache", None) is None:
            self._event_cache[cache_key] = rows
        if rows and received is not None:
            self._schedule_cache_received[cache_key] = received
        if not hasattr(self, "_status_category_received"):
            self._status_category_received = {}
        if category_observed_at is not None:
            self._status_category_received[cache_key] = category_observed_at
        else:
            self._status_category_received.pop(cache_key, None)
        return rows

    @classmethod
    def _response_rows(cls, payload, key):
        """An unknown/error envelope must not masquerade as an empty day."""
        if isinstance(payload, list):
            if not all(isinstance(row, dict) for row in payload):
                raise ProviderError(f"Invalid {key} list entries")
            return payload
        if isinstance(payload, dict):
            if payload.get("error") or payload.get("success") is False:
                raise ProviderError(f"Provider reported an error for {key}")
            for name in (key, "data", "result", "results", "response"):
                value = payload.get(name)
                if isinstance(value, (list, dict)):
                    return cls._response_rows(value, key)
        raise ProviderError(f"Unrecognised {key} response; refusing to mark date complete")

    @staticmethod
    def _annotate_event(
        raw: dict[str, Any],
        category_id: int,
        category_name: str,
    ) -> dict[str, Any]:
        event = dict(raw)
        event["_tbt_source_category_id"] = category_id
        event["_tbt_source_category_name"] = category_name
        provider_event_id = first_present(
            raw,
            "id",
            "eventId",
            "event_id",
        )
        if provider_event_id not in (None, ""):
            event["_tbt_provider_event_id"] = str(provider_event_id)
            home = raw.get("homeTeam", {})
            away = raw.get("awayTeam", {})
            status = raw.get("status", {})
            if (isinstance(home, dict) and isinstance(away, dict) and
                    isinstance(status, dict) and home.get("id") and away.get("id") and
                    status.get("type") == "finished"):
                event["_tbt_event_identity"] = {
                    "event_id": str(provider_event_id), "home": str(home["id"]),
                    "away": str(away["id"]), "status": "finished"}
        return event

    def matches_for_day(
        self,
        tour: str,
        day: date,
        historical: bool,
    ) -> list[MatchRecord]:
        tour = tour.lower()
        if tour not in {"atp", "wta"}:
            raise ValueError("tour must be atp or wta")

        matches: list[MatchRecord] = []

        for category in self.calendar_categories(day):
            category_id = self._category_id(category)
            if category_id is None:
                continue

            nested_category = (
                category.get("category")
                if isinstance(
                    category.get("category"),
                    dict,
                )
                else {}
            )

            category_name = str(
                first_present(
                    category,
                    "name",
                    "title",
                    "slug",
                )
                or first_present(
                    nested_category,
                    "name",
                    "title",
                    "slug",
                )
                or ""
            )
            category_tour = self._category_tour(category)

            if category_tour is not None and category_tour != tour:
                continue
            # Historical downloads must cover every tier the offer can issue,
            # otherwise issued Challenger/WTA 125 picks never receive a
            # completed match and the ledger result stays null (#2071: 0
            # settled picks since 22. 11. after #1755). Same scope both ways.
            eligible = is_match_winner_offer_scope
            if not eligible(tour, category_id=category_id, labels=(category_name,)):
                continue

            # Team cups (Davis/BJK) mix country-vs-country ties with rubbers;
            # their individual-player checks run only for the prospective
            # slate, so they never enter canonical history (Codex review #2076).
            if historical and team_cup_tour(category_name):
                continue
            for raw in self.category_events(category_id, day):
                if not self._is_singles_event(raw):
                    continue
                if historical and team_cup_tour(category_name, self._event_text(raw)):
                    continue

                event_tour = self._event_tour(
                    raw,
                    category_id,
                    category_name,
                )
                united = is_united_cup(category_name, self._event_text(raw))
                if united and event_tour is None:
                    event_tour = self._united_cup_tour(raw, getattr(self, "player_tours", None))
                if event_tour != tour:
                    continue
                # United Cup rubbers are checked in both directions, so issued picks can settle.
                if (united
                        and self._cup_singles_players(self._annotate_event(raw, category_id, category_name)) is None):
                    continue
                # Re-check the event grade; provider categories can be broad.
                if not eligible(tour, category_id=category_id,
                                labels=(category_name, self._event_text(raw))):
                    continue
                if (not historical and team_cup_tour(category_name, self._event_text(raw))
                        and self._cup_singles_players(raw) is None):
                    continue

                if category_id in {785, 213} and native_itf_event_identity(
                        raw, tour, category_id, labels=(category_name, self._event_text(raw))) is None:
                    # No partial IDs, mismatched aliases, or guessed crosswalk.
                    continue
                event = self._annotate_event(
                    raw,
                    category_id,
                    category_name,
                )
                try:
                    match = self.normalize_match(
                        event,
                        tour=tour,
                        historical=historical,
                    )
                except ValueError as exc:
                    if historical and "both sides have the same player ID" in str(exc):
                        home = event.get("homeTeam") if isinstance(event.get("homeTeam"), dict) else {}
                        away = event.get("awayTeam") if isinstance(event.get("awayTeam"), dict) else {}
                        quarantine_row = {
                            "reason": "provider_self_match_identity",
                            "tour": tour,
                            "day": day.isoformat(),
                            "provider_event_id": str(event.get("_tbt_provider_event_id") or ""),
                            "category_id": str(category_id),
                            "category_name": category_name,
                            "home_id": str(home.get("id") or ""),
                            "away_id": str(away.get("id") or ""),
                            "home_name": str(home.get("name") or ""),
                            "away_name": str(away.get("name") or ""),
                        }
                        self.historical_event_quarantine.append(quarantine_row)
                        logger.warning(
                            "Quarantining impossible %s historical event %s: %s",
                            tour.upper(), quarantine_row["provider_event_id"] or "?", exc,
                        )
                        continue
                    if historical:
                        raise ProviderError(
                            "Incomplete historical day: invalid required "
                            f"identity/date in {tour.upper()} event"
                        ) from exc
                    logger.warning(
                        "Skipping %s event with invalid required identity/date: %s",
                        tour.upper(),
                        exc,
                    )
                    continue

                if category_id in {785, 213} and not match_is_native_itf_singles(match):
                    continue
                matches.append(match)

        return _merge_matches(matches)

    def doubles_for_day(
        self,
        day: date,
        historical: bool,
    ) -> list[MatchRecord]:
        """Return non-mixed ATP/WTA doubles events without contaminating singles history.

        Category/event calls are shared with ``matches_for_day`` through the
        provider cache, so a normal refresh can collect doubles from the same raw
        daily payloads with almost no extra discovery requests.  Doubles are kept
        in a separate history/model pipeline and are never replayed through the
        singles feature builder.
        """
        matches: list[MatchRecord] = []
        for category in self.calendar_categories(day):
            category_id = self._category_id(category)
            if category_id is None:
                continue
            nested_category = category.get("category") if isinstance(category.get("category"), dict) else {}
            category_name = str(
                first_present(category, "name", "title", "slug")
                or first_present(nested_category, "name", "title", "slug")
                or ""
            )
            # Challenger, WTA 125 and ITF days are already read for singles, so the cache serves them.
            if not any(doubles_scope(tour, category_id=category_id, labels=(category_name,))
                       for tour in ("atp", "wta")):
                continue
            for raw in self.category_events(category_id, day):
                if self._is_singles_event(raw):
                    continue
                text = self._event_text(raw)
                if not historical and team_cup_tour(category_name, text):
                    continue
                if "mixed double" in text or "mixed doubles" in text:
                    # Mixed doubles needs a separate gender-aware calibration.
                    continue
                event_tour = self._event_tour(raw, category_id, category_name)
                if event_tour not in {"atp", "wta"}:
                    continue
                scope = doubles_scope(event_tour, category_id=category_id, labels=(category_name, text))
                if scope is None:
                    continue
                event = self._annotate_event(raw, category_id, category_name)
                event["_tbt_doubles"] = True
                event["_tbt_doubles_scope"] = scope
                try:
                    match = self.normalize_match(event, tour=event_tour, historical=historical)
                except ValueError as exc:
                    if historical:
                        logger.warning("Skipping doubles event with invalid identity/date: %s", exc)
                    continue
                matches.append(match)
        return _merge_matches(matches)

    def doubles_upcoming(
        self,
        start: date,
        end: date | None = None,
    ) -> list[MatchRecord]:
        end = end or start
        if end < start:
            raise ValueError("end must be on or after start")
        matches: list[MatchRecord] = []
        day = start
        while day <= end:
            matches.extend(self.doubles_for_day(day, historical=False))
            day += timedelta(days=1)
        return _merge_matches(matches)

    def upcoming(
        self,
        tour: str,
        start: date,
        end: date | None = None,
    ) -> list[MatchRecord]:
        end = end or start
        if end < start:
            raise ValueError("end must be on or after start")

        matches: list[MatchRecord] = []
        day = start
        while day <= end:
            matches.extend(
                self.matches_for_day(
                    tour,
                    day,
                    historical=False,
                )
            )
            day += timedelta(days=1)

        return _merge_matches(matches)

    @staticmethod
    def _match_richness_score(
        match: MatchRecord,
    ) -> tuple[int, int]:
        payload = (
            match.provider_payload
            if isinstance(
                match.provider_payload,
                dict,
            )
            else {}
        )

        score = 0

        score += int(
            bool(
                match.tournament_id
            )
        )

        score += int(
            bool(
                match.tournament
            )
        )

        score += int(
            bool(
                match.round_name
            )
        )

        score += int(
            bool(
                match.tournament_level
            )
        )

        score += int(
            match.surface
            != "unknown"
        )

        score += int(
            bool(
                match.stats
            )
        )

        score += int(
            match.best_of
            is not None
        )

        score += int(
            match.indoor
            is not None
        )

        score += int(
            match.player1_rank
            is not None
        )

        score += int(
            match.player2_rank
            is not None
        )

        return (
            score,
            len(payload),
        )

    @classmethod
    def _keep_richer_match(
        cls,
        matches: dict[
            str,
            MatchRecord,
        ],
        incoming: MatchRecord,
    ) -> None:
        existing = matches.get(
            incoming.match_id
        )

        if existing is None:
            matches[
                incoming.match_id
            ] = incoming
            return

        if (
            cls._match_richness_score(
                incoming
            )
            > cls._match_richness_score(
                existing
            )
        ):
            matches[
                incoming.match_id
            ] = incoming

    def historical_period(self, tour: str, start: date, end: date) -> list[MatchRecord]:
        """Inclusive bounded results window; category/event caches are shared by tours."""
        if end < start:
            raise ValueError("end must be on or after start")
        rows: list[MatchRecord] = []
        day = start
        while day <= end:
            rows.extend(
                match
                for match in self.matches_for_day(tour, day, historical=True)
                if match.is_completed
            )
            day += timedelta(days=1)
        return _merge_matches(rows)

    def historical_year(
        self,
        tour: str,
        year: int,
    ) -> list[MatchRecord]:
        """Fetch real completed singles through the provider-confirmed daily flow.

        TennisApi retired the old flat daily endpoint and the /tennis/v2 calendar
        route is not available on the current RapidAPI product. The supported
        coverage path is calendar/categories -> category/events.
        """
        tour = tour.lower()
        if tour not in {"atp", "wta"}:
            raise ValueError("tour must be atp or wta")

        today = date.today()
        start = date(year, 1, 1)
        end = min(date(year, 12, 31), today)

        if start > today:
            return []

        matches: list[MatchRecord] = []
        day = start
        days_checked = 0
        days_with_categories = 0
        normalized_matches = 0

        while day <= end:
            days_checked += 1

            try:
                categories = self.calendar_categories(day)
                if categories:
                    days_with_categories += 1

                daily = self.matches_for_day(
                    tour,
                    day,
                    historical=True,
                )
            except ProviderError as exc:
                logger.warning(
                    "Skipping %s %s after provider error: %s",
                    tour.upper(),
                    day.isoformat(),
                    exc,
                )
                day += timedelta(days=1)
                continue

            normalized_matches += len(daily)

            for match in daily:
                if not match.is_completed or not match.winner_id:
                    continue
                matches.append(match)

            day += timedelta(days=1)

        logger.info(
            "RapidAPI %s %s: days=%s category_days=%s normalized=%s "
            "completed=%s via calendar/categories -> category/events",
            tour.upper(),
            year,
            days_checked,
            days_with_categories,
            normalized_matches,
            len(_merge_matches(matches)),
        )

        if not matches:
            raise ProviderError(
                "TennisApi history returned zero completed matches for "
                f"{tour.upper()} {year}. "
                f"days_checked={days_checked}, "
                f"days_with_categories={days_with_categories}, "
                f"normalized_matches={normalized_matches}. "
                "Refusing to report a successful empty bootstrap."
            )

        return _merge_matches(matches)

    @classmethod
    def _walk_match_nodes(
        cls,
        value: Any,
    ) -> Iterable[
        dict[str, Any]
    ]:
        if isinstance(
            value,
            list,
        ):
            for item in value:
                yield from (
                    cls._walk_match_nodes(
                        item
                    )
                )

            return

        if not isinstance(
            value,
            dict,
        ):
            return

        keys = {
            str(key).lower()
            for key in value.keys()
        }

        has_p1 = any(
            key in keys
            for key in {
                "player1",
                "player1id",
                "player1_id",
                "participant1",
                "hometeam",
                "home_team",
            }
        )

        has_p2 = any(
            key in keys
            for key in {
                "player2",
                "player2id",
                "player2_id",
                "participant2",
                "awayteam",
                "away_team",
            }
        )

        if (
            has_p1
            and has_p2
        ):
            yield value

        for nested in (
            value.values()
        ):
            if isinstance(
                nested,
                (
                    dict,
                    list,
                ),
            ):
                yield from (
                    cls._walk_match_nodes(
                        nested
                    )
                )

    @staticmethod
    def _player(
        raw: dict[str, Any],
        number: int,
    ) -> tuple[
        str,
        str,
        int | None,
    ]:
        if number == 1:
            object_keys = (
                "player1",
                "participant1",
                "player_1",
                "homeTeam",
                "home_team",
            )

            id_keys = (
                "player1Id",
                "player1_id",
                "participant1Id",
                "homeTeamId",
                "home_team_id",
            )

            name_keys = (
                "player1Name",
                "player1_name",
                "participant1Name",
                "homeTeamName",
                "home_team_name",
            )

            rank_keys = (
                "player1Rank",
                "player1_rank",
                "homeRank",
                "home_rank",
            )

        else:
            object_keys = (
                "player2",
                "participant2",
                "player_2",
                "awayTeam",
                "away_team",
            )

            id_keys = (
                "player2Id",
                "player2_id",
                "participant2Id",
                "awayTeamId",
                "away_team_id",
            )

            name_keys = (
                "player2Name",
                "player2_name",
                "participant2Name",
                "awayTeamName",
                "away_team_name",
            )

            rank_keys = (
                "player2Rank",
                "player2_rank",
                "awayRank",
                "away_rank",
            )

        obj = first_present(
            raw,
            *object_keys,
        )

        player_id = first_present(
            raw,
            *id_keys,
        )

        name = first_present(
            raw,
            *name_keys,
        )

        rank = first_present(
            raw,
            *rank_keys,
        )

        if isinstance(
            obj,
            dict,
        ):
            player_id = (
                player_id
                or first_present(
                    obj,
                    "id",
                    "playerId",
                    "player_id",
                    "key",
                )
            )

            name = (
                name
                or first_present(
                    obj,
                    "name",
                    "playerName",
                    "fullName",
                    "displayName",
                    "shortName",
                )
            )

            rank = (
                rank
                or first_present(
                    obj,
                    "rank",
                    "ranking",
                    "position",
                    "currentRanking",
                )
            )

        elif isinstance(
            obj,
            str,
        ):
            name = (
                name
                or obj
            )

        def clean_text(value: Any) -> str:
            if value is None:
                return ""
            if isinstance(value, float) and not math.isfinite(value):
                return ""
            text = str(value).strip()
            if text.lower() in {"nan", "none", "null", "<na>", "nat"}:
                return ""
            return text

        name = clean_text(name)
        player_id = clean_text(player_id)

        return (
            player_id,
            name,
            safe_int(
                rank
            ),
        )

    @staticmethod
    def _status_text(
        raw: dict[str, Any],
    ) -> str:
        value = first_present(
            raw,
            "status",
            "state",
        )

        if isinstance(
            value,
            dict,
        ):
            nested = first_present(
                value,
                "type",
                "name",
                "status",
                "state",
                "description",
            )

            return str(
                nested
                or ""
            ).lower()

        return str(
            value
            or ""
        ).lower()

    @staticmethod
    def _winner_id(
        raw: dict[str, Any],
        p1_id: str,
        p2_id: str,
        historical: bool,
        status: str,
        result_text: Any,
    ) -> str | None:
        explicit_winner = (
            first_present(
                raw,
                "winnerId",
                "winner_id",
                "winnerTeamId",
            )
        )

        if explicit_winner not in (
            None,
            "",
        ):
            return str(
                explicit_winner
            )

        winner_code = first_present(
            raw,
            "winnerCode",
            "winner_code",
        )

        if winner_code not in (
            None,
            "",
        ):
            code = str(
                winner_code
            ).strip().lower()

            if code in {
                "1",
                "home",
                "player1",
                "p1",
            }:
                return p1_id

            if code in {
                "2",
                "away",
                "player2",
                "p2",
            }:
                return p2_id

        # Never infer a winner from player ordering or completed status.
        # Category/event payloads normally expose winnerCode; if the provider
        # omits a real winner signal, keep winner_id missing and exclude that row
        # from supervised training rather than manufacture a label.
        return None

    @staticmethod
    def _stats(
        raw: dict[str, Any],
    ) -> dict[
        str,
        float | None,
    ]:
        stat = first_present(
            raw,
            "stat",
            "stats",
            "statistics",
        )

        if not isinstance(
            stat,
            dict,
        ):
            return {}

        def side_value(
            side: str,
            aliases: tuple[
                str,
                ...,
            ],
        ) -> float | None:
            def normalized(alias: str, value: Any) -> float | None:
                alias_text = alias.lower()
                percent_hint = (
                    "pct" in alias_text
                    or "percent" in alias_text
                    or "percentage" in alias_text
                )
                return normalize_rate(
                    value,
                    percent_hint=percent_hint,
                )

            side_obj = stat.get(
                side
            )

            if isinstance(
                side_obj,
                dict,
            ):
                for alias in aliases:
                    if alias in side_obj:
                        value = normalized(
                            alias,
                            side_obj[
                                alias
                            ],
                        )
                        if value is not None:
                            return value

            for alias in aliases:
                for key in (
                    f"{side}_{alias}",
                    f"{alias}_{side}",
                ):
                    if key in stat:
                        value = normalized(
                            alias,
                            stat[
                                key
                            ],
                        )
                        if value is not None:
                            return value

            return None

        result: dict[
            str,
            float | None,
        ] = {}

        aliases = {
            "first_serve_win": (
                "firstServeWon",
                "first_serve_won",
                "win_1st_serve",
                "firstServeWinPct",
            ),
            "second_serve_win": (
                "secondServeWon",
                "second_serve_won",
                "win_2nd_serve",
                "secondServeWinPct",
            ),
            "ace_rate": (
                "aceRate",
                "ace_rate",
                "acesPct",
            ),
            "return_points_won": (
                "returnPointsWon",
                "return_points_won",
                "returnWinPct",
            ),
            "break_points_won": (
                "breakPointsWon",
                "break_points_won",
                "breakPointConversion",
            ),
        }

        for (
            prefix,
            provider_side,
        ) in (
            (
                "p1",
                "player1",
            ),
            (
                "p2",
                "player2",
            ),
        ):
            for (
                canonical,
                names,
            ) in aliases.items():
                result[
                    f"{prefix}_{canonical}"
                ] = side_value(
                    provider_side,
                    names,
                )

        return result

    @classmethod
    def normalize_match(
        cls,
        raw: dict[str, Any],
        tour: str,
        historical: bool,
    ) -> MatchRecord:
        cup_labels = (cls._event_text(raw), raw.get("_tbt_source_category_name"))
        if (not historical and team_cup_tour(*cup_labels)) or is_united_cup(*cup_labels):
            players = cls._cup_singles_players(raw)
            if players is None:
                raise ValueError("Missing individual team-cup singles identity")
            (p1_id, p1_name, p1_rank), (p2_id, p2_name, p2_rank) = players
        else:
            p1_id, p1_name, p1_rank = cls._player(raw, 1)
            p2_id, p2_name, p2_rank = cls._player(raw, 2)

        if not p1_id or not p2_id:
            raise ValueError("Missing required player identity")
        if p1_id == p2_id:
            raise ValueError("Invalid player identity: both sides have the same player ID")

        # Historical ranking snapshots from the provider are not trusted
        # unless their point-in-time semantics are explicitly guaranteed.
        # Dropping them prevents current-ranking leakage into old matches.
        if historical:
            p1_rank = None
            p2_rank = None

        tournament_obj = first_present(
            raw,
            "tournament",
            "tour",
        )

        if not isinstance(
            tournament_obj,
            dict,
        ):
            tournament_obj = {}

        court_obj = first_present(
            tournament_obj,
            "court",
            "surface",
        )

        rank_obj = first_present(
            tournament_obj,
            "rank",
            "level",
            "category",
        )

        surface_value: Any = (
            first_present(
                raw,
                "surface",
                "court",
                "courtName",
                "groundType",
            )
        )

        if isinstance(
            court_obj,
            dict,
        ):
            surface_value = (
                first_present(
                    court_obj,
                    "name",
                    "court_name",
                    "type",
                )
                or surface_value
            )

        elif isinstance(
            court_obj,
            str,
        ):
            surface_value = (
                court_obj
            )

        tournament_ground = first_present(
            tournament_obj,
            "groundType",
            "ground_type",
        )

        if (
            surface_value
            in (
                None,
                "",
            )
            and tournament_ground
            not in (
                None,
                "",
            )
        ):
            surface_value = (
                tournament_ground
            )

        level_value: Any = (
            first_present(
                raw,
                "tournamentLevel",
                "level",
                "rankName",
            )
        )

        if isinstance(
            rank_obj,
            dict,
        ):
            level_value = (
                first_present(
                    rank_obj,
                    "name",
                    "rank_name",
                    "title",
                )
                or level_value
            )

        elif isinstance(
            rank_obj,
            str,
        ):
            level_value = (
                rank_obj
            )

        category_obj = (
            tournament_obj.get(
                "category"
            )
            if isinstance(
                tournament_obj,
                dict,
            )
            else None
        )

        if (
            level_value
            in (
                None,
                "",
            )
            and isinstance(
                category_obj,
                dict,
            )
        ):
            level_value = (
                first_present(
                    category_obj,
                    "name",
                    "slug",
                )
            )

        tournament_name = (
            first_present(
                raw,
                "tournamentName",
                "eventName",
            )
        )

        tournament_id = (
            first_present(
                raw,
                "tournamentId",
                "tourId",
                "seasonId",
                "seasonid",
            )
        )

        if tournament_obj:
            tournament_name = (
                tournament_name
                or first_present(
                    tournament_obj,
                    "name",
                    "tournamentName",
                    "title",
                )
            )

            tournament_id = (
                tournament_id
                or first_present(
                    tournament_obj,
                    "id",
                    "seasonid",
                    "seasonId",
                    "tournamentId",
                )
            )

        scheduled = first_present(
            raw,
            "startTimestamp",
            "startTime",
            "scheduledAt",
            "scheduled_at",
            "date",
            "matchDate",
            "eventDate",
        )

        scheduled_dt = (
            parse_datetime(
                scheduled
            )
        )

        result_text = first_present(
            raw,
            "result",
            "score",
            "finalScore",
        )

        status = cls._status_text(
            raw
        )

        if not status:
            status = (
                "completed"
                if result_text
                not in (
                    None,
                    "",
                )
                else "upcoming"
            )

        winner_id = cls._winner_id(
            raw=raw,
            p1_id=p1_id,
            p2_id=p2_id,
            historical=historical,
            status=status,
            result_text=result_text,
        )
        if status not in {"finished", "completed", "ended", "ft"}:
            winner_id = None

        round_obj = first_present(
            raw,
            "round",
            "roundInfo",
        )

        round_name = first_present(
            raw,
            "roundName",
            "round_name",
        )

        round_id = first_present(
            raw,
            "roundId",
            "round_id",
        )

        if isinstance(
            round_obj,
            dict,
        ):
            round_id = (
                round_id
                or first_present(
                    round_obj,
                    "id",
                    "roundId",
                    "key",
                )
            )

            round_name = (
                round_name
                or first_present(
                    round_obj,
                    "name",
                    "roundName",
                    "title",
                )
            )

        elif isinstance(
            round_obj,
            str,
        ):
            round_name = (
                round_name
                or round_obj
            )

        round_token = str(
            round_id
            or round_name
            or ""
        ).strip().lower()

        player_pair = sorted(
            (
                str(
                    p1_id
                ),
                str(
                    p2_id
                ),
            )
        )

        # Canonical identity deliberately excludes provider event ID and
        # tournament_id. Both were observed to differ across representations
        # of the same real match.
        #
        # Player order is sorted, so home/away or winner-first reordering
        # does not alter identity.
        match_id = deterministic_id(
            [
                tour.lower(),
                scheduled_dt.date().isoformat(),
                player_pair[0],
                player_pair[1],
                round_token,
            ]
        )

        if raw.get("_tbt_source_category_id") in {785, 213}:
            # Explicit native ITF grade must reach downstream selectors; a
            # generic ATP/WTA gender tag is not the competition.
            level_value = ("ITF Men" if tour == "atp" else "ITF Women") + (
                " " + str(level_value) if level_value and "itf" not in str(level_value).casefold() else "")

        provider_best_of = explicit_best_of_from_event(raw)
        best_of, best_of_source = infer_best_of(
            explicit=provider_best_of,
            tour=tour,
            tournament=tournament_name,
            tournament_level=level_value,
            round_name=round_name,
        )
        normalized_payload = dict(raw)
        normalized_payload["_tbt_match_format"] = {
            "schema": 1,
            "status": "verified" if provider_best_of in {3, 5} else ("inferred" if best_of in {3, 5} else "unknown"),
            "best_of": best_of,
            "source": "provider_payload" if provider_best_of in {3, 5} else best_of_source,
        }

        indoor_raw = (
            first_present(
                raw,
                "indoor",
                "isIndoor",
            )
        )

        indoor = (
            None
            if indoor_raw is None
            else bool(
                indoor_raw
            )
        )

        surface = normalize_surface(
            surface_value
        )

        if surface == "clay":
            indoor = agreed_setting(*event_hall_witnesses(raw))
        elif surface_is_indoor(surface_value):
            indoor = True

        normalized_stats = cls._stats(raw)
        # Completed category/event payloads may already contain final structured
        # per-set scores. Parse those independently from any pre-match format
        # inference. A final score can prove BO3/BO5 exactly; an explicit provider
        # bestOf must agree or the S/G score sample fails closed.
        if status in {"finished", "completed", "ended", "ft"}:
            try:
                from ..models.point_rules import competition_rules
                rules = competition_rules(tournament_name, level_value, round_name, tour)
                mtb = bool(rules and rules.match_tiebreak)
                score_stats = parse_event_score(raw, match_tiebreak=mtb, home_is_player1=True, best_of=None)
            except ProviderError:
                score_stats = {}
            if score_stats:
                score_best_of, score_source = exact_best_of_from_score_stats(score_stats)
                if score_best_of in {3, 5}:
                    if provider_best_of in {3, 5} and provider_best_of != score_best_of:
                        normalized_payload["_tbt_match_format"] = {
                            "schema": 2,
                            "status": "conflict",
                            "best_of": None,
                            "source": "provider_vs_finished_score",
                            "provider_best_of": provider_best_of,
                            "score_best_of": score_best_of,
                        }
                        best_of = None
                    else:
                        best_of = provider_best_of or score_best_of
                        best_of_source = "provider_payload" if provider_best_of else score_source
                        normalized_payload["_tbt_match_format"] = {
                            "schema": 2,
                            "status": "verified",
                            "best_of": best_of,
                            "source": best_of_source,
                        }
                        normalized_stats = {
                            **normalized_stats,
                            **parse_event_score(raw, match_tiebreak=mtb, home_is_player1=True, best_of=best_of),
                        }

        return MatchRecord(
            match_id=match_id,
            tour=tour.lower(),
            scheduled_at=scheduled_dt,
            player1_id=p1_id,
            player1_name=p1_name,
            player2_id=p2_id,
            player2_name=p2_name,
            surface=surface,
            tournament=str(
                tournament_name
                or ""
            ),
            tournament_id=str(
                tournament_id
                or ""
            ),
            tournament_level=str(
                level_value
                or ""
            ),
            round_name=str(
                round_name
                or ""
            ),
            player1_rank=p1_rank,
            player2_rank=p2_rank,
            winner_id=winner_id,
            status=status,
            best_of=best_of,
            indoor=indoor,
            stats=normalized_stats,
            provider_payload=normalized_payload,
        )
