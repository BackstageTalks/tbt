from pathlib import Path
from collections import defaultdict, deque
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from threading import Lock
from concurrent.futures import ThreadPoolExecutor
import copy
import gzip
import hashlib
import ipaddress
import hmac
import logging
import json
import re
import os
import time
import zlib
import smtplib

import azure.functions as func

from tbt.config import settings
from tbt.services.bracket import (
    BRATISLAVA, build_feed as build_bracket_feed, load_bracket_snapshot,
    admin_brackets, prediction_summary, public_brackets, strip_bracket_financials, save_bracket_snapshot, settle_draws, update_bracket_predictions,
)
from tbt.services.bracket_presentation import enrich_draws, load_index as load_bracket_index
from tbt.services.bracket_observations import ObservedBracketEvents
from tbt.services.bracket_discovery import discover_bracket_events
from tbt.errors import ConfigurationError, ProviderError
from tbt.services.auth import (
    AuthUnavailable,
    auth_provider,
    is_admin,
    is_suspended,
    public_account,
    profile_claims,
    request_authorization,
    update_firebase_profile,
    verify_user,
    firebase_get_user_by_email,
    firebase_get_user,
    firebase_app,
)
from tbt.services.admin_accounts import (
    delete_user_account,
    get_user,
    list_users,
    tg_private_state,
    update_user_access,
    update_user_identity,
)
from tbt.services.account_storage import (
    load_account_metadata,
    load_account_metadata_many,
    normalize_profile_update,
    NavigationPreferenceConflict,
    normalize_admin_metadata_update,
    record_admin_metadata_audit,
    save_admin_metadata,
    save_profile_metadata,
    record_manual_payment,
    list_manual_payments,
    list_account_audit,
    list_account_activity,
    account_activity_settings,
    save_account_activity_settings,
    prune_account_activity,
    confirm_telegram_cleanup,
    delete_account_metadata,
    save_daily_access_allocations,
)
from tbt.services.admin_storage import (
    AdminStorageUnavailable,
    UIConfigVersionConflict,
    admin_storage_backend,
    admin_storage_diagnostics,
    banner_analytics_summary,
    load_runtime_ui_config,
    load_effective_ui_config,
    load_effective_ui_config_with_revision,
    list_runtime_ui_snapshots,
    load_runtime_ui_snapshot,
    record_banner_event,
    save_runtime_ui_config,
    ui_config_revision,
    list_insights,
    save_insight,
    delete_insight,
    list_info_results,
    info_result_retention_days,
    save_info_result_retention,
    cleanup_info_results,
    save_info_result,
    delete_info_result,
    mark_insight_read,
    list_project_groups,
    save_project_group,
    delete_project_group,
    join_project_group,
    leave_project_group,
    set_project_member_payment,
    save_live_worker_status,
    load_live_worker_status,
    save_live_odds_peak,
    load_live_odds_peak,
    save_match_status_snapshot,
    load_match_status_snapshot,
    save_account_worker_status,
    load_account_worker_status,
    save_model_calibration_status,
    load_model_calibration_status,
    live_min_level,
    membership_levels_from,
    list_live_radar_results,
    delete_live_radar_result,
    history_retention_settings,
    save_history_retention,
    cleanup_history,
    run_history_retention,
    run_history_retention_guarded,
)
from tbt.services.content_news import news_pool
from tbt.services.media_storage import (
    MediaStorageUnavailable, download_media, media_storage_diagnostics, upload_media,
)
from tbt.services.push_notifications import (
    delete_subscription, push_storage_diagnostics, save_subscription, subscription_preferences, sync_push_access, webpush_config,
    PUSH_TABLE, _clean_subscription, _get_subscription_row, _subscription_from_row,
)
from tbt.services import match_reminders, offer_push
from tbt.services.admin_storage import _table as _reminder_table
from tbt.services.ops_storage import record_system_event, list_system_events
from tbt.services.feed import read_feed, read_serving_source_cached, visible_feed, serving_artifact_readback, _row_betting_day
from tbt.services.ace_winner_bridge import with_issued_ace_leader_signals
from tbt.services.most_aces_pricing import annotate_most_aces_offer
from tbt.services.issued_authority import (
    filter_unissued_offers, load_authority, persist_authority, validate_authority,
)
from tbt.services.morning_offer_status import offer_is_preparing, prior_offer_was_served, record_refresh
from tbt.services.dashboard_kpis import admin_dashboard_kpi_config, selected_dashboard_cards
from tbt.services.shared_home_kpis import (
    SHARED_PLANS as SHARED_HOME_KPI_PLANS, enabled as shared_home_kpis_enabled,
    results_token, shared_dashboard_cards, with_today_values,
)
from tbt.services.result_exclusions import (
    result_candidates, load_result_exclusions, set_result_exclusions,
    apply_result_exclusions,
)
from tbt.providers.rapidapi import RapidTennisClient
from tbt.providers.quota_clock import PROVIDER_BUDGET_WINDOW
from tbt.providers.shared_budget import (
    reserve as reserve_shared_api_budget,
    status as shared_api_budget_status,
    PURPOSE_CAPS,
    PROVIDER_PLAN_LIMIT,
    PROVIDER_RESERVE,
    GLOBAL_CEILING,
    SharedBudgetExhausted,
    SharedBudgetUnavailable,
)
from tbt.providers.shared_rate import SharedRateBusy, SharedRateUnavailable
from tbt.services.entitlements import (
    filter_feed_for_access,
    filter_results_for_categories,
    filter_results_for_issued_day,
    filter_results_for_member_limits,
    entitlement_manifest,
    match_detail_entitlements,
    match_intelligence_row_authorized,
    redact_match_intelligence,
    scrub_clv_internal_fields,
    build_daily_access_state,
)
from tbt.services.login_metrics import load_login_statistics, TRACKING_STARTED_AT
from tbt.services.page_reload_metrics import record_reload, load_reload_statistics
from tbt.services import pwa_usage
from tbt.services.account_telemetry import (
    load_account_telemetry_settings, save_account_telemetry_settings,
    prune_account_telemetry,
)
from tbt.services.account_inactivity import run_inactivity_review, smtp_diagnostics, inactivity_policy
from tbt.services.api_budget_underuse_alert import send_underuse_alert, BudgetAlertUnavailable
from tbt.services.live_comeback import (
    scan_comeback_radar, publish_radar_signals, prime_radar_eligible,
    attach_second_set_odds, set2_push_eligible, set2_push_thresholds,
    settle_radar_results,
)
from tbt.services.match_status import (
    event_ids_from_feed, runtime_settled_results, scan_match_statuses,
    verified_terminal_statuses,
    apply_verified_schedule_overlay,
    published_ace_statistic_targets, attach_confirmed_aces_ou_sidecar,
    confirmed_rollover_rows, feed_with_issued_rollover,
)
from tbt.services.clv_market_history import (
    extract_verified_quotes, persist_quotes, attach_offer_clv,
)
from tbt.services.results_archive import (
    settled_archive_candidates, save_settled_results_archive,
    load_settled_results_archive, merge_settled_results,
    read_only_archive_category_counts,
)
from tbt.services.comparator_runtime import (
    RuntimeComparatorError,
    RuntimeArtifactStale,
    RuntimePlayerNotFound,
    RuntimeAmbiguousPlayer,
    compare_from_artifact,
    search_players,
)
from tbt.services.comparator_index import ComparatorIndexError, load_pair_artifact
from tbt.services.readiness import build_readiness, feed_readiness
from tbt.services.auth_email import send_blinq_action_email, claim_auth_email_slot

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)
FEED = Path(__file__).parent / "data/feed.json"
COMPARATOR_PLAYERS = Path(__file__).parent / "data/comparator-players.json"
COMPARATOR_INDEX = Path(__file__).parent / "data/comparator-serving.sqlite3"
RELEASE = "7.3.6"
API_VERSION = "3.10.0"

CONFIRMED_ACE_OU = Path(__file__).parent / "data/confirmed_aces_ou.json"


def _read_feed_with_confirmed_aces_ou(*, reuse_source=False):
    """Load a validated source and apply fresh sent-issuance evidence.

    Source reuse is ONLY for the authenticated member feed, whose downstream
    authorization/Results stages are copy-on-write. Workers, reconciliation and
    serving read-back retain a fresh independently parsed source.
    """
    base = read_serving_source_cached(FEED) if reuse_source else read_feed(FEED)
    if not CONFIRMED_ACE_OU.is_file():
        return base
    try:
        sidecar = json.loads(CONFIRMED_ACE_OU.read_text(encoding="utf-8"))
        return attach_confirmed_aces_ou_sidecar(base, sidecar)
    except (OSError, ValueError, TypeError):
        logging.exception("Confirmed ACE O/U receipt unreadable, no inferred results")
        return base


def _visible_issued_feed(payload):
    """One issued-only authorization boundary for feed and match detail."""
    public = visible_feed(payload)
    public.pop("morning_offer_preparing", None)  # only live workflow evidence may set this
    try:
        authority = load_authority(public["daily_offer_day"])
    except AdminStorageUnavailable:
        logging.exception("Publication authority unavailable; withholding active offers")
        return filter_unissued_offers(public, None)
    filtered = filter_unissued_offers(public, authority)
    if authority is None:
        try:
            if offer_is_preparing(payload, filtered, now=datetime.now(timezone.utc)):
                filtered["morning_offer_preparing"] = True
        except (AdminStorageUnavailable, OSError, ValueError, TypeError, OverflowError):
            # Presentation failure must not interrupt the issued feed or Results.
            logging.warning("Morning offer status unavailable")
    return filtered


# Lightweight abuse guard for the anonymous banner telemetry endpoint. This is intentionally
# instance-local: durable analytics remains in Table Storage, while this only absorbs accidental
# loops / trivial floods without keeping raw client identifiers in memory.
_BANNER_RATE_WINDOW_SECONDS = 60.0
_BANNER_RATE_MAX_EVENTS = 60
_BANNER_RATE_GLOBAL_MAX_EVENTS = 600
_BANNER_RATE_BUCKETS = defaultdict(deque)
_BANNER_RATE_GLOBAL = deque()
_BANNER_RATE_LOCK = Lock()

# Anonymous password-reset requests also get a best-effort instance-local
# client guard in front of the durable per-address SMTP cooldown. The public
# response remains identical when a request is throttled so this guard cannot
# be used as an account-existence oracle.
_AUTH_EMAIL_RATE_WINDOW_SECONDS = 5 * 60.0
_AUTH_EMAIL_RATE_MAX_REQUESTS = 20
_AUTH_EMAIL_RATE_GLOBAL_MAX_REQUESTS = 300
_AUTH_EMAIL_RATE_BUCKETS = defaultdict(deque)
_AUTH_EMAIL_RATE_GLOBAL = deque()
_AUTH_EMAIL_RATE_LOCK = Lock()


# Short-lived in-process cache for presentation-only match intelligence.  The
# endpoint can otherwise trigger several provider calls whenever a modal opens.
# Predictive/model features never read from this cache.
_MATCH_INTELLIGENCE_CACHE: dict[str, tuple[float, dict]] = {}
_MATCH_INTELLIGENCE_CACHE_LOCK = Lock()
_MATCH_INTELLIGENCE_TTL_SECONDS = 15 * 60

_LIVE_RADAR_CACHE: tuple[float, dict] | None = None
_LIVE_RADAR_CACHE_LOCK = Lock()
_LIVE_RADAR_TTL_SECONDS = 45
_LIVE_RADAR_LAST_PUBLISHED_SCAN: str | None = None
_LIVE_ODDS_CACHE: dict[str, tuple[float, object]] = {}
_LIVE_ODDS_CACHE_LOCK = Lock()
_LIVE_ODDS_CACHE_SECONDS = 120.0

_COMPARATOR_PLAYERS_CACHE: tuple[float, dict] | None = None
_COMPARATOR_PLAYERS_CACHE_LOCK = Lock()
_COMPARATOR_RESULT_CACHE: dict[str, tuple[float, dict]] = {}
_COMPARATOR_RESULT_CACHE_LOCK = Lock()
_COMPARATOR_RESULT_TTL_SECONDS = 5 * 60
_COMPARATOR_RESULT_MAX_ENTRIES = 2000
_COMPARATOR_RATE_WINDOW_SECONDS = 60.0
_COMPARATOR_RATE_MAX_REQUESTS = 60
_COMPARATOR_RATE_BUCKETS = defaultdict(deque)
_COMPARATOR_RATE_LOCK = Lock()


def _anonymous_client_key(req) -> str | None:
    """Hash a trusted edge socket IP, never a caller-controlled client IP.

    Azure Front Door documents X-Azure-ClientIP as potentially overwritten
    by the caller. X-Azure-SocketIP represents the TCP peer, provided that
    the trusted ingress injects/overwrites it; direct-origin access must also
    be blocked at the gateway. Missing/invalid socket IP uses only the
    existing global limit rather than a shared per-client NAT bucket.
    """
    headers = getattr(req, "headers", {}) or {}
    raw = str(headers.get("X-Azure-SocketIP") or "").strip()
    try:
        client = ipaddress.ip_address(raw).compressed
    except ValueError:
        return None
    return hashlib.sha256(client.encode("utf-8")).hexdigest()[:24]


def _banner_event_allowed(payload, req):
    # Payload client_id is telemetry metadata, not an abuse-protection identity.
    key = _anonymous_client_key(req)
    now = time.monotonic()
    cutoff = now - _BANNER_RATE_WINDOW_SECONDS
    with _BANNER_RATE_LOCK:
        while _BANNER_RATE_GLOBAL and _BANNER_RATE_GLOBAL[0] < cutoff:
            _BANNER_RATE_GLOBAL.popleft()
        if len(_BANNER_RATE_GLOBAL) >= _BANNER_RATE_GLOBAL_MAX_EVENTS:
            return False
        if key is not None:
            bucket = _BANNER_RATE_BUCKETS[key]
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= _BANNER_RATE_MAX_EVENTS:
                return False
            bucket.append(now)
        _BANNER_RATE_GLOBAL.append(now)
        # Keep this best-effort guard bounded on a long-running worker.
        if len(_BANNER_RATE_BUCKETS) > 10000:
            stale = [k for k, values in list(_BANNER_RATE_BUCKETS.items())[:2000] if not values or values[-1] < cutoff]
            for stale_key in stale:
                _BANNER_RATE_BUCKETS.pop(stale_key, None)
    return True


def _auth_email_request_allowed(req) -> bool:
    # Reuse the same platform-only identity as banner telemetry.
    key = _anonymous_client_key(req)
    now = time.monotonic()
    cutoff = now - _AUTH_EMAIL_RATE_WINDOW_SECONDS
    with _AUTH_EMAIL_RATE_LOCK:
        while _AUTH_EMAIL_RATE_GLOBAL and _AUTH_EMAIL_RATE_GLOBAL[0] < cutoff:
            _AUTH_EMAIL_RATE_GLOBAL.popleft()
        if len(_AUTH_EMAIL_RATE_GLOBAL) >= _AUTH_EMAIL_RATE_GLOBAL_MAX_REQUESTS:
            return False
        if key is not None:
            bucket = _AUTH_EMAIL_RATE_BUCKETS[key]
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= _AUTH_EMAIL_RATE_MAX_REQUESTS:
                return False
            bucket.append(now)
        _AUTH_EMAIL_RATE_GLOBAL.append(now)
        if len(_AUTH_EMAIL_RATE_BUCKETS) > 10000:
            stale = [k for k, values in list(_AUTH_EMAIL_RATE_BUCKETS.items())[:2000] if not values or values[-1] < cutoff]
            for stale_key in stale:
                _AUTH_EMAIL_RATE_BUCKETS.pop(stale_key, None)
    return True



def _prune_comparator_result_cache(now_mono: float) -> None:
    """Bound cache size even when every entry is still inside its TTL.

    Caller holds _COMPARATOR_RESULT_CACHE_LOCK; oldest valid results are
    evicted only when the capacity is exceeded.
    """
    cutoff = now_mono - _COMPARATOR_RESULT_TTL_SECONDS
    for key, item in list(_COMPARATOR_RESULT_CACHE.items()):
        if item[0] < cutoff:
            _COMPARATOR_RESULT_CACHE.pop(key, None)
    overflow = len(_COMPARATOR_RESULT_CACHE) - _COMPARATOR_RESULT_MAX_ENTRIES
    if overflow > 0:
        oldest = sorted(_COMPARATOR_RESULT_CACHE, key=lambda k: _COMPARATOR_RESULT_CACHE[k][0])[:overflow]
        for key in oldest:
            _COMPARATOR_RESULT_CACHE.pop(key, None)


def _load_comparator_players() -> dict:
    """Tiny derived canonical directory; never load the model to autocomplete."""
    global _COMPARATOR_PLAYERS_CACHE
    stat = COMPARATOR_PLAYERS.stat()
    mtime = float(stat.st_mtime)
    with _COMPARATOR_PLAYERS_CACHE_LOCK:
        cached = _COMPARATOR_PLAYERS_CACHE
        if cached is not None and cached[0] == mtime:
            return cached[1]
        with COMPARATOR_PLAYERS.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if (
            not isinstance(payload, dict)
            or int(payload.get("schema") or 0) != 1
            or not isinstance(payload.get("players"), list)
            or not payload.get("generated_at")
            or not payload.get("model_version")
        ):
            raise ValueError("invalid comparator player directory")
        _COMPARATOR_PLAYERS_CACHE = (mtime, payload)
        return payload


def _comparator_request_allowed(user) -> bool:
    key = str((user or {}).get("id") or "")[:256]
    if not key:
        return False
    now = time.monotonic()
    cutoff = now - _COMPARATOR_RATE_WINDOW_SECONDS
    with _COMPARATOR_RATE_LOCK:
        bucket = _COMPARATOR_RATE_BUCKETS[key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= _COMPARATOR_RATE_MAX_REQUESTS:
            return False
        bucket.append(now)
        if len(_COMPARATOR_RATE_BUCKETS) > 10000:
            stale = [k for k, values in list(_COMPARATOR_RATE_BUCKETS.items())[:2000]
                     if not values or values[-1] < cutoff]
            for stale_key in stale:
                _COMPARATOR_RATE_BUCKETS.pop(stale_key, None)
    return True


def _bracket_analysis_plans(runtime_ui: dict) -> dict | None:
    """Explicit per-level map from Admin; None = fall back to Comparator rules."""
    plans = (((runtime_ui or {}).get("dashboard") or {}).get("bracket_analysis") or {}).get("plans")
    return plans if isinstance(plans, dict) else None


def _bracket_page_access(account: dict, runtime_ui: dict) -> tuple[bool, str]:
    """Admin → Zobrazenie → Pavúk turnaja. Every member level is open until Admin closes it; expired never is."""
    account = account or {}
    if bool(account.get("is_admin")) or str(account.get("role") or "").lower() == "admin":
        return True, ""
    page = ((runtime_ui or {}).get("dashboard") or {}).get("bracket_page")
    plans = page.get("plans") if isinstance(page, dict) else None
    plans = plans if isinstance(plans, dict) else {}
    hierarchy = ["rookie", "pro", "elite", "legend", "goat"]
    status = str(account.get("status") or "expired").lower()
    plan = "rookie" if status == "trial" else str(account.get("plan") or "").lower()
    member = status in {"active", "lifetime", "trial"} and plan in hierarchy
    if member and plans.get(plan) is not False:
        return True, ""
    start = hierarchy.index(plan) if member else 0
    return False, next((p for p in hierarchy[start:] + hierarchy if plans.get(p) is not False), "goat")


def _bracket_financials_access(account: dict, runtime_ui: dict) -> bool:
    """#2239: explicit per-level opt-in; default OFF, no admin bypass, no inheritance."""
    financials = ((runtime_ui or {}).get("dashboard") or {}).get("bracket_financials")
    plans = financials.get("plans") if isinstance(financials, dict) else None
    if not isinstance(plans, dict):
        return False
    status = str((account or {}).get("status") or "expired").lower()
    if status not in {"active", "lifetime", "trial"}:
        return False
    plan = "rookie" if status == "trial" else str((account or {}).get("plan") or "").lower()
    return plan in {"rookie", "pro", "elite", "legend", "goat"} and plans.get(plan) is True


def _comparator_access(account: dict, runtime_ui: dict, feature: str = "comparator") -> tuple[bool, str]:
    if bool((account or {}).get("is_admin")) or str((account or {}).get("role") or "").lower() == "admin":
        return True, ""
    status = str((account or {}).get("status") or "expired").lower()
    plan = "rookie" if status == "trial" else str((account or {}).get("plan") or "expired").lower()
    if status not in {"active", "lifetime", "trial"}:
        plan = "expired"
    # Fail closed to the current published LEGEND+ baseline if runtime admin
    # storage is missing. Runtime admin rules remain authoritative when present.
    defaults = {
        "trial": False, "expired": False, "rookie": False, "pro": False,
        "elite": False, "legend": True, "goat": True,
    }
    plans = ((((runtime_ui or {}).get("dashboard") or {}).get("comparator") or {}).get("plans") or {})
    effective = {**defaults, **(plans if isinstance(plans, dict) else {})}
    if feature == "bracket_analysis" and _bracket_analysis_plans(runtime_ui) is not None:
        # Explicit selection wins, including an empty one (all levels off).
        explicit = _bracket_analysis_plans(runtime_ui)
        effective = {key: explicit.get(key) is True for key in defaults}
    normalized = "rookie" if plan == "trial" else plan
    allowed = bool(effective.get(normalized, False))
    if allowed:
        return True, ""
    hierarchy = ["rookie", "pro", "elite", "legend", "goat"]
    start = hierarchy.index(normalized) if normalized in hierarchy else 0
    for candidate in hierarchy[start:]:
        if bool(effective.get(candidate, False)):
            return False, candidate
    for candidate in hierarchy:
        if bool(effective.get(candidate, False)):
            return False, candidate
    return False, "goat"


def _comparator_user(req, feature: str = "comparator"):
    try:
        user = _verified_user(req)
    except AuthUnavailable:
        return None, response({"error": "auth_unavailable"}, 503)
    if not user:
        return None, response({"error": "unauthorized"}, 401)
    if not bool(user.get("email_verified", False)):
        return None, response({"error": "email_not_verified"}, 403)
    if is_suspended(user):
        return None, response({"error": "account_suspended"}, 403)
    profile = _profile_for(user, required=False)
    account = public_account(user, cfg=settings, profile=profile)
    runtime_ui, _, _ = load_effective_ui_config()
    allowed, required_level = _comparator_access(account, runtime_ui, feature)
    if not allowed:
        error = "bracket_analysis_access_required" if feature == "bracket_analysis" else "comparator_access_required"
        return None, response({"error": error, "required_level": required_level}, 403)
    if not _comparator_request_allowed(user):
        return None, response({"error": "rate_limited"}, 429)
    return user, None


def response(payload, status=200):
    return func.HttpResponse(
        json.dumps(payload, ensure_ascii=False, allow_nan=False),
        status_code=status,
        mimetype="application/json",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "X-BlinQ-Release": RELEASE},
    )


def _verified_user(req):
    return verify_user(request_authorization(req.headers), settings)


def _profile_for(user, *, required=False):
    if not user:
        return {}
    fallback = profile_claims(user)
    try:
        stored = load_account_metadata(user.get("id"))
    except AdminStorageUnavailable:
        if required:
            raise
        logging.warning("Account metadata storage unavailable; using Firebase claim mirror")
        fallback = dict(fallback)
        fallback["storage_fallback"] = True
        return fallback

    # Durable storage is authoritative once a field has actually been written.
    merged = dict(fallback)
    if stored.get("telegram_nick"):
        merged["telegram_nick"] = stored["telegram_nick"]
    if stored.get("admin_metadata_updated_at") is not None:
        merged["tg_private_member"] = bool(stored.get("tg_private_member", False))
    for key in (
        "payment_reference", "admin_note", "profile_updated_at",
        "access_metadata_updated_at", "admin_metadata_updated_at",
        "admin_metadata_updated_by",
        "legal_consent_version", "legal_consent_locale", "legal_consent_at",
        "daily_access_day", "daily_access_allocations", "daily_access_updated_at",
    ):
        if stored.get(key) not in (None, ""):
            merged[key] = stored.get(key)
    merged["navigation_preferences"] = stored.get("navigation_preferences")
    merged["storage_fallback"] = False
    return merged


def _access_context_with_daily_allocation(user, account_data: dict, profile: dict, feed_data: dict, runtime_ui):
    """Attach the durable betting-day allocation without exposing it publicly."""
    context = dict(account_data or {})
    if bool((profile or {}).get("storage_fallback")):
        context["_daily_allocations_fail_closed"] = True
        return context
    state, changed = build_daily_access_state(
        context,
        feed_data,
        runtime_ui,
        existing_day=str((profile or {}).get("daily_access_day") or ""),
        existing_allocations=(profile or {}).get("daily_access_allocations") if isinstance((profile or {}).get("daily_access_allocations"), dict) else {},
    )
    if changed:
        try:
            save_daily_access_allocations(user.get("id"), day=state["day"], allocations=state["sections"])
        except AdminStorageUnavailable:
            # The profile was read successfully. Reuse its existing assignment
            # and the deterministic additions computed from it for this request;
            # do not drop a FREE pick solely because the write was unavailable.
            # The next successful request persists the same allocation.
            logging.warning("Daily pick allocation write unavailable; serving the current computed assignment")
    context["_daily_allocations"] = state["sections"]
    context["_access_day"] = state["day"]
    return context


def _admin_user(req):
    user = _verified_user(req)
    if not user:
        return None, response({"error": "unauthorized"}, 401)
    if not bool(user.get("email_verified", False)):
        return None, response({"error": "email_not_verified"}, 403)
    if is_suspended(user):
        return None, response({"error": "account_suspended"}, 403)
    if not is_admin(user, settings):
        return None, response({"error": "forbidden"}, 403)
    return user, None


def _admin_account_row(user, profile=None):
    profile = profile if isinstance(profile, dict) else _profile_for(user, required=False)
    account = public_account(user, cfg=settings, profile=profile)
    tg_state = tg_private_state(account, profile)
    return {
        **account,
        "created_at": user.get("created_at"),
        "last_sign_in_at": user.get("last_sign_in_at"),
        "payment_reference": str(profile.get("payment_reference") or "")[:120],
        **tg_state,
        "admin_note": str(profile.get("admin_note") or "")[:500],
        "tg_cleanup_confirmed_event": str(profile.get("tg_cleanup_confirmed_event") or "")[:64],
        "tg_cleanup_confirmed_at": profile.get("tg_cleanup_confirmed_at"),
        "legal_consent_version": str(profile.get("legal_consent_version") or "")[:40],
        "legal_consent_locale": str(profile.get("legal_consent_locale") or "")[:8],
        "legal_consent_at": profile.get("legal_consent_at"),
    }


@app.route(route="health", methods=["GET"])
def health(req):
    return response({"ok": True, "version": API_VERSION, "release": RELEASE, "auth": auth_provider(settings)})


_READINESS_CACHE: tuple[float, dict, int] | None = None
_READINESS_CACHE_LOCK = Lock()
_READINESS_TTL_SECONDS = 15.0


@app.route(route="health/ready", methods=["GET"])
def health_ready(req):
    """Check the serving feed and durable storage; `health` stays pure liveness.

    The lock makes the anonymous probe single-flight per worker, so polling can
    cause at most one storage read every 15 seconds.
    """
    global _READINESS_CACHE
    with _READINESS_CACHE_LOCK:
        cached = _READINESS_CACHE
        if cached is None or time.monotonic() - cached[0] >= _READINESS_TTL_SECONDS:
            payload, status = build_readiness(feed_readiness(FEED), load_effective_ui_config()[2])
            cached = (time.monotonic(), {**payload, "release": RELEASE}, status)
            _READINESS_CACHE = cached
    return response(cached[1], cached[2])


@app.route(route="v1/internal/serving-readback", methods=["GET"])
def internal_serving_readback(req):
    # Production-only diagnostic. Authorization is a private worker secret,
    # not user-controlled account claims; no provider calls or writes.
    if not _live_worker_token_ok(req):
        return response({"error": "forbidden"}, 403)
    try:
        from tbt.services.issued_authority import additional_offer_contract_readback, offer_contract_readback
        readback = serving_artifact_readback(FEED)
        issued = _visible_issued_feed(_read_feed_with_confirmed_aces_ou())
        if issued.get("generated_at") != readback.get("generated_at"):
            raise ValueError("Serving generation moved during readback")
        readback["offer_authority_keys"] = offer_contract_readback(issued)
        readback["additional_offer_authority_keys"] = additional_offer_contract_readback(issued)
        return response(readback)
    except (OSError, ValueError, TypeError):
        logging.exception("Private production serving artifact readback unavailable")
        return response({"error": "serving_readback_unavailable"}, 503)


@app.route(route="v1/internal/bracket-readback", methods=["GET"])
def internal_bracket_readback(req):
    """Read persisted bracket aggregates; never infer, collect or write."""
    if not str(os.getenv("BLINQ_LIVE_WORKER_TOKEN") or "").strip():
        return response({"error": "live_worker_not_configured"}, 503)
    if not _live_worker_token_ok(req):
        return response({"error": "forbidden"}, 403)
    try:
        snapshot = load_bracket_snapshot()
        if not isinstance(snapshot, dict):
            raise ValueError("Invalid bracket snapshot")
        history = snapshot.get("prediction_history", {})
        if not isinstance(history, dict):
            raise ValueError("Invalid bracket prediction history")
        summary = {name: 0 for name in ("correct", "incorrect", "evaluated", "pending", "excluded")}
        recorded, editions = 0, 0
        for edition, archived in history.items():
            if not isinstance(archived, dict) or not isinstance(archived.get("predictions"), dict):
                raise ValueError("Invalid bracket prediction archive")
            records = archived["predictions"]
            counts = prediction_summary({"id": edition}, [], records=records)
            recorded += counts["recorded"]
            editions += bool(records)
            for name in summary:
                summary[name] += counts[name]
        day = snapshot.get("date")
        if day is not None and (not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day)):
            raise ValueError("Invalid bracket snapshot date")
        return response({
            "ok": True, "implementation": "frozen_tracking_v2_context",
            "snapshot_available": bool(day or snapshot.get("tournaments") or history),
            "date": day, "editions": editions, "recorded": recorded, "summary": summary,
        })
    except Exception as error:
        logging.warning("Private bracket readback unavailable: %s", type(error).__name__)
        return response({"error": "bracket_readback_unavailable"}, 503)



