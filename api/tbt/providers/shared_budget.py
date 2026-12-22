"""Shared Tennis RapidAPI budget aligned to the provider subscription day.

The provider allowance follows the fixed UTC clock in quota_clock.
One ETag-protected
Azure Table row coordinates every BlinQ TennisAPI caller. Reserve BEFORE every
billable attempt, including retries; never refund an ambiguous network failure.
A 500-request provider reserve is kept untouched, so BlinQ hard-stops at 14,500 of 15,000.
This guard is production-critical and must be deployed before provider work resumes.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from contextvars import ContextVar
import json
import os
import time
from typing import Any
from .budget import RequestBudgetExceeded
from .quota_clock import (
    BRATISLAVA, DAYTIME_PROTECTED_REQUESTS, NIGHT_HISTORY_CAP, PROVIDER_BUDGET_WINDOW, PROVIDER_RESET_UTC,
    ROLLOVER_STOP_BEFORE, daytime_collection_ceiling, history_window, next_provider_reset, provider_day_start,
    rollover_pause, rollover_pause_message,
)

SLOT_SECONDS = 300
# Reset-aligned bucket slots; schema-1 entries migrate without quota undercount.
SLOT_OFFSET_SECONDS = (PROVIDER_RESET_UTC.minute * 60) % SLOT_SECONDS
PROVIDER_PLAN_LIMIT = 15000
PROVIDER_RESERVE = 500
GLOBAL_CEILING = PROVIDER_PLAN_LIMIT - PROVIDER_RESERVE
# The provider clock is UTC; Bratislava is a presentation timezone only.
# ZoneInfo applies CET/CEST DST transitions from the timezone database.
PROVIDER_RESET_TIMEZONE = timezone.utc
DISPLAY_TIMEZONE = BRATISLAVA
RESET_TIMEZONE = PROVIDER_RESET_TIMEZONE
# Derived compatibility names for callers migrating to the shared clock.
RESET_HOUR = PROVIDER_RESET_UTC.hour
RESET_MINUTE = PROVIDER_RESET_UTC.minute
DAILY_STOP_MINUTE = (RESET_MINUTE - int(ROLLOVER_STOP_BEFORE.total_seconds()) // 60) % 60
# Runtime classes retain bounded allocations. History/backfill may opportunistically
# use any provider-day capacity that is still available, but GLOBAL_CEILING remains
# authoritative and always preserves the 500-request provider reserve.
PURPOSE_CAPS = {
    "live": 3000,
    "match": 2500,
    "refresh": GLOBAL_CEILING,
    "history": GLOBAL_CEILING,
}
PURPOSE_INDEX = {name: pos + 1 for pos, name in enumerate(PURPOSE_CAPS)}
TABLE = "BlinQApiBudget"
PARTITION = "rapidapi"
ROW = "rolling24h-v1"
MAX_RETRIES = 12
ITF_DAILY_LIMIT = 9000
# Daytime callers without the hourly spending ceiling keep the former ITF allowance.
ITF_UNSTAGED_DAYTIME_LIMIT = 1000
ITF_CANDIDATE = ContextVar("itf_candidate", default=False)


class SharedBudgetUnavailable(RequestBudgetExceeded):
    """No verified global reservation was possible; do not spend."""

    _SAFE_REASONS = frozenset({
        "storage", "missing_itf_counter", "invalid_itf_counter",
        "invalid_bucket", "unknown_schema", "unreadable",
    })

    def __init__(self, *args, reason="unreadable"):
        super().__init__(*args)
        self.reason = reason if isinstance(reason, str) and reason in self._SAFE_REASONS else "unreadable"


def _denial(reason="unknown", global_remaining=None, purpose_remaining=None,
            itf_remaining=None, observed_at_utc=None):
    return dict(reason=reason, global_remaining=global_remaining,
                purpose_remaining=purpose_remaining, itf_remaining=itf_remaining,
                observed_at_utc=observed_at_utc)


def _read_denial(body):
    """Project only known values from the authenticated reservation response."""
    reason = body.get("reason")
    if body.get("error") != "api_budget_exhausted" or reason not in (
        "global_limit", "purpose_limit", "itf_daily_limit", "itf_daytime_limit",
        "protected_window", "night_limit", "night_reserve", "daytime_limit", "rollover",
    ):
        return _denial()
    try:
        measured = datetime.fromisoformat(body["observed_at_utc"])
        if measured.utcoffset() != timedelta(0):
            return _denial()
    except (KeyError, TypeError, ValueError):
        return _denial()
    if reason == "rollover":
        return _denial(reason, observed_at_utc=measured.isoformat())
    fields = ("global_remaining", "purpose_remaining", "itf_remaining")
    balances = [body.get(key) for key in fields]
    if any(type(n) is not int or not 0 <= n <= cap for n, cap in
           zip(balances, (GLOBAL_CEILING, GLOBAL_CEILING, ITF_DAILY_LIMIT))):
        return _denial()
    if (reason == "itf_daily_limit" and
            (balances[2] != 0 or balances[0] == 0 or balances[1] != balances[0])):
        return _denial()
    return _denial(reason, *balances, observed_at_utc=measured.isoformat())


class SharedBudgetExhausted(RequestBudgetExceeded):
    """The shared ceiling or this purpose's allocation was reached."""

    def __init__(self, *args, denial=None):
        super().__init__(*args)
        self.denial = denial or _denial()


