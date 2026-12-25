"""Firebase identity and BlinQ account access helpers.

Firebase Auth is the only runtime identity provider. Tennis history remains outside
the identity layer.
"""
from __future__ import annotations

import logging

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Lock
import time



_LOG = logging.getLogger("blinq.auth")
LAST_INIT_STAGE: dict = {}
_INIT_STAGES = {"sdk_import", "certificate_parse", "sdk_initialize"}


def _log_init_failure(stage: str) -> None:
    """Server-side log of an allowlisted category only: no key data or exception text."""
    if stage in _INIT_STAGES:
        LAST_INIT_STAGE["stage"] = stage
        _LOG.warning("BLINQ_AUTH_INIT_FAILURE stage=%s", stage)


class AuthUnavailable(RuntimeError):
    pass


PAID_PLANS = {"rookie", "pro", "elite", "legend", "goat"}
PLAN_LABELS = {
    "trial": "Rookie Trial",
    "expired": "Expired",
    "rookie": "Rookie",
    "pro": "PRO",
    "elite": "Elite",
    "legend": "Legend",
    "goat": "GOAT",
    "admin": "Admin",
}

_FIREBASE_APP = None
_FIREBASE_APP_LOCK = Lock()
_ACTIVITY_TOUCH_LOCK = Lock()
_ACTIVITY_TOUCHES: dict[str, float] = {}
_LOGIN_OBSERVATIONS: set[tuple[str, int]] = set()
# Activity and login statistics are written after identity is verified, off the
# request path: a member must not wait for analytics on every fresh sign-in.
_ACTIVITY_WRITER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="blinq-activity")


def _in_background(task, *args) -> None:
    _ACTIVITY_WRITER.submit(task, *args)


def request_authorization(headers):
    """Return the user bearer token without trusting SWA's rewritten Authorization header."""
    custom = str(headers.get("X-Blinq-Access-Token") or "").strip()
    if custom:
        return custom if custom.lower().startswith("bearer ") else f"Bearer {custom}"
    return headers.get("Authorization")


def firebase_configured(cfg) -> bool:
    return bool(
        str(getattr(cfg, "firebase_project_id", "") or "").strip()
        and str(getattr(cfg, "firebase_client_email", "") or "").strip()
        and str(getattr(cfg, "firebase_private_key", "") or "").strip()
    )


def auth_provider(cfg) -> str:
    return "firebase" if firebase_configured(cfg) else "none"


def _firebase_modules():
    try:
        import firebase_admin
        from firebase_admin import auth as firebase_auth
        from firebase_admin import credentials
    except ImportError as exc:  # pragma: no cover - production dependency guard
        _log_init_failure("sdk_import")
        raise AuthUnavailable("Firebase Admin SDK is not installed") from exc
    return firebase_admin, firebase_auth, credentials


def _normalized_private_key(cfg) -> str:
    value = str(getattr(cfg, "firebase_private_key", "") or "").strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"\"", "'"}:
        value = value[1:-1].strip()
    # Azure may store a PEM either with real newlines or escaped \n sequences.
    if "\\n" in value and "\n" not in value:
        value = value.replace("\\n", "\n")
    return value


def firebase_app(cfg):
    """Return a lazily initialized named Firebase Admin app."""
    global _FIREBASE_APP
    if _FIREBASE_APP is not None:
        return _FIREBASE_APP
    if not firebase_configured(cfg):
        raise AuthUnavailable("Firebase authentication is not configured")

    firebase_admin, _, credentials = _firebase_modules()
    with _FIREBASE_APP_LOCK:
        if _FIREBASE_APP is not None:
            return _FIREBASE_APP
        try:
            _FIREBASE_APP = firebase_admin.get_app("blinq")
            return _FIREBASE_APP
        except ValueError:
            pass

        info = {
            "type": "service_account",
            "project_id": str(cfg.firebase_project_id).strip(),
            "private_key": _normalized_private_key(cfg),
            "client_email": str(cfg.firebase_client_email).strip(),
            "token_uri": "https://oauth2.googleapis.com/token",
        }
        try:
            credential = credentials.Certificate(info)
        except Exception as exc:  # key/config errors must not leak details
            _log_init_failure("certificate_parse")
            raise AuthUnavailable("Firebase authentication is not configured correctly") from exc
        try:
            _FIREBASE_APP = firebase_admin.initialize_app(
                credential,
                {"projectId": str(cfg.firebase_project_id).strip()},
                name="blinq",
            )
        except Exception as exc:
            _log_init_failure("sdk_initialize")
            raise AuthUnavailable("Firebase authentication is not configured correctly") from exc
    return _FIREBASE_APP