@app.route(route="v1/internal/morning-offer-status", methods=["POST"])
def internal_morning_offer_status(req):
    """Bounded, presentation-only workflow liveness; never publish an offer."""
    if not _live_worker_token_ok(req):
        return response({"error": "forbidden"}, 403)
    try:
        payload = req.get_json()
    except ValueError:
        payload = None
    if (not isinstance(payload, dict) or set(payload) != {"child_id", "running"}
            or type(payload["child_id"]) is not int or not 0 < payload["child_id"] < 10**17
            or type(payload["running"]) is not bool):
        return response({"error": "invalid_morning_status"}, 400)
    now = datetime.now(timezone.utc)
    try:
        record_refresh(
            **payload, now=now, prior_offer_verified=lambda: prior_offer_was_served(
                _read_feed_with_confirmed_aces_ou(reuse_source=True), now, load_authority,
            ),
        )
    except (AdminStorageUnavailable, OSError, ValueError, TypeError):
        logging.warning("Morning workflow status update unavailable")
        return response({"error": "morning_status_unavailable"}, 503)
    return response({"ok": True})


@app.route(route="v1/internal/issued-offer-authority", methods=["GET", "POST"])
def internal_issued_offer_authority(req):
    """After ledger confirmation, authorize exact deployed cards for member APIs.

    A missing receipt fails closed at /v1/feed. A successful Azure upload, a
    prepared candidate, or an unverified requester can never grant visibility.
    """
    if not _live_worker_token_ok(req):
        return response({"error": "forbidden"}, 403)
    try:
        now = datetime.now(timezone.utc)
        # Betting-day rollover is defined by 06:00 Bratislava, not UTC midnight.
        from tbt.services.feed import _betting_day_key
        from tbt.services.publication import prepared_offer_clock
        # C-011: a strictly valid pre-06:00 prepared feed is authorized for its
        # prepared day; without prepared_offer_day this is exactly `now`.
        try:
            offer_now = prepared_offer_clock(read_serving_source_cached(FEED), now)
        except (ValueError, TypeError, OSError):
            offer_now = now
        day = _betting_day_key(offer_now)
        if req.method == "GET":
            observed = load_authority(day)
            return response({
                "ok": True, "betting_day": day,
                "confirmed_only": bool(observed and observed.get("confirmed_only")),
                "keys": observed.get("keys", []) if observed else [],
                "count": len(observed.get("keys", [])) if observed else 0,
            })
        candidate = req.get_json()
        if not isinstance(candidate, dict):
            return response({"error": "invalid_authority"}, 400)
        expected_sha = str(candidate.get("feed_sha256") or "")
        actual_sha = hashlib.sha256(FEED.read_bytes()).hexdigest()
        if not hmac.compare_digest(expected_sha, actual_sha):
            return response({"error": "feed_generation_mismatch"}, 409)
        deployed = read_feed(FEED)
        verified = validate_authority(candidate, deployed,
                                      now=prepared_offer_clock(deployed, now))
        if offer_push.enabled():
            try:
                # The sync caller has already re-read the confirmed private
                # ledger and snapshot. Stage before persisting serving authority
                # to survive a crash after the offer becomes visible.
                prior = load_authority(verified["betting_day"])
                projection_now = prepared_offer_clock(deployed, now)
                offer_keys = offer_push.visible_keys(
                    visible_feed(deployed, now=projection_now), now=projection_now)
                keys = offer_keys.intersection(verified["keys"])
                # Unrelated authority (e.g. the generic fixture list) is not
                # evidence that this day's market offer already went live.
                prior_keys = set((prior or {}).get("keys") or [])
                push_table = _reminder_table(offer_push.TABLE)
                morning_done = offer_push.morning_staged(push_table, verified["betting_day"])
                if keys and not morning_done and not offer_keys.intersection(prior_keys):
                    offer_push.stage(push_table,
                                     day=verified["betting_day"], keys=keys, now=now,
                                     newly_confirmed=True)
                elif morning_done and keys - prior_keys and offer_push.intraday_enabled():
                    # Intraday append after the confirmed morning offer: one
                    # notice for exactly the newly issued, still-upcoming picks.
                    offer_push.stage_intraday(push_table,
                                              day=verified["betting_day"],
                                              keys=keys - prior_keys, now=now)
            except Exception:
                # Loss of push staging must never block normal offer issuance.
                logging.warning("Daily offer notification staging unavailable", exc_info=False)
        saved = persist_authority(verified)
        return response({
            "ok": True, "betting_day": saved["betting_day"],
            "confirmed_only": True, "keys": saved["keys"],
            "count": len(saved["keys"]), "feed_sha256": actual_sha,
        })
    except (ValueError, TypeError, KeyError) as exc:
        logging.warning("Rejected invalid issued authority sync: %s", type(exc).__name__)
        return response({"error": "invalid_issued_authority"}, 409)
    except (AdminStorageUnavailable, OSError):
        logging.exception("Issued authority storage unavailable")
        return response({"error": "issued_authority_unavailable"}, 503)
    except Exception:
        logging.exception("Issued authority synchronization failed")
        return response({"error": "issued_authority_sync_failed"}, 503)


@app.route(route="v1/comparator/players", methods=["GET"])
def comparator_players(req):
    # Bracket lookups are gated by bracket_analysis, like comparator_compare.
    feature = "bracket_analysis" if str(req.params.get("context") or "") == "bracket" else "comparator"
    _, denied = _comparator_user(req, feature)
    if denied:
        return denied
    query = str(req.params.get("q") or "").strip()[:80]
    tour = str(req.params.get("tour") or "").strip().lower()
    if len(query) < 2:
        return response({"players": [], "query": query, "tour": tour})
    try:
        directory = _load_comparator_players()
        players = search_players(directory, query, tour=tour, limit=12)
        return response({
            "players": players,
            "query": query,
            "tour": tour,
            "generated_at": directory.get("generated_at"),
            "model_version": directory.get("model_version"),
        })
    except FileNotFoundError:
        return response({"error": "comparator_unavailable"}, 503)
    except (ValueError, RuntimeComparatorError) as exc:
        logging.warning("Comparator player search unavailable: %s", exc)
        return response({"error": "comparator_unavailable"}, 503)


@app.route(route="v1/comparator/compare", methods=["POST"])
def comparator_compare(req):
    feature = "bracket_analysis" if str(req.params.get("context") or "") == "bracket" else "comparator"
    user, denied = _comparator_user(req, feature)
    if denied:
        return denied
    try:
        payload = req.get_json()
    except ValueError:
        return response({"error": "invalid_json"}, 400)
    if not isinstance(payload, dict):
        return response({"error": "invalid_payload"}, 400)

    player1 = str(payload.get("player1_id") or payload.get("player1") or "").strip()[:120]
    player2 = str(payload.get("player2_id") or payload.get("player2") or "").strip()[:120]
    tour = str(payload.get("tour") or "").strip().lower()
    surface = str(payload.get("surface") or "").strip().lower()
    try:
        best_of = int(payload.get("best_of") or 3)
    except (TypeError, ValueError):
        return response({"error": "invalid_match_format"}, 400)
    if not player1 or not player2:
        return response({"error": "players_required"}, 400)

    fixture_id = str(payload.get("event_id") or "").strip()
    if not re.fullmatch(r"[1-9][0-9]{0,17}", fixture_id):
        fixture_id = ""

    requested_at, authorized_once = datetime.now(timezone.utc), []

    def authorized_feed():
        # One authorized snapshot per request: the model and the card must describe the same fixture.
        if not authorized_once:
            authorized_once.append(_authorized_feed_payload(req))
        return authorized_once[0]

    hall = {}
    if surface == "clay" and fixture_id:
        # Clay does not say whether it is a hall. The card's own checks (players, tour, future start, status) decide.
        try:
            from tbt.services.comparator_card import match_card_context
            pair = {"surface": surface, "tour": tour, "player1": {"player_id": player1}, "player2": {"player_id": player2}}
            if match_card_context(pair, feed=authorized_feed(), event_id=fixture_id, now=requested_at)["setting"] == "indoor":
                hall = {"indoor": True}
        except Exception:
            logging.exception("Comparator hall unavailable")

    def public_result(result, cache):
        from tbt.services.comparator_card import apply_issued_probabilities, match_card_context

        out = {key: value for key, value in result.items() if key != "_court_speed_display"}
        if out.get("markets"):
            from tbt.services.offer_flags import load_offer_flags, as_env
            from tbt.services.ace_selection import minimum_stat_matches
            try:
                minimum = minimum_stat_matches(as_env(load_offer_flags()))
            except AdminStorageUnavailable:
                minimum = 201  # Cannot confirm the active publication threshold.
            out["markets"] = dict(out["markets"])
            for key in ("aces", "double_faults"):
                item = out["markets"].get(key) or {}
                if min(int((item.get(side) or {}).get("samples") or 0) for side in ("player1", "player2")) < minimum:
                    out["markets"][key] = {"data_quality": "low_data"}
        if fixture_id:
            # The same entitlement filter as the user's Dashboard. Keep
            # account-specific offer values outside the pair-result cache.
            try:
                authorized = authorized_feed()
                from tbt.services import point_model_shadow
                opts = {}
                if point_model_shadow.enabled() and os.getenv("BLINQ_POINT_MODEL_CARD", "").lower() == "true":
                    account = public_account(user, cfg=settings, profile=_profile_for(user, required=False))
                    runtime_ui, _, _ = load_effective_ui_config()
                    opts["point_analysis"] = _comparator_access(account, runtime_ui, "bracket_analysis")[0]
                out["match_context"] = match_card_context(
                    result, feed=authorized, event_id=fixture_id, now=requested_at, **opts,
                )
                out = apply_issued_probabilities(out, out["match_context"])
            except Exception:
                logging.exception("Comparator fixture context unavailable")
        return response({**out, "cache": cache})

    try:
        directory = _load_comparator_players()
        model_version = str(directory.get("model_version") or "")
        generated_at = str(directory.get("generated_at") or "")
        cache_key = "|".join((generated_at, model_version, tour, surface + ("|indoor" if hall else ""), str(best_of), player1, player2))
        now_mono = time.monotonic()
        with _COMPARATOR_RESULT_CACHE_LOCK:
            cached = _COMPARATOR_RESULT_CACHE.get(cache_key)
        if cached and now_mono - cached[0] <= _COMPARATOR_RESULT_TTL_SECONDS:
            return public_result(cached[1], "hit")
        artifact = load_pair_artifact(
            COMPARATOR_INDEX, directory, player1=player1, player2=player2, tour=tour,
        )
        result = compare_from_artifact(
            artifact,
            player1=player1,
            player2=player2,
            tour=tour,
            surface=surface,
            best_of=best_of,
            **hall,
        )
        result["_court_speed_display"] = artifact.get("court_speed_display")
        with _COMPARATOR_RESULT_CACHE_LOCK:
            _COMPARATOR_RESULT_CACHE[cache_key] = (now_mono, result)
            if len(_COMPARATOR_RESULT_CACHE) > _COMPARATOR_RESULT_MAX_ENTRIES:
                _prune_comparator_result_cache(now_mono)
        return public_result(result, "miss")
    except ComparatorIndexError as exc:
        if str(exc) == "player_not_found":
            return response({"error": "player_not_found"}, 404)
        if str(exc) == "ambiguous_player":
            return response({"error": "ambiguous_player"}, 409)
        if str(exc) == "same_player":
            return response({"error": "invalid_players"}, 400)
        logging.warning("Comparator serving index failed: %s", str(exc))
        return response({"error": "comparator_unavailable"}, 503)
    except RuntimePlayerNotFound:
        return response({"error": "player_not_found"}, 404)
    except RuntimeAmbiguousPlayer:
        return response({"error": "ambiguous_player"}, 409)
    except RuntimeArtifactStale:
        return response({"error": "comparator_stale"}, 503)
    except RuntimeComparatorError as exc:
        return response({"error": exc.code}, 400)
    except FileNotFoundError:
        return response({"error": "comparator_unavailable"}, 503)
    except Exception as exc:
        logging.exception("Comparator evaluation failed")
        return response({"error": "comparator_unavailable"}, 503)


@app.route(route="v1/media/{media_id}", methods=["GET"])
def public_media(req):
    try:
        media_id = str((req.route_params or {}).get("media_id") or "")
        # Uploaded INFO/LIVE screenshots must never be exposed by the public banner proxy.
        if media_id.startswith("insight-"):
            return response({"error": "media_not_found"}, 404)
        data, content_type, etag = download_media(media_id)
        headers = {
            "Cache-Control": "public, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
            "X-BlinQ-Release": RELEASE,
        }
        if etag:
            headers["ETag"] = f'"{etag}"'
        return func.HttpResponse(body=data, status_code=200, mimetype=content_type, headers=headers)
    except ValueError:
        return response({"error": "invalid_media_id"}, 400)
    except FileNotFoundError:
        return response({"error": "media_not_found"}, 404)
    except MediaStorageUnavailable:
        return response({"error": "media_storage_unavailable"}, 503)


@app.route(route="v1/insights/media/{media_id}", methods=["GET"])
def private_insight_media(req):
    """Serve a screenshot only to an admin or a currently entitled feed recipient."""
    try:
        media_id = str((req.route_params or {}).get("media_id") or "")
        if not re.fullmatch(r"insight-[A-Za-z0-9._-]{6,175}", media_id):
            return response({"error": "media_not_found"}, 404)
        admin, denied = _admin_user(req)
        if denied:
            user = _verified_user(req)
            if not user:
                return response({"error": "unauthorized"}, 401)
            if not bool(user.get("email_verified", False)) or is_suspended(user):
                return response({"error": "forbidden"}, 403)
            plan = _insight_plan_for_user(user)
            if plan == "expired":
                return response({"error": "forbidden"}, 403)
            visible = list_insights(plan=plan, user_id=str(user.get("id") or ""),
                                    limit=250, include_read_state=False)
            if not any(media_id in (item.get("media_ids") or []) for item in visible["items"]):
                return response({"error": "forbidden"}, 403)
        data, content_type, etag = download_media(media_id)
        headers = {
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "X-BlinQ-Release": RELEASE,
        }
        if etag:
            headers["ETag"] = f'"{etag}"'
        return func.HttpResponse(body=data, status_code=200, mimetype=content_type, headers=headers)
    except FileNotFoundError:
        return response({"error": "media_not_found"}, 404)
    except (ValueError, AuthUnavailable):
        return response({"error": "unauthorized"}, 401)
    except (AdminStorageUnavailable, MediaStorageUnavailable):
        return response({"error": "media_unavailable"}, 503)


def _auth_runtime_health() -> dict:
    """Allowlisted Firebase SDK readiness for admin diagnostics (no key data)."""
    from tbt.services import auth as _auth
    _auth.LAST_INIT_STAGE.clear()
    try:
        firebase_app(settings)
        return {"ready": True, "stage": "ready"}
    except AuthUnavailable:
        return {"ready": False, "stage": _auth.LAST_INIT_STAGE.get("stage", "not_configured")}
    except Exception:  # never break diagnostics
        return {"ready": False, "stage": "unknown"}


@app.route(route="v1/internal/auth-init-stage", methods=["GET"])
def internal_auth_init_stage(req):
    """Worker-token only: allowlisted Firebase init failure category, no key data."""
    if not _live_worker_token_ok(req):
        return response({"error": "unauthorized"}, 401)
    from tbt.services import auth as _auth
    _auth.LAST_INIT_STAGE.clear()
    try:
        firebase_app(settings)
        return response({"ready": True})
    except AuthUnavailable:
        body = {"ready": False, "stage": _auth.LAST_INIT_STAGE.get("stage", "not_configured")}
        if body["stage"] == "sdk_import":
            import importlib, platform, sys
            failed = []
            for name in ("cffi", "cryptography.hazmat.bindings._rust", "google.auth", "grpc",
                         "google.cloud.firestore", "google.cloud.storage", "firebase_admin"):
                try:
                    importlib.import_module(name)
                except Exception as exc:  # import errors name libraries/paths only, no secrets
                    failed.append({"module": name, "error": type(exc).__name__,
                                   "detail": str(exc).replace(os.getcwd(), ".")[:200]})
            files = {}
            try:
                import glob
                for pattern in ("**/cryptography/hazmat/bindings/_rust*.so", "**/grpc/_cython/*.so"):
                    for path in glob.glob(os.path.join(os.path.dirname(__file__), pattern), recursive=True)[:3]:
                        files[os.path.relpath(path, os.path.dirname(__file__))] = os.path.getsize(path)
                for path in sys.path:
                    for found in glob.glob(os.path.join(path, "cryptography/hazmat/bindings/_rust*.so"))[:2]:
                        files[found.replace(os.getcwd(), ".")] = os.path.getsize(found)
                api_bytes = sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(os.path.dirname(__file__)) for f in fs)
                body["api_dir_mb"] = round(api_bytes / 1048576, 1)
            except Exception as exc:
                files["error"] = type(exc).__name__
            body["native_files"] = files
            body.update({"python": platform.python_version(), "libc": "-".join(platform.libc_ver()),
                         "abi": sys.implementation.cache_tag, "failed_imports": failed})
        return response(body)


@app.route(route="v1/auth/config", methods=["GET"])
def auth_config(req):
    """Return public client auth metadata after validating Firebase Admin locally.

    Environment-variable presence alone is not readiness: malformed PEM/client
    values used to report enabled=True and only fail later on protected requests.
    Initializing the named Admin app validates the service-account material
    without requiring a Firebase user lookup.
    """
    provider = auth_provider(settings)
    payload = {
        "enabled": provider != "none",
        "provider": provider,
        "release": RELEASE,
        "server_ready": False,
    }
    if pwa_usage.enabled():  # the public answer stays unchanged while the feature is off
        payload["pwa_stats_enabled"] = True
    if provider != "firebase":
        payload["error"] = "firebase_not_configured"
        return response(payload, 503)

    payload.update({
        "project_id": settings.firebase_project_id,
        "auth_domain": f"{settings.firebase_project_id}.firebaseapp.com",
    })
    try:
        firebase_app(settings)
    except AuthUnavailable:
        payload.update({
            "enabled": False,
            "server_ready": False,
            "error": "firebase_server_config_invalid",
        })
        return response(payload, 503)

    payload["server_ready"] = True
    return response(payload)


@app.route(route="v1/auth/email", methods=["POST"])
def auth_email(req):
    """Send BlinQ-branded verification/reset e-mail with abuse-safe reset semantics."""
    try:
        try:
            payload = req.get_json()
        except ValueError:
            return response({"error": "invalid_json"}, 400)
        if not isinstance(payload, dict):
            return response({"error": "invalid_json"}, 400)
        kind = str(payload.get("type") or "").strip().lower()
        if kind not in {"verify", "reset"}:
            return response({"error": "invalid_email_action"}, 400)

        if kind == "verify":
            user = _verified_user(req)
            if not user:
                return response({"error": "unauthorized"}, 401)
            if is_suspended(user):
                return response({"error": "account_suspended"}, 403)
            recipient = str(user.get("email") or "").strip().lower()
            requested = str(payload.get("email") or recipient).strip().lower()
            if not recipient or requested != recipient:
                return response({"error": "email_mismatch"}, 403)
            if bool(user.get("email_verified", False)):
                return response({"ok": True, "accepted": True, "already_verified": True})
            if not claim_auth_email_slot(recipient, "verify", window_seconds=60):
                return response({"error": "rate_limited"}, 429)
            send_blinq_action_email(settings, recipient, "verify")
            return response({"ok": True, "accepted": True})

        recipient = str(payload.get("email") or "").strip().lower()
        if not recipient or "@" not in recipient or len(recipient) > 320:
            return response({"error": "invalid_email"}, 400)

        # Password-reset is deliberately enumeration-safe. All syntactically
        # valid addresses receive the same public response whether the account
        # exists, Firebase is transiently unavailable, SMTP fails, or abuse
        # protection suppresses delivery. Operational failures remain in logs.
        try:
            from tbt.services.reset_budget import claim
            if not _auth_email_request_allowed(req) or not claim(_anonymous_client_key(req)):
                return response({"ok": True, "accepted": True})
            if not claim_auth_email_slot(recipient, "reset", window_seconds=90):
                return response({"ok": True, "accepted": True})
            existing = firebase_get_user_by_email(settings, recipient)
            if existing is not None:
                send_blinq_action_email(settings, recipient, "reset")
        except (AuthUnavailable, AdminStorageUnavailable, RuntimeError, OSError, smtplib.SMTPException):
            logging.exception("BlinQ password-reset delivery suppressed after internal failure")
        return response({"ok": True, "accepted": True})
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AdminStorageUnavailable:
        return response({"error": "auth_email_throttle_unavailable"}, 503)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)
    except (RuntimeError, OSError, smtplib.SMTPException):
        logging.exception("BlinQ auth e-mail delivery failed")
        return response({"error": "email_delivery_unavailable"}, 503)


@app.route(route="v1/auth/me", methods=["GET"])
def account(req):
    try:
        user = _verified_user(req)
        return response(public_account(user, cfg=settings, profile=_profile_for(user), include_navigation=bool(user.get("email_verified", False)) and not is_suspended(user))) if user else response({"error": "unauthorized"}, 401)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)


@app.route(route="v1/auth/free", methods=["POST"])
def auth_reactivate_free(req):
    """Allow an authenticated expired member to return to the permanent FREE tier.

    This is deliberately a one-way, self-service recovery path: it can only
    replace expired non-admin membership with active ROOKIE/FREE. Active paid
    access, lifetime access and suspended/admin accounts are never downgraded.
    """
    try:
        user = _verified_user(req)
        if not user:
            return response({"error": "unauthorized"}, 401)
        if is_suspended(user):
            return response({"error": "account_suspended"}, 403)
        current = public_account(user, cfg=settings, profile=_profile_for(user, required=False))
        if current.get("is_admin") or str(current.get("role") or "").lower() == "admin":
            return response({"error": "admin_access_cannot_be_downgraded"}, 409)
        if str(current.get("status") or "").lower() != "expired":
            return response({"error": "free_reactivation_requires_expired_account"}, 409)
        updated = update_user_access(
            settings, str(user.get("id") or ""),
            {"role": "user", "plan": "rookie", "status": "active", "expires_at": None},
            actor_id=str(user.get("id") or ""),
        )
        sync_push_access(user_id=str(user.get("id") or ""), plan="rookie", status="active", expires_at=None)
        return response(public_account(updated, cfg=settings, profile=_profile_for(updated, required=False)))
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "account_storage_unavailable"}, 503)


@app.route(route="v1/account/reactivate-free", methods=["POST"])
def account_reactivate_free(req):
    """Canonical public route for returning an EXPIRED member to FREE.

    Keep ``v1/auth/free`` above as a backwards-compatible alias while the web
    client and release contract use the account-scoped endpoint.
    """
    return auth_reactivate_free(req)


@app.route(route="v1/auth/profile", methods=["PUT"])
def auth_profile(req):
    try:
        user = _verified_user(req)
        if not user:
            return response({"error": "unauthorized"}, 401)
        if is_suspended(user):
            return response({"error": "account_suspended"}, 403)
        if auth_provider(settings) != "firebase":
            return response({"error": "profile_update_unavailable"}, 503)
        try:
            payload = req.get_json()
        except ValueError:
            return response({"error": "invalid_json"}, 400)
        normalized = normalize_profile_update(payload)
        # Ignore the retired field from cached clients after whitelist validation.
        verified = bool(user.get("email_verified", False))
        # New accounts may store only their Telegram nickname before email
        # verification so registration can stay one-step. This grants no access.
        if not verified and set((payload or {}).keys()) - {"telegram_nick", "legal_consent_version", "legal_consent_locale", "blinq_avatar_variant"}:
            return response({"error": "email_not_verified"}, 403)
        if "navigation_preferences" in normalized:
            # Already passed verified-user/suspension/email checks. This
            # isolated presentation write must never touch Firebase profile.
            try:
                profile = save_profile_metadata(user.get("id"), payload)
            except NavigationPreferenceConflict as exc:
                return response({"error": "navigation_preference_conflict",
                                 "account_id": user.get("id"),
                                 "navigation_preferences": exc.current}, 409)
            return response(public_account(user, cfg=settings, profile=profile, include_navigation=True))
        firebase_payload = {}
        if verified and isinstance(payload, dict) and "display_name" in payload:
            firebase_payload["display_name"] = normalized["display_name"]
        updated = update_firebase_profile(settings, user.get("id"), firebase_payload)
        # Profile/Telegram data deliberately stay out of Firebase custom
        # claims. Claims are authorization-only; durable metadata failure is
        # therefore a failed profile write instead of a stale-claims fallback.
        profile = save_profile_metadata(user.get("id"), payload)
        return response(public_account(updated, cfg=settings, profile=profile))
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "account_storage_unavailable"}, 503)




def _surface_family(value):
    text = str(value or "").strip().lower().replace("_", " ")
    if "clay" in text:
        return "clay"
    if "grass" in text:
        return "grass"
    if "hard" in text:
        return "hard"
    if "carpet" in text:
        return "carpet"
    return text or "unknown"


def _event_side(event, player_id):
    target = str(player_id or "")
    home = event.get("homeTeam") if isinstance(event, dict) else None
    away = event.get("awayTeam") if isinstance(event, dict) else None
    home_id = str((home or {}).get("id") or "") if isinstance(home, dict) else ""
    away_id = str((away or {}).get("id") or "") if isinstance(away, dict) else ""
    if target and target == home_id:
        return 1, away if isinstance(away, dict) else {}
    if target and target == away_id:
        return 2, home if isinstance(home, dict) else {}
    return 0, {}


def _completed_player_events(events, player_id):
    out = []
    for event in events or []:
        if not isinstance(event, dict):
            continue
        side, opponent = _event_side(event, player_id)
        if not side:
            continue
        status = event.get("status") if isinstance(event.get("status"), dict) else {}
        status_type = str(status.get("type") or "").strip().lower()
        winner = event.get("winnerCode")
        try:
            winner = int(winner)
        except (TypeError, ValueError):
            winner = 0
        if status_type not in {"finished", "ended"} and winner not in {1, 2}:
            continue
        if winner not in {1, 2}:
            continue
        row = dict(event)
        row["_blinq_side"] = side
        row["_blinq_won"] = bool(winner == side)
        row["_blinq_opponent"] = opponent
        out.append(row)
    out.sort(key=lambda item: int(item.get("startTimestamp") or 0), reverse=True)
    return out


def _form_from_events(events, player_id, *, surface=None, limit=35):
    rows = _completed_player_events(events, player_id)
    if surface:
        wanted = _surface_family(surface)
        rows = [row for row in rows if _surface_family(row.get("groundType") or ((row.get("tournament") or {}).get("uniqueTournament") or {}).get("groundType")) == wanted]
    rows = rows[: max(1, int(limit))]
    if not rows:
        return {"matches": 0, "wins": 0, "win_pct": None}
    wins = sum(1 for row in rows if row.get("_blinq_won"))
    return {"matches": len(rows), "wins": wins, "win_pct": wins / len(rows)}


def _h2h_from_events(events, player1_id, player2_id):
    p2 = str(player2_id or "")
    rows = []
    for row in _completed_player_events(events, player1_id):
        opponent = row.get("_blinq_opponent") if isinstance(row.get("_blinq_opponent"), dict) else {}
        if str(opponent.get("id") or "") == p2:
            rows.append(row)
    wins = sum(1 for row in rows if row.get("_blinq_won"))
    return {"player1_wins": wins, "player2_wins": len(rows) - wins, "matches": len(rows), "source": "recent_player_history"}


def _ranking_rows(payload):
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if not isinstance(payload, dict):
        return []
    for key in ("rankings", "data", "results", "result"):
        value = payload.get(key)
        if isinstance(value, list):
            return [row for row in value if isinstance(row, dict)]
        if isinstance(value, dict):
            nested = _ranking_rows(value)
            if nested:
                return nested
    return []


def _ranking_summary(payload, player_id):
    rows = _ranking_rows(payload)
    target = str(player_id or "")
    if not rows:
        return {}
    def score(row):
        team = row.get("team") if isinstance(row.get("team"), dict) else {}
        exact = str(team.get("id") or row.get("teamId") or row.get("playerId") or "") == target
        rank = row.get("ranking")
        try:
            rank_ok = int(rank) > 0
        except (TypeError, ValueError):
            rank_ok = False
        return (1 if exact else 0, 1 if rank_ok else 0)
    row = max(rows, key=score)
    team = row.get("team") if isinstance(row.get("team"), dict) else {}
    country = team.get("country") if isinstance(team.get("country"), dict) else {}
    return {
        "rank": row.get("ranking"),
        "previous_rank": row.get("previousRanking"),
        "best_rank": row.get("bestRanking"),
        "ranking_points": row.get("points"),
        "country_code": country.get("alpha2") or country.get("code") or "",
    }


def _provider_events(payload):
    return RapidTennisClient._data(payload)



def _feed_match_intelligence(player1_id, player2_id, surface=""):
    """Return serving-feed analytics without any live provider dependency."""
    try:
        feed = read_feed(FEED)
    except Exception:
        return None
    target1, target2 = str(player1_id), str(player2_id)
    keys = (
        "upcoming", "prime_picks", "top_daily_picks", "top_daily", "daily_picks",
        "value_picks", "value", "doubles_picks", "doubles", "ace_picks",
        "aces", "sg_picks", "sets_games", "set_game_picks",
    )
    rows = []
    for key in keys:
        value = feed.get(key) if isinstance(feed, dict) else None
        if isinstance(value, list):
            rows.extend(value)
    markets = feed.get("markets") if isinstance(feed, dict) else None
    if isinstance(markets, dict):
        for value in markets.values():
            if isinstance(value, list):
                rows.extend(value)
    for row in rows:
        if not isinstance(row, dict):
            continue
        p1 = row.get("player1") if isinstance(row.get("player1"), dict) else {}
        p2 = row.get("player2") if isinstance(row.get("player2"), dict) else {}
        ids = (str(p1.get("id") or ""), str(p2.get("id") or ""))
        if set(ids) != {target1, target2}:
            continue
        result = {"source": "serving_feed", "surface": _surface_family(surface or row.get("surface")), "custom_id": row.get("custom_id") or ""}
        for label, player in (("player1", p1), ("player2", p2)):
            presentation = player.get("presentation") if isinstance(player.get("presentation"), dict) else {}
            result[label] = {
                "rank": player.get("rank"),
                "previous_rank": player.get("previous_rank"),
                "best_rank": player.get("best_rank"),
                "ranking_points": player.get("ranking_points"),
                "country_code": player.get("country_code") or "",
                "birth_date": player.get("birth_date"),
                "height_cm": player.get("height_cm"),
                "hand": player.get("hand"),
                "birthplace": player.get("birthplace"),
                "residence": player.get("residence"),
                "presentation": presentation,
            }
        pp1 = result["player1"].get("presentation") or {}
        result["h2h"] = {
            "player1_wins": pp1.get("h2h_wins"),
            "player2_wins": pp1.get("h2h_losses"),
            "matches": (pp1.get("h2h_wins") or 0) + (pp1.get("h2h_losses") or 0) if pp1.get("h2h_wins") is not None and pp1.get("h2h_losses") is not None else None,
            "source": "point_in_time_feed",
        }
        return result
    return None


