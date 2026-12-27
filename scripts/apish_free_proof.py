"""Fail-closed, opt-in manual credit proof. Never log the account payload."""
import datetime as dt
from dataclasses import dataclass
import httpx

ACCOUNT_URL = "https://api.api.sh/v1/account"


class Stop(Exception):
    """Account refused or exhausted: no further calls on it."""


class ProofError(RuntimeError):
    pass


class ReceiptError(RuntimeError):
    """Unknown/invalid receipt after a possible charged request; never retry."""


def integer(value, *, maximum=None):
    if type(value) is not int or value < 0 or (maximum is not None and value > maximum):
        raise ProofError("account_schema_or_balance")
    return value


def utc_reset(now):
    return dt.datetime(now.year + (now.month == 12), now.month % 12 + 1, 1, tzinfo=dt.timezone.utc)


def validate(payload, now):
    """Official /v1/account shape; reject any non-free balance or uncertain limit."""
    try:
        if payload["success"] is not True or payload["account"]["status"] != "active" or payload["account"]["unlimited"] is not False:
            raise ProofError("account_not_active_free")
        credits = payload["credits"]
        free = integer(credits["free"], maximum=1000)
        if integer(credits["total"], maximum=1000) != free or integer(credits["plan"]) or integer(credits["payg"]) or payload["plan"] is not None:
            raise ProofError("paid_or_mixed_balance")
        reset = dt.datetime.fromisoformat(credits["free_resets_at"].replace("Z", "+00:00"))
        if reset != utc_reset(now):
            raise ProofError("unexpected_free_reset")
        spend = payload["spend"]
        if spend["period"] != "UTC":
            raise ProofError("unexpected_spend_period")
        monthly = integer(spend["monthly_limit"], maximum=1000)
        used_month = integer(spend["this_month"])
        used_daily = integer(spend["today"])
        daily = spend["daily_limit"]
        if daily is not None:
            daily = integer(daily, maximum=1000)
        if used_daily > used_month:
            raise ProofError("inconsistent_spend")
        available = max(0, min(free, monthly - used_month, daily - used_daily if daily is not None else free))
        # Account API does not expose auto-top-up or key cap, so live mode
        # also needs an explicit owner free-only/no-concurrent-spending attestation.
        return {"free_credits": free, "monthly_headroom": max(0, monthly - used_month),
                "daily_headroom": max(0, daily - used_daily) if daily is not None else None,
                "free_room": available}
    except (KeyError, AttributeError, TypeError, ValueError, OverflowError):
        raise ProofError("account_schema_or_balance") from None


def account_proof(key, now, get=httpx.get):
    try:
        response = get(ACCOUNT_URL, headers={"x-api-key": key, "Accept": "application/json"},
                       timeout=30, follow_redirects=False)
        if response.status_code != 200:
            raise ProofError(f"account_http_{response.status_code}")
        if len(response.content) > 256_000 or response.headers.get("x-credits-used", "0") != "0":
            raise ProofError("account_response_untrusted")
        data = response.json()
        return validate(data, now.astimezone(dt.timezone.utc))
    except (httpx.HTTPError, ValueError):
        raise ProofError("account_transport_or_json") from None


@dataclass
class FreeMetered:
    remaining: int
    reset: dt.datetime
    transport: object
    clock: object

    def __call__(self, slot, path, params):
        if path != "matches" or self.remaining < 1 or self.clock().astimezone(dt.timezone.utc) >= self.reset:
            raise ReceiptError("free_proof_expired")
        try:
            response = self.transport(slot, path, params)
        except httpx.HTTPError:
            raise ReceiptError("unknown_transport") from None
        status = response.status_code
        if status in (401, 402, 403, 429):
            raise Stop(f"HTTP_{status}")
        if status not in (200, 404):
            raise ReceiptError("unknown_credit_receipt")
        if (response.headers.get("x-credits-used") != "1" or
                response.headers.get("x-credits-remaining") != str(self.remaining - 1)):
            raise ReceiptError("credit_receipt_mismatch")
        self.remaining -= 1
        if status == 404:
            return None, "HTTP_404"
        try:
            data = response.json()
        except ValueError:
            raise ReceiptError("bad_metered_json") from None
        if not isinstance(data, dict) or type(data.get("credits_used")) is not int or data["credits_used"] != 1 or data.get("success") is False:
            raise ReceiptError("bad_metered_receipt")
        return data, "ok"
