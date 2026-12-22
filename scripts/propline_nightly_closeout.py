#!/usr/bin/env python3
"""Research-only nightly tennis odds closeout (external dispatch, no cron).

Preserve the full board and the existing nearest-event detail pass for missing
props in independently verified private batches. Historical player statistics
belong to the separate, gain-gated harvest. No CDB access here.
"""
import base64
import gzip
import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from tbt.services.propline_live import ACCOUNT_STOPS, PropLineClient, supplemental_keys


def observe_quota(pool, response):
    if os.getenv("BLINQ_QUOTA_SAMPLE"):
        try:
            from tbt.providers.quota_sample import observe
            observe(pool, response)
        except ImportError:
            pass


API = "https://api.prop-line.com/v1"
REPO = os.getenv("TBT_DATA_REPOSITORY", "BackstageTalks/tbt-data")
ROOT = "research/propline_closeout"
TOKEN = os.getenv("TBT_DATA_GH_TOKEN", "")
MAX_CALLS = min(1000, max(0, int(os.getenv("CLOSEOUT_MAX_REQUESTS", "1000"))))
BATCH_SIZE = 25
# Night-only research: additional priced player and match totals, which
# Tennis API PRO's historical match stats do not supply as bookmaker lines.
SPECIAL_MARKETS = ("player_break_points_won", "total_tiebreaks", "total_aces",
                   "player_games_won")
MARKETS = SPECIAL_MARKETS + ("player_double_faults", "player_aces", "h2h",
                             "total_games", "totals", "total_sets", "spreads")


def odds_priority(market_keys):
    """Use scarce night closeout odds requests on rarer priced props first."""
    priority = (
        *SPECIAL_MARKETS, "player_double_faults", "player_aces",
        "h2h", "total_games", "totals", "total_sets", "spreads",
    )
    for index, key in enumerate(priority):
        if key in market_keys:
            return index
    return len(priority)


# Leave the existing headroom for the separate evening archive.
EVENING_ARCHIVE_REMAINING_RESERVE = int(os.getenv("PROPLINE_EVENING_RESERVE", "5"))
WAIT = 0.2  # Hard pacing: at most 5 attempted PropLine requests / second
STATE = {"calls": 0, "remaining": None, "reason": "", "batches": 0}
DATA = []


def now():
    return datetime.now(timezone.utc)


def allowed(t):
    # The cron sets the time. Kept out: the quota reset at 00:00 UTC and, until
    # 06:30 UTC, the fresh quota that the morning run needs.
    return 390 <= t.hour * 60 + t.minute < 1435


def blob_sha(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def github(path, method="GET", content=None, optional=False):
    req = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/contents/{path}", data=content,
        method=method, headers={"Authorization": "Bearer " + TOKEN,
          "Accept": "application/vnd.github+json",
          "X-GitHub-Api-Version": "2022-11-28",
          "Content-Type": "application/json"})
    # Retry bounded transient GitHub failures. PUT has a fixed create-only
    # path; on an uncertain result, save() verifies the exact blob digest.
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as exc:
            if optional and exc.code == 404:
                return None
            # 409: another writer moved the branch, nothing was stored. The repeated
            # body is identical, so GitHub still refuses to replace a newer file.
            if exc.code not in (409, 429, 500, 502, 503, 504) or attempt == 3:
                raise RuntimeError("GitHub persistence HTTP " + str(exc.code)) from None
        except (urllib.error.URLError, TimeoutError):
            if attempt == 3:
                raise RuntimeError("GitHub persistence transient network failure") from None
        time.sleep(min(4, 2 ** attempt))
    raise RuntimeError("GitHub persistence retry exhausted")


def save(day, runid):
    if not DATA:
        return
    n = STATE["batches"]
    filename = f"{runid}-batch-{n:04d}.json.gz"
    path = f"{ROOT}/{day}/{filename}"
    record = {"schema": 1, "day_utc": day, "run_id": runid,
              "records": DATA, "attempted_calls_at_save": STATE["calls"],
              "created_at_utc": now().isoformat(), "research_only": True}
    raw = gzip.compress(json.dumps(record, ensure_ascii=False, sort_keys=True).encode())
    Path("reports").mkdir(exist_ok=True)
    local = Path("reports") / filename
    local.write_bytes(raw)
    expected = blob_sha(raw)
    previous = github(path, optional=True)
    if previous is None:
        body = json.dumps({"message": "research: PropLine closeout batch",
                           "content": base64.b64encode(raw).decode()}).encode()
        try:
            github(path, method="PUT", content=body)
        except RuntimeError:
            pass  # Read-back decides whether an uncertain write succeeded.
    # A newly-created GitHub blob can briefly be invisible through Contents
    # API even after PUT succeeded; poll read-back but never accept mismatch.
    for attempt in range(5):
        result = github(path, optional=True)
        if result is not None:
            if result.get("sha") != expected or result.get("size") != len(raw):
                raise RuntimeError("Batch integrity/read-back FAILED: " + path)
            break
        if attempt < 4:
            time.sleep(min(4, attempt + 1))
    else:
        raise RuntimeError("Batch integrity/read-back FAILED: " + path)
    STATE["batches"] += 1
    print(json.dumps({"saved": path, "items": len(DATA),
                      "calls": STATE["calls"]}), flush=True)
    DATA.clear()


def flush_if_needed(day, runid):
    if len(DATA) >= BATCH_SIZE:
        save(day, runid)