def _h2h_from_provider_payload(payload, player1_id, player2_id):
    events = RapidTennisClient._data(payload)
    if not events and isinstance(payload, dict) and isinstance(payload.get("events"), list):
        events = [row for row in payload["events"] if isinstance(row, dict)]
    if not events:
        return None
    return _h2h_from_events(events, player1_id, player2_id)


def _player_detail_summary(payload):
    if not isinstance(payload, dict):
        return {}
    row = payload
    for key in ("player", "team", "data", "result"):
        value = row.get(key)
        if isinstance(value, dict):
            row = value
            break
    country = row.get("country") if isinstance(row.get("country"), dict) else {}
    birth_ts = row.get("dateOfBirthTimestamp") or row.get("birthTimestamp") or row.get("birth_timestamp")
    return {
        "country_code": country.get("alpha2") or country.get("code") or "",
        "birth_date": row.get("dateOfBirth") or row.get("birthDate") or row.get("birth_date"),
        "birth_timestamp": birth_ts,
        "height_cm": row.get("height") or row.get("heightCm") or row.get("height_cm"),
        "hand": row.get("plays") or row.get("hand") or row.get("handedness") or row.get("playsHand"),
        "birthplace": row.get("birthplace") or row.get("birthPlace") or row.get("placeOfBirth"),
        "residence": row.get("residence") or row.get("currentResidence"),
    }

def _cached_match_intelligence(key):
    now = time.monotonic()
    with _MATCH_INTELLIGENCE_CACHE_LOCK:
        cached = _MATCH_INTELLIGENCE_CACHE.get(key)
        if cached and now - cached[0] <= _MATCH_INTELLIGENCE_TTL_SECONDS:
            return cached[1]
        if cached:
            _MATCH_INTELLIGENCE_CACHE.pop(key, None)
    return None


def _store_match_intelligence(key, payload):
    with _MATCH_INTELLIGENCE_CACHE_LOCK:
        if len(_MATCH_INTELLIGENCE_CACHE) > 500:
            oldest = sorted(_MATCH_INTELLIGENCE_CACHE.items(), key=lambda item: item[1][0])[:100]
            for old_key, _ in oldest:
                _MATCH_INTELLIGENCE_CACHE.pop(old_key, None)
        _MATCH_INTELLIGENCE_CACHE[key] = (time.monotonic(), payload)


@app.route(route="v1/match-intelligence", methods=["GET"])
def match_intelligence(req):
    """Live presentation enrichment for the match-detail modal.

    This endpoint intentionally does not feed the predictive model.  It uses
    current TennisApi history/ranking data only to give members convenient
    research context (Form LXX, surface form, ranking movement/points, H2H).
    """
    try:
        user = _verified_user(req)
        if not user:
            return response({"error": "unauthorized"}, 401)
        if not bool(user.get("email_verified", False)):
            return response({"error": "email_not_verified"}, 403)
        if is_suspended(user):
            return response({"error": "account_suspended"}, 403)
        p1 = str(req.params.get("player1_id") or "").strip()
        p2 = str(req.params.get("player2_id") or "").strip()
        surface = str(req.params.get("surface") or "").strip()[:48]
        custom_id = str(req.params.get("custom_id") or "").strip()[:64]
        event_id = str(req.params.get("event_id") or "").strip()[:64]
        if not p1.isdigit() or not p2.isdigit() or len(p1) > 12 or len(p2) > 12:
            return response({"error": "invalid_player_ids"}, 400)

        # Match intelligence is a paid/detail capability, not an identity-only
        # endpoint. Resolve the exact same runtime access contract as /v1/feed
        # before touching the provider or shared cache. Fail closed if the
        # runtime access configuration cannot be loaded.
        profile = _profile_for(user)
        account_data = public_account(user, cfg=settings, profile=profile)
        runtime_ui, _, _ = load_effective_ui_config()
        detail_access = match_detail_entitlements(account_data, runtime_ui)
        if not detail_access.get("allowed"):
            return response({"error": "match_detail_forbidden"}, 403)
        try:
            visible = _visible_issued_feed(read_feed(FEED))
            access_context = _access_context_with_daily_allocation(user, account_data, profile, visible, runtime_ui)
            authorized_feed, _ = filter_feed_for_access(visible, access_context, runtime_ui)
        except PermissionError:
            return response({"error": "account_suspended"}, 403)
        if not match_intelligence_row_authorized(
            authorized_feed, p1, p2, event_id=event_id, custom_id=custom_id
        ):
            return response({"error": "match_not_authorized"}, 403)

        key = f"{p1}:{p2}:{_surface_family(surface)}:{custom_id}:{event_id}"
        cached = _cached_match_intelligence(key)
        if cached is not None:
            public_cached = redact_match_intelligence(cached, detail_access)
            return response({**public_cached, "cached": True})

        feed_result = _feed_match_intelligence(p1, p2, surface)
        live_provider_enabled = str(os.getenv("BLINQ_MATCH_INTELLIGENCE_LIVE_PROVIDER", "")).strip().lower() in {"1", "true", "yes", "on"}
        if not live_provider_enabled:
            if feed_result is None:
                return response({"error": "match_intelligence_unavailable"}, 503)
            _store_match_intelligence(key, feed_result)
            public_feed_result = redact_match_intelligence(feed_result, detail_access)
            return response({**public_feed_result, "cached": False, "live_provider": False})
        try:
            # Meter BEFORE constructing the paid client: real API keys may
            # never exist in an unguarded state. Prefer a configured remote
            # ledger; otherwise reserve atomically in Azure Table storage.
            remote_ledger_configured = any(os.getenv(key, "").strip() for key in (
                "BLINQ_SHARED_API_BUDGET_URL",
                "BLINQ_SHARED_API_BUDGET_TOKEN",
                "BLINQ_SHARED_API_BUDGET_PURPOSE",
            ))
            client = RapidTennisClient(
                settings,
                request_budget=None if remote_ledger_configured else (
                    lambda *args, **kwargs: reserve_shared_api_budget("history")
                ),
            )
            # Explicit opt-in still has a strict per-request ceiling. The default
            # production path above consumes zero online Tennis RapidAPI calls.
            client.request_limit = min(getattr(client, "request_limit", 9) or 9, 9)
        except Exception:
            if feed_result is not None:
                _store_match_intelligence(key, feed_result)
                public_feed_result = redact_match_intelligence(feed_result, detail_access)
                return response({**public_feed_result, "cached": False, "live_provider": False})
            raise
        histories = {}
        rankings = {}
        details = {}
        for pid in (p1, p2):
            events = []
            seen = set()
            # TennisApi returns 30 events/page in the observed contract.  Two
            # pages are enough for a dynamic L35 display while keeping modal
            # enrichment economical.
            for page in (0, 1):
                payload = client.previous_player_matches(pid, page)
                page_rows = _provider_events(payload)
                if not page_rows:
                    break
                for event in page_rows:
                    event_id = str(event.get("id") or event.get("customId") or "")
                    if event_id and event_id in seen:
                        continue
                    if event_id:
                        seen.add(event_id)
                    events.append(event)
                if len(page_rows) < 30:
                    break
            histories[pid] = events
            try:
                rankings[pid] = _ranking_summary(client.player_rankings(pid), pid)
            except Exception:
                logging.exception("Current ranking enrichment unavailable for player %s", pid)
                rankings[pid] = {}
            try:
                details[pid] = _player_detail_summary(client.player_details(pid))
            except Exception:
                logging.exception("Player detail enrichment unavailable for player %s", pid)
                details[pid] = {}

        h2h = None
        if custom_id:
            try:
                h2h = _h2h_from_provider_payload(client.head_to_head_history(custom_id), p1, p2)
            except Exception:
                logging.exception("Direct H2H enrichment unavailable for %s", custom_id)
        if not h2h or not h2h.get("matches"):
            h2h = _h2h_from_events(histories[p1], p1, p2)
        # If the second player's recent history includes older mutual matches,
        # merge them without double-counting provider event ids.
        p1_h2h_ids = {str(row.get("id") or "") for row in _completed_player_events(histories[p1], p1)
                      if str((row.get("_blinq_opponent") or {}).get("id") or "") == p2}
        extra_h2h = []
        for row in _completed_player_events(histories[p2], p2):
            opponent = row.get("_blinq_opponent") if isinstance(row.get("_blinq_opponent"), dict) else {}
            if str(opponent.get("id") or "") != p1:
                continue
            rid = str(row.get("id") or "")
            if rid and rid in p1_h2h_ids:
                continue
            extra_h2h.append(row)
        if extra_h2h:
            p1_extra_wins = sum(1 for row in extra_h2h if not row.get("_blinq_won"))
            h2h["player1_wins"] += p1_extra_wins
            h2h["player2_wins"] += len(extra_h2h) - p1_extra_wins
            h2h["matches"] += len(extra_h2h)

        result = {"source": "tennisapi_live_presentation", "surface": _surface_family(surface), "h2h": h2h}
        for label, pid, opponent_wins_key in (("player1", p1, "player1_wins"), ("player2", p2, "player2_wins")):
            completed = _completed_player_events(histories[pid], pid)
            profile = {
                "history_matches": min(len(completed), 60),
                "surface_history_matches": sum(1 for row in completed if _surface_family(row.get("groundType") or ((row.get("tournament") or {}).get("uniqueTournament") or {}).get("groundType")) == _surface_family(surface)),
                "recent_form": _form_from_events(histories[pid], pid, limit=35),
                "surface_form": _form_from_events(histories[pid], pid, surface=surface, limit=35),
                "h2h_wins": h2h.get(opponent_wins_key),
                "h2h_losses": h2h.get("player2_wins" if opponent_wins_key == "player1_wins" else "player1_wins"),
                "h2h_matches": h2h.get("matches"),
            }
            base = {}
            if feed_result and isinstance(feed_result.get(label), dict):
                base.update(feed_result.get(label) or {})
            base.update({k: v for k, v in details.get(pid, {}).items() if v not in (None, "")})
            base.update({k: v for k, v in rankings.get(pid, {}).items() if v not in (None, "")})
            base["presentation"] = {**((base.get("presentation") or {}) if isinstance(base.get("presentation"), dict) else {}), **profile}
            result[label] = base
        result["live_provider"] = True
        _store_match_intelligence(key, result)
        public_result = redact_match_intelligence(result, detail_access)
        try:
            client.close()
        except Exception:
            pass
        return response({**public_result, "cached": False})
    except AuthUnavailable:
        client = locals().get("client")
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
        return response({"error": "auth_unavailable"}, 503)
    except Exception:
        client = locals().get("client")
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
        logging.exception("Match intelligence live enrichment failed")
        # Azure Static Web Apps runtime does not inherit GitHub Actions
        # secrets. The deployed serving feed is therefore the authoritative
        # offline fallback for presentation analytics. Never turn a provider
        # outage/missing runtime secret into an empty modal when the feed
        # already contains point-in-time Form/Surface/H2H/ranking context.
        try:
            fallback = _feed_match_intelligence(
                locals().get("p1", ""),
                locals().get("p2", ""),
                locals().get("surface", ""),
            )
        except Exception:
            fallback = None
        if fallback is not None:
            cache_key = locals().get("key")
            if cache_key:
                _store_match_intelligence(cache_key, fallback)
            detail = locals().get("detail_access") or {"sections": {}}
            public_fallback = redact_match_intelligence(fallback, detail)
            return response({**public_fallback, "cached": False, "live_provider": False})
        return response({"error": "match_intelligence_unavailable"}, 503)


@app.route(route="v1/player-image/{player_id}", methods=["GET"])
def player_image_proxy(req):
    """Legacy compatibility endpoint.

    Player artwork is deployed from the private presentation release. A public
    request must never create a paid provider request, so missing assets fail
    closed and the web client uses its gender-aware local fallback.
    """
    return func.HttpResponse(status_code=404, headers={"Cache-Control": "public, max-age=86400"})


@app.route(route="v1/tournament-logo/{tournament_id}", methods=["GET"])
def tournament_logo_proxy(req):
    """Legacy compatibility endpoint; never proxy a paid provider request."""
    return func.HttpResponse(status_code=404, headers={"Cache-Control": "public, max-age=86400"})

@app.route(route="v1/ui-config", methods=["GET"])
def runtime_ui_config(req):
    config, runtime_configured, storage_available, revision = load_effective_ui_config_with_revision()
    payload = {
        "configured": True,
        "runtime_configured": runtime_configured,
        "config": config,
        "config_revision": revision,
        "source": "runtime" if runtime_configured else "release_access_defaults",
    }
    if not storage_available:
        return response({**payload, "storage_available": False})
    return response({**payload, "storage_available": True})


@app.route(route="v1/content/news", methods=["GET"])
def content_news(req):
    try:
        runtime = None
        try:
            runtime = load_runtime_ui_config()
        except AdminStorageUnavailable:
            runtime = None
        return response(news_pool(config=runtime))
    except (ValueError, OSError, TypeError):
        logging.exception("RSS/news content unavailable")
        return response({"items": [], "sources": 0, "error": "news_unavailable"}, 503)


@app.route(route="v1/banner-events", methods=["POST"])
def banner_events(req):
    try:
        try:
            payload = req.get_json()
        except ValueError:
            return response({"error": "invalid_json"}, 400)
        if not isinstance(payload, dict):
            return response({"error": "invalid_analytics_event"}, 400)
        if len(json.dumps(payload, ensure_ascii=False).encode("utf-8")) > 4096:
            return response({"error": "analytics_event_too_large"}, 413)
        if not _banner_event_allowed(payload, req):
            return response({"error": "rate_limited"}, 429)
        record_banner_event(payload)
        return response({"accepted": True}, 202)
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AdminStorageUnavailable:
        return response({"error": "analytics_storage_unavailable"}, 503)


_MEMBER_RULES_CACHE: dict[str, dict] = {}


def _member_result_rules_cached(runtime_ui):
    """Admin-only per-plan rules depend solely on the UI config; cache by its hash.

    Was ~1 s of every admin feed request (5 full entitlement manifests).
    """
    try:
        key = hashlib.sha256(json.dumps(runtime_ui, sort_keys=True, default=str).encode()).hexdigest()
    except (TypeError, ValueError):
        key = ""
    cached = _MEMBER_RULES_CACHE.get(key) if key else None
    if cached is None:
        cached = {
            plan: entitlement_manifest({"plan": plan, "status": "active"}, {}, runtime_ui)["sections"]
            for plan in ("rookie", "pro", "elite", "legend", "goat")
        }
        if key:
            if len(_MEMBER_RULES_CACHE) > 16:
                _MEMBER_RULES_CACHE.clear()
            _MEMBER_RULES_CACHE[key] = cached
    return copy.deepcopy(cached)


def _feed_support_reads_parallel():
    """Read independent member-feed overlays concurrently, without writes or caching.

    Preserve each source's existing fail-open/fail-closed policy by returning
    its exception for the normal feed handler to apply at the original boundary.
    """
    sources = {
        "archive": load_settled_results_archive,
        "statuses": load_match_status_snapshot,
        "exclusions": load_result_exclusions,
        "ui": load_effective_ui_config,
    }

    def read(source):
        try:
            return source(), None
        except Exception as exc:
            return None, exc

    with ThreadPoolExecutor(max_workers=4, thread_name_prefix="blinq-feed-read") as pool:
        futures = {name: pool.submit(read, source) for name, source in sources.items()}
        return {name: future.result() for name, future in futures.items()}


def _feed_support_value(snapshot, name):
    value, error = snapshot[name]
    if error is not None:
        raise error
    return value


def _prefetch_independent_feed_reads(pool):
    """Run existing independent read-only serving sources after verified auth.

    Await the original source futures before applying publication, exclusion,
    result-access or KPI gates; no new cache, fallback or authorization shortcut.
    """
    issued = pool.submit(lambda: _visible_issued_feed(_read_feed_with_confirmed_aces_ou(reuse_source=True)))
    overlays = pool.submit(_feed_support_reads_parallel)
    return issued, overlays




def _feed_gzip_acceptable(req):
    """Honor browser opt-in even when the proxy rewrites Accept-Encoding.

    The custom header is capability negotiation only, never authorization.
    An explicit standard gzip refusal still wins; legacy callers are unchanged.
    """
    headers = (getattr(req, "headers", None) or {})
    offered = str(headers.get("Accept-Encoding") or headers.get("accept-encoding") or "").lower()
    for entry in offered.split(","):
        name, *parameters = entry.strip().split(";")
        if name != "gzip":
            continue
        for item in parameters:
            key, sep, value = item.strip().partition("=")
            if sep and key.strip() == "q":
                try:
                    return float(value.strip()) > 0
                except ValueError:
                    return False
        return True
    return str(headers.get("X-Blinq-Feed-Encoding") or headers.get("x-blinq-feed-encoding") or "").lower() == "gzip"


def _gzip_feed_response(payload):
    """The same authorized JSON, compressed only when a client explicitly asks.

    The normal API endpoint and clients without Accept-Encoding:gzip retain the
    original response; browser fallback can recover from incompatible edges.
    """
    begin = time.perf_counter()
    raw = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
    serialized_ms = (time.perf_counter() - begin) * 1000
    begin = time.perf_counter()
    compressed = gzip.compress(raw, compresslevel=5, mtime=0)
    compressed_ms = (time.perf_counter() - begin) * 1000
    return func.HttpResponse(
        body=compressed,
        status_code=200,
        mimetype="application/json",
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "X-BlinQ-Release": RELEASE,
            "Content-Encoding": "gzip",
            "Vary": "Accept-Encoding, X-Blinq-Feed-Encoding",
            # Standard same-origin diagnostics; no data, identity or token.
            # This distinguishes response encoding from the Azure edge queue.
            "Server-Timing": (
                f"blinq_json;dur={serialized_ms:.1f}, "
                f"blinq_gzip;dur={compressed_ms:.1f}"
            ),
        },
    )


# Cache only digests. A correction to an older result, row order or entitlement
# must invalidate a snapshot even when its count and latest settlement agree.
_RESULTS_REVISIONS = {}
_RESULTS_REVISION_LOCK = Lock()


def _authorized_results_revision(rows):
    import marshal
    # C-level binary encoding is an internal change detector only. Keep the
    # existing canonical JSON hash for both cold results and public cursors.
    key = hashlib.sha256(marshal.dumps(rows, 2)).digest()
    with _RESULTS_REVISION_LOCK:
        cached = _RESULTS_REVISIONS.get(key)
    if cached is not None:
        return cached
    digest = hashlib.sha256(
        json.dumps(rows, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")
    ).hexdigest()[:24]
    with _RESULTS_REVISION_LOCK:
        if len(_RESULTS_REVISIONS) >= 128:
            _RESULTS_REVISIONS.pop(next(iter(_RESULTS_REVISIONS)))
        _RESULTS_REVISIONS[key] = digest
    return digest


@app.route(route="v1/feed", methods=["GET"])
def feed(req):
    data = _authorized_feed_payload(req, bootstrap=True)
    if not isinstance(data, dict) or "error" in data:
        return data
    if str((getattr(req, "params", None) or {}).get("blinq_feed_gzip") or "") == "1" and _feed_gzip_acceptable(req):
        return _gzip_feed_response(data)
    return response(data)


def _authorized_feed_payload(req, *, bootstrap=False):
    # Preserve the public feed builder and its tracing/return contract.
    return _build_authorized_feed_payload(req, bootstrap=bootstrap)


def _authorized_results_payload(req):
    # Only Results uses the lean internal mode; never infer this from user input.
    return _build_authorized_feed_payload(req, results_only=True)


def _build_authorized_feed_payload(req, *, bootstrap=False, results_only=False):
    try:
        # Explicit authenticated diagnostics only: relative durations, no account
        # fields, IDs, prices, or private payloads. Ordinary feed stays identical.
        trace_requested = str((getattr(req, "params", None) or {}).get("blinq_feed_trace") or "") == "1"
        trace_started = time.perf_counter() if trace_requested else None
        trace_marks = []

        def trace_stage(name):
            if trace_started is not None:
                trace_marks.append([name, round((time.perf_counter() - trace_started) * 1000)])

        user = _verified_user(req)
        if not user:
            return response({"error": "unauthorized"}, 401)
        if not bool(user.get("email_verified", False)):
            return response({"error": "email_not_verified"}, 403)
        trace_stage("auth_verified")
        # Only verified members start these independent read-only Azure reads.
        # Profile/account work overlaps publication authority and support I/O.
        # Each result is still consumed before its original security boundary.
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="blinq-feed-overlap") as pool:
            issued_future, overlays_future = _prefetch_independent_feed_reads(pool)
            profile = _profile_for(user)
            trace_stage("account_profile")
            account_data = public_account(user, cfg=settings, profile=profile)
            trace_stage("account_public")
            source_feed = issued_future.result()
            trace_stage("issued_feed")
            if results_only and "morning_offer_preparing" in source_feed:
                source_feed = dict(source_feed)
                source_feed.pop("morning_offer_preparing")
            # The current issued ESÁ cards may predate the separate VIAC ES market.
            # Display their frozen pre-match ball signal without inventing an issuance.
            source_feed = with_issued_ace_leader_signals(source_feed)
            source_feed = annotate_most_aces_offer(source_feed)
            trace_stage("aces_projection")
            support_reads = overlays_future.result()
            trace_stage("support_reads")
        issued_results = source_feed.get("results")
        try:
            # Metadata is read-only until the entitlement gate detaches the
            # authorized rows. Archive publications/outcomes remain detached.
            source_feed = merge_settled_results(source_feed, _feed_support_value(support_reads, "archive"), borrow_metadata=True)
        except AdminStorageUnavailable:
            # An archive outage cannot grant access or invent outcomes. The
            # immutable issued feed remains available, but health is explicit.
            logging.exception("Durable Results archive read unavailable")
            source_feed["results_archive_unavailable"] = True
        # Reuse the persisted worker snapshot for the Results overlay and KPI.
        try:
            status_snapshot = _feed_support_value(support_reads, "statuses") or {}
        except AdminStorageUnavailable:
            logging.exception("Match status read unavailable; Results overlay unavailable")
            status_snapshot = {}
        # Test exclusions are centrally enforced before both entitlements
        # and KPI evaluation. Never trust a browser-side-only filter.
        exclusions_available = True
        try:
            excluded_result_ids = _feed_support_value(support_reads, "exclusions")
        except AdminStorageUnavailable:
            # Keep predictions/accounts working, but fail CLOSED on public
            # Results when the authoritative exclusion policy is unavailable.
            logging.exception("Result exclusion policy unavailable; Results suppressed")
            excluded_result_ids = set()
            exclusions_available = False
        source_feed = apply_result_exclusions(source_feed, excluded_result_ids)
        if not exclusions_available:
            source_feed = {**source_feed, "results": [], "results_exclusions_unavailable": True}
        runtime_ui = None
        try:
            runtime_ui, _, _ = _feed_support_value(support_reads, "ui")
            access_context = _access_context_with_daily_allocation(user, account_data, profile, source_feed, runtime_ui)
            data, entitlements = filter_feed_for_access(source_feed, access_context, runtime_ui)
            # Capture this account's authorized feed for the error path.
            # Computing Results KPIs here is redundant on the healthy path:
            # they are recomputed below after verified runtime settlement.
            # A shallow dict snapshot is safe because runtime settlement
            # returns new Results rows rather than mutating authorized rows.
            data.pop("dashboard_kpi_config", None)
            fallback_kpi_source = dict(data)
            if not results_only and is_admin(user, settings):
                data["member_result_rules"] = _member_result_rules_cached(runtime_ui)
        except PermissionError:
            return response({"error": "account_suspended"}, 403)
        trace_stage("access_filter")
        # The Results endpoint returns only authorized settled rows. Group
        # membership is presentation data, never used in the access gate above.
        if not results_only:
            try:
                project_payload = list_project_groups(user_id=str(user.get("id") or ""), include_inactive=False, joined_only=True)
                account_data["project_groups"] = [
                    item for item in project_payload.get("items", []) if bool(item.get("joined"))
                ]
            except AdminStorageUnavailable:
                account_data["project_groups"] = []
            trace_stage("project_groups")
        data["account"] = {**account_data, "navigation_preferences": profile.get("navigation_preferences")} if not results_only else account_data
        data["entitlements"] = entitlements
        # Match outcomes are a tiny runtime overlay. They never mutate the
        # immutable prediction feed; only statuses for rows this account can
        # already see are returned.
        # Admin switch, OFF by default. Grants of offers and Results are unchanged.
        shared_home = (
            not results_only and not is_admin(user, settings)
            and shared_home_kpis_enabled(runtime_ui)
            and str(entitlements.get("plan") or "").lower() in SHARED_HOME_KPI_PLANS
        )
        kpi_finalized = False
        try:
            allowed_event_ids = event_ids_from_feed(data)
            # Do not expose stale terminal rows if the original provider state
            # still said this event was live. The worker will repair on recheck.
            raw_statuses = verified_terminal_statuses(status_snapshot.get("statuses"))
            # KPI source is finalized after settlement AND member authorization,
            # not from the unrestricted source feed for customer result metrics.
            data["match_statuses"] = {
                str(event_id): value
                for event_id, value in raw_statuses.items()
                if str(event_id) in allowed_event_ids and isinstance(value, dict)
            }
            # External scheduler settlements become response-time Results only
            # after the normal membership entitlement filter has run. The
            # deployed feed/ledger stays immutable and projection markets are
            # never inferred from the match-winner status.
            if bool(entitlements.get("results")):
                # Results are already detached by filter_feed_for_access;
                # the final category gate rebuilds rows without another nested copy.
                data["results"] = runtime_settled_results(
                    data, data["match_statuses"], already_detached=True,
                )
                data = apply_result_exclusions(data, excluded_result_ids)
                # Security boundary after response-time settlements. Already
                # authorized market rows may embed other category publications.
                data["results"] = filter_results_for_categories(
                    data.get("results") or [], entitlements.get("result_categories") or [],
                    already_detached=True,
                )
                trace_stage("results_categories")
                # Recheck the exact tier category/position grants after
                # response-time settlement; this must not expand access.
                data["results"] = filter_results_for_member_limits(
                    data["results"], entitlements, access_context, authorized_feed=data,
                    already_detached=True,
                )
                trace_stage("results_member")
                # The post-settlement pass must also honor the exact issued
                # 2 Nov offer, not just its broad TOP / VALUE / Aces category.
                data["results"] = filter_results_for_issued_day(
                    data["results"], entitlements, authorized_feed=data,
                    already_detached=True,
                )
                trace_stage("results_issued")
                if not exclusions_available:
                    data["results"] = []
                    data["results_exclusions_unavailable"] = True
            # Results-only exits after the complete authorization/settlement
            # boundary, before unrelated dashboard/KPI/storage work.
            if results_only:
                # Private in-process grant only; never included in the public
                # Results payload. No source access on the default-off path.
                if (os.getenv("BLINQ_CLOSING_RECEIPT_PROJECTION_ENABLED") == "true"
                        and exclusions_available and not data.get("results_archive_unavailable")
                        and not source_feed.get("results_archive_unavailable")
                        and entitlements.get("results") is True
                        and not is_suspended(user)):
                    data["_closing_receipt_detail_grant"] = match_detail_entitlements(account_data, runtime_ui)
                return scrub_clv_internal_fields(data)
            # Results-based dashboard scalars must observe exactly the same
            # category, position and per-account grants as the Results table.
            # ADMIN retains the unrestricted global operational KPI universe.
            if shared_home:
                # Same inputs and formulas as the ADMIN branch below. Only the
                # four scalars leave this call; no global row reaches a member.
                data["dashboard_kpi_cards"] = with_today_values(
                    shared_dashboard_cards(
                        source_feed, raw_statuses, excluded_result_ids,
                        exclusions_available, runtime_ui,
                        # None (archive outage) digests the rows themselves.
                        token=results_token(issued_results, support_reads["archive"][0]),
                    ), source_feed, entitlements.get("daily_pick_count"),
                )
                data["dashboard_kpi_shared"] = True
            else:
                kpi_source = dict(source_feed)
                if is_admin(user, settings):
                    kpi_source["results"] = runtime_settled_results(
                        source_feed, raw_statuses
                    )
                    kpi_source = apply_result_exclusions(
                        kpi_source, excluded_result_ids
                    )
                else:
                    kpi_source["results"] = data.get("results") or []
                if not exclusions_available:
                    kpi_source["results"] = []
                data["dashboard_kpi_cards"] = selected_dashboard_cards(
                    kpi_source, runtime_ui
                )
            trace_stage("kpi_cards")
            kpi_finalized = True
            # Response-only schedule corrections for published offer cards.
            data = apply_verified_schedule_overlay(
                data, status_snapshot.get("schedule_updates"),
            )
            data["match_status_updated_at"] = status_snapshot.get("updated_at")
        except AdminStorageUnavailable:
            # Preserve the exact pre-settlement, membership-filtered KPI source
            # if a required Results overlay failed before final KPI computation.
            # If the final cards were already computed, keep them unchanged.
            if not kpi_finalized and shared_home:
                # Never present a member-only calculation as the shared one.
                data["dashboard_kpi_cards"] = []
                data["dashboard_kpi_shared"] = True
            elif not kpi_finalized:
                data["dashboard_kpi_cards"] = selected_dashboard_cards(
                    fallback_kpi_source, runtime_ui
                ) if not results_only else None
            data["match_statuses"] = {}
            data["match_status_updated_at"] = None
        # Admin editor must compare the config used for this exact scalar snapshot.
        if not results_only and is_admin(user, settings):
            data["dashboard_kpi_config"] = admin_dashboard_kpi_config(runtime_ui)
        trace_stage("results_kpis")
        # Presentation-only history is joined AFTER entitlement filtering. Never
        # mutate the immutable publication or expand the member's visible picks.
        # CLV only enriches current TOP/VALUE offer cards, not Results rows.
        if not results_only:
            try:
                data = attach_offer_clv(data)
            except AdminStorageUnavailable:
                logging.exception("CLV historical odds overlay unavailable")
                data["clv_history_unavailable"] = True
            trace_stage("clv_complete")
        if trace_started is not None:
            data["__blinq_feed_stage_ms"] = trace_marks
            # Traced requests only: largest top-level feed keys (kB), no values.
            try:
                sizes = sorted(((k, len(json.dumps(v, default=str))) for k, v in data.items()
                                if not str(k).startswith("__")), key=lambda kv: -kv[1])[:10]
                data["__blinq_feed_size_kb"] = [[k, round(n / 1024)] for k, n in sizes]
            except (TypeError, ValueError):
                pass
        # Full authorized Results have already passed every entitlement,
        # settlement, exclusion and KPI gate above. Returning any historical
        # rows during dashboard boot wastes network time; the existing Results
        # / Stats route fetches the *complete* authorized ledger via v1/results
        # only when opened. The normal (non-bootstrap) API remains unchanged.
        if bootstrap and str((getattr(req, "params", None) or {}).get("blinq_feed_view") or "") == "bootstrap":
            data["results_snapshot"] = _authorized_results_revision(data.get("results") or [])
            data["results_boot_partial"] = bool(data.get("results"))
            data["results"] = []
            # board_results (~9 MB) is only a click-lookup fallback pool in
            # the UI; today's board rows come from board_upcoming/daily data.
            if data.get("board_results"):
                data["board_results"] = []
                data["board_results_boot_partial"] = True
        return scrub_clv_internal_fields(data)
    except AuthUnavailable as exc:
        record_system_event("error", "feed", "Authentication service unavailable while serving feed", details={"error": exc.__class__.__name__})
        return response({"error": "auth_unavailable"}, 503)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        logging.exception("Serving feed unavailable")
        record_system_event("error", "feed", "Serving feed unavailable", details={"error": exc.__class__.__name__})
        return response({"error": "feed_unavailable"}, 503)


