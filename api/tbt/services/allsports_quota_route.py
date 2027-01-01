"""Default-OFF central AllSports budget control plane; no provider access."""
import hmac
import json
import os
import time

from ..providers import allsports_research_quota as quota

MAX_BODY = 4096
TOKENS = {"TTBT2": "ALLSPORTS_QUOTA_TOKEN_TTBT2",
          "HBT2": "ALLSPORTS_QUOTA_TOKEN_HBT2", "tbt": "ALLSPORTS_QUOTA_TOKEN_TBT"}
HEADER_NAMES = {"x-ratelimit-requests-limit", "x-ratelimit-requests-remaining",
                "x-ratelimit-requests-reset"}


def enabled(env):
    return (env.get("ALLSPORTS_SHARED_QUOTA_ENABLED") == "true"
            and env.get("ALLSPORTS_SHARED_QUOTA_MIGRATION_READY") == "true")


def authorized_repo(env, header):
    tokens = {name: env.get(var, "") for name, var in TOKENS.items()}
    # A missing, short or duplicate token is a configuration error, not fallback.
    if any(not isinstance(x, str) or len(x) < 32 for x in tokens.values()) or len(set(tokens.values())) != len(tokens):
        raise quota.Denied("auth_unavailable")
    if not isinstance(header, str) or not header.startswith("Bearer "):
        raise quota.Denied("forbidden")
    supplied = header[7:]
    for name, secret in tokens.items():
        if hmac.compare_digest(supplied.encode(), secret.encode()):
            return name
    raise quota.Denied("forbidden")


def registry_from_config(env):
    try:
        rows = json.loads(env["ALLSPORTS_SHARED_QUOTA_REGISTRY"])
        if not isinstance(rows, list) or not 1 <= len(rows) <= 27:
            raise ValueError
        registry = {}
        for item in rows:
            if set(item) != {"repo", "alias", "account", "fingerprint"}:
                raise ValueError
            key = item["repo"], item["alias"]
            if key in registry:
                raise ValueError
            registry[key] = item["account"], item["fingerprint"]
        # Validate all entries (the pure module rejects conflicting fingerprints).
        first = next(iter(registry))
        quota.account(registry, *first, registry[first][1])
        return registry
    except Exception:
        raise quota.Denied("invalid_registry") from None


def handle(action, body, auth, env, store_factory, clock=lambda: int(time.time())):
    """Transport-independent handler. No storage initialization if disabled/auth fails."""
    if not enabled(env):
        return 503, {"error": "shared_allsports_quota_disabled"}
    try:
        repo = authorized_repo(env, auth)
    except quota.Denied:
        return 403, {"error": "forbidden"}
    if not isinstance(body, dict):
        return 400, {"error": "invalid_request"}
    common = {"alias", "proof"}
    expected = common if action == "reserve" else common | {"nonce", "status", "headers"}
    if action not in ("reserve", "finish") or set(body) != expected:
        return 400, {"error": "invalid_request"}
    if (not isinstance(body["alias"], str) or len(body["alias"]) > 64
            or not isinstance(body["proof"], str) or not quota.HEX.fullmatch(body["proof"])):
        return 400, {"error": "invalid_request"}
    if action == "finish":
        headers = body["headers"]
        if (not isinstance(body["nonce"], str) or not quota.NONCE.fullmatch(body["nonce"])
                or (body["status"] is not None and
                    (type(body["status"]) is not int or not 100 <= body["status"] <= 599))
                or not isinstance(headers, dict) or set(headers) - HEADER_NAMES
                or any(not isinstance(v, str) or len(v) > 10 for v in headers.values())):
            return 400, {"error": "invalid_request"}
    try:
        registry = registry_from_config(env)
        quota.account(registry, repo, body["alias"], body["proof"])
        core = quota.ResearchQuota(registry, store_factory(), enabled=True, clock=clock)
        if action == "reserve":
            nonce = core.reserve(repo, body["alias"], body["proof"])
            return 200, {"ok": True, "nonce": nonce}
        result = core.finish(repo, body["alias"], body["proof"], body["nonce"],
                             body["status"], body["headers"])
        if result.get("status") != "observed":
            return 409, {"error": "quota_held"}
        return 200, {"ok": True, "status": "observed"}
    except quota.Denied:
        return 409, {"error": "quota_denied"}
    except Exception:
        return 503, {"error": "quota_unavailable"}


def azure_store():
    from azure.core import MatchConditions
    from ..services.admin_storage import _table
    # Deliberately separate partition and same central storage table.
    return quota.AzureAccountStore(_table("BlinQApiBudget"), MatchConditions.IfNotModified)


def http_handler(req, action, response):
    if not enabled(os.environ):
        out = response({"error": "shared_allsports_quota_disabled"}, 503)
        out.headers["Cache-Control"] = "no-store"
        return out
    try:
        authorized_repo(os.environ, req.headers.get("Authorization"))
    except quota.Denied:
        out = response({"error": "forbidden"}, 403)
        out.headers["Cache-Control"] = "no-store"
        return out
    try:
        raw = req.get_body()
        if len(raw) > MAX_BODY:
            raise ValueError
        body = json.loads(raw)
        status, payload = handle(action, body, req.headers.get("Authorization"),
                                 os.environ, azure_store)
    except Exception:
        status, payload = 400, {"error": "invalid_request"}
    out = response(payload, status)
    out.headers["Cache-Control"] = "no-store"
    return out

def migration_candidates(registry, observations, *, now, legacy_stop_verified,
                         gateway_monthly_verified, bandwidth_verified):
    """Pure staging plan only, never creates/overwrites storage rows.

    Caller must authenticate observed account/subscription identity and dashboard
    receipts separately. Incomplete proof cannot be patched by a local reset.
    """
    if (legacy_stop_verified is not True or gateway_monthly_verified is not True
            or bandwidth_verified is not True or type(now) is not int):
        raise quota.Denied("migration_unverified")
    try:
        first = next(iter(registry))
        quota.account(registry, *first, registry[first][1])
        slots = {item[0] for item in registry.values()}
        if not isinstance(observations, dict) or set(observations) != slots:
            raise ValueError
        out = {}
        for slot, item in observations.items():
            if (not isinstance(item, dict) or set(item) != {"limit", "remaining", "reset_at", "observed_at"}
                    or type(item["observed_at"]) is not int
                    or not 0 <= now - item["observed_at"] <= 900
                    or type(item["reset_at"]) is not int
                    or not quota.RESET_MARGIN < item["reset_at"] - now <= 86401):
                raise ValueError
            row = {k:v for k,v in item.items() if k != "observed_at"}
            row.update(schema=1, status="observed")
            if not quota.valid_observation(row):
                raise ValueError
            out[slot] = row
        return out
    except Exception:
        raise quota.Denied("migration_unverified") from None