class ItfDailyExhausted(SharedBudgetExhausted):
    """The ITF sublimit denied this reservation, regardless of global balance."""


def _now_slot(now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("Budget times must be timezone-aware")
    return int(now.timestamp() - SLOT_OFFSET_SECONDS) // SLOT_SECONDS


def _slot_utc(slot: int) -> datetime:
    return datetime.fromtimestamp(slot * SLOT_SECONDS + SLOT_OFFSET_SECONDS, tz=timezone.utc)


def _provider_day_start_slot(slot: int) -> int:
    return _now_slot(provider_day_start(_slot_utc(slot)))


def _provider_day_next_reset(slot: int) -> datetime:
    return next_provider_reset(_slot_utc(slot))


def _normalized(raw: object, slot: int) -> list[list[int]]:
    if raw is None:
        return []
    if not isinstance(raw, dict) or raw.get("schema") not in (1, 2, 3):
        raise SharedBudgetUnavailable("Unknown API budget ledger schema", reason="unknown_schema")
    buckets = raw.get("buckets", [])
    if not isinstance(buckets, list):
        raise SharedBudgetUnavailable("Invalid budget ledger", reason="invalid_bucket")
    start_slot = _provider_day_start_slot(slot)
    values: dict[int, list[int]] = {}
    for entry in buckets:
        if not isinstance(entry, list) or len(entry) != 5:
            raise SharedBudgetUnavailable("Invalid budget bucket", reason="invalid_bucket")
        try:
            numbers = [int(v) for v in entry]
        except (ValueError, TypeError, OverflowError) as exc:
            raise SharedBudgetUnavailable("Invalid budget bucket", reason="invalid_bucket") from exc
        minute_slot = numbers[0]
        if raw["schema"] == 1:
            # Count a legacy bucket through its end to preserve spend when
            # the unaligned bucket straddles the current provider reset.
            legacy_start = minute_slot * SLOT_SECONDS
            current_start = slot * SLOT_SECONDS + SLOT_OFFSET_SECONDS
            # The legacy clock can legitimately start a bucket inside the
            # current reset-aligned five-minute slot.
            if legacy_start >= current_start + SLOT_SECONDS:
                raise SharedBudgetUnavailable("Future-dated legacy budget bucket", reason="invalid_bucket")
            legacy_end = datetime.fromtimestamp(
                legacy_start + SLOT_SECONDS - 1, tz=timezone.utc
            )
            # The ongoing legacy bucket might not have ended yet; it is still
            # already spent, so include it in the current new-provider slot.
            minute_slot = min(_now_slot(legacy_end), slot)
            numbers[0] = minute_slot
        if any(v < 0 for v in numbers[1:]) or minute_slot > slot:
            raise SharedBudgetUnavailable("Corrupt or future-dated budget bucket", reason="invalid_bucket")
        if minute_slot >= start_slot:
            if minute_slot in values:
                raise SharedBudgetUnavailable("Duplicate budget bucket", reason="invalid_bucket")
            values[minute_slot] = numbers
    return [values[key] for key in sorted(values)]


def _summary(buckets: list[list[int]], slot: int) -> dict[str, Any]:
    spent = {name: sum(item[idx] for item in buckets)
             for name, idx in PURPOSE_INDEX.items()}
    total = sum(spent.values())
    global_remaining = max(0, GLOBAL_CEILING - total)
    next_reset_utc = _provider_day_next_reset(slot)
    next_reset_bratislava = next_reset_utc.astimezone(DISPLAY_TIMEZONE)
    return {
        "schema": 2,
        "window": PROVIDER_BUDGET_WINDOW,
        "updated_slot": slot,
        "provider_day_start_slot": _provider_day_start_slot(slot),
        "next_reset_utc": next_reset_utc.isoformat(),
        "next_reset_bratislava": next_reset_bratislava.isoformat(),
        "next_reset_bratislava_time": next_reset_bratislava.strftime("%H:%M"),
        "next_reset_bratislava_zone": next_reset_bratislava.tzname(),
        "display_timezone": "Europe/Bratislava",
        "provider_plan_limit": PROVIDER_PLAN_LIMIT,
        "global_limit": GLOBAL_CEILING,
        "global_spent": total,
        "global_remaining": global_remaining,
        "reserved_provider_headroom": PROVIDER_RESERVE,
        "itf_daily_limit": ITF_DAILY_LIMIT,
        "purpose_limits": dict(PURPOSE_CAPS),
        "spent": spent,
        "remaining": {name: min(global_remaining, max(0, PURPOSE_CAPS[name] - spent[name]))
                      for name in PURPOSE_CAPS},
    }


def _itf_spent(ledger, day, historical_spend):
    # Historical buckets predating ITF attribution may include paid ITF attempts.
    itf_spent = min(ITF_DAILY_LIMIT, historical_spend)
    if ledger and ledger.get("schema") == 3:
        # Legacy schema-3 rows may predate both ITF fields. Their existing
        # global/purpose buckets remain authoritative. GET does not migrate;
        # calculate() adds both fields in the next existing conditional write.
        if "itf_day" not in ledger and "itf_spent" not in ledger:
            return 0
        if "itf_day" not in ledger or "itf_spent" not in ledger:
            raise SharedBudgetUnavailable("Missing daily ITF counter", reason="missing_itf_counter")
        if (type(ledger["itf_day"]) is not int or type(ledger["itf_spent"]) is not int
                or not 0 <= ledger["itf_day"] <= day
                or not 0 <= ledger["itf_spent"] <= GLOBAL_CEILING):
            raise SharedBudgetUnavailable("Invalid daily ITF counter", reason="invalid_itf_counter")
        itf_spent = ledger["itf_spent"] if ledger["itf_day"] == day else 0
    return itf_spent


def _decode_ledger(entity):
    """A missing row is distinct from a present row with unreadable payload."""
    try:
        ledger = json.loads(entity["payload"])
    except (ValueError, KeyError, TypeError) as exc:
        raise SharedBudgetUnavailable("API budget ledger unreadable", reason="unreadable") from exc
    if not isinstance(ledger, dict):
        raise SharedBudgetUnavailable("Unknown API budget ledger schema", reason="unknown_schema")
    return ledger


def calculate(ledger: dict | None, purpose: str, requested: int = 1,
              *, now: datetime | None = None, staged: bool = False) -> tuple[dict, dict]:
    """Pure reservation planning; no paid API or storage requests."""
    instant = now or datetime.now(timezone.utc)
    if instant.tzinfo is None:
        raise ValueError("Budget times must be timezone-aware")
    if rollover_pause(instant):
        raise SharedBudgetExhausted(rollover_pause_message(), denial=_denial(
            "rollover", observed_at_utc=instant.astimezone(timezone.utc).isoformat()))
    if purpose not in {*PURPOSE_CAPS, "itf"}:
        raise ValueError("Unknown budget purpose")
    if isinstance(requested, bool) or not isinstance(requested, int) or not 1 <= requested <= 3000:
        raise ValueError("Requests must be an integer from 1 to 3000")
    slot = _now_slot(instant)
    buckets = _normalized(ledger, slot)
    before = _summary(buckets, slot)
    day = _provider_day_start_slot(slot)
    itf_spent = _itf_spent(ledger, day, before["spent"]["history"])
    # Capture the decision input before speculative ITF accounting. Never read
    # a later balance or reuse the last successful reservation for a denial.
    allocation = "history" if purpose == "itf" else purpose
    balances = (before["global_remaining"], before["remaining"][allocation],
                max(0, ITF_DAILY_LIMIT - itf_spent), instant.astimezone(timezone.utc).isoformat())

    def denied(reason, message):
        if before["global_remaining"] < requested:
            reason = "global_limit"
        error = ItfDailyExhausted if reason == "itf_daily_limit" else SharedBudgetExhausted
        return error(message, denial=_denial(reason, *balances))

    itf_request = purpose == "itf"
    if itf_request:
        if (not staged and history_window(instant) == "day"
                and itf_spent + requested > ITF_UNSTAGED_DAYTIME_LIMIT):
            raise denied("itf_daytime_limit", "ITF daytime allocation exhausted")
        itf_spent += requested
        purpose = "history"
    if purpose == "history":
        phase = history_window(instant)
        if phase == "protected":
            raise denied("protected_window", "Historical collection is outside its permitted window")
        if staged and phase == "day" and before["global_spent"] + requested > daytime_collection_ceiling(instant):
            raise denied("daytime_limit", "Daytime history hourly allocation exhausted")
        if phase == "night" and before["spent"]["history"] + requested > NIGHT_HISTORY_CAP:
            # The same ETag transaction guards every history caller, including
            # ITF, retries and separate workflow invocations in this provider day.
            raise denied("night_limit", "Night history allocation exhausted")
        if phase == "night" and before["global_remaining"] - requested < DAYTIME_PROTECTED_REQUESTS:
            # Other purposes may already have spent tonight; still leave the day its share.
            raise denied("night_reserve", "Night history must leave the daytime allocation")
    if (before["global_remaining"] < requested
            or before["remaining"][purpose] < requested):
        raise denied("purpose_limit", "Shared Tennis API budget exhausted")
    # Only the isolated ITF limit permits switching to another history task.
    if itf_request and itf_spent > ITF_DAILY_LIMIT:
        raise denied("itf_daily_limit", "ITF daily allocation exhausted")
    if not buckets or buckets[-1][0] != slot:
        buckets.append([slot, 0, 0, 0, 0])
    buckets[-1][PURPOSE_INDEX[purpose]] += requested
    after = _summary(buckets, slot)
    updated = {"schema": 3, "buckets": buckets, "itf_day": day, "itf_spent": itf_spent}
    after["itf_spent"] = itf_spent
    return updated, after


def _conflict(exc: Exception) -> bool:
    code = getattr(exc, "status_code", None)
    name = type(exc).__name__.lower()
    return code in (409, 412) or any(
        marker in name for marker in ("conflict", "precondition", "resourceexists")
    )


def reserve(purpose: str, requested: int = 1, *, now: datetime | None = None,
            table: Any = None, paced: bool | None = None, pace_table: Any = None,
            staged: bool = False) -> dict:
    """Atomic reservation in the same durable store used by BlinQ admin.

    Table may be injected in tests. Retries only on optimistic write races,
    never on uncertain transport failures.
    """
    if purpose not in {*PURPOSE_CAPS, "itf"}:
        raise ValueError("Unknown budget purpose")
    # Capture runtime provenance before resolving the Azure Table client.
    # Otherwise a direct Azure caller could silently miss the default pace.
    runtime_default_paced = (table is None and bool(
        os.getenv("FUNCTIONS_WORKER_RUNTIME", "").strip()))
    if table is None:
        from ..services.admin_storage import _table
        try:
            table = _table(TABLE)
        except Exception as exc:
            raise SharedBudgetUnavailable("API budget storage unavailable", reason="storage") from exc
    # Reserve a global time slot before the independent provider-day quota.
    # A failed daily budget may waste a time slot but cannot spend quota on a
    # request that never happens. Both operations fail closed on store errors.
    pace_proof = None
    if paced is None:
        # Runtime direct storage reservations must not silently bypass the
        # distributed limiter. Injected synthetic tables keep old test rules.
        paced = runtime_default_paced
    if paced:
        from .shared_rate import SharedRateBusy, reserve_pace
        # Runtime callers share one CAS-protected 6/s slot coordinator.
        # Brief slot collisions are expected under concurrent LIVE/match
        # workers, not a provider outage or an excuse to spend unmetered.
        # No daily quota is reserved until a pace slot is confirmed.
        for pace_attempt in range(12):
            try:
                pace_proof = reserve_pace(table=pace_table)
                break
            except SharedRateBusy as exc:
                if pace_attempt == 11:
                    raise
                time.sleep(max(0.005, min(exc.retry_after_seconds, 0.25)))
    for attempt in range(MAX_RETRIES):
        try:
            entity = table.get_entity(partition_key=PARTITION, row_key=ROW)
        except Exception as exc:
            from ..services.admin_storage import _storage_not_found
            if not _storage_not_found(exc):
                raise SharedBudgetUnavailable("API budget read failed", reason="storage") from exc
            entity = None
        try:
            ledger = _decode_ledger(entity) if entity is not None else None
            new_ledger, result = calculate(ledger, purpose, requested, now=now, staged=staged)
            updated = {"PartitionKey": PARTITION, "RowKey": ROW,
                       "payload": json.dumps(new_ledger, separators=(",", ":"))}
            if entity is None:
                table.create_entity(updated)
            else:
                from azure.core import MatchConditions
                etag = getattr(entity, "metadata", {}).get("etag")
                if etag is None:
                    raise SharedBudgetUnavailable("Budget store lacks conditional writes")
                table.update_entity(
                    updated, mode="merge", etag=etag,
                    match_condition=MatchConditions.IfNotModified,
                )
            # Threshold events are emitted after the durable reservation commits.
            # Failed monitoring must never refund or duplicate an API allowance.
            try:
                from ..services.ops_storage import record_system_event
                for key, spent, limit in (
                    ("global", result["global_spent"], GLOBAL_CEILING),
                    (purpose, result["itf_spent"], ITF_DAILY_LIMIT) if purpose == "itf" else
                    (purpose, result["spent"][purpose], PURPOSE_CAPS[purpose]),
                ):
                    for percent in (80, 95):
                        if (spent - requested) * 100 < percent * limit <= spent * 100:
                            record_system_event(
                                "warning" if percent == 80 else "error",
                                "api-budget",
                                f"TennisAPI {key} budget reached {percent}%",
                                details={"purpose": key, "spent": spent,
                                         "limit": limit, "threshold": percent},
                            )
            except Exception:
                pass
            if pace_proof is not None:
                result["rate_pace"] = {"schema": pace_proof["pace_schema"],
                                       "max_rps": pace_proof["max_rps"]}
            return result
        except SharedBudgetExhausted:
            raise
        except Exception as exc:
            if isinstance(exc, SharedBudgetUnavailable):
                raise
            if not _conflict(exc):
                raise SharedBudgetUnavailable("API budget reservation failed") from exc
            # ETag conflict: re-read and retry; never overwrite another reserve.
            if attempt + 1 == MAX_RETRIES:
                raise SharedBudgetUnavailable("API budget contention") from exc
            time.sleep(min(0.025 * (attempt + 1), 0.15))
    raise SharedBudgetUnavailable("API budget contention")


def status(*, now: datetime | None = None, table: Any = None) -> dict:
    if table is None:
        from ..services.admin_storage import _table
        try:
            table = _table(TABLE)
        except Exception as exc:
            raise SharedBudgetUnavailable("API budget storage unavailable", reason="storage") from exc
    try:
        row = table.get_entity(partition_key=PARTITION, row_key=ROW)
    except Exception as exc:
        from ..services.admin_storage import _storage_not_found
        if _storage_not_found(exc):
            return {**_summary([], _now_slot(now)), "itf_spent": 0}
        raise SharedBudgetUnavailable("API budget read failed", reason="storage") from exc
    try:
        ledger = _decode_ledger(row)
        slot = _now_slot(now)
        summary = _summary(_normalized(ledger, slot), slot)
        summary["itf_spent"] = _itf_spent(ledger, _provider_day_start_slot(slot), summary["spent"]["history"])
        return summary
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        raise SharedBudgetUnavailable("API budget ledger unreadable", reason="unreadable") from exc


# Shared Budget Service outages (HTTP 5xx, timeouts) interrupted whole
# harvest jobs on 2026-12-10. Retry briefly before failing closed.
TRANSIENT_RETRIES = 4
TRANSIENT_BACKOFF = (1.0, 2.0, 4.0, 8.0)


class HttpReservation:
    """Per-attempt reservation for GitHub Actions jobs without storage keys."""

    def __init__(self, endpoint: str, token: str, purpose: str) -> None:
        if not endpoint.startswith("https://") or "/api/v1/internal/api-budget/reserve" not in endpoint:
            raise ValueError("Shared budget endpoint must be HTTPS")
        if not token or purpose not in {*PURPOSE_CAPS, "itf"}:
            raise ValueError("Missing budget credential or invalid purpose")
        self.endpoint = endpoint
        self.token = token
        self.purpose = purpose
        self.reservations = 0
        self.last_budget = None
        import httpx
        self._http = httpx.Client(timeout=7.0)

    def close(self) -> None:
        self._http.close()

    def __call__(self, client=None, cfg=None, *, enrichment=False) -> None:
        try:
            # A distributed pace denial must never count as a paid attempt.
            # Wait only for the server-provided short slot and re-reserve.
            purpose = "itf" if self.purpose == "history" and ITF_CANDIDATE.get() else self.purpose
            if purpose in {"history", "itf"} and os.getenv("BLINQ_CDB_FILL_AUTO") == "1":
                purpose = "cdb_auto_" + purpose
            transient_failures = 0
            for pace_retry in range(24):
                try:
                    response = self._http.post(
                        self.endpoint,
                        headers={"X-Blinq-Worker-Token": self.token},
                        json={"purpose": purpose, "requests": 1},
                    )
                except Exception:
                    # Timeout/connection reset. A retry may over-count one
                    # reservation (conservative), never under-count paid use.
                    transient_failures += 1
                    if transient_failures > TRANSIENT_RETRIES:
                        raise
                    time.sleep(TRANSIENT_BACKOFF[transient_failures - 1])
                    continue
                if response.status_code in {502, 503, 504}:
                    transient_failures += 1
                    if transient_failures > TRANSIENT_RETRIES:
                        break
                    time.sleep(TRANSIENT_BACKOFF[transient_failures - 1])
                    continue
                if response.status_code == 429:
                    try:
                        denial = response.json()
                        is_pace = denial.get("error") == "api_rate_busy"
                    except (ValueError, AttributeError):
                        denial = {}
                        is_pace = False
                    detail = _read_denial(denial)
                    if purpose == "cdb_auto_itf" and detail["reason"] == "itf_daily_limit":
                        raise ItfDailyExhausted("ITF daily allocation exhausted", denial=detail)
                    if is_pace:
                        if pace_retry == 23:
                            raise SharedBudgetUnavailable("Shared API pace queue exhausted")
                        try:
                            delay = float(response.headers.get("Retry-After", "0.18"))
                        except (TypeError, ValueError):
                            delay = 0.18
                        time.sleep(max(0.02, min(delay, 0.5)))
                        continue
                    raise SharedBudgetExhausted("Shared Tennis API budget exhausted", denial=detail)
                break
            if response.status_code != 200:
                raise SharedBudgetUnavailable("Shared API budget verification failed")
            payload = response.json()
            budget = payload.get("budget") if isinstance(payload, dict) else None
            if (payload.get("ok") is not True or not isinstance(budget, dict)
                    or budget.get("window") != PROVIDER_BUDGET_WINDOW
                    or type(budget.get("provider_plan_limit")) is not int
                    or budget["provider_plan_limit"] != PROVIDER_PLAN_LIMIT
                    or type(budget.get("global_limit")) is not int
                    or budget["global_limit"] != GLOBAL_CEILING
                    or type(budget.get("reserved_provider_headroom")) is not int
                    or budget["reserved_provider_headroom"] != PROVIDER_RESERVE
                    or type(budget.get("global_spent")) is not int
                    or not 1 <= budget["global_spent"] <= GLOBAL_CEILING
                    or type(budget.get("global_remaining")) is not int
                    or budget["global_remaining"] != GLOBAL_CEILING - budget["global_spent"]
                    or budget.get("schema") != 2
                    or (os.getenv("BLINQ_SHARED_RPS_REQUIRED", "").strip().lower()
                        in {"1", "true", "yes", "on"}
                        and budget.get("rate_pace") != {"schema": 1, "max_rps": 6})):
                # A stale Azure runtime may still use an older, looser limit.
                # Fail closed rather than trusting only a successful HTTP status.
                raise SharedBudgetUnavailable("Shared API budget contract mismatch")
            self.reservations += 1
            self.last_budget = budget
        except RequestBudgetExceeded:
            raise
        except Exception as exc:
            raise SharedBudgetUnavailable("Cannot reserve shared API capacity") from exc


def from_environment():
    endpoint = os.getenv("BLINQ_SHARED_API_BUDGET_URL", "").strip()
    token = os.getenv("BLINQ_SHARED_API_BUDGET_TOKEN", "").strip()
    purpose = os.getenv("BLINQ_SHARED_API_BUDGET_PURPOSE", "").strip()
    if not (endpoint or token or purpose):
        return None
    # Partially configured jobs must never fall back to unmetered calls.
    if not all((endpoint, token, purpose)):
        raise SharedBudgetUnavailable("Incomplete shared API budget configuration")
    return HttpReservation(endpoint, token, purpose)