@app.route(route="v1/brackets", methods=["GET"])
def tournament_brackets(req):
    try:
        user = _verified_user(req)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)
    if user is None:
        return response({"error": "unauthorized"}, 401)
    try:
        analysis_allowed = financials_allowed = False
        page_allowed, required_level = None, ""
        try:
            profile = _profile_for(user, required=False)
            account = public_account(user, cfg=settings, profile=profile)
            runtime_ui, _, settings_ready = load_effective_ui_config()
            page_allowed, required_level = _bracket_page_access(account, runtime_ui)
            if settings_ready is False and account.get("role") != "admin" and not account.get("is_admin"):
                page_allowed = page_allowed and None     # defaults must not reopen a level Admin closed
            analysis_allowed = bool(
                page_allowed and _comparator_access(account, runtime_ui, "bracket_analysis")[0]
                and bool(user.get("email_verified", False)) and not is_suspended(user))
            financials_allowed = analysis_allowed and _bracket_financials_access(account, runtime_ui)
        except Exception:
            logging.exception("Bracket analysis access check failed")
            page_allowed, analysis_allowed, financials_allowed = None, False, False
        if page_allowed is None:
            return response({"error": "brackets_unavailable"}, 503)
        if not page_allowed:
            return response({"error": "bracket_access_required", "required_level": required_level}, 403)
        payload = public_brackets(
            load_bracket_snapshot(), datetime.now(BRATISLAVA).date(), analysis_allowed=analysis_allowed,
        )
        enrich_draws(payload, load_bracket_index(FEED.with_name("bracket-presentation.json")))
        if not financials_allowed:
            payload = strip_bracket_financials(payload)
        payload["analysis_allowed"] = analysis_allowed
        payload["financials_allowed"] = financials_allowed
        return response(payload)
    except Exception:
        logging.exception("Tournament bracket snapshot unavailable")
        return response({"error": "brackets_unavailable"}, 503)


@app.route(route="v1/admin/brackets", methods=["GET"])
def admin_tournament_brackets(req):
    """Read-only admin bracket report with verified odds, units and Yield (#2239)."""
    try:
        admin, denied = _admin_user(req)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)
    if denied:
        return denied
    try:
        payload = admin_brackets(load_bracket_snapshot(), datetime.now(BRATISLAVA).date())
        return response(payload)
    except Exception:
        logging.exception("Admin bracket report unavailable")
        return response({"error": "brackets_unavailable"}, 503)


RESULTS_PAGE_MAX = 2000
RESULTS_WINDOWS = ("", *map(str, range(1, 31)))


# Audit evidence kept in the feed and archive. The Results page never reads it,
# yet it was about half of every response.
_RESULTS_ROW_EVIDENCE = ("prepared_publication",)
_RESULTS_PUBLICATION_EVIDENCE = ("prepared_snapshot",)


def _results_page_row(row):
    """Shallow response copy without audit evidence; the ledger row is untouched."""
    if not isinstance(row, dict):
        return row
    slim = {key: value for key, value in row.items() if key not in _RESULTS_ROW_EVIDENCE}
    publications = slim.get("market_publications")
    if isinstance(publications, list):
        slim["market_publications"] = [
            {key: value for key, value in item.items() if key not in _RESULTS_PUBLICATION_EVIDENCE}
            if isinstance(item, dict) else item for item in publications
        ]
    return slim


@app.route(route="v1/results", methods=["GET"])
def results_page(req):
    """Deterministically page the exact complete member-authorized Results view.

    No alternate authorization, cache or globally scoped cursor. Each request
    runs the same complete feed's access, exclusion and settlement gates. Clients
    must restart if the authorized snapshot changes while paging.
    """
    params = getattr(req, "params", None) or {}
    try:
        page = int(params.get("page", "0"))
        size = int(params.get("limit", "250"))
    except (TypeError, ValueError):
        return response({"error": "invalid_results_page"}, 400)
    window_days = str(params.get("window_days") or "")
    # Every page re-runs the complete authorized ledger, so a few large pages are
    # much cheaper than many small ones. Windows count whole betting days.
    if (not 0 <= page <= 100000 or not 1 <= size <= RESULTS_PAGE_MAX
            or window_days not in RESULTS_WINDOWS):
        return response({"error": "invalid_results_page"}, 400)

    # Returning the private in-process payload avoids a wasteful serialize +
    # decode of the entire ledger before selecting this page.
    authorized = _authorized_results_payload(req)
    if not isinstance(authorized, dict) or "error" in authorized:
        return authorized  # Existing 401/403/503 path; never bypass auth.
    rows = authorized.get("results") or []
    # Existing feed order is stable, so reassembled pages retain source order;
    # the version binds both ordering and contents to an authorized snapshot.
    revision = _authorized_results_revision(rows)
    requested_revision = str(params.get("snapshot") or "")
    if requested_revision and requested_revision != revision:
        return response({"error": "results_snapshot_changed"}, 409)
    start = page * size
    scope_day = None
    if window_days:
        # Filter only AFTER the existing auth, settlement, exclusion and tier
        # gates. The unscoped endpoint still returns complete authorized rows.
        zone = ZoneInfo("Europe/Bratislava")
        betting_day = (datetime.now(zone) - timedelta(hours=6)).date()
        scope_day = betting_day.isoformat()
        expected_scope_day = str(params.get("scope_day") or "")
        if expected_scope_day and expected_scope_day != scope_day:
            return response({"error": "results_snapshot_changed"}, 409)
        first = betting_day - timedelta(days=int(window_days) - 1)
        lower = datetime.combine(first, datetime.min.time().replace(hour=6), tzinfo=zone).timestamp()
        upper = datetime.combine(betting_day + timedelta(days=1),
                                 datetime.min.time().replace(hour=6), tzinfo=zone).timestamp()
        def in_scope(row):
            if not isinstance(row, dict):
                return False
            raw = row.get("scheduled_at") or row.get("date")
            if not raw:
                return False
            try:
                when = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
                if when.tzinfo is None:
                    when = when.replace(tzinfo=timezone.utc)
                return lower <= when.timestamp() < upper
            except (TypeError, ValueError, OverflowError):
                return False
        page_rows = []
        total = 0
        for row in rows:
            if in_scope(row):
                if start <= total < start + size:
                    page_rows.append(row)
                total += 1
    else:
        page_rows = rows[start:start + size]
        total = len(rows)
    # Response-only enrichment after existing member authorization and page
    # window. The optional minimized private projection never rewrites ledger,
    # revision, KPI or independently authenticated issued results.
    if os.getenv("BLINQ_CLOSING_RECEIPT_PROJECTION_ENABLED") == "true":
        from tbt.services.closing_receipt_projection import (
            attach_authorized_results, load_configured_projection, stamp as receipt_stamp,
        )
        now = datetime.now(timezone.utc)
        if window_days:
            lower_bound = datetime.fromtimestamp(lower, timezone.utc)
            upper_bound = datetime.fromtimestamp(upper, timezone.utc)
        else:
            # Only rows on this already-authorized unscoped page are eligible.
            dates = [dt for row in page_rows if isinstance(row, dict)
                     if (dt := receipt_stamp(row.get("scheduled_at"))) is not None]
            lower_bound = min(dates, default=now)
            upper_bound = now + timedelta(microseconds=1)
        detail_grant = authorized.get("_closing_receipt_detail_grant")
        page_rows = attach_authorized_results(
            page_rows, enabled=os.getenv("BLINQ_CLOSING_RECEIPT_PROJECTION_ENABLED"),
            authenticated=isinstance(detail_grant, dict), email_verified=isinstance(detail_grant, dict),
            suspended=False, detail_access=detail_grant,
            results_allowed=(authorized.get("entitlements") or {}).get("results") is True,
            window_start=lower_bound, window_end=upper_bound, now=now,
            load_private_index=load_configured_projection,
        )
    return response({
        "results": [_results_page_row(row) for row in page_rows],
        "page": page,
        "limit": size,
        "total": total,
        "has_more": start + size < total,
        "snapshot": revision,
        **{key: True for key in ("results_archive_unavailable", "results_exclusions_unavailable")
           if authorized.get(key)},
        **({"scope_days": int(window_days), "scope_day": scope_day} if scope_day else {}),
    })


@app.route(route="v1/internal/clv-snapshot", methods=["POST"])
def internal_clv_snapshot(req):
    """Accept only verified pre-match Match Winner quotes for issued TOP/VALUE."""
    if not _live_worker_token_ok(req):
        return response({"error": "unauthorized"}, 401)
    try:
        payload = req.get_json()
        # Quote collection is private, but the public 06:00 betting-day view
        # hides TOMORROW's already issued TOP/VALUE rows. Link against the
        # immutable complete issued feed so pre-match observations are not
        # lost before the pick's display day. Public entitlement/day filtering
        # still applies ONLY at v1/feed, after quote history is persisted.
        issued_feed = read_feed(FEED)
        diagnostics = {}
        quotes, rejected = extract_verified_quotes(payload, issued_feed, diagnostics=diagnostics)
        saved = persist_quotes(quotes) if quotes else {
            "written": 0, "already_present": 0, "verified": 0,
        }
        return response({
            "ok": True, "rejected_events": rejected, **diagnostics,
            **saved,
        })
    except (ValueError, TypeError) as exc:
        return response({"error": "invalid_clv_snapshot", "reason": str(exc)[:80]}, 400)
    except (AdminStorageUnavailable, OSError):
        logging.exception("CLV snapshot persistence/read-back unavailable")
        return response({"error": "clv_storage_unavailable"}, 503)


def _membership_allowed(account: dict, min_level: str = "rookie") -> bool:
    if account.get("is_admin") or str(account.get("role") or "").lower() == "admin":
        return True
    status = str(account.get("status") or "").lower()
    plan = "rookie" if status == "trial" else str(account.get("plan") or "").lower()
    return status in {"trial", "active", "lifetime"} and plan in set(membership_levels_from(min_level))

def _live_radar_allowed(account: dict) -> bool:
    return _membership_allowed(account, live_min_level())

def _push_allowed(account: dict) -> bool:
    return _membership_allowed(account, "rookie")


def _public_live_radar_payload(result: dict) -> dict:
    candidates=result.get("candidates") or []
    signals=result.get("signals") or []
    candidate_rows=[x for x in candidates if isinstance(x,dict)] if isinstance(candidates,list) else list(result.get("candidate_items") or [])
    set2_candidates=int(result.get("set2_candidates") or len(candidate_rows))
    set2_priced=int(result.get("set2_priced") or sum(1 for row in candidate_rows if isinstance(row.get("second_set_odds"),(int,float)) and float(row.get("second_set_odds"))>1.0))
    raw_set2_eligible=result.get("set2_eligible")
    set2_eligible=int(raw_set2_eligible) if isinstance(raw_set2_eligible,(int,float)) else sum(1 for row in candidate_rows if set2_push_eligible(row))
    public_candidate=lambda x:{k:x.get(k) for k in ("event_id","favorite","opponent","first_set","second_set","stage","reason","tournament","second_set_probability","second_set_model","second_set_quality","second_set_samples","second_set_odds","second_set_fair_probability","second_set_edge","second_set_ev","second_set_market","live_match_odds","live_match_odds_observed_at","max_live_odds","max_live_odds_at","live_odds_observations") if k in x}
    return {
        "ok": True,
        "scanned_at": result.get("scanned_at"),
        "live_events": int(result.get("live_events") or 0),
        "candidates": len(candidates) if isinstance(candidates,list) else int(result.get("candidates") or 0),
        "signals": len(signals) if isinstance(signals,list) else int(result.get("signals") or 0),
        "candidate_items": [public_candidate(x) for x in candidate_rows[:3]],
        "signal_items": [public_candidate(x) for x in signals[:3] if isinstance(x,dict)] if isinstance(signals,list) else list(result.get("signal_items") or [])[:3],
        "set2_candidates": set2_candidates,
        "set2_priced": set2_priced,
        "set2_eligible": set2_eligible,
        "set2_push_thresholds": {k: (sorted(v) if isinstance(v,set) else v) for k,v in set2_push_thresholds().items()},
        "new_alerts": int(result.get("created") or result.get("new_alerts") or 0),
        "prime_total": int(result.get("prime_total") or 0),
        "prime_eligible": int(result.get("prime_eligible") or 0),
        "matched_prime_live": int(result.get("matched_prime_live") or 0),
        "matched_eligible_live": int(result.get("matched_eligible_live") or 0),
        "provider_skipped_reason": result.get("provider_skipped_reason"),
        "budget_paused": bool(result.get("budget_paused")),
        "cached": bool(result.get("cached")),
        "alert_storage_unavailable": bool(result.get("alert_storage_unavailable")),
        "alert_publish_error": str(result.get("alert_publish_error") or "")[:64],
        "thresholds": result.get("thresholds") or {},
    }


def _live_worker_token_ok(req) -> bool:
    expected=str(os.getenv("BLINQ_LIVE_WORKER_TOKEN") or "").strip()
    supplied=str((getattr(req,"headers",{}) or {}).get("X-Blinq-Worker-Token") or "").strip()
    return bool(expected and supplied and hmac.compare_digest(expected,supplied))


def _account_worker_token_ok(req) -> bool:
    expected=str(getattr(settings, "blinq_account_worker_token", "") or "").strip()
    supplied=str((getattr(req,"headers",{}) or {}).get("X-Blinq-Worker-Token") or "").strip()
    return bool(expected and supplied and hmac.compare_digest(expected,supplied))


def _live_worker_snapshot(max_age_seconds: int = 180) -> dict | None:
    try:
        snapshot=load_live_worker_status()
    except AdminStorageUnavailable:
        return None
    if not snapshot or snapshot.get("last_error"):
        return None
    raw=str(snapshot.get("updated_at") or snapshot.get("scanned_at") or "").strip()
    try:
        moment=datetime.fromisoformat(raw.replace("Z","+00:00"))
        if moment.tzinfo is None: moment=moment.replace(tzinfo=timezone.utc)
        age=(datetime.now(timezone.utc)-moment.astimezone(timezone.utc)).total_seconds()
    except ValueError:
        return None
    if age<0 or age>max_age_seconds:
        return None
    return {**snapshot,"cached":True,"worker_snapshot":True}


def _public_live_worker_heartbeat() -> dict:
    """Expose only the non-sensitive autonomous LIVE heartbeat for the footer."""
    snapshot=load_live_worker_status()
    if not snapshot:
        return {"scanned_at": None, "updated_at": None, "fresh": False}
    last_error=bool(snapshot.get("last_error"))
    # Prefer the most recent successful scan. Legacy successful snapshots did
    # not yet carry last_success_at, so their scanned_at remains valid.
    success_raw=str(snapshot.get("last_success_at") or ((snapshot.get("scanned_at") or "") if not last_error else "")).strip()
    raw=success_raw
    age_seconds=None
    fresh=False
    if raw:
        try:
            moment=datetime.fromisoformat(raw.replace("Z","+00:00"))
            if moment.tzinfo is None:
                moment=moment.replace(tzinfo=timezone.utc)
            age_seconds=max(0,int((datetime.now(timezone.utc)-moment.astimezone(timezone.utc)).total_seconds()))
            fresh=age_seconds<=180 and not last_error
        except ValueError:
            pass
    return {
        "scanned_at": success_raw or None,
        "updated_at": snapshot.get("updated_at"),
        "fresh": fresh,
        "age_seconds": age_seconds,
        "budget_paused": bool(snapshot.get("budget_paused")),
    }


def _run_live_radar(*,force:bool=False,publish:bool=True)->dict:
    """One independently metered LIVE scan; odds cache never bypasses the quota."""
    global _LIVE_RADAR_CACHE, _LIVE_RADAR_LAST_PUBLISHED_SCAN
    now=time.monotonic(); fresh=False
    with _LIVE_RADAR_CACHE_LOCK:
        if not force and _LIVE_RADAR_CACHE and now-_LIVE_RADAR_CACHE[0]<_LIVE_RADAR_TTL_SECONDS:
            scan=dict(_LIVE_RADAR_CACHE[1]); scan["cached"]=True
        else:
            scan=None
    if scan is None:
        feed_payload=read_feed(FEED)
        prime_pool=feed_payload.get("prime_picks") if isinstance(feed_payload.get("prime_picks"),list) else []
        eligible_pool=[row for row in prime_pool if isinstance(row,dict) and prime_radar_eligible(row)]
        if not eligible_pool:
            scan=scan_comeback_radar(feed_payload,[])
            scan["provider_skipped_reason"]="no_eligible_prime_candidates"
        else:
            client=RapidTennisClient(
                settings,
                request_budget=lambda *args, **kwargs: reserve_shared_api_budget("live"),
            )
            # A single slow provider request must not exceed the SWA HTTP window.
            client.configure_runtime_fast_fail(timeout_seconds=5,attempts=1)
            client.request_limit=7  # 1 LIVE request + up to six eligible odds.
            try:
                try:
                    live_events=client.live_events()
                except SharedBudgetExhausted:
                    # Normal economic pause: no paid calls, no fabricated signals.
                    scan=scan_comeback_radar(feed_payload,[])
                    scan["provider_skipped_reason"]="shared_budget_exhausted"
                    scan["budget_paused"]=True
                else:
                    scan=scan_comeback_radar(feed_payload,live_events)
                    odds_payloads={}
                    budget=shared_api_budget_status()
                    scan["budget"]=budget
                    remaining_live=int(budget["remaining"]["live"])
                    remaining_global=int(budget["global_remaining"])
                    default_odds=2  # Preserve LIVE feed headroom over optional odds.
                    max_odds_events=max(0,min(6,int(os.getenv(
                        "BLINQ_LIVE_SET2_ODDS_MAX_EVENTS",str(default_odds)))))
                    if remaining_live < 200 or remaining_global < 500:
                        max_odds_events=0
                    with _LIVE_ODDS_CACHE_LOCK:
                        stale=[key for key,(stamp,_) in _LIVE_ODDS_CACHE.items()
                               if time.monotonic()-stamp >= _LIVE_ODDS_CACHE_SECONDS]
                        for key in stale: _LIVE_ODDS_CACHE.pop(key,None)
                    for candidate in (scan.get("candidates") or [])[:max_odds_events]:
                        eid=str(candidate.get("event_id") or "").strip() if isinstance(candidate,dict) else ""
                        if not eid:continue
                        with _LIVE_ODDS_CACHE_LOCK:
                            cached=_LIVE_ODDS_CACHE.get(eid)
                            odds=cached[1] if cached and time.monotonic()-cached[0]<_LIVE_ODDS_CACHE_SECONDS else None
                        if odds is not None:
                            odds_payloads[eid]=odds
                            continue
                        try:
                            odds=client.event_odds(eid,provider_id=1)
                            odds_payloads[eid]=odds
                            with _LIVE_ODDS_CACHE_LOCK:
                                _LIVE_ODDS_CACHE[eid]=(time.monotonic(),odds)
                        except SharedBudgetExhausted:
                            scan["odds_paused_reason"]="shared_budget_exhausted"
                            break
                        except Exception as exc:
                            logging.info("Set-2 odds unavailable for %s: %s",eid,exc.__class__.__name__)
                    scan=attach_second_set_odds(scan,odds_payloads,live_events)
                    # Reuse the same already-budgeted provider payloads to persist
                    # the highest Match Winner price observed after the favourite
                    # lost set 1. No additional provider/API request is made here.
                    peak_by_event={}
                    for candidate in scan.get("candidates") or []:
                        if not isinstance(candidate,dict):
                            continue
                        eid=str(candidate.get("event_id") or "").strip()
                        live_price=candidate.get("live_match_odds")
                        if not eid or not isinstance(live_price,(int,float)) or float(live_price)<=1.0:
                            continue
                        try:
                            peak=save_live_odds_peak(
                                eid,float(live_price),
                                observed_at=str(candidate.get("live_match_odds_observed_at") or scan.get("scanned_at") or ""),
                                first_set=str(candidate.get("first_set") or ""),
                            )
                        except AdminStorageUnavailable:
                            scan["live_odds_peak_storage_unavailable"]=True
                            break
                        except ValueError:
                            continue
                        peak_by_event[eid]=peak
                        candidate["max_live_odds"]=peak.get("max_live_odds")
                        candidate["max_live_odds_at"]=peak.get("max_live_odds_at")
                        candidate["live_odds_observations"]=peak.get("observations")
                    if peak_by_event:
                        for signal in scan.get("signals") or []:
                            if not isinstance(signal,dict):
                                continue
                            peak=peak_by_event.get(str(signal.get("event_id") or "").strip())
                            if peak:
                                signal["max_live_odds"]=peak.get("max_live_odds")
                                signal["max_live_odds_at"]=peak.get("max_live_odds_at")
                                signal["live_odds_observations"]=peak.get("observations")
            finally:
                try:client.close()
                except Exception:pass
        scan["prime_total"]=len(prime_pool)
        scan["prime_eligible"]=len(eligible_pool)
        scan["cached"]=False; fresh=True
        # A quota pause must not overwrite a successful cached LIVE snapshot.
        if not scan.get("budget_paused"):
            with _LIVE_RADAR_CACHE_LOCK:_LIVE_RADAR_CACHE=(time.monotonic(),dict(scan))

    pub={"published":[],"created":0,"watch_created":0,"confirmed_created":0}
    storage_unavailable=False
    scan_id=str(scan.get("scanned_at") or "")
    should_publish=bool(publish and scan_id and not scan.get("budget_paused"))
    with _LIVE_RADAR_CACHE_LOCK:
        if should_publish and not force and _LIVE_RADAR_LAST_PUBLISHED_SCAN==scan_id:
            should_publish=False
    if should_publish:
        try:
            pub=publish_radar_signals(scan)
            with _LIVE_RADAR_CACHE_LOCK:_LIVE_RADAR_LAST_PUBLISHED_SCAN=scan_id
        except AdminStorageUnavailable:
            storage_unavailable=True
            logging.warning("Comeback LIVE Radar alert storage unavailable")
        except Exception as exc:
            logging.exception("Comeback LIVE Radar alert publish failed")
            return {**scan,**pub,"alert_storage_unavailable":False,
                    "alert_publish_error":exc.__class__.__name__,"fresh_scan":fresh}
    return {**scan,**pub,"alert_storage_unavailable":storage_unavailable,
            "fresh_scan":fresh}

def _insight_plan_for_user(user):
    """Resolve the membership level used by the private BlinQ Insights feed."""
    profile = _profile_for(user, required=False)
    account = public_account(user, cfg=settings, profile=profile)
    if account.get("is_admin") or str(account.get("role") or "").lower() == "admin":
        # Admins may preview every active audience in the public drawer.
        return ""
    status = str(account.get("status") or "expired").lower()
    if status == "trial":
        return "rookie"
    if status not in {"active", "lifetime"}:
        return "expired"
    return str(account.get("plan") or "expired").lower()


@app.route(route="v1/live-radar", methods=["GET"])
def live_radar(req):
    try:
        user=_verified_user(req)
        if not user:return response({"error":"unauthorized"},401)
        if not bool(user.get("email_verified",False)):return response({"error":"email_not_verified"},403)
        if is_suspended(user):return response({"error":"account_suspended"},403)
        account=public_account(user,cfg=settings,profile=_profile_for(user))
        if not _live_radar_allowed(account):return response({"error":"live_access_required","required_level":live_min_level()},403)
        # Prefer the autonomous worker snapshot. If its heartbeat is stale or
        # durable storage is temporarily unavailable, fall back to one cached
        # on-demand scan so eligible members/admin still get a usable service.
        snapshot=_live_worker_snapshot()
        status=str(account.get("status") or "").lower()
        history_plan=(
            "" if account.get("is_admin") or str(account.get("role") or "").lower()=="admin"
            else "rookie" if status=="trial"
            else str(account.get("plan") or "").lower()
        )
        try:
            results=list_live_radar_results(limit=60, plan=history_plan)
        except AdminStorageUnavailable:
            results=[]
        if snapshot is not None:
            return response({**_public_live_radar_payload(snapshot),"results":results,"autonomous":True})
        # On a deliberate quota pause, serve the last heartbeat instead of
        # triggering paid browser fallback scans on every page view.
        last_status=load_live_worker_status() or {}
        if last_status.get("budget_paused"):
            return response({**_public_live_radar_payload(last_status),
                             "results":results,"autonomous":True,"stale":True})
        r=_run_live_radar(force=False,publish=True)
        return response({**_public_live_radar_payload(r),"results":results,"autonomous":False,"fallback_scan":True})
    except AuthUnavailable:return response({"error":"auth_unavailable"},503)
    except AdminStorageUnavailable:return response({"error":"live_radar_storage_unavailable"},503)
    except Exception as exc:
        logging.exception("Comeback LIVE Radar scan failed");return response({"error":"live_radar_unavailable"},503)


def _allsports_worker_token_ok(req):
    """Dedicated, repo-scoped AllSports credentials; no generic worker fallback."""
    from tbt.services.allsports_quota_route import enabled, authorized_repo
    try:
        if not enabled(os.environ):
            return False
        return bool(authorized_repo(os.environ, req.headers.get("Authorization")))
    except Exception:
        return False


@app.route(route="v1/internal/allsports-quota/{action}", methods=["POST"])
def internal_allsports_quota(req):
    if not _allsports_worker_token_ok(req):
        out = response({"error":"forbidden"},403)
        out.headers["Cache-Control"] = "no-store"
        return out
    # Re-authentication in the service before interpreting body remains deliberate.
    from tbt.services.allsports_quota_route import http_handler
    return http_handler(req, req.route_params.get("action"), response)


@app.route(route="v1/internal/api-budget/reserve", methods=["GET", "POST"])
def internal_api_budget_reserve(req):
    """Secret-protected read-only status (GET) and atomic reservation (POST)."""
    if not _live_worker_token_ok(req):
        return response({"error":"forbidden"},403)
    if str(getattr(req, "method", "POST")).upper() == "GET":
        try:
            return response({"ok":True,"budget":shared_api_budget_status()})
        except SharedBudgetUnavailable as exc:
            logging.warning("Shared API budget status unavailable: reason=%s", exc.reason)
            return response({"error":"api_budget_unavailable","reason":exc.reason},503)
        except Exception:
            logging.error("Shared API budget status unavailable: reason=unreadable")
            return response({"error":"api_budget_unavailable","reason":"unreadable"},503)
    staged = False
    try:
        data=req.get_json()
        if not isinstance(data,dict):
            return response({"error":"invalid_budget_request"},400)
        purpose=str(data.get("purpose") or "").strip()
        count=data.get("requests",1)
        # External paid clients reserve exactly one attempt at a time.
        staged = purpose in {"cdb_auto_history", "cdb_auto_itf"}
        if staged:
            purpose = purpose.removeprefix("cdb_auto_")
        if purpose not in {"live","match","refresh","history","itf"} or type(count) is not int or count != 1:
            return response({"error":"invalid_budget_request"},400)
        result=reserve_shared_api_budget(purpose,count, paced=True, **({"staged": True} if staged else {}))
        return response({"ok":True,"budget":result})
    except SharedBudgetExhausted as exc:
        body = {"error": "api_budget_exhausted"}
        if staged:
            body.update(exc.denial)
        return response(body, 429)
    except SharedRateBusy as exc:
        out = response({"error":"api_rate_busy"},429)
        out.headers["Retry-After"] = str(max(0.02, min(exc.retry_after_seconds, 0.5)))
        return out
    except SharedRateUnavailable:
        return response({"error":"api_rate_unavailable"},503)
    except SharedBudgetUnavailable:
        logging.exception("Shared API budget unavailable")
        return response({"error":"api_budget_unavailable"},503)
    except Exception:
        logging.exception("Unexpected API budget reservation error")
        return response({"error":"api_budget_unavailable"},503)



@app.route(route="v1/internal/api-budget/underuse-alert", methods=["POST"])
def internal_api_budget_underuse_alert(req):
    """Existing external match-status clock; no paid API request or CDB writer."""
    if not _live_worker_token_ok(req):
        return response({"error": "forbidden"}, 403)
    try:
        return response(send_underuse_alert(settings))
    except BudgetAlertUnavailable as exc:
        logging.error("BlinQ 16:50 API budget notice unavailable: %s", exc)
        return response({"error": "api_budget_alert_unavailable", "detail": str(exc)}, 503)
    except Exception:
        logging.exception("Unexpected 16:50 API budget alert failure")
        return response({"error": "api_budget_alert_unavailable"}, 503)


