"""Scheduling policy for the external clock; never reserves or spends quota."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from tbt.providers.quota_clock import (
    daytime_history_cutoff,
    daytime_collection_ceiling,
    morning_offer_start,
    next_provider_reset,
    nightly_history_window,
    provider_day_start,
)

# Keep enough time for the native data.yml job to bootstrap before paid cutoff.
BOOTSTRAP_MARGIN = timedelta(minutes=15)
AUTO_API_LAST_TOPUP_SK = time(21, 30)
BRATISLAVA = ZoneInfo("Europe/Bratislava")


@dataclass(frozen=True)
class CollectionWindow:
    provider_start: datetime
    phase: str
    cutoff: datetime

    @property
    def launch_deadline(self) -> datetime:
        return self.cutoff - BOOTSTRAP_MARGIN


def collection_window(instant: datetime) -> CollectionWindow | None:
    if instant.utcoffset() is None:
        raise ValueError("Provider dispatch timestamp must be timezone-aware")
    utc = instant.astimezone(timezone.utc)
    reset = provider_day_start(utc)
    night_start, night_end = nightly_history_window(utc)
    if night_start <= utc < night_end:
        return CollectionWindow(reset, "night", night_end)
    day_end = daytime_history_cutoff(utc)
    if morning_offer_start(utc) <= utc < day_end:
        # Clock eligibility is not proof of issuance. The orchestrator gates
        # this case on an independently verified current-morning publication.
        return CollectionWindow(reset, "day", day_end)
    return None


DAY_CALENDAR_CAP = 600
# data.yml waits at most 20 minutes for the CDB lock that a calendar block holds for about 15.
TENNIS_REFRESH_SK = (time(8, 15), time(10, 15), time(12, 15), time(15, 15), time(18, 15))
REFRESH_CLEARANCE = timedelta(minutes=30)


def tennis_refresh_near(now: datetime) -> bool:
    local = now.astimezone(BRATISLAVA)
    return any(timedelta(0) <= datetime.combine(local.date(), start, BRATISLAVA) - local < REFRESH_CLEARANCE
               for start in TENNIS_REFRESH_SK)


def closeout_budget_remaining(now: datetime, budget: dict) -> int | None:
    """Use a same-provider-day receipt; the per-request shared CAS stays authoritative."""
    if not isinstance(budget, dict) or budget.get("next_reset_utc") != next_provider_reset(now).isoformat():
        return None
    remaining = budget.get("remaining")
    if not isinstance(remaining, dict):
        return None
    spent, global_left, history_left = budget.get("global_spent"), budget.get("global_remaining"), remaining.get("history")
    if any(type(x) is not int or x < 0 for x in (spent, global_left, history_left)):
        return None
    if budget.get("global_limit") != 14500 or spent + global_left != 14500 or history_left > global_left:
        return None
    return max(0, min(global_left, history_left, daytime_collection_ceiling(now) - spent))


def day_calendar_limit(now: datetime, *, cutoff: str, morning_confirmed: bool,
                            queue_exhausted: bool, itf_denied: bool, unsafe_attempt: bool,
                            useful_gain: bool, has_block: bool, paid: int, allocation: int,
                            remaining: int | None) -> int | None:
    """Absolute per-run ceiling for one daytime block of never collected match days, only when statistics have run out."""
    if (not morning_confirmed or not queue_exhausted or itf_denied or unsafe_attempt
            or useful_gain or not has_block):
        return None
    if type(remaining) is not int or remaining <= 0 or paid >= allocation:
        return None
    window = collection_window(now)
    if (window is None or window.phase != "day" or
            tennis_refresh_near(now) or
            cutoff != window.cutoff.isoformat()):
        return None
    return paid + min(DAY_CALENDAR_CAP, allocation - paid, remaining)


def provider_launch_deadline(created: datetime) -> datetime:
    """Pin the launch cutoff to the provider day and phase when queued."""
    window = collection_window(created)
    return window.launch_deadline if window else created.astimezone(timezone.utc)


def hourly_wait_window_open(now: datetime) -> bool:
    window = collection_window(now)
    return window is not None and now < window.launch_deadline


def early_collection_mode(now: datetime, window: CollectionWindow) -> str:
    """Preserve the existing bounded 12:00 UTC extras rotation in daytime."""
    return ("extras" if window.phase == "day" and now.astimezone(timezone.utc).hour == 12
            else "statistics")


def completed_history_end(now: datetime):
    """Use only complete UTC days accepted by the native history importer.

    At local midnight Bratislava is already on the next calendar day while
    UTC is still yesterday. The previous local-only end date caused the
    guarded nightly gapfill to fail before its first provider request.
    """
    if now.utcoffset() is None:
        raise ValueError("An aware dispatch time is required")
    utc_date = now.astimezone(timezone.utc).date()
    local_date = now.astimezone(BRATISLAVA).date()
    return min(utc_date, local_date) - timedelta(days=1)


SMOKE_SOURCE = "operator-approved-500-statistics-smoke"


def operator_smoke_request_cap(path, *, enabled: bool, now: datetime) -> int | None:
    """Apply a fresh operator's *restrictive* <=500-call cap to one tick only.

    Only a non-dry-run, marker-approved push of the existing hourly tick can
    use this override. The existing shared CAS ledger, provider-header and
    writer checks remain authoritative.
    """
    if not enabled:
        return None

    import json
    from pathlib import Path

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if payload.get("source") != SMOKE_SOURCE:
        raise ValueError("Invalid operator smoke request source; no dispatch")
    if (payload.get("schema") != 1 or type(payload.get("max_requests")) is not int
            or not 1 <= payload["max_requests"] <= 500):
        raise ValueError("Invalid operator smoke request cap; no dispatch")

    requested = datetime.fromisoformat(str(payload.get("requested_utc", "")).replace("Z", "+00:00"))
    if requested.tzinfo is None or now.tzinfo is None:
        raise ValueError("Operator smoke request must use timezone-aware UTC")
    age = now.astimezone(timezone.utc) - requested.astimezone(timezone.utc)
    if not timedelta(0) <= age <= timedelta(minutes=25):
        raise ValueError("Operator smoke request expired or not yet valid; no dispatch")
    return payload["max_requests"]


def _external_slot(instant: datetime) -> str:
    window = collection_window(instant)
    if window is None:
        return ""
    if window.phase == "night":
        # Midnight is not a new provider day or a second night grant.
        return f"{window.provider_start.date().isoformat()}:night"
    return instant.astimezone(timezone.utc).strftime("%Y-%m-%dT%H") + ":day"


def external_clock_gapfill_decision(now: datetime, workflow_runs: list[dict]) -> tuple[bool, str, str]:
    """Reuse existing Match Status dispatch, with only one persisted night slot."""
    window = collection_window(now)
    if window is None:
        return False, "outside_existing_guarded_slots", ""
    if now >= window.launch_deadline:
        return False, "provider_cutoff_preflight", ""
    if window.phase == "day" and now.astimezone(BRATISLAVA).time() >= AUTO_API_LAST_TOPUP_SK:
        # The ordered pre-existing Auto API 21:30 SK job is the last top-up.
        # This disables only new Match Status ticks, not the direct launch.
        return False, "existing_closeout_owns_last_day_slot", ""
    now = now.astimezone(timezone.utc)
    target_slot = _external_slot(now)
    recent = []
    for item in workflow_runs:
        if item.get("event") != "workflow_dispatch":
            continue
        raw = str(item.get("created_at") or "")
        created = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if created.tzinfo is None:
            raise ValueError("Ambiguous orchestrator run timestamp; fail closed")
        created = created.astimezone(timezone.utc)
        if created > now + timedelta(minutes=2):
            raise ValueError("Future orchestrator run timestamp; fail closed")
        if created < now - timedelta(hours=6):
            continue
        recent.append((created, item))

    # Never queue competing orchestrators while one is active or pending.
    if any(str(run.get("status")) in
           {"requested", "queued", "pending", "waiting", "in_progress"}
           for _, run in recent):
        return False, "orchestrator_already_active", target_slot

    failures_in_slot = sum(
        1 for created, run in recent
        if _external_slot(created) == target_slot
        and run.get("status") == "completed"
        and run.get("conclusion") in {"failure", "cancelled", "timed_out"}
    )
    if failures_in_slot >= 2:
        # A third identical retry would obscure the original failure.
        # The next staged hour can make a new attempt after investigation.
        return False, "repeated_guard_failures_need_diagnosis", target_slot

    for created, run in recent:
        if _external_slot(created) != target_slot:
            continue
        if run.get("status") == "completed" and run.get("conclusion") == "success":
            return False, "already_dispatched_this_slot", target_slot
        # Allow an automatic retry on the next existing 15-minute tick
        # after genuine guard failure, not duplicate runs immediately.
        if now - created < timedelta(minutes=12):
            return False, "retry_cooldown", target_slot

    return True, "eligible_external_clock_tick", target_slot
