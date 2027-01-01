"""Optional fail-closed private Matchstat quota ledger; no provider transport.

All Matchstat callers share one CAS file per *verified distinct* subscription
binding. A reservation is spent before transport and remains pending on any
uncertain result. Never seed or repair this proof from a paid request.
"""
import hashlib
import time
import uuid

from tennis_state import State, StateError

HOST = "tennis-api-atp-wta-itf.p.rapidapi.com"
ALIASES = ("primary", "B", "BT", "D", "K", "L", "M", "HBTBT", "TTTBT")
DAY = 86400
TOLERANCE = 45


class Hold(RuntimeError):
    """Fixed diagnostic only."""


def require(ok, label):
    if not ok:
        raise Hold(label)


def number(value, cap):
    require(type(value) is int and 0 <= value <= cap, "quota_invalid")
    return value


def header(headers, name, cap):
    raw = headers.get(name)
    require(isinstance(raw, str) and raw.isascii() and raw.isdecimal()
            and len(raw) <= 10, "quota_header_missing_or_invalid")
    return number(int(raw), cap)


def monthly(headers, suffix, cap):
    # RapidAPI documentation uses x-rate-limit; some clients emit x-ratelimit.
    names = [f"x-rate-limit-rapid-free-plans-hard-limit-{suffix}",
             f"x-ratelimit-rapid-free-plans-hard-limit-{suffix}"]
    present = [header(headers, n, cap) for n in names if headers.get(n) is not None]
    require(bool(present) and len(set(present)) == 1, "quota_monthly_header_missing_or_conflict")
    return present[0]


class WindowBudget:
    def __init__(self, alias, key, *, state=State, clock=time.time, nonce=uuid.uuid4):
        require(alias in ALIASES and isinstance(key, str) and bool(key.strip()), "quota_alias_invalid")
        self.alias, self.key_digest = alias, hashlib.sha256(key.strip().encode()).hexdigest()
        self.factory, self.clock, self.nonce = state, clock, nonce
        self.pending = None

    def _open(self):
        try:
            s = self.factory("matchstat-tennis-quota-" + self.alias)
        except (StateError, ValueError, KeyError, OSError):
            raise Hold("quota_private_state_unavailable") from None
        d = s.data
        require(s.sha is not None and isinstance(d, dict) and d.get("schema") == 1
                and d.get("host") == HOST and d.get("alias") == self.alias
                and d.get("key_sha256") == self.key_digest
                and d.get("free_hard_stop_verified") is True
                and d.get("distinct_subscription_verified") is True
                and d.get("monthly_scope") == "verified_subscription"
                and isinstance(d.get("entitlement_ref"), str) and bool(d["entitlement_ref"].strip())
                and len(d["entitlement_ref"]) <= 200
                and d.get("daily_limit") == 50 and type(d["daily_limit"]) is int,
                "quota_bootstrap_proof_missing")
        require("pending" in d and d["pending"] is None, "quota_uncertain_pending")
        now = int(self.clock())
        observed = number(d.get("observed_at"), 10**10)
        require(now - 2*DAY < observed <= now, "quota_observation_stale")
        daily_reset = number(d.get("daily_reset"), 10**10)
        month_reset = number(d.get("monthly_reset"), 10**10)
        month_limit = number(d.get("monthly_limit"), 10**9)
        require(month_limit > 0 and now < month_reset <= now + 32*DAY, "quota_monthly_reverify")
        number(d.get("monthly_remaining"), month_limit)
        number(d.get("daily_remaining"), 50)
        require(now - DAY < daily_reset <= now + DAY + TOLERANCE, "quota_daily_reverify")
        if now >= daily_reset:
            # Previously verified fixed daily reset, at most one elapsed window.
            # The next response must independently agree; no second attempt if it does not.
            d["daily_reset"] += DAY
            d["daily_remaining"] = 50
        return s

    def available(self):
        d = self._open().data
        return min(d["daily_remaining"], d["monthly_remaining"])

    def _save(self, s):
        try:
            s.save()
            sha, reread = s._read()
            require(sha == s.sha and reread == s.data, "quota_cas_readback")
        except (StateError, ValueError, KeyError, OSError):
            raise Hold("quota_cas_unavailable") from None

    def __call__(self):
        # Called by the existing GuardedRapidApiHttp immediately before transport.
        require(self.pending is None, "quota_uncertain_pending")
        s = self._open()
        d = s.data
        require(min(d["daily_remaining"], d["monthly_remaining"]) > 0, "quota_clean_exhausted")
        d["daily_remaining"] -= 1
        d["monthly_remaining"] -= 1
        pending = str(self.nonce())
        d["pending"] = pending
        self._save(s)
        self.pending = pending

    def confirm(self, response):
        # Auth/quota failures, malformed responses, unknown transport and missing
        # receipts leave the durable attempt pending. Never automatically refund.
        require(self.pending is not None, "quota_receipt_without_reservation")
        require(200 <= response.status_code < 300, "quota_http_failure")
        try:
            s = self.factory("matchstat-tennis-quota-" + self.alias)
        except (StateError, ValueError, KeyError, OSError):
            raise Hold("quota_private_state_unavailable") from None
        d = s.data
        require(d.get("pending") == self.pending and d.get("key_sha256") == self.key_digest,
                "quota_pending_drift")
        h, now = response.headers, int(self.clock())
        require(header(h, "x-ratelimit-requests-limit", 50) == 50
                and header(h, "x-ratelimit-requests-remaining", 50) == d["daily_remaining"]
                and abs(now + header(h, "x-ratelimit-requests-reset", DAY + TOLERANCE)
                        - d["daily_reset"]) <= TOLERANCE
                and now < d["daily_reset"],
                "quota_daily_receipt_drift")
        require(monthly(h, "limit", 10**9) == d["monthly_limit"]
                and monthly(h, "remaining", d["monthly_limit"]) == d["monthly_remaining"]
                and abs(now + monthly(h, "reset", 32*DAY) - d["monthly_reset"]) <= TOLERANCE
                and now < d["monthly_reset"], "quota_monthly_receipt_drift")
        d["pending"] = None
        d["observed_at"] = now
        self._save(s)
        self.pending = None

    def close(self):
        # Intentionally do not release an unresolved reservation.
        pass