@app.route(route="v1/admin/api-quotas", methods=["GET"])
def admin_quota_report(req):
    user, denied = _admin_user(req)
    if denied is not None:
        denied.headers["Cache-Control"] = "private, no-store"
        return denied
    return _quota_request(req, user)


@app.route(route="v1/admin/api-quotas/{pool}/reset-config", methods=["POST", "PUT"])
def admin_api_quotas(req):
    user, denied = _admin_user(req)
    if denied is not None:
        denied.headers["Cache-Control"] = "private, no-store"
        return denied
    return _quota_request(req, user)


def _quota_request(req, user):
    from tbt.services import admin_quotas as quotas

    try:
        if req.method == "GET":
            result = response(quotas.report(datetime.now(timezone.utc)))
        elif len(req.get_body()) > 1024:
            result = response({"error": "payload_too_large"}, 413)
        else:
            result = response(quotas.configure(req.route_params.get("pool"), req.get_json(),
                              user["id"] if req.method == "PUT" else None, datetime.now(timezone.utc)))
    except quotas.Conflict:
        result = response({"error": "quota_config_changed"}, 409)
    except ValueError:
        result = response({"error": "invalid_quota_config"}, 400)
    except Exception:
        result = response({"error": "quota_storage_unavailable"}, 503)
    result.headers["Cache-Control"] = "private, no-store"
    return result


@app.route(route="v1/internal/quota-samples", methods=["POST"])
def internal_quota_samples(req):
    from tbt.services import admin_quotas as quotas

    if not _live_worker_token_ok(req):
        return response({"error": "forbidden"}, 403)
    try:
        if len(req.get_body()) > 8192:  # the daily audit covers every key at once
            return response({"error": "payload_too_large"}, 413)
        audit = quotas.accept(req.get_json(), datetime.now(timezone.utc))
        return response({"ok": True, **({"audit": audit} if audit else {})})
    except ValueError:
        return response({"error": "invalid_sample"}, 400)
    except Exception:
        return response({"error": "unavailable"}, 503)



@app.route(route="v1/admin/api-budget", methods=["GET"])
def admin_api_budget(req):
    admin,denied=_admin_user(req)
    if denied:return denied
    try:
        return response({"ok":True,"budget":shared_api_budget_status()})
    except SharedBudgetUnavailable:
        return response({"error":"api_budget_unavailable"},503)


@app.route(route="v1/admin/api-collection", methods=["GET", "POST"])
def admin_api_collection(req):
    from tbt.services import manual_collection

    try:
        admin, denied = _admin_user(req)
        if denied is not None:
            return denied
        if req.method == "GET":
            return response(manual_collection.status())
        if len(req.get_body()) > 1024:
            return response({"error": "payload_too_large"}, 413)
        return response({"collection": manual_collection.start(req.get_json(), admin["id"])}, 202)
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except manual_collection.CollectionConflict as exc:
        return response({"error": str(exc)}, 409)
    except (AuthUnavailable, AdminStorageUnavailable, SharedBudgetUnavailable):
        return response({"error": "Ručný zber alebo register kvóty je dočasne nedostupný."}, 503)


@app.route(route="v1/internal/api-collection-sync", methods=["GET", "POST"])
def internal_api_collection_sync(req):
    from tbt.services import manual_collection

    if not _live_worker_token_ok(req):
        return response({"error": "forbidden"}, 403)
    try:
        if req.method == "GET":
            return response({"collection": manual_collection.worker_status()})
        if len(req.get_body()) > 4096:
            return response({"error": "payload_too_large"}, 413)
        return response(manual_collection.sync(req.get_json()))
    except ValueError:
        return response({"error": "invalid_collection_observation"}, 400)
    except manual_collection.CollectionConflict:
        return response({"error": "collection_conflict"}, 409)
    except AdminStorageUnavailable:
        return response({"error": "collection_storage_unavailable"}, 503)


@app.route(route="v1/internal/telegram/settled-results", methods=["GET"])
def internal_telegram_settled_results(req):
    """Read-only verified settlement archive for current/previous Telegram offer.

    No API provider calls, model updates, score inference or archive mutations.
    A shared worker-token is mandatory; no public/admin browser bypass.
    """
    if not _live_worker_token_ok(req):
        return response({"error": "unauthorized"}, 401)
    day_text = str((getattr(req, "params", {}) or {}).get("day") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day_text):
        return response({"error": "invalid_betting_day"}, 400)
    try:
        target = datetime.strptime(day_text, "%Y-%m-%d").date()
        local = datetime.now(ZoneInfo("Europe/Bratislava"))
        # The 06:00 BlinQ betting-day boundary is authoritative. Same-day
        # settlements are readable after the match-status worker persists them;
        # an unfinished or future fixture never receives a fabricated result.
        current_betting_day = local.date() if local.hour >= 6 else local.date()-timedelta(days=1)
        if not (current_betting_day - timedelta(days=14) <= target <= current_betting_day):
            return response({"error": "outside_settlement_window"}, 400)
        archived = load_settled_results_archive()
        approved = []
        for row in archived:
            if not isinstance(row, dict) or _row_betting_day(row) != day_text:
                continue
            pubs = [
                pub for pub in row.get("market_publications") or []
                if isinstance(pub, dict)
                and pub.get("publication_status", "published") == "published"
                and isinstance(pub.get("result"), dict)
                and pub["result"].get("runtime_source") == "match_status_snapshot"
                and (type(pub["result"].get("correct")) is bool or pub["result"].get("void") is True)
            ]
            for pub in pubs:
                if pub.get("section") not in {"top_daily", "value", "ace"}:
                    continue
                approved.append({
                    "event_id": str(row.get("event_id") or ""),
                    "scheduled_at": str(row.get("scheduled_at") or ""),
                    "section": str(pub.get("section") or ""),
                    "market": str(pub.get("market") or ""),
                    "selection_id": str(pub.get("selection_id") or pub.get("winner_id") or ""),
                    "publication_key": str(pub.get("publication_key") or ""),
                    "market_line": pub.get("market_line"),
                    "projection_direction": str(pub.get("ou_side") or pub.get("projection_direction") or ""),
                    "odds": pub.get("odds"),
                    "price_status": pub.get("price_status"),
                    "result": {
                        k: pub["result"].get(k)
                        for k in ("correct", "void", "status", "actual_count",
                                  "opponent_actual_count", "profit_units",
                                  "staked_units", "runtime_source")
                    },
                })
        if len(approved) > 1000:
            return response({"error": "telegram_result_limit_exceeded"}, 503)
        return response({
            "schema": 1,
            "betting_day": day_text,
            "source": "verified_match_status_snapshot",
            "archived_rows": len(approved),
            "rows": approved,
        })
    except AdminStorageUnavailable:
        return response({"error": "archive_unavailable"}, 503)


@app.route(route="v1/internal/telegram/site-results-parity", methods=["GET"])
def internal_telegram_site_results_parity(req):
    """Authenticated, read-only website backend Results projection by betting day.

    This mirrors the server-side result assembly *before* member entitlements.
    It is not a substitute for authenticated actual member UI evidence.
    """
    if not _live_worker_token_ok(req):
        return response({"error": "unauthorized"}, 401)
    day = str((getattr(req, "params", {}) or {}).get("day") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        return response({"error": "invalid_betting_day"}, 400)
    try:
        requested = datetime.strptime(day, "%Y-%m-%d").date()
        local = datetime.now(ZoneInfo("Europe/Bratislava"))
        current = local.date() if local.hour >= 6 else local.date() - timedelta(days=1)
        if not current - timedelta(days=14) <= requested <= current:
            return response({"error": "outside_settlement_window"}, 400)
        from tbt.services.telegram_site_parity import site_day_projection
        # Exactly the feed's source, persisted CAS Results and runtime status
        # overlay. Never query tennis providers or run a Results writer.
        deployed = _visible_issued_feed(_read_feed_with_confirmed_aces_ou())
        archived = load_settled_results_archive()
        source = merge_settled_results(deployed, archived)
        snapshot = load_match_status_snapshot() or {}
        status = verified_terminal_statuses(snapshot.get("statuses"))
        source["results"] = runtime_settled_results(source, status)
        exclusions = load_result_exclusions()
        projected = site_day_projection(source, day, exclusions)
        # Aggregate diagnostics distinguish day reassignment from a lost row.
        from collections import Counter
        from tbt.services.results_archive import (
            _identity, _time, _verified_original_winner_day,
        )
        from tbt.services.feed import _betting_day_key
        by_identity = {_identity(row, pub): row for row in source.get("results") or []
                       for pub in row.get("market_publications") or [] if isinstance(pub, dict)}
        gaps = Counter()
        for row in archived:
            if _row_betting_day(row) != day:
                continue
            for pub in row.get("market_publications") or []:
                if pub.get("section") not in {"top_daily", "value", "ace"}:
                    continue
                merged = by_identity.get(_identity(row, pub))
                if merged is None:
                    gaps["archive_contract_not_merged"] += 1
                elif _row_betting_day(merged) != day:
                    gaps["archive_contract_shifted_betting_day"] += 1
                    # Classify only aggregate fail-closed gates; private original
                    # event/player IDs and quotes never leave the worker.
                    market = str(pub.get("market") or "match_winner").lower()
                    if market != "match_winner":
                        gaps["shifted_other_market"] += 1
                        continue
                    key = _identity(row, pub)
                    published = [p for p in merged.get("market_publications") or []
                                 if isinstance(p, dict) and _identity(merged, p) == key]
                    incumbent = published[0] if len(published) == 1 else None
                    if incumbent is None:
                        reason = "no_exact_publication"
                    elif len(merged.get("market_publications") or []) != 1:
                        reason = "multiple_publications"
                    elif _time(merged.get("scheduled_at") or merged.get("date")) != _time(
                            row.get("scheduled_at") or row.get("date")):
                        reason = "schedule_disagrees"
                    elif any(
                        str((merged.get(side) or {}).get("id") or "") !=
                        str((row.get(side) or {}).get("id") or "")
                        for side in ("player1", "player2")
                    ):
                        reason = "participants_disagree"
                    elif any(
                        incumbent.get(field) not in (None, "")
                        and pub.get(field) not in (None, "")
                        and str(incumbent.get(field)) != str(pub.get(field))
                        for field in ("publication_key", "selection_id", "issued_at", "odds")
                    ):
                        reason = "issued_contract_disagrees"
                    elif _time(row.get("scheduled_at") or row.get("date")) is None or (
                        _row_betting_day(row) != _betting_day_key(
                            _time(row.get("scheduled_at") or row.get("date")))
                    ):
                        reason = "archive_day_disagrees"
                    elif _verified_original_winner_day(merged, row, incumbent, pub) is not None:
                        reason = "eligible_but_not_applied"
                    else:
                        reason = "other_strict_guard"
                    gaps["shifted_winner_" + reason] += 1
        projected["archive_merge_diagnostics"] = dict(gaps)
        return response(projected)
    except AdminStorageUnavailable:
        return response({"error": "parity_source_unavailable"}, 503)
    except (ValueError, TypeError):
        logging.exception("Website result parity data invalid")
        return response({"error": "parity_source_invalid"}, 503)


@app.route(route="v1/internal/telegram/reconcile-daily-aces", methods=["POST"])
def internal_telegram_reconcile_daily_aces(req):
    """Existing verified Results CAS append for exact SENT Telegram player O/U.

    No added provider requests, CDB writers, price changes or Telegram sends.
    Requires a private worker token, dry-run digest and native archive readback.
    """
    if not str(os.getenv("BLINQ_LIVE_WORKER_TOKEN") or "").strip():
        return response({"error": "worker_not_configured"}, 503)
    if not _live_worker_token_ok(req):
        return response({"error": "forbidden"}, 403)
    mode = str((getattr(req, "params", {}) or {}).get("mode") or "dry-run")
    if mode not in {"dry-run", "commit"}:
        return response({"error": "invalid_reconciliation_mode"}, 400)
    try:
        payload = req.get_json()
        if (not isinstance(payload, dict) or payload.get("schema") != 1
                or len(json.dumps(payload, ensure_ascii=False)) > 100_000):
            return response({"error": "invalid_reconciliation_receipt"}, 400)
        from tbt.services.telegram_daily_aces_reconcile import reconcile
        result = reconcile(
            str(payload.get("day") or ""),
            payload.get("receipt"),
            _read_feed_with_confirmed_aces_ou(),
            load_match_status_snapshot() or {},
            dry_run=(mode != "commit"),
            expected_digest=payload.get("expected_digest"))
        return response({"ok": True, **result})
    except AdminStorageUnavailable:
        logging.exception("Daily Telegram native Results archive unavailable")
        return response({"error": "reconciliation_archive_unavailable"}, 503)
    except (ValueError, TypeError) as exc:
        logging.warning("Daily Telegram exact Aces reconciliation rejected: %s",
                        type(exc).__name__)
        return response({"error": "original_aces_evidence_mismatch"}, 409)
    except RuntimeError as exc:
        logging.warning("Daily Telegram Results readback rejected: %s", type(exc).__name__)
        return response({"error": "results_archive_integrity_failure"}, 503)
    except Exception:
        logging.exception("Daily Telegram Aces reconciliation failed")
        return response({"error": "daily_aces_reconciliation_failed"}, 503)


@app.route(route="v1/internal/live-radar-status", methods=["GET"])
def internal_live_radar_status(req):
    """Read back durable heartbeat and global quota without paid provider calls.

    Only the existing worker token grants access; do not expose LIVE alerts,
    user data, or any privileged Admin settings on this diagnostics endpoint.
    """
    if not _live_worker_token_ok(req):
        return response({"error": "forbidden"}, 403)
    try:
        snapshot = load_live_worker_status()
        budget = shared_api_budget_status()
        if not isinstance(snapshot, dict):
            return response({"ok": False, "error": "live_heartbeat_missing"}, 503)
        last_success = str(snapshot.get("last_success_at") or (
            snapshot.get("scanned_at") if not snapshot.get("last_error") else ""
        )).strip()
        try:
            moment = datetime.fromisoformat(last_success.replace("Z", "+00:00"))
            if moment.tzinfo is None:
                raise ValueError("Heartbeat timestamp must be timezone-aware")
            age = (datetime.now(timezone.utc) - moment.astimezone(timezone.utc)).total_seconds()
            fresh = 0 <= age <= 600
        except (TypeError, ValueError):
            fresh = False
        heartbeat = {
            "scanned_at": snapshot.get("scanned_at"),
            "updated_at": snapshot.get("updated_at"),
            "last_success_at": last_success or None,
            "last_error": snapshot.get("last_error"),
            "budget_paused": bool(snapshot.get("budget_paused")),
            "fresh": fresh,
        }
        # Fail closed on durable budget schema mismatch instead of guessing.
        valid_budget = (
            isinstance(budget, dict)
            and budget.get("schema") == 2
            and budget.get("window") == PROVIDER_BUDGET_WINDOW
            and budget.get("provider_plan_limit") == PROVIDER_PLAN_LIMIT
            and budget.get("reserved_provider_headroom") == PROVIDER_RESERVE
            and budget.get("global_limit") == GLOBAL_CEILING
            and isinstance(budget.get("global_spent"), int)
            and 0 <= budget["global_spent"] <= GLOBAL_CEILING
            and budget.get("global_remaining") == GLOBAL_CEILING - budget["global_spent"]
            and isinstance(budget.get("spent"), dict)
            and isinstance(budget.get("purpose_limits"), dict)
            and budget["purpose_limits"].get("live") == 3000
            and isinstance(budget["spent"].get("live"), int)
            and 0 <= budget["spent"]["live"] <= 3000
        )
        if not valid_budget:
            return response({"ok": False, "error": "api_budget_invalid"}, 503)
        status = 200 if fresh and not snapshot.get("last_error") else 503
        return response({
            "ok": status == 200,
            "heartbeat": heartbeat,
            "budget": {
                "provider_plan_limit": budget["provider_plan_limit"],
                "reserved_provider_headroom": budget["reserved_provider_headroom"],
                "global_limit": budget["global_limit"],
                "global_spent": budget["global_spent"],
                "live_limit": budget["purpose_limits"]["live"],
                "live_spent": budget["spent"]["live"],
                "next_reset_utc": budget.get("next_reset_utc"),
                "next_reset_bratislava": budget.get("next_reset_bratislava"),
                "next_reset_bratislava_time": budget.get("next_reset_bratislava_time"),
                "next_reset_bratislava_zone": budget.get("next_reset_bratislava_zone"),
            },
        }, status)
    except (AdminStorageUnavailable, SharedBudgetUnavailable):
        return response({"ok": False, "error": "live_status_storage_unavailable"}, 503)
    except Exception:
        logging.exception("LIVE status readback failed")
        return response({"ok": False, "error": "live_status_unavailable"}, 503)


@app.route(route="v1/internal/live-radar-worker", methods=["POST"])
def internal_live_radar_worker(req):
    """Secret-protected autonomous scheduler hook; never exposed to browser auth."""
    if not str(os.getenv("BLINQ_LIVE_WORKER_TOKEN") or "").strip():
        return response({"error":"live_worker_not_configured"},503)
    if not _live_worker_token_ok(req):
        return response({"error":"forbidden"},403)
    try:
        result=_run_live_radar(force=True,publish=True)
        public=_public_live_radar_payload(result)
        if public.get("budget_paused"):
            previous=load_live_worker_status() or {}
            public["last_error"]="api_budget_exhausted"
            public["last_success_at"]=(
                previous.get("last_success_at")
                or (previous.get("scanned_at") if not previous.get("last_error") else None)
            )
        # A successful provider HTTP request is NOT an operational success
        # when the durable LIVE signal/heartbeat write failed. Preserve the
        # last-good scan clock, report a non-2xx status, and let Actions fail.
        failure = ("live_alert_storage_unavailable" if public.get("alert_storage_unavailable")
                   else "live_alert_publish_failed" if public.get("alert_publish_error")
                   else "")
        if failure:
            public["ok"]=False
            previous=load_live_worker_status() or {}
            public["last_error"]=failure
            public["last_success_at"]=(
                previous.get("last_success_at")
                or (previous.get("scanned_at") if not previous.get("last_error") else None)
            )
        try:
            save_live_worker_status(public)
        except AdminStorageUnavailable:
            logging.warning("LIVE worker heartbeat storage unavailable")
            return response({**public,"ok":False,"error":"live_heartbeat_storage_unavailable",
                             "autonomous":True,"heartbeat_persisted":False},503)
        if failure:
            return response({**public,"error":failure,
                             "autonomous":True,"heartbeat_persisted":True},503)
        return response({**public,"ok":not public.get("budget_paused"),"autonomous":True,
                         "heartbeat_persisted":True,
                         "status":"budget_paused" if public.get("budget_paused") else "ok"})
    except Exception as exc:
        logging.exception("Autonomous LIVE Radar worker failed")
        try:
            previous=load_live_worker_status() or {}
            last_success_at=previous.get("last_success_at") or (previous.get("scanned_at") if not previous.get("last_error") else None)
            save_live_worker_status({
                "scanned_at":datetime.now(timezone.utc).isoformat(),
                "last_success_at":last_success_at,
                "last_error":exc.__class__.__name__,
            })
        except Exception:
            pass
        return response({"error":"live_worker_failed","detail":exc.__class__.__name__},503)


@app.route(route="v1/internal/match-status-worker", methods=["POST"])
def internal_match_status_worker(req):
    """Reconcile prestart fixture times and settle verified finished predictions."""
    if not str(os.getenv("BLINQ_LIVE_WORKER_TOKEN") or "").strip():
        return response({"error": "live_worker_not_configured"}, 503)
    if not _live_worker_token_ok(req):
        return response({"error": "forbidden"}, 403)
    phase = "read_feed"
    try:
        feed_payload = _read_feed_with_confirmed_aces_ou()
        phase = "load_snapshot"
        previous = load_match_status_snapshot() or {}
        # Capture only pre-start market commitments with durable exact-serving
        # authority. Preserve yesterday's already confirmed receipts across
        # 06:00 without exposing them as today's member-facing offer.
        from tbt.services.feed import _betting_day_key
        today = _betting_day_key(datetime.now(timezone.utc))
        try:
            confirmed_authority = load_authority(today)
        except AdminStorageUnavailable:
            logging.warning("Issued authority unavailable for rollover capture")
            confirmed_authority = None
        phase = "capture_issued_rollover"
        issued_rollover = confirmed_rollover_rows(
            feed_payload, confirmed_authority, previous,
        )
        tracking_feed = feed_with_issued_rollover(feed_payload, issued_rollover)
        phase = "initialize_provider"
        client = RapidTennisClient(
            settings, request_budget=lambda *args, **kwargs: reserve_shared_api_budget("match")
        )
        # An earlier run hit the HTTP gateway after ~45s. This worker uses
        # short batches and a bounded latency/request budget; all other users
        # of RapidTennisClient retain their existing retry policy.
        # Match Status is isolated behind the shared daily quota guard. Give
        # it the full bounded per-run allowance so a finished fixture can query
        # both participants when the compact /near route misses on the first one.
        # Worst case remains 24 provider calls/run; the shared budget can still
        # pause the worker before the daily account quota is exhausted.
        client.request_limit = 24
        client.retry_attempts = 1
        client.client.timeout = 4.0
        worker_started = time.monotonic()
        from tbt.services import point_model_shadow
        point_events = {} if point_model_shadow.enabled() else None
        bracket_events = ObservedBracketEvents(lambda: datetime.now(timezone.utc))
        bracket_snapshot = None
        bracket_report = {"status": "pending", "readback_verified": False}
        bracket_prepared = False
        bracket_inference_attempts = 0
        bracket_new_prediction_keys = set()
        try:
            phase = "scan_match_statuses"
            snapshot = scan_match_statuses(
                tracking_feed,
                client,
                previous,
                issued_rollover_rows=issued_rollover,
                max_checks=max(
                    1,
                    min(20, int(os.getenv("BLINQ_MATCH_STATUS_MAX_CHECKS", "20"))),
                ),
                # Allow both sides of the current unresolved cohort to
                # be checked in one run. 20 near calls + one live call stays
                # below the hard client cap of 24.
                max_near_checks=20,
                max_wall_seconds=22.0,
                bracket_events=bracket_events,
                **({"point_events": point_events} if point_events is not None else {}),
            )
            # Only issued Aces/DF offers qualify for post-match statistics.
            # Reuse the same client/quota; never start an unbounded enrichment.
            from tbt.providers.statistics import parse_statistics
            phase = "enrich_post_match_stats"
            stat_rows = published_ace_statistic_targets(tracking_feed)
            checked_stats = 0
            unavailable_stats = 0
            quota_paused = False
            before_stat_requests = client.request_count
            for event, target in stat_rows.items():
                row = target["row"]
                # Leave time for provider timeout and Azure snapshot readback.
                if checked_stats >= 2 or time.monotonic() - worker_started + 5.0 >= 22.0:
                    break
                if client.request_count >= client.request_limit - 1:
                    break
                entry = (snapshot.get("statuses") or {}).get(event)
                if not isinstance(entry, dict) or entry.get("status") not in {"win", "loss", "retired"}:
                    continue
                p1 = str((row.get("player1") or {}).get("id") or "")
                p2 = str((row.get("player2") or {}).get("id") or "")
                home = str(entry.get("provider_home_id") or "")
                away = str(entry.get("provider_away_id") or "")
                if not p1 or not p2 or p1 == p2 or {p1, p2} != {home, away}:
                    continue
                evidence = entry.get("projection_stats")
                evidence = evidence if isinstance(evidence, dict) else {}
                markets = target["markets"]
                fields = set()
                for market in markets & {"aces", "double_faults"}:
                    fields.update({f"p1_{market}", f"p2_{market}"})
                if fields and all(field in evidence for field in fields):
                    continue
                last = entry.get("projection_stats_checked_at")
                try:
                    last_time = datetime.fromisoformat(str(last).replace("Z", "+00:00"))
                    if last_time.tzinfo is None:
                        last_time = last_time.replace(tzinfo=timezone.utc)
                except (TypeError, ValueError):
                    last_time = None
                if last_time and (datetime.now(timezone.utc) - last_time).total_seconds() < 3600:
                    continue
                try:
                    payload = client.event_statistics(event)
                    parsed = parse_statistics(payload, home_is_player1=home == p1)
                except (SharedBudgetExhausted, SharedBudgetUnavailable):
                    quota_paused = True
                    break
                except Exception as exc:
                    # Missing provider coverage remains pending. Retry after
                    # an hour, never turn absent stats into zero counts.
                    logging.warning("Post-match statistics unavailable: %s", type(exc).__name__)
                    parsed = {}
                    unavailable_stats += 1
                entry["projection_stats_p1_id"] = p1
                entry["projection_stats_p2_id"] = p2
                entry["projection_stats"] = {
                    **evidence,
                    **{k: v for k, v in parsed.items()
                       if k in {"p1_aces", "p2_aces", "p1_double_faults", "p2_double_faults"}}
                }
                entry["projection_stats_checked_at"] = datetime.now(timezone.utc).isoformat()
                checked_stats += 1
            snapshot["provider_requests"] = int(snapshot.get("provider_requests") or 0) + max(
                0, client.request_count - before_stat_requests
            )
            snapshot["projection_statistics_checked"] = checked_stats
            snapshot["projection_statistics_unavailable"] = unavailable_stats
            snapshot["projection_statistics_budget_paused"] = quota_paused

            try:
                bracket_now = datetime.now(timezone.utc)
                day = bracket_now.astimezone(BRATISLAVA).date()
                previous_brackets, bracket_revision = load_bracket_snapshot(with_revision=True)

                # Generic draw fixtures need their own bounded discovery path:
                # the issued-pick settlement cohort may already be all terminal.
                # Reuse any fresh responses collected above and keep the same
                # shared quota, per-run request cap and inference deadline.
                before_draw_requests = client.request_count
                discovery = discover_bracket_events(
                    feed_payload, previous_brackets, bracket_events, bracket_now, client,
                    lambda: (not quota_paused and not snapshot.get("budget_paused")
                             and client.request_count < client.request_limit
                             and time.monotonic() - worker_started < 11.0),
                    max_category_requests=2,
                )

                def fetch_draw(tournament, season):
                    try:
                        return client.tournament_cup_trees(tournament, season)
                    except (ProviderError, SharedBudgetExhausted, SharedBudgetUnavailable) as exc:
                        raise ValueError(type(exc).__name__) from exc

                remaining = (client.request_count < client.request_limit
                             and discovery.get("status") != "budget_paused")
                bracket_snapshot, bracket_report = build_bracket_feed(
                    feed_payload, {"events": list(bracket_events.values())},
                    previous_brackets, day, fetch_draw,
                    1 if remaining and not quota_paused and not snapshot.get("budget_paused")
                    and time.monotonic() - worker_started < 11.0 else 0,
                )
                bracket_report["discovery"] = discovery
            except Exception as error:
                bracket_report = {
                    "status": "error", "phase": "refresh", "error": type(error).__name__,
                    "readback_verified": False,
                }
                logging.exception("Tournament bracket refresh failed")
            else:
                snapshot["provider_requests"] += client.request_count - before_draw_requests
                # Prepare bounded local predictions while the provider phase is
                # still fresh. Azure status/archive latency must not consume the
                # existing inference allowance. Nothing is published here.
                # #2202: 4 pairs/run left 92 % of eligible fixtures deferred.
                # Time guards below still bound the worker.
                pair_cap = remaining_evaluations = 10
                prediction_diagnostics = {"can_compare_calls": 0, "budget_stop_reason": None,
                                          "inference_errors": {}}
                systemic_error = None
                bracket_report["prediction_diagnostics"] = prediction_diagnostics
                before_inference = None
                try:
                    settle_draws(bracket_snapshot, snapshot.get("statuses") or {}, bracket_events)
                    before_inference = time.monotonic()
                    directory = None

                    def can_compare():
                        prediction_diagnostics["can_compare_calls"] += 1
                        now = time.monotonic()
                        reason = ("index_unavailable" if systemic_error else
                                  "pair_limit" if remaining_evaluations <= 0 else
                                  "worker_deadline" if now - worker_started >= 17 else
                                  "preparation_deadline" if now - before_inference >= 5 else None)
                        if reason:
                            prediction_diagnostics["budget_stop_reason"] = reason
                        return reason is None

                    def predict_bracket_pair(pair, context):
                        nonlocal directory, remaining_evaluations, systemic_error
                        remaining_evaluations -= 1
                        try:
                            if directory is None:
                                directory = _load_comparator_players()
                            args = dict(player1=pair[0], player2=pair[1], tour=context["tour"])
                            artifact = load_pair_artifact(COMPARATOR_INDEX, directory, **args)
                            compared = compare_from_artifact(
                                artifact, **args, surface=context["surface"], best_of=context["best_of"],
                                **({"indoor": True} if context.get("indoor") is True else {}),
                            )
                        except Exception as error:
                            # Record why, so a stale index is visible in the run report.
                            label = type(error).__name__
                            if isinstance(error, ComparatorIndexError):
                                label += ":" + str(error)[:60]
                            errors = prediction_diagnostics["inference_errors"]
                            errors[label] = errors.get(label, 0) + 1
                            logging.warning("Bracket pair inference unavailable: %s", label)
                            # Index/directory problems hit every pair: stop burning slots.
                            if any(token in str(error).lower() for token in (
                                    "mismatch", "index_metadata", "schema", "unable to open", "no such table")):
                                systemic_error = label
                            return None
                        return {
                            "predicted_winner_id": compared["winner"]["player_id"],
                            "probability": compared["confidence"]["model_probability"],
                            "quality": compared["quality"], "model_version": compared["model_version"],
                            "generated_at": compared.get("generated_at"),
                            "artifact": {
                                key: (compared.get("artifact") or {}).get(key)
                                for key in ("generated_at", "cutoff_utc")
                            },
                            "source": "comparator", "odds": None,
                        }

                    bracket_price_calls = 0

                    def fetch_bracket_prices(eid, event):
                        nonlocal bracket_price_calls, quota_paused
                        if (quota_paused or snapshot.get("budget_paused") or discovery.get("budget_skipped")
                                or bracket_price_calls >= 1 or client.request_count >= client.request_limit
                                or time.monotonic() - worker_started >= 11):
                            return None
                        from tbt.services.market_selection import extract_match_winner_odds
                        bracket_price_calls += 1
                        home, away = event["homeTeam"], event["awayTeam"]
                        before_price = client.request_count
                        try:
                            payload = client.event_odds(eid)
                            market = extract_match_winner_odds(payload, home.get("name", ""), away.get("name", ""))
                        except (SharedBudgetExhausted, SharedBudgetUnavailable):
                            quota_paused = True
                            return None
                        except Exception as exc:
                            logging.warning("Bracket price unavailable: %s", type(exc).__name__)
                            return None
                        finally:
                            snapshot["provider_requests"] += client.request_count - before_price
                        if market:
                            market["captured_at"] = datetime.now(timezone.utc).isoformat()
                            return {"player1": home, "player2": away, "match_winner_market": market}

                    bracket_new_prediction_keys = update_bracket_predictions(
                        bracket_snapshot, feed_payload, bracket_events, snapshot.get("statuses") or {},
                        predict_bracket_pair, lambda: datetime.now(timezone.utc), can_compare,
                        diagnostics=prediction_diagnostics, fetch_prices=fetch_bracket_prices,
                    )
                    prediction_diagnostics["price_requests_attempted"] = bracket_price_calls
                    bracket_prepared = True
                except Exception as error:
                    bracket_report = {
                        **bracket_report, "status": "error", "phase": "prepare",
                        "error": type(error).__name__, "readback_verified": False,
                    }
                    logging.exception("Tournament bracket prediction preparation failed")
                finally:
                    bracket_inference_attempts = pair_cap - remaining_evaluations
                    if before_inference is not None:
                        prediction_diagnostics["preparation_elapsed_ms"] = round(
                            max(0.0, time.monotonic() - before_inference) * 1000
                        )
        finally:
            try:
                client.close()
            except Exception:
                pass
        # Attach only persisted provider evidence collected by LIVE Radar.
        # This remains display metadata; settlement P/L still uses the immutable
        # publication odds from the issued pick.
        phase = "attach_live_odds"
        settled_by_id={
            str(item.get("event_id") or "").strip():item
            for item in snapshot.get("settled_events") or []
            if isinstance(item,dict) and item.get("event_id")
        }
        # Include previously settled current-day events: their LIVE peak may
        # have been observed before this rollout, and no billable tennis API
        # calls are needed to read the existing Azure peak evidence.
        for eid,status_row in (snapshot.get("statuses") or {}).items():
            if not isinstance(status_row,dict):
                continue
            try:
                peak=load_live_odds_peak(str(eid))
            except AdminStorageUnavailable:
                logging.warning("LIVE odds peak lookup unavailable")
                snapshot["live_odds_peak_storage_unavailable"]=True
                break
            if not peak:
                continue
            for key in ("max_live_odds","max_live_odds_at","live_odds_observations","live_odds_scope"):
                source_key={"live_odds_observations":"observations","live_odds_scope":"scope"}.get(key,key)
                value=peak.get(source_key)
                if value not in (None,""):
                    status_row[key]=value
            settled=settled_by_id.get(str(eid))
            if isinstance(settled,dict):
                for key in ("max_live_odds","max_live_odds_at"):
                    value=peak.get(key)
                    if value not in (None,""):
                        settled[key]=value
        snapshot["rollover_issued_rows"] = issued_rollover
        phase = "persist_match_status"
        saved = save_match_status_snapshot(snapshot)
        # Independent durable Azure read-back: a successful upsert alone is not
        # evidence that the provider-verified schedule overlay can be served.
        persisted = load_match_status_snapshot()
        if (
            not isinstance(persisted, dict)
            or persisted.get("schedule_updates") != saved.get("schedule_updates")
            or persisted.get("rollover_issued_rows") != saved.get("rollover_issued_rows")
        ):
            raise AdminStorageUnavailable("Verified schedule read-back mismatch")
        saved["schedule_readback_verified"] = True
        from tbt.services.actual_start_archive import worker_archive_fields
        actual_start_archive_fields = worker_archive_fields(
            previous, saved, persisted, datetime.now(timezone.utc),
            enabled=req.headers.get("X-Blinq-Actual-Start-Archive") == "true",
        )
        # Persist verified settled public offers before the 06:00 feed rollover.
        # Zero API calls: use only the provider-verified status snapshot and the
        # already deployed immutable offer. Readback is required to pass cron.
        phase = "archive_settled_results"
        saved["results_archive"] = save_settled_results_archive(
            settled_archive_candidates(tracking_feed, saved.get("statuses") or {})
        )
        if point_events is not None and (bracket_events or point_events):
            try:
                from tbt.services.point_shadow_results import settle
                settle({**bracket_events, **point_events})
            except Exception as exc:
                logging.warning("Point shadow settlement failed (%s)", type(exc).__name__)
        # Trusted worker response only: verify persisted Results category coverage,
        # without names, match IDs, selections, writes or provider API calls.
        archived_results = load_settled_results_archive()
        saved["results_archive"]["category_readback"] = read_only_archive_category_counts(archived_results)
        saved["brackets"] = {**bracket_report, "inference_attempts": bracket_inference_attempts}
        saved["brackets_readback_verified"] = False
        if bracket_prepared:
            try:
                settle_draws(bracket_snapshot, persisted.get("statuses") or {}, bracket_events)
                # Reconcile only existing records with independently reloaded
                # statuses. No second inference or late creation from the feed.
                update_bracket_predictions(
                    bracket_snapshot, {"results": archived_results}, bracket_events, persisted.get("statuses") or {},
                    lambda *_: None, lambda: datetime.now(timezone.utc), lambda: False,
                )
                publication = save_bracket_snapshot(
                    bracket_snapshot, revision=bracket_revision,
                    new_prediction_keys=bracket_new_prediction_keys,
                    clock=lambda: datetime.now(timezone.utc),
                )
                if (not isinstance(publication, dict) or publication.get("persisted") is not True
                        or publication.get("readback_verified") is not True):
                    raise ValueError("Bracket publication has no verified readback")
                saved["brackets"] = {
                    **bracket_report, **publication, "status": "verified",
                    "inference_attempts": bracket_inference_attempts,
                }
                saved["brackets_readback_verified"] = True
            except Exception as error:
                saved["brackets"] = {
                    **bracket_report, "status": "error", "phase": "publish",
                    "error": type(error).__name__, "readback_verified": False,
                    "inference_attempts": bracket_inference_attempts,
                }
                logging.exception("Tournament bracket snapshot publication failed")
        live_results = {"saved": 0, "comeback": 0, "set2": 0}
        try:
            live_results = settle_radar_results(snapshot.get("settled_events") or [])
        except AdminStorageUnavailable:
            logging.warning("LIVE Radar result storage unavailable during match settlement")
        except Exception:
            logging.exception("LIVE Radar result settlement failed")
        response_saved = {k: v for k, v in saved.items() if k != "actual_start_receipts"}
        if saved.get("budget_paused"):
            logging.info(
                "Hourly match status safely paused by shared API budget: due=%s checked=%s",
                saved.get("due"),
                saved.get("checked"),
            )
            return response({
                **response_saved, **actual_start_archive_fields,
                "autonomous": True,
                "status": "shared_budget_exhausted_safe_skip",
                "live_results": live_results,
            })
        if saved.get("degraded"):
            logging.warning(
                "Hourly match status provider failed: checked=%s requests=%s codes=%s",
                saved.get("checked"),
                saved.get("provider_requests"),
                saved.get("provider_errors"),
            )
            return response({
                "error": "match_status_provider_unavailable",
                "autonomous": True,
                "due": saved.get("due"),
                "checked": saved.get("checked"),
                "provider_requests": saved.get("provider_requests"),
                "provider_errors": saved.get("provider_errors"),
                "newly_resolved": saved.get("newly_resolved"),
                "brackets": saved["brackets"],
                **actual_start_archive_fields,
            }, 503)
        return response({**response_saved, **actual_start_archive_fields, "autonomous": True, "live_results": live_results})
    except AdminStorageUnavailable:
        return response({"error": "match_status_storage_unavailable"}, 503)
    except Exception as exc:
        logging.exception("Hourly match status worker failed in phase=%s", phase)
        record_system_event(
            "warning",
            "match-status",
            "Hourly match status worker failed",
            details={"error": exc.__class__.__name__, "phase": phase},
        )
        return response(
            {"error": "match_status_worker_failed", "detail": exc.__class__.__name__, "phase": phase},
            503,
        )


@app.route(route="v1/internal/account-inactivity-worker", methods=["POST"])
def internal_account_inactivity_worker(req):
    """Secret-protected daily account inactivity review hook."""
    if not str(getattr(settings, "blinq_account_worker_token", "") or "").strip():
        return response({"error":"account_worker_not_configured"},503)
    if not _account_worker_token_ok(req):
        return response({"error":"forbidden"},403)
    try:
        try:
            runtime=load_runtime_ui_config() or {}
        except AdminStorageUnavailable:
            # Without runtime storage we can still report using safe defaults, but
            # never auto-expire because the published admin policy is unavailable.
            runtime={"account_inactivity":{"enabled":True,"notify_admin":True,"notify_user":False,"auto_expire_rookie":False}}
        result=run_inactivity_review(settings,runtime)
        try:
            result["activity_pruned"] = prune_account_activity()
        except AdminStorageUnavailable:
            logging.exception("Account activity retention cleanup unavailable")
            result["activity_pruned"] = {"error": "storage_unavailable"}
        try:
            result["telemetry_pruned"] = prune_account_telemetry()
        except AdminStorageUnavailable:
            logging.exception("Account telemetry retention cleanup unavailable")
            result["telemetry_pruned"] = {"error": "storage_unavailable"}
        if pwa_usage.enabled():
            try:
                result["pwa_stats_pruned"] = pwa_usage.prune()
            except AdminStorageUnavailable:
                logging.warning("App telemetry retention unavailable")
                result["pwa_stats_pruned"] = {"error": "storage_unavailable"}
        persisted=True
        try:
            save_account_worker_status(result)
        except AdminStorageUnavailable:
            persisted=False
            logging.warning("Account inactivity worker heartbeat storage unavailable")
        return response({**result,"heartbeat_persisted":persisted})
    except Exception as exc:
        logging.exception("Account inactivity worker failed")
        try:
            save_account_worker_status({"scanned_at":datetime.now(timezone.utc).isoformat(),"enabled":True,"last_error":exc.__class__.__name__})
        except Exception:
            pass
        return response({"error":"account_worker_failed","detail":exc.__class__.__name__},503)


@app.route(route="v1/admin/live-radar", methods=["GET","POST"])
def admin_live_radar(req):
    admin,error=_admin_user(req)
    if error:return error
    try:
        force=str(req.params.get("force") or "").lower() in {"1","true","yes"} or req.method=="POST"
        return response(_run_live_radar(force=force,publish=req.method=="POST"))
    except AdminStorageUnavailable:return response({"error":"live_radar_storage_unavailable"},503)
    except Exception as exc:
        logging.exception("Admin LIVE Radar scan failed");return response({"error":"live_radar_unavailable","detail":exc.__class__.__name__},503)


@app.route(route="v1/admin/results-test-exclusions", methods=["GET", "POST"])
def admin_result_test_exclusions(req):
    admin, denied = _admin_user(req)
    if denied:
        return denied
    sport = str((req.params or {}).get("sport") or "")
    if sport not in ("", "tt", "hb"):
        return response({"error": "invalid_result_exclusion_request"}, 400)
    try:
        if sport:
            from tbt.services import handball_board as hb, sport_exclusions, tt_board as tt
            try:
                board = hb.snapshot() if sport == "hb" else tt.snapshot(results=True)
            except Exception as exc:
                raise AdminStorageUnavailable("Unable to read the board") from exc
            available, excluded = sport_exclusions.candidates(board, sport), sport_exclusions.load(sport)
        else:
            source = visible_feed(read_feed(FEED))
            source = merge_settled_results(source, load_settled_results_archive())
            try:
                statuses = load_match_status_snapshot() or {}
                source["results"] = runtime_settled_results(
                    source, verified_terminal_statuses(statuses.get("statuses"))
                )
            except AdminStorageUnavailable:
                # Durable settled archive remains the minimum authoritative source.
                pass
            available = result_candidates(source)
            excluded = load_result_exclusions()
        if req.method == "GET":
            return response({
                "items": [{**row, "excluded": row["id"] in excluded} for row in available],
                "excluded_total": len(excluded),
                "total": len(available),
            })
        try:
            payload = req.get_json()
        except ValueError:
            return response({"error": "invalid_json"}, 400)
        if not isinstance(payload, dict):
            return response({"error": "invalid_json"}, 400)
        ids = payload.get("ids")
        excluded_action = payload.get("excluded")
        if not isinstance(ids, list) or not isinstance(excluded_action, bool):
            return response({"error": "invalid_result_exclusion_request"}, 400)
        permitted = {row["id"] for row in available}
        if any(not isinstance(k, str) or k not in permitted for k in ids):
            return response({"error": "unknown_or_stale_result_id"}, 409)
        actor = str(admin.get("id") or "")
        if sport:
            return response(sport_exclusions.save(sport, ids, excluded_action, actor))
        return response(set_result_exclusions(ids, excluded_action, actor))
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AdminStorageUnavailable:
        logging.exception("Admin result exclusion storage unavailable")
        return response({"error": "result_exclusion_storage_unavailable"}, 503)


@app.route(route="v1/admin/pick-diagnostics", methods=["GET"])
def admin_pick_diagnostics(req):
    """Read-only diagnostics, bound to the same confirmed rows as the member feed."""
    from tbt.services.pick_diagnostics import confirmed_pick_diagnostics

    try:
        _, denied = _admin_user(req)
        if denied:
            return denied
        source = read_serving_source_cached(FEED)
        return response(confirmed_pick_diagnostics(_visible_issued_feed(source)))
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except (OSError, ValueError, TypeError):
        logging.exception("Confirmed pick diagnostics unavailable")
        return response({"error": "pick_diagnostics_unavailable"}, 503)


@app.route(route="v1/admin/offer-flags", methods=["GET", "POST"])
def admin_offer_flags(req):
    """Admin 'Ponuka': switches that shape the published offer."""
    from tbt.services.offer_flags import describe, set_offer_flags
    admin, denied = _admin_user(req)
    if denied:
        return denied
    try:
        if req.method == "GET":
            return response(describe())
        try:
            payload = req.get_json()
        except ValueError:
            return response({"error": "invalid_json"}, 400)
        updates = payload.get("updates") if isinstance(payload, dict) else None
        set_offer_flags(updates, str(admin.get("id") or ""))
        return response(describe())
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AdminStorageUnavailable:
        logging.exception("Offer flag storage unavailable")
        return response({"error": "offer_flags_storage_unavailable"}, 503)


@app.route(route="v1/internal/offer-flags", methods=["GET"])
def internal_offer_flags(req):
    """Pipeline reads admin-saved switches; unsaved keys keep GitHub Variables."""
    from tbt.services.offer_flags import as_env, load_offer_flags
    if not _live_worker_token_ok(req):
        return response({"error": "forbidden"}, 403)
    try:
        return response({"ok": True, "env": as_env(load_offer_flags())})
    except AdminStorageUnavailable:
        return response({"ok": False, "error": "offer_flags_storage_unavailable"}, 503)


@app.route(route="v1/internal/offer-shadow", methods=["POST"])
def internal_offer_shadow(req):
    """Monthly aggregates and private tier settlement observations."""
    from tbt.services.offer_shadow import save_month
    if not _live_worker_token_ok(req):
        return response({"error": "forbidden"}, 403)
    if len(req.get_body()) > 2_000_000:
        return response({"error": "payload_too_large"}, 413)
    try:
        body = req.get_json()
        save_month(str(body.get("month")), body.get("report"))
        return response({"ok": True})
    except (ValueError, AttributeError):
        return response({"error": "invalid_offer_shadow"}, 400)
    except AdminStorageUnavailable:
        return response({"error": "offer_shadow_storage_unavailable"}, 503)


@app.route(route="v1/admin/point-model-shadow", methods=["GET"])
def admin_point_model_shadow(req):
    from tbt.services.point_model_shadow import enabled, shadow_card

    try:
        _, denied = _admin_user(req)
        if denied:
            return denied
        if not enabled():
            return response({"error": "not_found"}, 404)
        match_id = str(req.params.get("match_id") or "").strip()
        if not match_id or len(match_id) > 128:
            return response({"error": "invalid_match_id"}, 400)
        card = shadow_card(match_id)
        if card is None:
            return response({"error": "not_found"}, 404)
        return response({"analysis_v2": card})
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except (OSError, ValueError):
        return response({"error": "point_model_shadow_unavailable"}, 503)


@app.route(route="v1/admin/offer-shadow", methods=["GET"])
def admin_offer_shadow(req):
    """Admin 'Shadow testing': results of virtual picks by category."""
    from tbt.services.offer_shadow import load_months, summarize
    try:
        _, denied = _admin_user(req)
        if denied:
            return denied
        from tbt.services.tier_results import rolling
        months = load_months()
        payload = {"ok": True, **summarize(months), "tiers": rolling(months)}
        from tbt.services import point_model_shadow
        if point_model_shadow.enabled():
            try:
                from tbt.services.point_shadow_results import rolling
                payload["point_model"] = rolling()
            except Exception as exc:
                logging.warning("Point shadow report unavailable (%s)", type(exc).__name__)
                payload["point_model"] = {"unavailable": True}
        return response(payload)
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "offer_shadow_storage_unavailable"}, 503)


