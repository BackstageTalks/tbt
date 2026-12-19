"""Private, best-effort GitHub runner ledger for actual RapidAPI attempts.

This does not reserve requests or touch the authoritative budget ledger. It
keeps only an allowlisted route template plus a numeric native event ID. The
caller must archive the spool through a separately verified private sink.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import stat
from collections import OrderedDict
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from uuid import uuid4

from .quota_clock import provider_day_start

MAX_ROWS = 50_000
_ENDPOINTS = (
    "/api/tennis/event/{event}",
    "/api/tennis/event/{event}/statistics",
    "/api/tennis/event/{event}/point-by-point",
    "/api/tennis/event/{event}/odds",
    "/api/tennis/event/{event}/odds/{id}/all",
    "/api/tennis/event/{event}/provider/{id}/winning-odds",
    "/api/tennis/event/{event}/graph/sequence",
    "/api/tennis/event/{event}/streak",
    "/api/tennis/event/{event}/win-probability",
    "/api/tennis/event/{token}/h2h",
    "/api/tennis/match/{token}/h2h",
    "/api/tennis/events/live",
    "/api/tennis/events/{date}",
    "/api/tennis/events/odds/{date}",
    "/api/tennis/events/odds/{period}",
    "/api/tennis/events/odds/featured/{id}",
    "/api/tennis/rankings/{tour}",
    "/api/tennis/ranking/{tour}/player/{id}/history",
    "/api/tennis/player/{id}",
    "/api/tennis/player/{id}/details",
    "/api/tennis/player/{id}/image",
    "/api/tennis/player/{id}/ranking-history",
    "/api/tennis/player/{id}/rankings",
    "/api/tennis/player/{id}/rankings/history",
    "/api/tennis/player/{id}/events/near",
    "/api/tennis/player/{id}/near-events",
    "/api/tennis/player/{id}/events/last/{id}",
    "/api/tennis/player/{id}/events/previous/{id}",
    "/api/tennis/player/{id}/events/next/{id}",
    "/api/tennis/player/{id}/events/singles/last/{id}",
    "/api/tennis/player/{id}/events/{id}/{id}",
    "/api/tennis/player/{id}/tournaments/last",
    "/api/tennis/team/{id}",
    "/api/tennis/team/{id}/events/{id}/{id}",
    "/api/tennis/team/{id}/year-statistics/{id}",
    "/api/tennis/calendar/{date}/categories",
    "/api/tennis/category/{id}/events/{date}",
    "/api/tennis/tournament/{id}",
    "/api/tennis/tournament/all/category/{id}",
    "/api/tennis/tournament/{id}/image",
    "/api/tennis/tournament/{id}/image/dark",
    "/api/tennis/tournament/{id}/season/{id}",
    "/api/tennis/tournament/{id}/seasons",
    "/api/tennis/tournament/{id}/season/{id}/cup-trees",
    "/api/tennis/tournament/{id}/season/{id}/events/last/{id}",
    "/api/tennis/tournament/{id}/season/{id}/venue/{id}/events/all/{id}",
    "/api/tennis/tournament/{id}/scheduled-events/{date}",
    "/api/tennis/tournament/{id}/schedules/{date}",
    "/api/tennis/scheduled-tournaments/{period}/page/{id}",
    "/api/calendar/season/{id}/{id}/days-with-events",
    "/api/odds/providers/SK/{token}",
    "/api/odds/season/{id}/provider/{id}/all",
)
_REPLACEMENTS = {
    "{event}": r"(?P<event>[0-9]{1,32})",
    "{id}": r"-?[0-9]{1,32}",
    "{date}": r"(?:[0-9]{1,4}(?:/[0-9]{1,4}){1,2}|[0-9]{4}-[0-9]{2}-[0-9]{2})",
    "{tour}": r"(?:atp|wta)",
    "{token}": r"[A-Za-z0-9_-]{1,64}",
    "{period}": r"(?:today|tomorrow|yesterday|live|upcoming|last|next)",
}


def _pattern(template):
    expression = re.escape(template)
    for name, value in _REPLACEMENTS.items():
        expression = expression.replace(re.escape(name), value)
    return re.compile(expression)


_ROUTES = tuple((template, _pattern(template)) for template in _ENDPOINTS)
_PROVIDER = {
    "tennisapi1.p.rapidapi.com": "tennisapi1",
    "allsportsapi2.p.rapidapi.com": "allsportsapi2",
    "tennis-api-atp-wta-itf.p.rapidapi.com": "tennis-api-atp-wta-itf",
    "tennis-live-api.p.rapidapi.com": "tennis-live-api",
    "tennis-predictions-api.p.rapidapi.com": "tennis-predictions-api",
}
_OTHER_PROVIDER = "other_rapidapi"
_UNKNOWN_ENDPOINT = "unclassified"
_NULL_COLUMNS = {"status", "event_id", "rate_limit_remaining", "missing_rate_limit_header"}
_OUTCOMES = {"empty", "data", "unchanged", "invalid_json", "http", "transport", "unknown"}
API_USAGE_ENDPOINTS = frozenset((*_ENDPOINTS, _UNKNOWN_ENDPOINT))
_SCHEMA = """
CREATE TABLE IF NOT EXISTS usage (
    id TEXT NOT NULL PRIMARY KEY, attempted_at TEXT NOT NULL, provider_day TEXT NOT NULL,
    workflow TEXT NOT NULL, run_id INTEGER NOT NULL, run_attempt INTEGER NOT NULL, job TEXT NOT NULL,
    provider TEXT NOT NULL, endpoint TEXT NOT NULL, event_id TEXT, status INTEGER,
    cache_hit INTEGER NOT NULL, outcome TEXT NOT NULL, rate_limit_remaining INTEGER,
    missing_rate_limit_header INTEGER
);
CREATE TABLE IF NOT EXISTS overflow (marked INTEGER NOT NULL UNIQUE);
"""
_COLUMNS = (
    "id", "attempted_at", "provider_day", "workflow", "run_id", "run_attempt", "job",
    "provider", "endpoint", "event_id", "status", "cache_hit", "outcome",
    "rate_limit_remaining", "missing_rate_limit_header",
)


def endpoint_identity(path: str) -> tuple[str, str | None]:
    # Do not keep arbitrary alphabetic segments, query fields, or raw URLs.
    for template, pattern in _ROUTES:
        match = pattern.fullmatch(path.split("?", 1)[0].rstrip("/"))
        if match:
            event = match.groupdict().get("event")
            return template, str(int(event)) if event is not None else None
    return _UNKNOWN_ENDPOINT, None


def payload_outcome(path: str, payload: object) -> str:
    """Distinguish a known provider response from an unknown payload shape."""
    route, _ = endpoint_identity(path)
    if payload is None or payload == {} or payload == []:
        return "empty"
    if isinstance(payload, dict) and (payload.get("error") or payload.get("success") is False):
        return "unknown"
    if path.endswith(("/statistics", "/point-by-point", "/all")):
        from ..services.hourly_http_metrics import usable_payload

        if usable_payload(path, payload):
            return "data"
        # Missing keys/malformed bodies are not evidence of empty data.
        if path.endswith("/statistics"):
            # Other periods without ALL data do not prove an empty response.
            periods = payload.get("statistics") if isinstance(payload, dict) else None
            if (periods == [] or isinstance(periods, list) and any(
                isinstance(row, dict) and row.get("period") == "ALL"
                and row.get("groups") == [] for row in periods
            )):
                return "empty"
        elif path.endswith("/point-by-point"):
            points = payload.get("pointByPoint") if isinstance(payload, dict) else payload
            if points == [] or isinstance(points, dict) and points.get("sets") == []:
                return "empty"
        elif isinstance(payload, dict) and payload.get("markets") == []:
            return "empty"
        return "unknown"
    for key in ("events", "categories", "rankings") if isinstance(payload, dict) else ():
        if isinstance(payload.get(key), list):
            return "data" if payload[key] else "empty"
    if route.startswith("/api/tennis/event/") and isinstance(payload, dict):
        if isinstance(payload.get("event"), dict):
            return "data" if payload["event"] else "empty"
    return "data" if isinstance(payload, list) else "unknown"


def _metadata_text(value, *, limit):
    return isinstance(value, str) and 0 < len(value) <= limit and value.isprintable()


def _positive_id(value):
    return isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,17}", value) is not None


def _safe_file(path: Path) -> None:
    mode = path.lstat().st_mode
    if not stat.S_ISREG(mode) or mode & 0o077:
        raise ValueError("API usage spool must be a private regular file")


# Each worker constructs a new UsageSpool. Serialize short local transactions
# across those instances, leaving cross-process exclusion to SQLite.
_LOCAL_WRITER = Lock()


class UsageSpool:
    """A bounded runner-local ledger; SQLite transactions serialize writers."""

    def __init__(self, path: Path, *, workflow: str, run_id: int, run_attempt: int, job: str):
        self.path = path
        self.workflow, self.run_id = workflow, run_id
        self.run_attempt, self.job = run_attempt, job
        self.disabled = False
        self._digest_key = os.urandom(16)
        self._last_fingerprints = OrderedDict()
        self._fingerprint_lock = Lock()
        # The runner can create this directory before any paid work. Refuse to
        # follow a symlink or reuse a group/world-readable SQLite file.
        fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        os.close(fd)
        _safe_file(path)
        with self._connect() as con:
            # executescript does not wrap its statements in a transaction.
            # Acquire the writer slot before reading/updating the schema, so
            # concurrent openers cannot race on a deferred lock upgrade.
            con.executescript("BEGIN IMMEDIATE;\n" + _SCHEMA)

    @contextmanager
    def _connect(self):
        # SQLite's Connection context manager commits but does not close.
        with _LOCAL_WRITER:
            con = sqlite3.connect(self.path, timeout=5.0)
            try:
                with con:
                    yield con
            finally:
                con.close()

    @classmethod
    def from_environment(cls):
        if os.getenv("GITHUB_ACTIONS", "").lower() != "true":
            return None
        raw, temp = os.getenv("BLINQ_API_USAGE_SPOOL"), os.getenv("RUNNER_TEMP")
        workflow, job = os.getenv("GITHUB_WORKFLOW"), os.getenv("GITHUB_JOB")
        run_id, attempt = os.getenv("GITHUB_RUN_ID"), os.getenv("GITHUB_RUN_ATTEMPT")
        if (not raw or not temp or not _metadata_text(workflow, limit=180)
                or not _metadata_text(job, limit=80) or not _positive_id(run_id)
                or not _positive_id(attempt)):
            return None
        path = Path(raw)
        if not path.is_absolute() or path.parent != Path(temp) or path.suffix != ".sqlite":
            return None
        try:
            return cls(path, workflow=workflow, run_id=int(run_id), run_attempt=int(attempt), job=job)
        except (OSError, sqlite3.Error, ValueError):
            return None

    def begin(self, path: str, host: str, *, cache_hit=False, now=None) -> str | None:
        if self.disabled:
            return None
        stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        endpoint, event_id = endpoint_identity(path)
        row_id = uuid4().hex
        try:
            with self._connect() as con:
                con.execute("BEGIN IMMEDIATE")
                if con.execute("SELECT COALESCE(MAX(rowid), 0) FROM usage").fetchone()[0] >= MAX_ROWS:
                    con.execute("INSERT OR IGNORE INTO overflow VALUES (1)")
                    self.disabled = True
                    return None
                con.execute(
                    "INSERT INTO usage VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, 'unknown', NULL, NULL)",
                    (row_id, stamp.isoformat(), provider_day_start(stamp).date().isoformat(),
                     self.workflow, self.run_id, self.run_attempt, self.job,
                     _PROVIDER.get(host.lower(), _OTHER_PROVIDER),
                     endpoint, event_id, int(cache_hit)),
                )
        except (OSError, sqlite3.Error):
            self._mark_incomplete()
            return None
        return row_id

    def _mark_incomplete(self):
        # A partial spool must never masquerade as full coverage. The sidecar
        # is deliberately zero bytes and never archived or logged.
        self.disabled = True
        try:
            fd = os.open(self.path.with_suffix(".incomplete"),
                         os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
            os.close(fd)
        except OSError:
            pass

    def finish(self, row_id, *, status=None, outcome="unknown", remaining=None, missing_header=None):
        if row_id is None:
            return
        try:
            with self._connect() as con:
                con.execute(
                    "UPDATE usage SET status=?, outcome=?, rate_limit_remaining=?, "
                    "missing_rate_limit_header=? WHERE id=? AND outcome='unknown' AND status IS NULL",
                    (status, outcome if outcome in _OUTCOMES else "unknown", _remaining(remaining),
                     missing_header, row_id),
                )
        except (OSError, sqlite3.Error):
            self._mark_incomplete()

    def detect_unchanged(self, host, path, params, content, outcome):
        """Mark exact repeated bytes for one request identity in this client only.

        Use ephemeral keyed digests, never archived. Unknown and failing
        responses do not enter this comparison, and cache hits are separate.
        """
        if self.disabled or outcome != "data" or not isinstance(content, bytes):
            return outcome
        try:
            identity = json.dumps([host, path, params or {}], sort_keys=True).encode()
        except (TypeError, ValueError):
            return outcome
        fingerprint = hashlib.blake2b(identity, key=self._digest_key, digest_size=16).digest()
        data = hashlib.blake2b(content, key=self._digest_key, digest_size=16).digest()
        with self._fingerprint_lock:
            previous = self._last_fingerprints.pop(fingerprint, None)
            self._last_fingerprints[fingerprint] = data
            if len(self._last_fingerprints) > 512:
                self._last_fingerprints.popitem(last=False)
        return "unchanged" if previous == data else outcome

    def cache(self, path: str, host: str, payload: object):
        self.finish(self.begin(path, host, cache_hit=True), outcome=payload_outcome(path, payload))


def _remaining(value):
    if isinstance(value, int) and not isinstance(value, bool):
        return value if 0 <= value <= 15_000 else None
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,5}", value.strip()):
        return _remaining(int(value))
    return None


def _verified_row(row):
    stamp = datetime.fromisoformat(row["attempted_at"])
    if (stamp.utcoffset() != timezone.utc.utcoffset(stamp)
            or row["provider_day"] != provider_day_start(stamp).date().isoformat()
            or re.fullmatch("[0-9a-f]{32}", row["id"]) is None
            or not _metadata_text(row["workflow"], limit=180)
            or not _metadata_text(row["job"], limit=80)
            or not _positive_id(str(row["run_id"])) or not _positive_id(str(row["run_attempt"]))
            or row["provider"] not in {*_PROVIDER.values(), _OTHER_PROVIDER}
            or row["endpoint"] not in API_USAGE_ENDPOINTS
            or row["outcome"] not in _OUTCOMES
            or row["cache_hit"] not in (0, 1)
            or row["missing_rate_limit_header"] not in (None, 0, 1)
            or (row["status"] is not None and not 100 <= row["status"] <= 599)
            or (row["event_id"] is not None and (
                "{event}" not in row["endpoint"] or re.fullmatch(r"[0-9]{1,32}", row["event_id"]) is None))
            or (row["rate_limit_remaining"] is not None and _remaining(row["rate_limit_remaining"]) is None)
            or (row["cache_hit"] and any(row[k] is not None for k in _NULL_COLUMNS - {"event_id"}))):
        raise ValueError("Invalid API usage ledger row")
    row["cache_hit"] = bool(row["cache_hit"])
    if row["missing_rate_limit_header"] is not None:
        row["missing_rate_limit_header"] = bool(row["missing_rate_limit_header"])
    return row


def read_usage(path: str | Path) -> list[dict]:
    """Read only fixed/validated fields; report incomplete spools as failures."""
    try:
        path = Path(path)
        if path.with_suffix(".incomplete").exists():
            raise ValueError("Incomplete API usage ledger")
        _safe_file(path)
        con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            if con.execute("SELECT 1 FROM overflow LIMIT 1").fetchone():
                raise ValueError("API usage ledger limit exceeded")
            rows = con.execute(
                f"SELECT {', '.join(_COLUMNS)} FROM usage ORDER BY attempted_at, id LIMIT ?",
                (MAX_ROWS + 1,),
            ).fetchall()
        finally:
            con.close()
        if len(rows) > MAX_ROWS:
            raise ValueError("API usage ledger limit exceeded")
        return [_verified_row(dict(zip(_COLUMNS, row))) for row in rows]
    except (OSError, sqlite3.Error, TypeError, ValueError):
        raise ValueError("Incomplete or invalid private API usage ledger") from None