def _millis_iso(value):
    try:
        millis = int(value)
    except (TypeError, ValueError):
        return None
    if millis <= 0:
        return None
    return datetime.fromtimestamp(millis / 1000, tz=timezone.utc).isoformat()


def firebase_user_to_dict(record) -> dict:
    """Normalize Firebase UserRecord to the internal BlinQ account shape."""
    claims = dict(getattr(record, "custom_claims", None) or {})
    metadata = getattr(record, "user_metadata", None)
    created_at = _millis_iso(getattr(metadata, "creation_timestamp", None))
    last_sign_in_at = _millis_iso(getattr(metadata, "last_sign_in_timestamp", None))
    display_name = str(getattr(record, "display_name", None) or "").strip()
    return {
        "id": str(getattr(record, "uid", "") or ""),
        "email": str(getattr(record, "email", None) or ""),
        "email_verified": bool(getattr(record, "email_verified", False)),
        "firebase_disabled": bool(getattr(record, "disabled", False)),
        "created_at": created_at,
        "last_sign_in_at": last_sign_in_at,
        "app_metadata": claims,
        "user_metadata": {
            "display_name": display_name,
            "name": display_name,
        },
    }


def firebase_get_user(cfg, user_id):
    user_id = str(user_id or "").strip()
    if not user_id or len(user_id) > 256:
        raise ValueError("Invalid user id")
    _, firebase_auth, _ = _firebase_modules()
    try:
        record = firebase_auth.get_user(user_id, app=firebase_app(cfg))
        return firebase_user_to_dict(record)
    except Exception as exc:
        user_not_found = getattr(firebase_auth, "UserNotFoundError", None)
        if isinstance(user_not_found, type) and isinstance(exc, user_not_found):
            return None
        raise AuthUnavailable("Identity service temporarily unavailable") from exc


def firebase_get_user_by_email(cfg, email):
    """Lookup a Firebase user by email without leaking provider exceptions."""
    normalized = str(email or "").strip().lower()
    if not normalized or "@" not in normalized or len(normalized) > 320:
        raise ValueError("Invalid email")
    _, firebase_auth, _ = _firebase_modules()
    try:
        record = firebase_auth.get_user_by_email(normalized, app=firebase_app(cfg))
        return firebase_user_to_dict(record)
    except Exception as exc:
        user_not_found = getattr(firebase_auth, "UserNotFoundError", None)
        if isinstance(user_not_found, type) and isinstance(exc, user_not_found):
            return None
        raise AuthUnavailable("Identity service temporarily unavailable") from exc


def _verify_firebase_user(token, cfg):
    _, firebase_auth, _ = _firebase_modules()
    try:
        decoded = firebase_auth.verify_id_token(token, app=firebase_app(cfg), check_revoked=True)
        user_id = str(decoded.get("uid") or decoded.get("sub") or "").strip()
        if not user_id:
            return None
        user = firebase_get_user(cfg, user_id)
        if user:
            user["_auth_time"] = decoded.get("auth_time")
        return user
    except Exception as exc:
        invalid_names = (
            "InvalidIdTokenError",
            "ExpiredIdTokenError",
            "RevokedIdTokenError",
            "UserDisabledError",
            "UserNotFoundError",
        )
        invalid_types = tuple(
            value
            for value in (getattr(firebase_auth, name, None) for name in invalid_names)
            if isinstance(value, type)
        )
        if invalid_types and isinstance(exc, invalid_types):
            return None
        if isinstance(exc, ValueError):
            return None
        if isinstance(exc, AuthUnavailable):
            raise
        raise AuthUnavailable("Identity service temporarily unavailable") from exc