@app.route(route="v1/admin/live-radar/results", methods=["GET"])
def admin_live_radar_results(req):
    admin, denied = _admin_user(req)
    if denied:
        return denied
    try:
        return response({"items": list_live_radar_results(limit=200)})
    except AdminStorageUnavailable:
        return response({"error": "live_results_storage_unavailable"}, 503)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)


@app.route(route="v1/admin/live-radar/results/{result_id}", methods=["DELETE"])
def admin_live_radar_result_item(req):
    admin, denied = _admin_user(req)
    if denied:
        return denied
    result_id = str((req.route_params or {}).get("result_id") or "")
    try:
        result = delete_live_radar_result(
            result_id, actor_id=str(admin.get("id") or "")
        )
        if result.get("deleted"):
            record_system_event("info", "live-radar", "Admin removed LIVE result",
                                details={"id": result_id, "kind": result.get("kind"),
                                         "actor": str(admin.get("id") or "")})
        return response(result)
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AdminStorageUnavailable:
        return response({"error": "live_results_storage_unavailable"}, 503)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)


@app.route(route="v1/internal/match-reminders-worker", methods=["POST"])
def internal_match_reminders_worker(req):
    """Existing service identity only; no provider access and no fixture writes."""
    if not _live_worker_token_ok(req):
        return response({"error": "forbidden"}, 403)
    if not match_reminders.enabled():
        return response({"status": "disabled", "provider_requests": 0}, 503)
    now = datetime.now(timezone.utc)
    try:
        snapshot = load_match_status_snapshot()
        ui, _, ui_storage_ready = load_effective_ui_config()
        public = visible_feed(read_serving_source_cached(FEED), now=now)
        authority = load_authority(public["daily_offer_day"])
        healthy = bool(ui_storage_ready and authority and not public["stale"]
                       and match_reminders.status_fresh(snapshot, now))
        receipts = _reminder_table(match_reminders.REMINDER_TABLE)
        if not healthy:
            match_reminders.record_tick(receipts, now, False)
            return response({"status": "source_unavailable", "provider_requests": 0}, 503)

        from tbt.services.auth import firebase_get_user

        def authorize(uid, feed_source):
            try:
                user = firebase_get_user(settings, uid)
            except AuthUnavailable as exc:
                raise AdminStorageUnavailable("Reminder identity unavailable") from exc
            if not user or not user.get("email_verified") or user.get("firebase_disabled") or is_suspended(user):
                return None
            profile = _profile_for(user, required=True)
            ctx = public_account(user, cfg=settings, now=now, profile=profile)
            if not _push_allowed(ctx):
                return None
            allocations, _ = build_daily_access_state(
                ctx, feed_source, ui, existing_day=str(profile.get("daily_access_day") or ""),
                existing_allocations=profile.get("daily_access_allocations") or {},
            )
            ctx["_daily_allocations"], ctx["_access_day"] = allocations["sections"], allocations["day"]
            return filter_feed_for_access(feed_source, ctx, ui)[0]

        # Require a demonstrated cadence before sending, not just an API flag.
        warm = match_reminders.readiness(now=now)["ready"]
        if not warm:
            match_reminders.record_tick(receipts, now, True)
            return response({"status": "warming_scheduler", "provider_requests": 0})
        source = filter_unissued_offers(public, authority)
        report = match_reminders.dispatch(
            now=now, load_source=lambda: source, authorize=authorize, snapshot=snapshot,
            prefs=_reminder_table(PUSH_TABLE), receipts=receipts,
        )
        match_reminders.record_tick(receipts, now, report["status"] in {"ok", "capacity_limited"})
        return response(report, 200 if report["status"] == "ok" else 503)
    except Exception:
        logging.warning("Match reminder worker failed before safe completion", exc_info=False)
        return response({"status": "worker_unavailable", "provider_requests": 0}, 503)


@app.route(route="v1/internal/offer-push-worker", methods=["POST"])
def internal_offer_push_worker(req):
    if not _live_worker_token_ok(req):
        return response({"error": "forbidden"}, 403)
    if not offer_push.enabled() or not webpush_config()["enabled"]:
        return response({"status": "disabled", "attempts": 0})
    clock = lambda: datetime.now(timezone.utc)
    now = clock()
    try:
        feed = visible_feed(read_serving_source_cached(FEED), now=now)
        day = feed["daily_offer_day"]
        authority = load_authority(day)
        keys = (offer_push.visible_keys(feed, now=now).intersection(authority["keys"])
                if authority and authority.get("confirmed_only") is True
                and authority.get("betting_day") == day else set())
        if not keys:
            return response({"status": "not_confirmed_visible", "attempts": 0})
        ui, _, ui_storage_ready = load_effective_ui_config()
        if not ui_storage_ready:
            return response({"status": "access_unavailable", "attempts": 0}, 503)
        prefs = _reminder_table(PUSH_TABLE)

        def recheck(row, event_keys):
            from tbt.services.auth import firebase_get_user

            current = _get_subscription_row(prefs, offer_push.OFFER_PARTITION, row["RowKey"])
            # A different owner or changed subscription is not the selected
            # device consent (including revocation followed by re-subscribe).
            if not current or dict(current) != dict(row):
                return None
            try:
                user = firebase_get_user(settings, current["user_id"])
            except AuthUnavailable as exc:
                raise AdminStorageUnavailable("Offer push identity unavailable") from exc
            if (not user or not user.get("email_verified") or user.get("firebase_disabled")
                    or is_suspended(user)):
                return None
            at = clock()
            profile = _profile_for(user, required=True)
            access = public_account(user, cfg=settings, now=at, profile=profile)
            if not _push_allowed(access):
                return None
            allocations, _ = build_daily_access_state(
                access, feed, ui, existing_day=str(profile.get("daily_access_day") or ""),
                existing_allocations=profile.get("daily_access_allocations") or {},
            )
            access["_daily_allocations"], access["_access_day"] = allocations["sections"], allocations["day"]
            authorised, _ = filter_feed_for_access(feed, access, ui)
            if not offer_push.visible_keys(authorised, now=at).intersection(event_keys):
                return None
            return _clean_subscription(_subscription_from_row(current))

        return response(offer_push.drain(
            _reminder_table(offer_push.TABLE), now=now, serving_day=day, verified_visible_keys=keys,
            recipients=lambda: prefs.query_entities(query_filter="PartitionKey eq 'offer'"),
            recheck=recheck, send=offer_push.transport, clock=clock,
        ))
    except Exception:
        logging.warning("Daily offer push worker unavailable", exc_info=False)
        return response({"status": "worker_unavailable", "attempts": "unknown"}, 503)


@app.route(route="v1/push/preferences", methods=["POST"])
def push_preferences(req):
    try:
        user = _verified_user(req)
        if not user:
            return response({"error": "unauthorized"}, 401)
        if not user.get("email_verified") or is_suspended(user):
            return response({"error": "push_access_denied"}, 403)
        payload = req.get_json()
        if not isinstance(payload, dict) or not isinstance(payload.get("endpoint", ""), str):
            return response({"error": "invalid_request"}, 400)
        return response(subscription_preferences(user_id=str(user.get("id") or ""),
                                                 endpoint=payload.get("endpoint", "")))
    except ValueError:
        return response({"error": "invalid_request"}, 400)
    except (AdminStorageUnavailable, AuthUnavailable):
        return response({"error": "push_storage_unavailable"}, 503)


@app.route(route="v1/push/match-reminder-test", methods=["POST"])
def push_match_reminder_test(req):
    try:
        user = _verified_user(req)
        if not user:
            return response({"error": "unauthorized"}, 401)
        if (not user.get("email_verified") or is_suspended(user)
                or not _push_allowed(public_account(user, cfg=settings, profile=_profile_for(user)))):
            return response({"error": "push_access_denied"}, 403)
        if not match_reminders.readiness()["ready"]:
            return response({"error": "match_reminders_not_ready"}, 503)
        payload = req.get_json()
        if not isinstance(payload, dict) or not isinstance(payload.get("endpoint"), str):
            return response({"error": "invalid_request"}, 400)
        result = match_reminders.send_test(user_id=str(user.get("id") or ""), endpoint=payload["endpoint"])
        code = {"accepted_by_push_service": 200, "not_enabled": 409, "try_next_minute": 429,
                "subscription_expired": 410, "not_sent": 502}[result]
        return response({"status": result}, code)
    except ValueError:
        return response({"error": "invalid_request"}, 400)
    except Exception:
        return response({"error": "push_test_unavailable"}, 503)


@app.route(route="v1/push/config", methods=["GET"])
def push_config(req):
    try:
        user = _verified_user(req)
        if not user:
            return response({"error": "unauthorized"}, 401)
        if not bool(user.get("email_verified", False)):
            return response({"error": "email_not_verified"}, 403)
        if is_suspended(user):
            return response({"error": "account_suspended"}, 403)
        account = public_account(user, cfg=settings, profile=_profile_for(user))
        eligible = _push_allowed(account)
        cfg = webpush_config()
        return response({**cfg, "eligible": bool(eligible),
                         "offer_notifications_ready": bool(eligible and cfg["enabled"] and offer_push.enabled()),
                         "tt_notifications_ready": bool(eligible and cfg["enabled"]
                             and str(account.get("status")).lower() in ("active", "lifetime")),
                         "match_reminders": match_reminders.readiness() if eligible else {"ready": False}})
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)


@app.route(route="v1/push/subscription", methods=["POST", "DELETE"])
def push_subscription(req):
    try:
        user = _verified_user(req)
        if not user:
            return response({"error": "unauthorized"}, 401)
        if not bool(user.get("email_verified", False)):
            return response({"error": "email_not_verified"}, 403)
        if is_suspended(user):
            return response({"error": "account_suspended"}, 403)
        account = public_account(user, cfg=settings, profile=_profile_for(user))
        try:
            payload = req.get_json() or {}
        except ValueError:
            return response({"error": "invalid_json"}, 400)
        if not isinstance(payload, dict):
            return response({"error": "invalid_request"}, 400)
        if req.method == "DELETE":
            endpoint = str(payload.get("endpoint") or "")
            return response(delete_subscription(user_id=str(user.get("id") or ""),
                                                endpoint=endpoint, channel=payload.get("channel")))
        if not _push_allowed(account):
            return response({"error": "membership_required"}, 403)
        if payload.get("channel") == "match_reminders" and not match_reminders.readiness()["ready"]:
            return response({"error": "match_reminders_not_ready"}, 503)
        if payload.get("channel") == "offers" and not offer_push.enabled():
            return response({"error": "offer_push_not_ready"}, 503)
        cfg = webpush_config()
        if not cfg.get("enabled"):
            return response({"error": "webpush_not_configured"}, 503)
        plan = str(account.get("plan") or "").lower()
        push_status = str(account.get("status") or "").lower()
        push_expires_at = account.get("expires_at")
        if push_status == "trial":
            plan = "rookie"
            push_status = "active"
        if account.get("is_admin") or str(account.get("role") or "").lower() == "admin":
            plan = plan if plan in {"elite", "legend", "goat"} else "goat"
            # Admin push is operational access and must not depend on a paid-plan expiry.
            push_status = push_status if push_status in {"active", "lifetime"} else "lifetime"
            if push_status == "lifetime":
                push_expires_at = None
        return response(save_subscription(
            user_id=str(user.get("id") or ""),
            subscription=(payload or {}).get("subscription") or payload,
            plan=plan,
            status=push_status,
            expires_at=push_expires_at,
            channel=payload.get("channel", "insights"), lead_minutes=payload.get("lead_minutes"),
            locale=payload.get("locale"),
        ), 201)
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AdminStorageUnavailable:
        return response({"error": "push_storage_unavailable"}, 503)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)


@app.route(route="v1/project-groups", methods=["GET"])
def project_groups_feed(req):
    try:
        user = _verified_user(req)
        if not user:
            return response({"error": "unauthorized"}, 401)
        if not bool(user.get("email_verified", False)):
            return response({"error": "email_not_verified"}, 403)
        if is_suspended(user):
            return response({"error": "account_suspended"}, 403)
        account_data = public_account(user, cfg=settings, profile=_profile_for(user))
        if str(account_data.get("status") or "").lower() not in {"active", "lifetime"}:
            return response({"items": []})
        payload = list_project_groups(user_id=str(user.get("id") or ""), include_inactive=False)
        return response(payload)
    except AdminStorageUnavailable:
        return response({"items": [], "storage_unavailable": True}, 503)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)


@app.route(route="v1/project-groups/{group_id}/join", methods=["POST", "DELETE"])
def project_group_membership(req):
    try:
        user = _verified_user(req)
        if not user:
            return response({"error": "unauthorized"}, 401)
        if not bool(user.get("email_verified", False)):
            return response({"error": "email_not_verified"}, 403)
        if is_suspended(user):
            return response({"error": "account_suspended"}, 403)
        account_data = public_account(user, cfg=settings, profile=_profile_for(user))
        if str(account_data.get("status") or "").lower() not in {"active", "lifetime"}:
            return response({"error": "account_inactive"}, 403)
        group_id = str((req.route_params or {}).get("group_id") or "").strip()
        uid = str(user.get("id") or "")
        if req.method == "DELETE":
            return response(leave_project_group(group_id, uid))
        return response(join_project_group(group_id, uid, admin=False), 201)
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)


