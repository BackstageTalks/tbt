"""Standalone, standard-library AllSports metered client; no automatic fallback.
Vendor byte-identical in TTBT2/HBT2 when their approved cutover is prepared.
"""
import hashlib
import hmac
import json
import re
from urllib.request import build_opener, HTTPRedirectHandler, Request
from urllib.error import HTTPError

HOST = "allsportsapi2.p.rapidapi.com"
CONTROL = "https://blinq.is-cool.dev/api/v1/internal/allsports-quota/"
PREFIX = {"TTBT2": "/api/table-tennis/", "HBT2": "/api/handball/", "tbt": "/api/tennis/"}
NONCE = re.compile(r"[0-9a-f]{32}\Z")
PATH = re.compile(r"/[A-Za-z0-9_/-]+\Z")
QUOTA_HEADERS = ("x-ratelimit-requests-limit", "x-ratelimit-requests-remaining",
                 "x-ratelimit-requests-reset")
MAX_CONTROL_RESPONSE = 4096
MAX_PROVIDER_RESPONSE = 8 * 1024 * 1024


class Stop(RuntimeError):
    """Fixed safe reason; caller MUST stop entire run, not rotate account."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class AccountClient:
    def __init__(self, repo, alias, api_key, pepper, token, *, enabled=False, opener=None):
        self.enabled = enabled is True
        if (repo not in PREFIX or not isinstance(alias, str) or not alias or len(alias) > 64
                or not isinstance(api_key, str) or not api_key or not isinstance(pepper, bytes)
                or len(pepper) < 32 or not isinstance(token, str) or len(token) < 32):
            raise Stop("invalid_binding")
        self.repo, self.alias, self.key, self.token = repo, alias, api_key, token
        self.proof = hmac.new(pepper, (HOST + "\0" + api_key).encode(),
                              hashlib.sha256).hexdigest()
        self.opener = opener or build_opener(NoRedirect())
        self.failed = False

    def _control(self, action, **data):
        payload = {"alias": self.alias, "proof": self.proof, **data}
        req = Request(CONTROL + action, data=json.dumps(payload).encode(),
                      headers={"Authorization": "Bearer " + self.token,
                               "Content-Type": "application/json",
                               "Accept": "application/json"}, method="POST")
        try:
            with self.opener.open(req, timeout=15) as result:
                if result.status != 200:
                    raise Stop("control_denied")
                raw = result.read(MAX_CONTROL_RESPONSE + 1)
                if len(raw) > MAX_CONTROL_RESPONSE:
                    raise Stop("control_denied")
                reply = json.loads(raw)
                if not isinstance(reply, dict) or reply.get("ok") is not True:
                    raise Stop("control_denied")
                return reply
        except Exception:
            raise Stop("control_denied_or_uncertain") from None

    @staticmethod
    def _headers(raw):
        values = {}
        for name in QUOTA_HEADERS:
            value = raw.get(name)
            if isinstance(value, str) and len(value) <= 10:
                values[name] = value
        return values

    def get(self, path):
        if not self.enabled or self.failed:
            raise Stop("disabled_or_stopped")
        if (not isinstance(path, str) or not PATH.fullmatch(path)
                or not path.startswith(PREFIX[self.repo]) or "//" in path):
            self.failed = True
            raise Stop("invalid_provider_path")
        # No retry of reserve on denial or ambiguity. No other-key fallback.
        try:
            reply = self._control("reserve")
            nonce = reply.get("nonce")
            if not isinstance(nonce, str) or not NONCE.fullmatch(nonce):
                raise Stop("invalid_reservation")
        except Exception:
            self.failed = True
            raise Stop("reservation_failed") from None
        status, headers, raw = None, {}, None
        # Construct only exact host URL. A single physical GET follows reserve.
        try:
            req = Request("https://" + HOST + path,
                          headers={"x-rapidapi-key": self.key, "x-rapidapi-host": HOST,
                                   "Accept": "application/json"}, method="GET")
            with self.opener.open(req, timeout=60) as result:
                status = result.status
                headers = self._headers(result.headers)
                if status in (200, 204):
                    raw = result.read(MAX_PROVIDER_RESPONSE + 1)
                    if len(raw) > MAX_PROVIDER_RESPONSE:
                        raw = None
        except HTTPError as exc:
            status = exc.code
            try:
                headers = self._headers(exc.headers)
            except Exception:
                headers = {}
        except Exception:
            # Unknown transport/read state is a consumed attempt, never retry.
            status, headers, raw = None, {}, None
        try:
            receipt = self._control("finish", nonce=nonce, status=status, headers=headers)
            if receipt.get("status") != "observed" or status not in (200, 204) or raw is None:
                raise Stop("provider_or_receipt_failed")
        except Exception:
            self.failed = True
            raise Stop("provider_or_receipt_failed") from None
        return status, raw