def _touch_verified_activity(user_id: str) -> None:
    """Best-effort, throttled server activity marker for inactivity policy.

    One write per process/user/6h is enough to distinguish a genuinely active
    restored session from a dormant account without turning every API request
    into a storage write. Storage failures must never make authentication fail.
    """
    uid = str(user_id or "").strip()
    if not uid:
        return
    now_mono = time.monotonic()
    with _ACTIVITY_TOUCH_LOCK:
        previous = _ACTIVITY_TOUCHES.get(uid, 0.0)
        if now_mono - previous < 21600:
            return
        _ACTIVITY_TOUCHES[uid] = now_mono
    _in_background(_write_activity, uid)


def _write_activity(uid: str) -> None:
    try:
        from .account_storage import touch_account_activity
        touch_account_activity(uid)
    except Exception:
        # Activity is an operational signal, not an auth dependency. A failed
        # write merely keeps the older timestamp and is retried later.
        with _ACTIVITY_TOUCH_LOCK:
            _ACTIVITY_TOUCHES.pop(uid, None)


def _observe_login(user_id: str, auth_time: int) -> None:
    """Queue one idempotent login record per Firebase auth_time and process."""
    marker = (user_id, auth_time)
    with _ACTIVITY_TOUCH_LOCK:
        if marker in _LOGIN_OBSERVATIONS:
            return
        if len(_LOGIN_OBSERVATIONS) > 10000:
            _LOGIN_OBSERVATIONS.clear()
        _LOGIN_OBSERVATIONS.add(marker)
    _in_background(_write_login, marker)


def _write_login(marker: tuple[str, int]) -> None:
    try:
        from .login_metrics import record_login
        record_login(*marker)
    except Exception:
        # Analytics storage must never affect sign-in; retry on a later request.
        with _ACTIVITY_TOUCH_LOCK:
            _LOGIN_OBSERVATIONS.discard(marker)


def verify_user(authorization, cfg, client=None):
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    if not token or len(token) > 16384:
        return None
    if auth_provider(cfg) != "firebase":
        raise AuthUnavailable("Authentication is not configured")
    user = _verify_firebase_user(token, cfg)
    if user:
        _touch_verified_activity(user.get("id"))
        try:
            _observe_login(str(user.get("id") or ""), int(user.get("_auth_time") or 0))
        except Exception:
            pass  # Analytics must never block authentication.
    return user


def update_firebase_profile(cfg, user_id, payload):
    """Update Firebase-owned profile fields without touching authorization claims.

    Non-auth profile metadata (Telegram) is stored separately in Azure
    Table Storage by the API layer. Keeping this function claim-free prevents a
    profile save from racing with or overwriting plan/admin custom claims.
    """
    if not firebase_configured(cfg):
        raise AuthUnavailable("Firebase authentication is not configured")
    if not isinstance(payload, dict):
        raise ValueError("Invalid profile update")
    user_id = str(user_id or "").strip()
    if not user_id:
        raise ValueError("Invalid user id")

    display_name = str(payload.get("display_name") or "").strip()
    if len(display_name) > 80:
        raise ValueError("Display name is too long")

    _, firebase_auth, _ = _firebase_modules()
    app = firebase_app(cfg)
    try:
        if "display_name" in payload:
            firebase_auth.update_user(user_id, display_name=display_name or None, app=app)
        updated = firebase_auth.get_user(user_id, app=app)
        return firebase_user_to_dict(updated)
    except ValueError:
        raise
    except Exception as exc:
        raise AuthUnavailable("Identity service temporarily unavailable") from exc