@app.route(route="v1/insights", methods=["GET"])
def insights_feed(req):
    try:
        user = _verified_user(req)
        if not user:
            return response({"error": "unauthorized"}, 401)
        if not bool(user.get("email_verified", False)):
            return response({"error": "email_not_verified"}, 403)
        if is_suspended(user):
            return response({"error": "account_suspended"}, 403)
        plan = _insight_plan_for_user(user)
        if plan == "expired":
            try:
                heartbeat=_public_live_worker_heartbeat()
            except AdminStorageUnavailable:
                heartbeat={"scanned_at":None,"updated_at":None,"fresh":False}
            return response({"items": [], "unread": 0, "live_radar_status": heartbeat})
        # INFO can target any active membership level. LIVE items themselves
        # remain server-restricted to the published LIVE minimum by normalize_insight().
        payload = list_insights(plan=plan, user_id=str(user.get("id") or ""), include_inactive=False, limit=100)
        # The homepage footer needs only the autonomous worker heartbeat. It is
        # intentionally separate from the protected LIVE candidates/signals.
        payload["live_radar_status"] = _public_live_worker_heartbeat()
        return response(payload)
    except AdminStorageUnavailable:
        # Insights are optional presentation content. A storage outage must not
        # break the dashboard/feed itself.
        return response({"items": [], "unread": 0, "storage_unavailable": True, "live_radar_status":{"scanned_at":None,"updated_at":None,"fresh":False}})
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)


@app.route(route="v1/insights/{insight_id}/read", methods=["POST"])
def insights_mark_read(req):
    try:
        user = _verified_user(req)
        if not user:
            return response({"error": "unauthorized"}, 401)
        if not bool(user.get("email_verified", False)):
            return response({"error": "email_not_verified"}, 403)
        if is_suspended(user):
            return response({"error": "account_suspended"}, 403)
        insight_id = str((req.route_params or {}).get("insight_id") or "")
        # Verify that the message is actually visible to the caller before
        # accepting a read marker.
        plan = _insight_plan_for_user(user)
        visible = list_insights(plan=plan, user_id=str(user.get("id") or ""),
                                    limit=250, include_read_state=False)
        if not any(str(item.get("id") or "") == insight_id for item in visible.get("items", [])):
            return response({"error": "insight_not_available"}, 404)
        return response(mark_insight_read(insight_id=insight_id, user_id=str(user.get("id") or "")))
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)

def _feed_asset_health(raw_feed: dict) -> dict:
    """Describe actual deployed media and public price coverage, read-only.

    A numeric provider id is useful for a proxy request, but is not evidence
    that a real image was deployed. Prefer the serving snapshot's asset bundle
    metadata and keep proxy capability as a separate diagnostic.
    """
    rows = []
    seen_rows = set()
    row_sections = (
        "upcoming", "results", "prime_picks", "top_daily_picks", "value_picks",
        "ace_picks", "sg_picks", "doubles_picks",
    )
    for key in row_sections:
        for row in raw_feed.get(key) or []:
            if not isinstance(row, dict):
                continue
            row_key = str(row.get("id") or row.get("event_id") or row.get("scheduled_at") or id(row))
            if row_key in seen_rows:
                continue
            seen_rows.add(row_key)
            rows.append(row)

    players = {}
    tournaments = {}
    for row in rows:
        for side in ("player1", "player2"):
            player = row.get(side) or {}
            if not isinstance(player, dict):
                player = {}
            pid = str(player.get("id") or row.get(f"{side}_id") or "").strip()
            name = str(player.get("name") or row.get(f"{side}_name") or "").strip()
            key = pid or name.lower()
            if not key:
                continue
            explicit = str(
                player.get("photo_url") or player.get("image_url") or player.get("photo")
                or row.get(f"{side}_photo_url") or row.get(f"{side}_image_url") or ""
            ).strip()
            item = players.setdefault(key, {"explicit": False, "proxy": False})
            item["explicit"] = bool(item["explicit"] or explicit)
            item["proxy"] = bool(item["proxy"] or pid.isdigit())

        tournament = str(
            row.get("tournament") or row.get("competition_name")
            or row.get("competition") or ""
        ).strip()
        tid = str(
            row.get("tournament_logo_id") or row.get("tournament_id")
            or row.get("unique_tournament_id") or ""
        ).strip()
        tkey = tid or tournament.lower()
        if tkey:
            explicit_logo = str(
                row.get("tournament_logo_url") or row.get("competition_logo_url")
                or row.get("competition_logo") or row.get("tournament_logo") or ""
            ).strip()
            item = tournaments.setdefault(tkey, {"explicit": False, "proxy": False})
            item["explicit"] = bool(item["explicit"] or explicit_logo)
            item["proxy"] = bool(item["proxy"] or tid.isdigit())

    player_meta = raw_feed.get("player_assets")
    player_meta = player_meta if isinstance(player_meta, dict) else {}
    player_total = int(player_meta.get("player_ids_requested") or len(players) or 0)
    deployed_players = int(player_meta.get("photos_deployed") or 0)
    if not player_meta.get("available"):
        deployed_players = sum(1 for item in players.values() if item["explicit"])
    player_missing = (
        int(player_meta.get("photos_missing"))
        if player_meta.get("photos_missing") is not None
        else max(0, player_total - deployed_players)
    )
    player_proxy = sum(1 for item in players.values() if item["proxy"])

    tournament_meta = raw_feed.get("tournament_assets")
    tournament_meta = tournament_meta if isinstance(tournament_meta, dict) else {}
    tournament_total = int(
        tournament_meta.get("tournament_ids_requested") or len(tournaments) or 0
    )
    deployed_tournaments = int(tournament_meta.get("logos_deployed") or 0)
    if not tournament_meta.get("available"):
        deployed_tournaments = sum(
            1 for item in tournaments.values() if item["explicit"]
        )
    tournament_missing = (
        int(tournament_meta.get("logos_missing"))
        if tournament_meta.get("logos_missing") is not None
        else max(0, tournament_total - deployed_tournaments)
    )
    tournament_proxy = sum(1 for item in tournaments.values() if item["proxy"])

    def real_odds(row):
        if not isinstance(row, dict):
            return None
        if str(row.get("historical_display_placeholder_source") or "") == "synthetic_illustrative_not_bookmaker":
            return None
        sources = [row]
        if isinstance(row.get("betting"), dict):
            sources.append(row["betting"])
        for source in sources:
            for key in ("odds", "decimal_odds", "price"):
                value = source.get(key)
                if value is None or isinstance(value, bool):
                    continue
                try:
                    number = float(value)
                except (TypeError, ValueError):
                    continue
                if number == number and number not in (float("inf"), float("-inf")) and number > 1:
                    return number
        return None

    required_sections = {
        "short_odds": "prime_picks",
        "top": "top_daily_picks",
        "value": "value_picks",
        "doubles": "doubles_picks",
    }
    projection_rows = {"aces": [], "double_faults": [], "games": [], "sets": []}
    for row in raw_feed.get("ace_picks") or []:
        if isinstance(row, dict):
            metric = str(row.get("market") or "").strip().lower()
            if metric in projection_rows:
                projection_rows[metric].append(row)
    for row in raw_feed.get("sg_picks") or []:
        if isinstance(row, dict):
            metric = str(row.get("market") or "").strip().lower()
            if metric in projection_rows:
                projection_rows[metric].append(row)

    def price_stats(rows):
        rows = [row for row in (rows or []) if isinstance(row, dict)]
        priced = sum(1 for row in rows if real_odds(row) is not None)
        total = len(rows)
        missing = max(0, total - priced)
        return {
            "total": total,
            "priced": priced,
            "missing": missing,
            "coverage": round(priced / total, 4) if total else 1.0,
        }

    required_price_sections = {
        name: price_stats(raw_feed.get(key) or [])
        for name, key in required_sections.items()
    }
    projection_price_sections = {
        name: price_stats(section_rows)
        for name, section_rows in projection_rows.items()
    }
    required_total = sum(item["total"] for item in required_price_sections.values())
    required_priced = sum(item["priced"] for item in required_price_sections.values())
    projection_total = sum(item["total"] for item in projection_price_sections.values())
    projection_priced = sum(item["priced"] for item in projection_price_sections.values())

    return {
        "player_images": {
            "total": player_total,
            "deployed_assets": deployed_players,
            "provider_or_proxy_refs": player_proxy,
            "fallback_needed": player_missing,
            "coverage": round(deployed_players / player_total, 4) if player_total else 1.0,
            "source": "deployed_bundle" if player_meta.get("available") else "feed_explicit_only",
            "ok": player_total == 0 or player_missing == 0,
        },
        "tournament_logos": {
            "total": tournament_total,
            "deployed_assets": deployed_tournaments,
            "provider_or_proxy_refs": tournament_proxy,
            "fallback_needed": tournament_missing,
            "coverage": round(deployed_tournaments / tournament_total, 4) if tournament_total else 1.0,
            "source": "deployed_bundle" if tournament_meta.get("available") else "feed_explicit_only",
            "ok": tournament_total == 0 or tournament_missing == 0,
        },
        "market_odds": {
            "required": {
                "total": required_total,
                "priced": required_priced,
                "missing": max(0, required_total - required_priced),
                "coverage": round(required_priced / required_total, 4) if required_total else 1.0,
                "ok": required_total == required_priced,
                "sections": required_price_sections,
            },
            "projections": {
                "total": projection_total,
                "priced": projection_priced,
                "missing": max(0, projection_total - projection_priced),
                "coverage": round(projection_priced / projection_total, 4) if projection_total else 1.0,
                "sections": projection_price_sections,
            },
        },
    }


@app.route(route="v1/internal/itf-import-status", methods=["POST"])
def internal_itf_import_status(req):
    """Signed aggregate-only status from the guarded ITF workflows."""
    if not str(os.getenv("BLINQ_LIVE_WORKER_TOKEN") or "").strip():
        return response({"error": "itf_worker_not_configured"}, 503)
    if not _live_worker_token_ok(req):
        return response({"error": "forbidden"}, 403)
    if len(req.get_body()) > 4096:
        return response({"error": "payload_too_large"}, 413)
    from tbt.services.itf_import_status import save
    try:
        saved = save(req.get_json())
        return response({"stored": True, "observed_at": saved["observed_at"]}, 200)
    except (ValueError, TypeError, KeyError):
        return response({"error": "invalid_itf_status"}, 400)
    except AdminStorageUnavailable:
        return response({"error": "itf_status_unavailable"}, 503)


@app.route(route="v1/internal/model-calibration-snapshot", methods=["GET", "POST"])
def internal_model_calibration_snapshot(req):
    """Receive signed read-only calibration evidence from GitHub Actions."""
    if not str(os.getenv("BLINQ_LIVE_WORKER_TOKEN") or "").strip():
        return response({"error": "calibration_worker_not_configured"}, 503)
    if not _live_worker_token_ok(req):
        return response({"error": "forbidden"}, 403)
    if req.method == "GET":
        try:
            saved = load_model_calibration_status()
            if not saved:
                return response({"error": "calibration_snapshot_pending"}, 503)
            return response({
                "production_version": saved["production_version"],
                "candidate_version": saved["candidate_version"],
                "source_generated_at": saved["source_generated_at"],
                "snapshot_sha256": saved.get("snapshot_sha256"),
                "shadow": {k: saved["shadow"][k] for k in ("captured", "settled", "pending")},
                "unseen": {"eligible_rows": saved["unseen"]["eligible_rows"]},
                "updated_at": saved["updated_at"],
            })
        except AdminStorageUnavailable:
            return response({"error": "calibration_storage_unavailable"}, 503)
    if len(req.get_body()) > 32_000:
        return response({"error": "calibration_payload_too_large"}, 413)
    try:
        payload = req.get_json()
        saved = save_model_calibration_status(payload)
        return response({
            "stored": True,
            "production_version": saved["production_version"],
            "candidate_version": saved["candidate_version"],
            "offline_candidate_version": (saved.get("offline_candidate") or {}).get("candidate_version"),
            "snapshot_sha256": saved["snapshot_sha256"],
            "source_generated_at": saved["source_generated_at"],
            "updated_at": saved["updated_at"],
        })
    except (ValueError, TypeError) as exc:
        logging.warning("Invalid calibration monitor payload: %s", exc)
        return response({"error": "invalid_calibration_snapshot"}, 400)
    except AdminStorageUnavailable:
        logging.exception("Calibration monitor durable storage unavailable")
        return response({"error": "calibration_storage_unavailable"}, 503)


@app.route(route="v1/admin/model-training", methods=["GET", "POST"])
def admin_model_training(req):
    from tbt.services import model_training
    try:
        admin, denied = _admin_user(req)
        if denied:
            return denied
        if req.method == "GET":
            return response(model_training.status())
        return response(model_training.start(req.get_json(), admin.get("id", "")), 202)
    except (ValueError, TypeError):
        return response({"error": "Neplatná požiadavka na tréning."}, 400)
    except model_training.TrainingBlocked as exc:
        return response({"error": str(exc)}, 409)
    except model_training.TrainingUnavailable as exc:
        return response({"error": str(exc)}, 503)
    except (AuthUnavailable, AdminStorageUnavailable):
        return response({"error": "Tréningová služba je dočasne nedostupná."}, 503)


@app.route(route="v1/internal/model-training-sync", methods=["POST"])
def internal_model_training_sync(req):
    from tbt.services import model_training
    if not _live_worker_token_ok(req):
        return response({"error": "forbidden"}, 403)
    if len(req.get_body()) > 64000:
        return response({"error": "payload_too_large"}, 413)
    try:
        return response(model_training.sync(req.get_json()))
    except (ValueError, TypeError, KeyError):
        return response({"error": "invalid_snapshot"}, 400)
    except AdminStorageUnavailable:
        return response({"error": "storage_unavailable"}, 503)


@app.route(route="v1/admin/model-lab", methods=["GET", "POST"])
def admin_model_lab(req):
    """Admin-only queued operator controls; Azure never receives GitHub keys."""
    from tbt.services import model_lab
    try:
        admin, denied = _admin_user(req)
        if denied:
            return denied
        if req.method == "GET":
            return response(model_lab.status())
        if len(req.get_body()) > 4096:
            return response({"error": "payload_too_large"}, 413)
        payload = req.get_json()
        if isinstance(payload, dict) and payload.get("action") == "acknowledge_failed":
            return response(model_lab.acknowledge_failed(payload))
        return response(model_lab.start(payload, admin.get("id", "")), 202)
    except (TypeError, ValueError):
        return response({"error": "Neplatná požiadavka na Model Lab."}, 400)
    except model_lab.TrainingBlocked as exc:
        return response({"error": str(exc)}, 409)
    except model_lab.TrainingUnavailable as exc:
        return response({"error": str(exc)}, 503)
    except (AuthUnavailable, AdminStorageUnavailable):
        return response({"error": "Model Lab úložisko nie je dostupné."}, 503)


@app.route(route="v1/internal/model-lab-sync", methods=["POST"])
def internal_model_lab_sync(req):
    """Signed worker snapshot, one-shot claim and independent run verification."""
    from tbt.services import model_lab
    if not _live_worker_token_ok(req):
        return response({"error": "forbidden"}, 403)
    if len(req.get_body()) > 64000:
        return response({"error": "payload_too_large"}, 413)
    try:
        return response(model_lab.sync(req.get_json()))
    except (ValueError, TypeError, KeyError):
        return response({"error": "invalid_snapshot"}, 400)
    except model_lab.TrainingBlocked as exc:
        return response({"error": str(exc)}, 409)
    except AdminStorageUnavailable:
        return response({"error": "model_lab_storage_unavailable"}, 503)


@app.route(route="v1/admin/model-calibration", methods=["GET"])
def admin_model_calibration(req):
    """Only verified admins can see private model-pair evaluation progress."""
    try:
        _, denied = _admin_user(req)
        if denied:
            return denied
        status = load_model_calibration_status()
        if status is None:
            return response({"ready": False, "error": "calibration_snapshot_pending"}, 503)
        return response({"ready": True, **status})
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "calibration_storage_unavailable"}, 503)


@app.route(route="v1/admin/diagnostics", methods=["GET"])
def admin_diagnostics(req):
    try:
        actor, denied = _admin_user(req)
        if denied:
            return denied
        from tbt.services.hourly_collection import load_overview

        try:
            hourly_collection = load_overview()
        except Exception:
            hourly_collection = {"available": False}
        from tbt.services.itf_import_status import load as load_itf_status
        try:
            itf_staging = load_itf_status()
        except AdminStorageUnavailable:
            itf_staging = {"available": False, "status": "unavailable"}
        storage = admin_storage_diagnostics()
        storage_ok = storage.get("backend") != "unavailable"
        media = media_storage_diagnostics()
        push = push_storage_diagnostics()
        try:
            runtime_ui = load_runtime_ui_config() or {}
        except AdminStorageUnavailable:
            runtime_ui = {}
        inactivity = inactivity_policy(runtime_ui)
        smtp = smtp_diagnostics(settings)
        account_worker_configured = bool(str(getattr(settings, "blinq_account_worker_token", "") or "").strip())
        try:
            account_worker_status = load_account_worker_status() or {}
        except AdminStorageUnavailable:
            account_worker_status = {}
        account_worker_age_seconds = None
        account_worker_healthy = False
        raw_account_worker_time = str(account_worker_status.get("updated_at") or account_worker_status.get("scanned_at") or "").strip()
        if raw_account_worker_time:
            try:
                account_worker_moment = datetime.fromisoformat(raw_account_worker_time.replace("Z", "+00:00"))
                if account_worker_moment.tzinfo is None: account_worker_moment = account_worker_moment.replace(tzinfo=timezone.utc)
                account_worker_age_seconds = max(0, int((datetime.now(timezone.utc)-account_worker_moment.astimezone(timezone.utc)).total_seconds()))
                account_worker_healthy = bool(account_worker_configured and account_worker_age_seconds <= 36*3600 and not account_worker_status.get("last_error"))
            except ValueError:
                pass
        worker_configured = bool(str(os.getenv("BLINQ_LIVE_WORKER_TOKEN") or "").strip())
        try:
            worker_status = load_live_worker_status() or {}
        except AdminStorageUnavailable:
            worker_status = {}
        worker_age_seconds = None
        worker_healthy = False
        raw_worker_time = str(worker_status.get("updated_at") or worker_status.get("scanned_at") or "").strip()
        worker_next_due_at = None
        if raw_worker_time:
            try:
                worker_moment = datetime.fromisoformat(raw_worker_time.replace("Z", "+00:00"))
                if worker_moment.tzinfo is None: worker_moment = worker_moment.replace(tzinfo=timezone.utc)
                worker_moment = worker_moment.astimezone(timezone.utc)
                worker_age_seconds = max(0, int((datetime.now(timezone.utc)-worker_moment).total_seconds()))
                worker_healthy = bool(worker_configured and worker_age_seconds <= 600 and not worker_status.get("last_error"))
                worker_next_due_at = datetime.fromtimestamp(
                    worker_moment.timestamp() + 300, tz=timezone.utc
                ).isoformat()
            except ValueError:
                pass

        try:
            match_status_snapshot = load_match_status_snapshot() or {}
        except AdminStorageUnavailable:
            match_status_snapshot = {}
        match_status_age_seconds = None
        match_status_healthy = False
        match_status_next_due_at = None
        raw_match_status_time = str(match_status_snapshot.get("updated_at") or "").strip()
        if raw_match_status_time:
            try:
                match_status_moment = datetime.fromisoformat(
                    raw_match_status_time.replace("Z", "+00:00")
                )
                if match_status_moment.tzinfo is None:
                    match_status_moment = match_status_moment.replace(tzinfo=timezone.utc)
                match_status_moment = match_status_moment.astimezone(timezone.utc)
                match_status_age_seconds = max(
                    0,
                    int((datetime.now(timezone.utc) - match_status_moment).total_seconds()),
                )
                match_status_healthy = bool(
                    worker_configured
                    and match_status_age_seconds <= 2700
                    and not match_status_snapshot.get("degraded")
                )
                match_status_next_due_at = datetime.fromtimestamp(
                    match_status_moment.timestamp() + 1800, tz=timezone.utc
                ).isoformat()
            except ValueError:
                pass
        feed_health = {"ready": False, "stale": True, "generated_at": None, "upcoming": 0, "results": 0, "model_version": None}
        try:
            raw_feed = read_feed(FEED)
            visible = visible_feed(raw_feed)
            model = raw_feed.get("model") or {}
            feed_health = {
                "ready": bool(raw_feed.get("ready") or raw_feed.get("generated_at") or raw_feed.get("upcoming") or raw_feed.get("results")),
                "stale": bool(visible.get("stale", True)),
                "generated_at": raw_feed.get("generated_at"),
                "upcoming": len(raw_feed.get("upcoming") or []),
                "results": len(raw_feed.get("results") or []),
                # The static release is not the full Results ledger since
                # verified current-day settlements live in the Azure sidecar.
                "served_results": None,
                "results_archive_count": None,
                "model_version": model.get("version") if isinstance(model, dict) else None,
            }
            try:
                settled_archive=load_settled_results_archive()
                feed_health["results_archive_count"]=len(settled_archive)
                feed_health["served_results"]=len(
                    merge_settled_results(visible,settled_archive).get("results") or []
                )
            except AdminStorageUnavailable:
                feed_health["results_archive_unavailable"]=True
        except Exception as exc:
            feed_health["error"] = exc.__class__.__name__
        asset_health = _feed_asset_health(raw_feed if 'raw_feed' in locals() else {})
        storage_services = storage.get("services") or {}
        service_health = {
            "info_storage": bool(storage_services.get("premium_info")),
            "live_data": bool(feed_health.get("ready") and not feed_health.get("stale")),
            "live_worker": bool(worker_healthy),
            "match_status_worker": bool(match_status_healthy),
        }
        provider_health = {
            "configured": bool(str(getattr(settings, "rapidapi_key", "") or "").strip()),
            "host": str(getattr(settings, "rapidapi_host", "") or "")[:120],
        }
        try:
            api_budget = shared_api_budget_status()
            api_budget["available"] = True
            api_budget["alerts"] = [
                {"name": name, "percent": int(100 * spent / cap)}
                for name, spent, cap in (
                    ("global", api_budget["global_spent"], api_budget["global_limit"]),
                    *((kind, used, PURPOSE_CAPS[kind])
                      for kind, used in api_budget["spent"].items()),
                )
                if spent * 100 >= cap * 80
            ]
        except SharedBudgetUnavailable:
            api_budget = {"available": False, "alerts": []}
        users_ok = False
        try:
            list_users(settings, page=1, per_page=1)
            users_ok = True
        except Exception:
            users_ok = False
        firebase_server_configured = bool(
            str(getattr(settings, "firebase_project_id", "") or "").strip()
            and str(getattr(settings, "firebase_client_email", "") or "").strip()
            and str(getattr(settings, "firebase_private_key", "") or "").strip()
        )
        try:
            ops = list_system_events(hours=24, limit=50)
        except AdminStorageUnavailable:
            ops = {"hours": 24, "counts": {"info": 0, "warning": 0, "error": 0}, "items": [], "available": False}
        problems = []
        if not firebase_server_configured:
            problems.append("firebase_admin_credentials_missing")
        elif not users_ok:
            problems.append("firebase_admin_users_unavailable")
        if not storage_ok:
            problems.append("admin_storage_unavailable")
        if not api_budget.get("available"):
            problems.append("tennis_api_budget_unavailable")
        if not media.get("configured") or not media.get("available"):
            problems.append("media_storage_unavailable")
        if not worker_configured:
            problems.append("live_worker_token_missing")
        elif not worker_healthy:
            problems.append("live_worker_stale")
        if worker_configured and not match_status_healthy:
            problems.append("match_status_worker_stale")
        if inactivity.get("enabled"):
            if not account_worker_configured:
                problems.append("account_worker_token_missing")
            elif not account_worker_healthy:
                problems.append("account_worker_stale")
            if (inactivity.get("notify_admin") or inactivity.get("notify_user") or inactivity.get("auto_expire_rookie")) and not smtp.get("configured"):
                problems.append("smtp_not_configured")
            if inactivity.get("notify_admin") and not smtp.get("admin_recipient_configured"):
                problems.append("admin_email_missing")
        if not push.get("enabled"):
            problems.append("webpush_not_configured")
        elif not push.get("storage_available"):
            problems.append("webpush_storage_unavailable")
        return response({
            "ok": bool(users_ok),
            "accounts_ready": bool(users_ok),
            "content_storage_ready": bool(storage_ok),
            "release": RELEASE,
            "media_storage": media,
            "webpush": push,
            "live_worker": {
                "configured": worker_configured,
                "healthy": worker_healthy,
                "scheduler_owner": "external",
                "expected_cadence_seconds": 300,
                "age_seconds": worker_age_seconds,
                "next_due_at": worker_next_due_at,
                "overdue": bool(worker_age_seconds is None or worker_age_seconds > 300),
                "scanned_at": worker_status.get("scanned_at"),
                "live_events": int(worker_status.get("live_events") or 0),
                "candidates": int(worker_status.get("candidates") or 0),
                "signals": int(worker_status.get("signals") or 0),
                "new_alerts": int(worker_status.get("new_alerts") or 0),
                "last_error": str(worker_status.get("last_error") or "")[:160],
            },
            "match_status_worker": {
                "configured": worker_configured,
                "healthy": match_status_healthy,
                "scheduler_owner": "external",
                "expected_cadence_seconds": 1800,
                "age_seconds": match_status_age_seconds,
                "next_due_at": match_status_next_due_at,
                "overdue": bool(
                    match_status_age_seconds is None or match_status_age_seconds > 1800
                ),
                "updated_at": match_status_snapshot.get("updated_at"),
                "tracked": int(match_status_snapshot.get("tracked") or 0),
                "due": int(match_status_snapshot.get("due") or 0),
                "checked": int(match_status_snapshot.get("checked") or 0),
                "provider_requests": int(match_status_snapshot.get("provider_requests") or 0),
                "budget_paused": bool(match_status_snapshot.get("budget_paused")),
                "degraded": bool(match_status_snapshot.get("degraded")),
                "provider_errors": match_status_snapshot.get("provider_errors") or {},
            },
            "account_inactivity": {
                "policy": inactivity,
                "worker": {
                    "configured": account_worker_configured,
                    "healthy": account_worker_healthy,
                    "age_seconds": account_worker_age_seconds,
                    "scanned_at": account_worker_status.get("scanned_at"),
                    "scanned": int(account_worker_status.get("scanned") or 0),
                    "inactive": int(account_worker_status.get("inactive") or 0),
                    "warnings": int(account_worker_status.get("warnings") or 0),
                    "expired": int(account_worker_status.get("expired") or 0),
                    "subscription_7": int(account_worker_status.get("subscription_7") or 0),
                    "subscription_3": int(account_worker_status.get("subscription_3") or 0),
                    "mail_failures": int(account_worker_status.get("mail_failures") or 0),
                    "admin_emails": int(account_worker_status.get("admin_emails") or 0),
                    "last_error": str(account_worker_status.get("last_error") or "")[:160],
                },
                "smtp": smtp,
            },
            "auth_provider": auth_provider(settings),
            "admin_storage": storage.get("backend"),
            "storage": storage,
            "firebase_server_configured": firebase_server_configured,
            "firebase_admin_users": users_ok,
            "auth_runtime": _auth_runtime_health(),
            "feed": feed_health,
            "assets": asset_health,
            "services": service_health,
            "provider": provider_health,
            "api_budget": api_budget,
            "hourly_collection_14d": hourly_collection,
            "itf_staging": itf_staging,
            "ops": ops,
            "problems": problems,
            "actor_id": actor.get("id"),
            "checked_at": time.time(),
        }, 200)
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)

@app.route(route="v1/telemetry/page-reload", methods=["POST"])
def page_reload_event(req):
    """A genuine reload is signalled once by the authenticated browser per navigation."""
    try:
        user = _verified_user(req)
        if not user:
            return response({"error": "unauthorized"}, 401)
        if is_suspended(user):
            return response({"error": "account_suspended"}, 403)
        payload = req.get_json()
        event_id = payload.get("event_id") if isinstance(payload, dict) else None
        if not isinstance(event_id, str) or len(event_id) > 40:
            return response({"error": "invalid_event_id"}, 400)
        if not record_reload(user.get("id"), event_id):
            return response({"recorded": False}, 200)
        return response({"recorded": True}, 200)
    except (ValueError, TypeError):
        return response({"error": "invalid_event_id"}, 400)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "telemetry_storage_unavailable"}, 503)


@app.route(route="v1/telemetry/pwa-usage", methods=["POST"])
def pwa_usage_event(req):
    """Only authenticated, verified, consented standalone-instance metrics."""
    try:
        user = _verified_user(req)
        if not user:
            return response({"error": "unauthorized"}, 401)
        if not pwa_usage.enabled():
            return response({"recorded": False, "enabled": False})
        if not user.get("email_verified") or is_suspended(user):
            return response({"error": "forbidden"}, 403)
        if len(req.get_body()) > 512:
            return response({"error": "invalid_app_observation"}, 400)
        return response({"recorded": pwa_usage.observe(req.get_json()), "enabled": True})
    except (ValueError, TypeError):
        return response({"error": "invalid_app_observation"}, 400)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "telemetry_storage_unavailable"}, 503)


@app.route(route="v1/admin/pwa-usage", methods=["GET"])
def admin_pwa_usage(req):
    try:
        _, denied = _admin_user(req)
        if denied:
            return denied
        return response(pwa_usage.aggregate())
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "telemetry_storage_unavailable"}, 503)