class CloseoutClient(PropLineClient):
    """Reuse shared failover, with the night cutoff and archive reserve on each attempt."""

    def __init__(self, env):
        pool = supplemental_keys(env)
        primary = env.get("PROPL", "").strip()
        if primary:
            pool.append(("", primary))
        if not pool:
            raise RuntimeError("Missing PropLine accounts")
        self.labels = {key: "prop" + suffix for suffix, key in pool}
        first, *fallback = self.labels
        super().__init__(first, max_calls=MAX_CALLS, fallback_keys=fallback,
                         min_remaining=EVENING_ARCHIVE_REMAINING_RESERVE)

    def get(self, path, params=None):
        try:
            return super().get(path, params)
        except RuntimeError as exc:
            if str(exc) not in ACCOUNT_STOPS:
                raise
            STATE["reason"] = "accounts_exhausted"
            return None

    def _get_once(self, path, params):
        if self.calls >= self.max_calls:
            STATE["reason"] = "run_cap"
            return None
        if self.remaining is not None and self.remaining <= self.min_remaining:
            raise RuntimeError("PropLine daily quota reserve reached")
        time.sleep(WAIT)
        if not allowed(now()) or time.time() >= STATE.get("reset_at", float("inf")) - 300:
            STATE["reason"] = "quota_reset_cutoff"
            return None
        url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(url, headers={
            "X-API-Key": self.key, "Accept": "application/json",
            "User-Agent": "BlinQ-nightly-closeout/1"})
        self.calls += 1
        STATE.update(calls=self.calls, remaining=None)
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                observe_quota(self.labels[self.key], resp)
                remaining = resp.headers.get("X-Daily-Remaining")
                reset = resp.headers.get("X-Daily-Reset")
                if remaining is None or reset is None:
                    STATE["reason"] = "missing_quota_headers"
                    return None
                self.remaining = STATE["remaining"] = int(remaining)
                STATE["reset_at"] = min(int(reset), STATE.get("reset_at", int(reset)))
                if STATE["reset_at"] <= time.time():
                    STATE["reason"] = "provider_reset"
                    return None
                return json.load(resp)
        except urllib.error.HTTPError as exc:
            observe_quota(self.labels[self.key], exc)
            if exc.code in (401, 403, 429):
                raise RuntimeError(f"PropLine HTTP {exc.code}") from None
            STATE["reason"] = "provider_http_" + str(exc.code)
            return None
        except (urllib.error.URLError, TimeoutError):
            STATE["reason"] = "provider_network_error"
            return None


def unpack(data, names):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for name in names:
            if isinstance(data.get(name), list):
                return data[name]
    raise ValueError("Invalid provider list shape")


def collect():
    if not TOKEN or REPO != "BackstageTalks/tbt-data":
        raise RuntimeError("Private BlinQ archive required")
    client = CloseoutClient(os.environ)
    started = now()
    if not allowed(started):
        raise RuntimeError("Closeout refused: quota reset or morning run (23:55-06:30 UTC)")
    day = started.date().isoformat()
    runid = os.getenv("GITHUB_RUN_ID", str(int(started.timestamp())))
    try:
        bulk = client.get("/sports/tennis/odds", {"markets": ",".join(MARKETS)})
        if bulk is None:
            raise RuntimeError("Nightly board unavailable: " + STATE["reason"])
        prop_missing = []
        try:
            events = bulk if isinstance(bulk, list) else unpack(bulk, ("events", "data", "results"))
        except ValueError:
            events = []
        DATA.append({"stage": "odds_bulk", "captured_at_utc": now().isoformat(),
                     "requested_markets": list(MARKETS), "payload": bulk})
        future = 0
        for e in events:
            if not isinstance(e, dict):
                continue
            try:
                kickoff = datetime.fromisoformat(str(e.get("commence_time", "")).replace("Z", "+00:00"))
                if kickoff.tzinfo is None:
                    kickoff = kickoff.replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if kickoff > started:
                future += 1
                present = {m.get("key") for b in (e.get("bookmakers") or []) if isinstance(b, dict)
                           for m in (b.get("markets") or []) if isinstance(m, dict)}
                if not present & set(SPECIAL_MARKETS + ("player_aces", "player_double_faults")):
                    prop_missing.append((kickoff, str(e.get("id", ""))))
                DATA.append({"stage": "odds", "event_id": str(e.get("id", "")), "event": e,
                             "commence_time": kickoff.isoformat(),
                             "captured_at_utc": now().isoformat(),
                             "requested_markets": list(MARKETS), "odds": e,
                             "source": "bulk"})
        print(json.dumps({"bulk_odds_events": len(events), "future_events": future}), flush=True)
        flush_if_needed(day, runid)
        # Preserve the existing detail pass for future events lacking props.
        prop_missing.sort()
        for kickoff, eid in prop_missing[:100]:
            if STATE["reason"] or STATE["calls"] >= MAX_CALLS or not eid.isdigit():
                break
            detail = client.get(f"/sports/tennis/events/{eid}/odds", {"markets": ",".join(MARKETS)})
            if detail is None:
                break
            DATA.append({"stage": "odds", "event_id": eid, "commence_time": kickoff.isoformat(),
                         "captured_at_utc": now().isoformat(), "requested_markets": list(MARKETS),
                         "source": "event_detail", "odds": detail})
            flush_if_needed(day, runid)
        if not STATE["reason"]:
            STATE["reason"] = "useful_slate_exhausted"
    finally:
        save(day, runid)
        print(json.dumps({"summary": STATE, "records_pending": len(DATA)}), flush=True)


if __name__ == "__main__":
    collect()