def profile_claims(user) -> dict:
    """Read the tiny non-sensitive profile mirror stored in Firebase claims.

    Durable account storage remains preferred. These claims keep Telegram
    identity available when Azure Table/Firestore is temporarily unavailable.
    """
    app = (user or {}).get("app_metadata") or {}
    telegram = str(app.get("blinq_telegram_nick") or "").strip()[:33]
    return {
        "telegram_nick": telegram,
        "tg_private_member": bool(app.get("blinq_tg_private_member", False)),
        "payment_reference": "",
        "admin_note": "",
        "profile_updated_at": None,
        "access_metadata_updated_at": None,
        "admin_metadata_updated_at": None,
        "admin_metadata_updated_by": "",
        "storage_fallback": True,
    }


def mirror_profile_claims(cfg, user_id, payload):
    """Legacy compatibility shim; profile metadata is no longer written to claims.

    Firebase custom claims are the authorization boundary and are replaced as a
    whole object by the Admin SDK.  Mixing profile fields with role/plan/status
    writers can therefore roll back a concurrent access revocation.  Profile
    data now lives only in durable account metadata.  Existing legacy profile
    claims may still be read by :func:`profile_claims` during migration, but
    this helper deliberately performs no custom-claim write.
    """
    if not isinstance(payload, dict):
        raise ValueError("Invalid profile update")
    uid = str(user_id or "").strip()
    if not uid:
        raise ValueError("Invalid user id")
    _, firebase_auth, _ = _firebase_modules()
    app = firebase_app(cfg)
    try:
        return firebase_user_to_dict(firebase_auth.get_user(uid, app=app))
    except ValueError:
        raise
    except Exception as exc:
        raise AuthUnavailable("Identity service temporarily unavailable") from exc

