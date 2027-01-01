"""Optional durable per-subscription run grant. Unfinished grants stay spent."""
import blinq_quota as quota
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
        self.local = None
        self.limit = quota.CAP
        self.keep = 0
        self.used = 0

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
        now = int(self.clock())
        require(number(d["observed_at"], 10**10) <= now, "quota_clock")
        daily = number(d["daily_reset"],10**10)
        month = number(d["monthly_reset"],10**10)
        number(d["daily_remaining"],quota.CAP)
        number(d["monthly_remaining"],number(d["monthly_limit"],10**9))
        # Migrate legacy pending debits without ever refunding an unknown attempt.
        if d.get("pending") is not None:
            d["daily_remaining"] = 0
        if daily <= now:
            d.update(daily_remaining=quota.CAP,daily_reset=now+DAY,verify_daily=True)
        if month <= now:
            d.update(monthly_remaining=d["monthly_limit"],monthly_reset=now+32*DAY,verify_month=True)
        return s

    def available(self):
        d = self.local if self.local is not None else self._open().data
        if self.local is not None and self.clock() >= min(d["daily_reset"],d["monthly_reset"]):
            return 0
        return min(d["daily_remaining"],d["monthly_remaining"],self.limit-self.used+self.keep)

    def _save(self, s):
        try:
            s.save()
            sha, reread = s._read()
            require(sha == s.sha and reread == s.data, "quota_cas_readback")
        except (StateError, ValueError, KeyError, OSError):
            raise Hold("quota_cas_unavailable") from None

    def __call__(self):
        require(self.pending is None, "quota_unconfirmed")
        if self.local is None:
            s = self._open()
            d = s.data
            grant = min(self.limit, min(d["daily_remaining"],d["monthly_remaining"])-self.keep)
            require(grant > 0, "quota_clean_exhausted")
            local = dict(d)
            self.grant_id = str(self.nonce())
            d.update(grant_id=self.grant_id,pending=None,
                     daily_remaining=d["daily_remaining"]-grant,
                     monthly_remaining=d["monthly_remaining"]-grant)
            self._save(s)
            self.local = local
            self.limit = grant
        require(self.available()>self.keep, "quota_clean_exhausted")
        self.used += 1
        self.local["daily_remaining"] -= 1
        self.local["monthly_remaining"] -= 1
        self.pending = self.grant_id

    def confirm(self,response):
        require(self.pending is not None,"quota_receipt_without_reservation")
        now = int(self.clock())
        d = self.local
        h = response.headers
        try:
            proof = quota.window(h,now)
        except ValueError:
            raise Hold("quota_daily_receipt_drift") from None
        require(now < d["daily_reset"] and (d.get("verify_daily") or
                (proof["left"] == d["daily_remaining"] and abs(proof["reset"]-d["daily_reset"])<=TOLERANCE)),
                "quota_daily_receipt_drift")
        left = monthly(h,"remaining",d["monthly_limit"])
        seconds = monthly(h,"reset",32*DAY)
        require(monthly(h,"limit",10**9)==d["monthly_limit"] and left<d["monthly_limit"]
                and seconds>0 and now<d["monthly_reset"] and (d.get("verify_month") or
                (left==d["monthly_remaining"] and abs(now+seconds-d["monthly_reset"])<=TOLERANCE)),
                "quota_monthly_receipt_drift")
        d.update(daily_reset=proof["reset"],daily_remaining=proof["left"],monthly_reset=now+seconds,
                 monthly_remaining=left,observed_at=now,verify_daily=False,verify_month=False)
        self.pending=None

    def close(self):
        if self.local is None:
            return
        s=self.factory("matchstat-tennis-quota-"+self.alias)
        require(s.data.get("grant_id")==self.grant_id,"quota_grant_drift")
        if self.pending is not None:
            self.local["daily_remaining"]=0
        s.data.update(self.local,grant_id=self.grant_id,pending=None)
        self._save(s)
        self.local=None