@app.route(route="v1/admin/users", methods=["GET"])
def admin_users(req):
    try:
        actor, denied = _admin_user(req)
        if denied:
            return denied
        try:
            page = max(1, int(req.params.get("page") or 1))
            per_page = max(1, min(200, int(req.params.get("per_page") or 100)))
        except (TypeError, ValueError):
            return response({"error": "invalid_pagination"}, 400)
        users = list_users(settings, page=page, per_page=per_page)
        storage_warning = None
        try:
            profiles = load_account_metadata_many([user.get("id") for user in users])
        except AdminStorageUnavailable:
            profiles = {str(user.get("id") or ""): profile_claims(user) for user in users}
            storage_warning = "operational_metadata_fallback"
        try:
            login_metrics = load_login_statistics([user.get("id") for user in users])
        except AdminStorageUnavailable:
            login_metrics = {}
        try:
            reload_metrics = load_reload_statistics([user.get("id") for user in users])
        except AdminStorageUnavailable:
            reload_metrics = {}
        payload = {
            "users": [{**_admin_account_row(user, profiles.get(str(user.get("id") or ""), {})), **login_metrics.get(str(user.get("id") or ""), {"login_count": None, "login_tracking_started_at": TRACKING_STARTED_AT}), **reload_metrics.get(str(user.get("id") or ""), {"reload_count_today": None, "reload_count_7d": None, "reload_count_30d": None})} for user in users],
            "page": page,
            "per_page": per_page,
            "actor_id": actor.get("id"),
        }
        if storage_warning:
            payload["storage_warning"] = storage_warning
        return response(payload)
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)
    except (ValueError, TypeError):
        logging.exception("Admin user listing failed")
        return response({"error": "admin_users_unavailable"}, 503)


@app.route(route="v1/admin/users/{user_id}/access", methods=["PUT"])
def admin_user_access(req):
    try:
        actor, denied = _admin_user(req)
        if denied:
            return denied
        user_id = str((req.route_params or {}).get("user_id") or "").strip()
        if not user_id:
            return response({"error": "invalid_user_id"}, 400)
        try:
            payload = req.get_json()
        except ValueError:
            return response({"error": "invalid_json"}, 400)
        if user_id == str(actor.get("id")):
            requested_role = str((payload or {}).get("role") or "user").strip().lower()
            requested_status = str((payload or {}).get("status") or "expired").strip().lower()
            if requested_role != "admin" or requested_status == "suspended":
                return response({"error": "cannot_disable_own_admin_access"}, 409)
        updated = update_user_access(
            settings,
            user_id,
            payload,
            actor_id=str(actor.get("id") or ""),
        )
        updated_row = _admin_account_row(updated)
        sync_push_access(
            user_id=user_id,
            plan=str(updated_row.get("plan") or ""),
            status=str(updated_row.get("status") or ""),
            expires_at=updated_row.get("expires_at"),
        )
        return response(updated_row)
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)
    except (TypeError, KeyError):
        logging.exception("Admin access update failed")
        return response({"error": "admin_update_unavailable"}, 503)

@app.route(route="v1/admin/users/{user_id}/profile", methods=["PUT"])
def admin_user_profile(req):
    """Let an admin correct the small set of user-owned account fields.

    This intentionally stays separate from level/expiry management.
    """
    try:
        actor, denied = _admin_user(req)
        if denied:
            return denied
        user_id = str((req.route_params or {}).get("user_id") or "").strip()
        if not user_id:
            return response({"error": "invalid_user_id"}, 400)
        try:
            payload = req.get_json()
        except ValueError:
            return response({"error": "invalid_json"}, 400)
        if not isinstance(payload, dict):
            return response({"error": "invalid_profile_update"}, 400)

        identity_payload = {key: payload[key] for key in ("email", "display_name") if key in payload}
        profile_payload = {key: payload[key] for key in ("telegram_nick", "display_name") if key in payload}
        if not identity_payload and not profile_payload:
            return response({"error": "empty_profile_update"}, 400)

        target = update_user_identity(settings, user_id, identity_payload) if identity_payload else get_user(settings, user_id)
        profile = _profile_for(target, required=False)
        storage_warning = None
        if profile_payload:
            normalize_profile_update(profile_payload)
            profile = save_profile_metadata(user_id, profile_payload)
        row = _admin_account_row(target, profile)
        return response(row)
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "account_storage_unavailable"}, 503)


@app.route(route="v1/admin/users/{user_id}", methods=["DELETE"])
def admin_user_delete(req):
    try:
        actor, denied = _admin_user(req)
        if denied:
            return denied
        user_id = str((req.route_params or {}).get("user_id") or "").strip()
        if not user_id:
            return response({"error": "invalid_user_id"}, 400)
        if user_id == str(actor.get("id") or ""):
            return response({"error": "cannot_delete_own_admin_account"}, 409)
        # Delete identity first: an account that still authenticates is never
        # reported as deleted merely because optional metadata cleanup failed.
        delete_user_account(settings, user_id)
        storage_warning = None
        try:
            delete_subscription(user_id=user_id)
        except AdminStorageUnavailable:
            storage_warning = "push_cleanup_pending"
        try:
            delete_account_metadata(user_id)
        except AdminStorageUnavailable:
            storage_warning = (storage_warning + ",profile_metadata_cleanup_pending").strip(",")
        payload = {"ok": True, "deleted_user_id": user_id}
        if storage_warning:
            payload["storage_warning"] = storage_warning
        return response(payload)
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)


@app.route(route="v1/admin/users/{user_id}/metadata", methods=["PUT"])
def admin_user_metadata(req):
    try:
        actor, denied = _admin_user(req)
        if denied:
            return denied
        user_id = str((req.route_params or {}).get("user_id") or "").strip()
        if not user_id:
            return response({"error": "invalid_user_id"}, 400)
        try:
            payload = req.get_json()
        except ValueError:
            return response({"error": "invalid_json"}, 400)
        normalized = normalize_admin_metadata_update(payload)
        target = get_user(settings, user_id)
        before = load_account_metadata(user_id)
        after = save_admin_metadata(user_id, normalized, actor_id=str(actor.get("id") or ""))
        try:
            record_admin_metadata_audit(
                actor_id=str(actor.get("id") or ""),
                target_id=user_id,
                before=before,
                after=after,
            )
        except AdminStorageUnavailable:
            logging.warning("Admin account metadata audit unavailable")
        return response(_admin_account_row(target, after))
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)
    except (TypeError, KeyError):
        logging.exception("Admin metadata update failed")
        return response({"error": "admin_update_unavailable"}, 503)


@app.route(route="v1/admin/users/{user_id}/payments", methods=["GET", "POST"])
def admin_user_payments(req):
    try:
        actor, denied = _admin_user(req)
        if denied:
            return denied
        user_id = str((req.route_params or {}).get("user_id") or "").strip()
        if not user_id:
            return response({"error": "invalid_user_id"}, 400)
        if req.method == "GET":
            return response({"items": list_manual_payments(user_id, limit=200)})
        try:
            payload = req.get_json()
        except ValueError:
            return response({"error": "invalid_json"}, 400)
        payment = record_manual_payment(user_id, payload, actor_id=str(actor.get("id") or ""))
        return response({"saved": True, "payment": payment, "items": list_manual_payments(user_id, limit=200)}, 201)
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)


@app.route(route="v1/admin/history-retention", methods=["GET", "PUT", "POST"])
def admin_history_retention(req):
    """Administrative storage retention; unlike LIVE member visibility settings."""
    try:
        admin, denied = _admin_user(req)
        if denied:
            return denied
        if req.method == "GET":
            return response({"settings": history_retention_settings()})
        try:
            payload = req.get_json()
        except ValueError:
            return response({"error": "invalid_json"}, 400)
        if not isinstance(payload, dict):
            return response({"error": "invalid_json"}, 400)
        kind = str(payload.get("kind") or "").lower()
        if req.method == "PUT":
            if set(payload) != {"kind", "retention_hours"}:
                return response({"error": "invalid_retention_request"}, 400)
            return response(save_history_retention(
                kind, payload["retention_hours"], actor_id=str(admin.get("id") or "")
            ))
        mode = payload.get("mode")
        if mode not in {"all", "older_than_24h"}:
            return response({"error": "invalid_cleanup_mode"}, 400)
        if set(payload) != {"kind", "mode", "confirmation"}:
            return response({"error": "invalid_cleanup_request"}, 400)
        expected = f"DELETE HISTORY {kind.upper()} {mode.upper()}"
        if payload.get("confirmation") != expected:
            return response({"error": "confirmation_required"}, 400)
        result = cleanup_history(
            kind, delete_all=(mode == "all"),
            older_than_hours=24 if mode == "older_than_24h" else None,
            actor_id=str(admin.get("id") or ""),
        )
        try:
            record_system_event("info", "history", "Admin history cleanup",
                                details={"kind": kind, "mode": mode, "deleted": result["deleted"],
                                         "failed": result["failed"]})
        except Exception:
            logging.warning("History cleanup audit notification unavailable")
        return response(result, 207 if result["failed"] else 200)
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except (AuthUnavailable, AdminStorageUnavailable):
        return response({"error": "history_management_unavailable"}, 503)


@app.route(route="v1/internal/history-retention-worker", methods=["POST"])
def internal_history_retention_worker(req):
    """Six-hourly job, separate from RapidAPI budget and LIVE scan."""
    if not str(os.getenv("BLINQ_LIVE_WORKER_TOKEN") or "").strip():
        return response({"error": "worker_not_configured"}, 503)
    if not _live_worker_token_ok(req):
        return response({"error": "forbidden"}, 403)
    try:
        result = run_history_retention_guarded()
        if result.get('skipped'):
            return response(result)
        return response(result)
    except AdminStorageUnavailable:
        logging.exception("Scheduled history retention could not access storage")
        return response({"error": "history_retention_storage_unavailable"}, 503)


@app.route(route="v1/admin/info-results/manage", methods=["GET", "PUT", "DELETE"])
def admin_info_results_management(req):
    try:
        actor, denied = _admin_user(req)
        if denied:
            return denied
        if req.method == "GET":
            return response({"retention_days": info_result_retention_days()})
        try:
            payload = req.get_json()
        except ValueError:
            return response({"error": "invalid_json"}, 400)
        if not isinstance(payload, dict):
            return response({"error": "invalid_json"}, 400)
        if req.method == "PUT":
            days = save_info_result_retention(payload.get("retention_days"), actor_id=str(actor.get("id") or ""))
            return response({"retention_days": days})
        if payload.get("confirmation") != "DELETE ALL INFO RESULTS":
            return response({"error": "confirmation_required"}, 400)
        result = cleanup_info_results(delete_all=True, actor_id=str(actor.get("id") or ""))
        return response(result, 200 if not result["failed"] else 207)
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)


@app.route(route="v1/admin/audit", methods=["GET"])
def admin_audit(req):
    try:
        _, denied = _admin_user(req)
        if denied:
            return denied
        target_id = str(req.params.get("target_id") or "").strip()
        try:
            limit = int(req.params.get("limit") or 200)
        except (TypeError, ValueError):
            return response({"error": "invalid_limit"}, 400)
        return response({"items": list_account_audit(target_id=target_id, limit=limit)})
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)




@app.route(route="v1/admin/account-telemetry", methods=["GET"])
def admin_account_telemetry(req):
    try:
        _, denied = _admin_user(req)
        if denied:
            return denied
        return response({"settings": load_account_telemetry_settings()})
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)


@app.route(route="v1/admin/account-telemetry/retention", methods=["PUT"])
def admin_account_telemetry_retention(req):
    try:
        _, denied = _admin_user(req)
        if denied:
            return denied
        payload = req.get_json()
        if not isinstance(payload, dict) or set(payload) != {"retention_days"}:
            return response({"error": "invalid_retention_request"}, 400)
        settings = save_account_telemetry_settings(payload["retention_days"])
        result = prune_account_telemetry()
        return response({"settings": settings, **result})
    except (ValueError, TypeError) as exc:
        return response({"error": str(exc)}, 400)
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)


@app.route(route="v1/admin/account-telemetry/clear", methods=["POST"])
def admin_account_telemetry_clear(req):
    try:
        _, denied = _admin_user(req)
        if denied:
            return denied
        payload = req.get_json()
        if not isinstance(payload, dict) or payload.get("confirm") != "DELETE_TELEMETRY":
            return response({"error": "confirmation_required"}, 400)
        return response(prune_account_telemetry(all_events=True))
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)


@app.route(route="v1/admin/account-activity", methods=["GET"])
def admin_account_activity(req):
    try:
        _, denied = _admin_user(req)
        if denied:
            return denied
        try:
            limit = int(req.params.get("limit") or 500)
        except (TypeError, ValueError):
            return response({"error": "invalid_limit"}, 400)
        return response(list_account_activity(limit=limit))
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)


@app.route(route="v1/admin/account-activity/retention", methods=["PUT"])
def admin_account_activity_retention(req):
    try:
        _, denied = _admin_user(req)
        if denied:
            return denied
        payload = req.get_json()
        if not isinstance(payload, dict) or set(payload) != {"retention_days"}:
            return response({"error": "invalid_retention_request"}, 400)
        settings = save_account_activity_settings(payload["retention_days"])
        pruned = prune_account_activity()
        return response({"settings": settings, **pruned})
    except (ValueError, TypeError) as exc:
        return response({"error": str(exc)}, 400)
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)


@app.route(route="v1/admin/account-activity/clear", methods=["POST"])
def admin_account_activity_clear(req):
    try:
        _, denied = _admin_user(req)
        if denied:
            return denied
        payload = req.get_json()
        if not isinstance(payload, dict) or payload.get("confirm") != "DELETE_ACTIVITY_LOG":
            return response({"error": "confirmation_required"}, 400)
        return response(prune_account_activity(all_events=True))
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)


@app.route(route="v1/admin/account-activity/tg-confirm", methods=["POST"])
def admin_account_telegram_cleanup(req):
    try:
        actor, denied = _admin_user(req)
        if denied:
            return denied
        payload = req.get_json()
        if not isinstance(payload, dict):
            return response({"error": "invalid_cleanup_request"}, 400)
        uid = str(payload.get("target_id") or "").strip()
        event_id = str(payload.get("event_id") or "").strip()
        if not uid or not event_id or set(payload) != {"target_id", "event_id"}:
            return response({"error": "invalid_cleanup_request"}, 400)
        target = firebase_get_user(settings, uid)
        if target:
            current = public_account(target, cfg=settings)
            if str(current.get("plan") or "").lower() not in {"rookie", "expired"}:
                return response({"error": "paid_access_restored"}, 409)
        saved = confirm_telegram_cleanup(
            uid, event_id=event_id, actor_id=str(actor.get("id") or ""),
            user_exists=bool(target),
        )
        return response(saved)
    except (ValueError, TypeError) as exc:
        return response({"error": str(exc)}, 400)
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)


@app.route(route="v1/admin/project-groups", methods=["GET", "POST"])
def admin_project_groups(req):
    try:
        admin, failure = _admin_user(req)
        if failure:
            return failure
        if req.method == "GET":
            return response(list_project_groups(include_inactive=True, include_members=True))
        try:
            payload = req.get_json()
        except ValueError:
            return response({"error": "invalid_json"}, 400)
        return response(save_project_group(payload, actor_id=str(admin.get("id") or "")), 201)
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)


@app.route(route="v1/admin/project-groups/{group_id}", methods=["PUT", "DELETE"])
def admin_project_group_item(req):
    try:
        admin, failure = _admin_user(req)
        if failure:
            return failure
        group_id = str((req.route_params or {}).get("group_id") or "").strip()
        if req.method == "DELETE":
            return response(delete_project_group(group_id))
        try:
            payload = req.get_json()
        except ValueError:
            return response({"error": "invalid_json"}, 400)
        return response(save_project_group(payload, actor_id=str(admin.get("id") or ""), group_id=group_id))
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)


@app.route(route="v1/admin/project-groups/{group_id}/members/{user_id}", methods=["PUT", "DELETE"])
def admin_project_group_member(req):
    try:
        _, failure = _admin_user(req)
        if failure:
            return failure
        group_id = str((req.route_params or {}).get("group_id") or "").strip()
        user_id = str((req.route_params or {}).get("user_id") or "").strip()
        if req.method == "DELETE":
            return response(leave_project_group(group_id, user_id))
        get_user(settings, user_id)
        return response(join_project_group(group_id, user_id, admin=True))
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)


@app.route(route="v1/admin/project-groups/{group_id}/members/{user_id}/payment", methods=["PUT"])
def admin_project_group_member_payment(req):
    try:
        _, failure = _admin_user(req)
        if failure:
            return failure
        group_id = str((req.route_params or {}).get("group_id") or "").strip()
        user_id = str((req.route_params or {}).get("user_id") or "").strip()
        try:
            payload = req.get_json()
        except ValueError:
            return response({"error": "invalid_json"}, 400)
        return response(set_project_member_payment(group_id, user_id, str((payload or {}).get("status") or "")))
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)


@app.route(route="v1/admin/insights", methods=["GET", "POST"])
def admin_insights(req):
    try:
        admin, failure = _admin_user(req)
        if failure:
            return failure
        if req.method == "GET":
            return response(list_insights(include_inactive=True, limit=250))
        try:
            payload = req.get_json()
        except ValueError:
            return response({"error": "invalid_json"}, 400)
        return response(save_insight(payload, actor_id=str(admin.get("id") or "")), 201)
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)


@app.route(route="v1/admin/insights/{insight_id}", methods=["PUT", "DELETE"])
def admin_insight_item(req):
    try:
        admin, failure = _admin_user(req)
        if failure:
            return failure
        insight_id = str((req.route_params or {}).get("insight_id") or "")
        if req.method == "DELETE":
            result = delete_insight(insight_id, actor_id=str(admin.get("id") or ""))
            if result.get("deleted"):
                record_system_event("info", "insights", "Admin removed insight",
                                    details={"id": insight_id,
                                             "automated_live": bool(result.get("suppressed")),
                                             "actor": str(admin.get("id") or "")})
            return response(result)
        try:
            payload = req.get_json()
        except ValueError:
            return response({"error": "invalid_json"}, 400)
        return response(save_insight(payload, actor_id=str(admin.get("id") or ""), insight_id=insight_id))
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)


@app.route(route="v1/admin/info-results", methods=["GET"])
def admin_info_results(req):
    try:
        _, failure = _admin_user(req)
        if failure:
            return failure
        return response({"items": list_info_results(limit=250)})
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)


@app.route(route="v1/admin/insights/{insight_id}/result", methods=["POST"])
def admin_info_result_settle(req):
    try:
        admin, failure = _admin_user(req)
        if failure:
            return failure
        insight_id = str((req.route_params or {}).get("insight_id") or "")
        try:
            payload = req.get_json()
        except ValueError:
            return response({"error": "invalid_json"}, 400)
        outcome = str((payload or {}).get("outcome") or "")
        item = save_info_result(
            insight_id, outcome, actor_id=str(admin.get("id") or "")
        )
        record_system_event(
            "info", "insights", "Admin settled INFO result",
            details={
                "source_id": insight_id,
                "result_id": item.get("id"),
                "outcome": item.get("outcome"),
                "actor": str(admin.get("id") or ""),
            },
        )
        return response(item)
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)


@app.route(route="v1/admin/info-results/{result_id}", methods=["DELETE"])
def admin_info_result_delete(req):
    try:
        admin, failure = _admin_user(req)
        if failure:
            return failure
        result_id = str((req.route_params or {}).get("result_id") or "")
        item = delete_info_result(
            result_id, actor_id=str(admin.get("id") or "")
        )
        return response(item)
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)
    except AuthUnavailable:
        return response({"error": "auth_unavailable"}, 503)


@app.route(route="v1/admin/ui-config/snapshots", methods=["GET"])
def admin_ui_config_snapshots(req):
    try:
        actor, denied = _admin_user(req)
        if denied:
            return denied
        return response({"snapshots": list_runtime_ui_snapshots()})
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)


@app.route(route="v1/admin/ui-config/snapshots/{snapshot_id}", methods=["GET"])
def admin_ui_config_snapshot(req):
    try:
        actor, denied = _admin_user(req)
        if denied:
            return denied
        snapshot_id = str(req.route_params.get("snapshot_id") or "")
        item = load_runtime_ui_snapshot(snapshot_id)
        if item is None:
            return response({"error": "snapshot_not_found"}, 404)
        return response({"id": snapshot_id, "config": item})
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)


@app.route(route="v1/admin/ui-config", methods=["PUT"])
def admin_ui_config(req):
    try:
        actor, denied = _admin_user(req)
        if denied:
            return denied
        try:
            payload = req.get_json()
        except ValueError:
            return response({"error": "invalid_json"}, 400)
        expected = req.headers.get("x-blinq-ui-revision")
        # A still-open pre-upgrade Admin tab must never bypass optimistic
        # concurrency by submitting the legacy unversioned PUT.
        if expected is None:
            return response({"error": "ui_config_revision_required"}, 409)
        if not re.fullmatch(r"[a-f0-9]{64}", expected):
            return response({"error": "invalid_ui_config_revision"}, 400)
        try:
            previous_config = load_effective_ui_config()[0]
        except Exception:
            previous_config = None
        saved = save_runtime_ui_config(
            payload, actor_id=str(actor.get("id") or ""),
            expected_revision=expected,
        )
        # Owner rule: a changed level duration shifts active accounts by the
        # difference (original switch date + new duration). Never blocks save.
        try:
            from tbt.services.plan_terms import apply_term_deltas, term_deltas
            deltas = term_deltas(previous_config, load_effective_ui_config()[0]) if previous_config else {}
            if deltas:
                report = apply_term_deltas(settings, deltas, actor_id=str(actor.get("id") or ""))
                logging.info("Plan term deltas applied: %s", report)
                if isinstance(saved, dict):
                    saved = {**saved, "plan_term_update": report}
        except Exception:
            logging.exception("Plan term delta update failed")
        return response(saved)
    except UIConfigVersionConflict as exc:
        return response({"error": str(exc)}, 409)
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"error": "admin_storage_unavailable"}, 503)


@app.route(route="v1/admin/media", methods=["POST"])
def admin_media_upload(req):
    try:
        actor, denied = _admin_user(req)
        if denied:
            return denied
        content_type = str(req.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        filename = str(req.headers.get("X-Blinq-Filename") or "")[:240]
        data = req.get_body() or b""
        return response(upload_media(
            data,
            content_type=content_type,
            original_name=filename,
            actor_id=str(actor.get("id") or ""),
            scope="insight" if str(req.headers.get("X-Blinq-Media-Scope") or "").strip().lower() == "insight" else "banner",
        ), 201)
    except ValueError as exc:
        return response({"error": str(exc)}, 400)
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except MediaStorageUnavailable:
        return response({"error": "media_storage_unavailable"}, 503)


@app.route(route="v1/admin/banner-analytics", methods=["GET"])
def admin_banner_analytics(req):
    try:
        _, denied = _admin_user(req)
        if denied:
            return denied
        try:
            days = int(req.params.get("days") or 30)
        except (TypeError, ValueError):
            return response({"error": "invalid_days"}, 400)
        return response(banner_analytics_summary(days=days))
    except AuthUnavailable:
        return response({"error": "admin_auth_unavailable"}, 503)
    except AdminStorageUnavailable:
        return response({"available": False, "error": "admin_storage_unavailable"}, 503)



@app.route(route="v1/internal/tennis-raw-cache", methods=["GET", "POST"])
def internal_tennis_raw_cache(req):
    """Worker-token protected private raw cache, never public or canonical CDB."""
    if not _live_worker_token_ok(req):
        return response({"error": "forbidden"}, 403)
    from tbt.services.private_tennis_cache import (
        read as read_tennis_raw, claim as claim_tennis_raw,
        publish as publish_tennis_raw, abort as abort_tennis_raw,
        CacheStoreUnavailable,
    )
    from tbt.services.tennis_verified_cache_policy import PERMANENT

    def cache_age(value, kind):
        return PERMANENT if kind is not None and value == PERMANENT else float(value)

    try:
        if str(getattr(req, "method", "GET")).upper() == "GET":
            params = getattr(req, "params", {}) or {}
            kind = params.get("kind")
            result = read_tennis_raw(
                str(params.get("key", "")),
                max_age=cache_age(params.get("max_age", 0), kind),
                kind=kind,
            )
            if kind is not None:
                result["verified_cache_protocol"] = 2
        else:
            data = req.get_json()
            if not isinstance(data, dict):
                return response({"error": "invalid_cache_request"}, 400)
            action = data.get("action")
            key = data.get("key")
            owner = data.get("owner")
            if action == "claim":
                result = claim_tennis_raw(key, owner, max_age=data.get("max_age", 0), kind=data.get("kind"))
            elif action == "publish":
                result = publish_tennis_raw(
                    key, owner, data.get("payload"), data.get("parser_version", ""), kind=data.get("kind")
                )
            elif action == "abort":
                result = abort_tennis_raw(key, owner)
            else:
                return response({"error": "invalid_cache_action"}, 400)
        return response({"ok": True, **result})
    except (ValueError, TypeError):
        return response({"error": "invalid_cache_request"}, 400)
    except CacheStoreUnavailable:
        return response({"error": "private_cache_unavailable"}, 503)
    except Exception:
        logging.exception("Private Tennis API raw cache unavailable")
        return response({"error": "private_cache_unavailable"}, 503)


def _notify_added_tt(board, sport="tt"):
    """Best effort: a push problem must never block the published board."""
    from tbt.services import tt_push
    try:
        if not webpush_config()["enabled"]:
            return
        prefs = _reminder_table(PUSH_TABLE)
        from tbt.services.entitlements import effective_plan
        from tbt.services import handball_board, tt_board
        ui, plans = load_runtime_ui_config(), {}
        rule = (handball_board if sport == tt_push.HANDBALL else tt_board).sees

        def recheck(row):
            from tbt.services.auth import firebase_get_user
            current = _get_subscription_row(prefs, sport, row["RowKey"])
            if not current or dict(current) != dict(row):
                return None
            user = firebase_get_user(settings, current["user_id"])
            if (not user or not user.get("email_verified") or user.get("firebase_disabled")
                    or is_suspended(user)):
                return None
            account = public_account(user, cfg=settings, profile=_profile_for(user, required=True))
            if str(account.get("status")).lower() not in ("active", "lifetime"):
                return None
            plans[row["RowKey"]] = effective_plan(account)
            return _clean_subscription(_subscription_from_row(current))

        table = _reminder_table(offer_push.TABLE)
        if sport == tt_push.PARTITION:
            board = tt_push.with_priced(table, board, datetime.now(timezone.utc))
        result = tt_push.drain(
            table, board, now=datetime.now(timezone.utc),
            recipients=lambda: prefs.query_entities(query_filter=f"PartitionKey eq '{sport}'"),
            recheck=recheck, send=offer_push.transport, sport=sport,
            sees=lambda device, match: rule(ui, plans[device["RowKey"]], match))
        if result["attempts"]:
            logging.info("Added notices %s: %s", sport, result)
    except Exception:
        logging.warning("Added notices unavailable: %s", sport, exc_info=False)


@app.route(route="v1/tt-board", methods=["GET","POST"])
def tt_board(req):
    from tbt.services.tt_board import publisher, read_body, snapshot
    try:
        if req.method=="POST":
            token = req.headers.get("X-TTBT-Identity","")
            if not token or len(token)>10000:
                return response({"error":"invalid_request"},403)
            try:
                allowed = publisher(token)
            except Exception:
                allowed = False
            if not allowed:
                return response({"error":"forbidden"},403)
            try:
                board = read_body(req.get_body())
            except (ValueError,zlib.error):
                return response({"error":"invalid_request"},413)
            stored = snapshot(board)
            _notify_added_tt(stored)
            return response(stored)
        user = _verified_user(req)
        if not user:
            return response({"error":"unauthorized"},401)
        if not user.get("email_verified") or is_suspended(user):
            return response({"error":"forbidden"},403)
        account = public_account(user,cfg=settings,profile=_profile_for(user))
        if str(account.get("status")).lower() not in ("active","lifetime"):
            return response({"items":[]})
        from tbt.services.entitlements import effective_plan, _results_access_allowed, _results_history_hours
        from tbt.services.tt_board import card_rule, member_offer, results_view
        plan = effective_plan(account)
        ui = load_runtime_ui_config()
        offer,winner = card_rule(ui,"daily",plan),card_rule(ui,"winner",plan)
        if (req.params or {}).get("results")=="1":
            from tbt.services.tt_board import history_hours
            hours = history_hours(ui,plan,_results_history_hours(ui,plan))
            if not _results_access_allowed(ui,plan) or hours==0 or card_rule(ui,"results",plan)!="all":
                return response({"error":"results_access_denied"},403)
            from tbt.services import sport_exclusions
            from tbt.services.tt_board import with_added
            stored = sport_exclusions.without(with_added(snapshot(results=True)),"tt",sport_exclusions.load("tt"))
            return response(results_view(stored,datetime.now(timezone.utc),hours,offer=="all",winner=="all"))
        board = snapshot()
        return response(member_offer(board,(offer,winner)))
    except Exception:
        logging.warning("TT board unavailable")
        return response({"error":"tt_unavailable"},503)


@app.route(route="v1/handball-board", methods=["GET", "POST"])
def handball_board(req):
    from tbt.services.handball_board import publisher
    from tbt.services import handball_board as hb
    try:
        if req.method == "POST":
            token = req.headers.get("X-HBT-Identity", "")
            if not token or len(token) > 10000:
                return response({"error": "invalid_request"}, 403)
            try:
                allowed = publisher(token)
            except Exception:
                allowed = False
            if not allowed:
                return response({"error": "forbidden"}, 403)
            if len(req.get_body()) > 12000000:
                return response({"error": "invalid_request"}, 413)
            stored = hb.snapshot(req.get_json())
            _notify_added_tt(hb.added_board(stored, datetime.now(timezone.utc)), "hb")
            return response(stored)
        user = _verified_user(req)
        if not user:
            return response({"error": "unauthorized"}, 401)
        if not user.get("email_verified") or is_suspended(user):
            return response({"error": "forbidden"}, 403)
        account = public_account(user, cfg=settings, profile=_profile_for(user))
        if str(account.get("status")).lower() not in ("active", "lifetime"):
            return response({"cards": {}})
        from tbt.services.entitlements import effective_plan, _results_access_allowed, _results_history_hours
        plan, ui, now = effective_plan(account), load_runtime_ui_config(), datetime.now(timezone.utc)
        rules = {card: hb.card_rule(ui, card, plan) for card in hb.CARDS}
        if (req.params or {}).get("results") == "1":
            hours = hb.history_hours(ui, plan, _results_history_hours(ui, plan))
            if not _results_access_allowed(ui, plan) or hours == 0 or rules["results"] != "all":
                return response({"error": "results_access_denied"}, 403)
            from tbt.services import sport_exclusions
            stored = sport_exclusions.without(hb.snapshot(), "hb", sport_exclusions.load("hb"))
            return response(hb.results_view(stored, rules, now, hours))
        return response(hb.offer_view(hb.snapshot(), rules, now))
    except Exception:
        logging.warning("Handball board unavailable")
        return response({"error": "handball_unavailable"}, 503)