def _parse_utc(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def is_suspended(user) -> bool:
    if not isinstance(user, dict):
        return False
    app = user.get("app_metadata") or {}
    return str(app.get("blinq_status") or "").strip().lower() == "suspended"


def is_admin(user, cfg=None):
    """Return whether an explicit server-issued admin claim is present."""
    if not isinstance(user, dict):
        return False
    app = user.get("app_metadata") or {}
    return str(app.get("role") or "").strip().lower() == "admin"


def account_access(user, *, cfg=None, now=None):
    """Resolve role/plan state from server-controlled membership metadata.

    ROOKIE is the permanent free base tier. It has no fixed expiry and is used for
    every ordinary account that has no explicit paid membership assignment. Paid
    tiers remain server-controlled; PRO/ELITE/LEGEND require a future expiration
    timestamp and GOAT uses the same finite-expiry contract. Legacy GOAT lifetime claims are grandfathered. An explicit expired/suspended ROOKIE claim
    is still respected so the optional inactivity worker can archive dormant free
    accounts without changing the default free-tier contract.
    """
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("account_access requires timezone-aware now")
    now = now.astimezone(timezone.utc)

    app = user.get("app_metadata") or {}
    admin = is_admin(user, cfg)
    assigned_plan = str(app.get("blinq_plan") or "").strip().lower()
    assigned_status = str(app.get("blinq_status") or "").strip().lower()
    expires_at = _parse_utc(app.get("blinq_expires_at"))

    # Suspension overrides every role, including admin. This makes revocation a
    # real kill-switch instead of a cosmetic account flag.
    if assigned_status == "suspended":
        return {
            "role": "user",
            "plan": assigned_plan if assigned_plan in PAID_PLANS else "rookie",
            "plan_label": PLAN_LABELS.get(assigned_plan, PLAN_LABELS["rookie"]),
            "status": "suspended",
            "expires_at": None if assigned_plan == "rookie" else (expires_at.isoformat() if expires_at else None),
            "trial_expires_at": None,
            "is_admin": False,
        }

    if admin:
        return {
            "role": "admin",
            "plan": "admin",
            "plan_label": PLAN_LABELS["admin"],
            "status": "active",
            "expires_at": None,
            "trial_expires_at": None,
            "is_admin": True,
        }

    # Explicitly archived free accounts remain expired until an admin reactivates
    # them. This is separate from the ordinary ROOKIE plan duration, which is
    # unlimited.
    if assigned_plan == "rookie" and assigned_status == "expired":
        return {
            "role": "user",
            "plan": "rookie",
            "plan_label": PLAN_LABELS["rookie"],
            "status": "expired",
            "expires_at": None,
            "trial_expires_at": None,
            "is_admin": False,
        }

    # ROOKIE never needs an expiration timestamp. Legacy 30-day ROOKIE claims
    # become unlimited automatically without a data migration.
    if assigned_plan == "rookie":
        return {
            "role": "user",
            "plan": "rookie",
            "plan_label": PLAN_LABELS["rookie"],
            "status": "active",
            "expires_at": None,
            "trial_expires_at": None,
            "is_admin": False,
        }

    if assigned_plan == "goat" and assigned_status == "lifetime":
        return {
            "role": "user",
            "plan": "goat",
            "plan_label": PLAN_LABELS["goat"],
            "status": "lifetime",
            "expires_at": None,
            "trial_expires_at": None,
            "is_admin": False,
        }

    # Access changes at the exact paid deadline, independent of the daily worker.
    # Preserve the Firebase identity and operational profile; only the effective
    # membership becomes the permanent free tier. Explicit suspension, admin and
    # grandfathered lifetime GOAT have already been handled above. A paid claim
    # missing a valid expiry remains expired (fail closed), not auto-converted.
    if (
        assigned_plan in {"pro", "elite", "legend", "goat"}
        and assigned_status in {"active", "expired"}
        and expires_at is not None
        and expires_at <= now
    ):
        return {
            "role": "user",
            "plan": "rookie",
            "plan_label": PLAN_LABELS["rookie"],
            "status": "active",
            "expires_at": None,
            "trial_expires_at": None,
            "is_admin": False,
        }

    if assigned_plan in {"pro", "elite", "legend", "goat"} and assigned_status == "active" and expires_at is not None and expires_at > now:
        return {
            "role": "user",
            "plan": assigned_plan,
            "plan_label": PLAN_LABELS[assigned_plan],
            "status": "active",
            "expires_at": expires_at.isoformat(),
            "trial_expires_at": None,
            "is_admin": False,
        }

    if assigned_plan in PAID_PLANS:
        return {
            "role": "user",
            "plan": assigned_plan,
            "plan_label": PLAN_LABELS[assigned_plan],
            "status": "expired",
            "expires_at": None if assigned_plan == "rookie" else (expires_at.isoformat() if expires_at else None),
            "trial_expires_at": None,
            "is_admin": False,
        }

    # No membership claim means the permanent free base tier, not a trial.
    return {
        "role": "user",
        "plan": "rookie",
        "plan_label": PLAN_LABELS["rookie"],
        "status": "active",
        "expires_at": None,
        "trial_expires_at": None,
        "is_admin": False,
    }


def public_account(user, *, cfg=None, now=None, profile=None, include_navigation=False):
    metadata = user.get("user_metadata") or {}
    access = account_access(user, cfg=cfg, now=now)
    # Advertising is no longer plan-gated. Every membership level follows the
    # same active-ad -> RSS/news -> BlinQ fallback policy in the web client.
    hide_ads_allowed = False
    hide_ads = False
    profile = profile if isinstance(profile, dict) else {}
    telegram_nick = str(profile.get("telegram_nick") or "").strip()[:33]
    return {
        "id": user["id"],
        "email": user.get("email", ""),
        "email_verified": bool(user.get("email_verified", False)),
        "name": str(telegram_nick or user.get("email") or "BlinQ Member")[:80],
        "created_at": user.get("created_at"),
        "last_sign_in_at": user.get("last_sign_in_at"),
        **access,
        "telegram_nick": telegram_nick,
        **({"navigation_preferences": profile.get("navigation_preferences")} if include_navigation else {}),
        "hide_ads_allowed": hide_ads_allowed,
        "hide_ads": hide_ads,
    }
