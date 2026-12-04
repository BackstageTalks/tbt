"""Bratislava morning recovery. Dispatch only, never publish or remove locks."""
import argparse
from datetime import datetime, timedelta, time as wall_time
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.request import Request, urlopen

from morning_reliability import ZONE


def same_day(stamp, now):
    try:
        issued = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        return issued.tzinfo is not None and issued <= now and issued.astimezone(ZONE).date() == now.astimezone(ZONE).date()
    except (AttributeError, ValueError, TypeError):
        return False


def current_candidate(readback, now):
    return (same_day(readback.get("generated_at"), now) and readback.get("ready") is True
            and readback.get("betting_day") == now.astimezone(ZONE).date().isoformat()
            and readback.get("stale") is False)


def action(now, live, cached):
    local = now.astimezone(ZONE)
    if local.time() < wall_time(6, 50):
        return "wait"
    authority = live.get("offer_authority_keys") or {}
    if current_candidate(live, now) and any(authority.get(key) for key in ("top", "value", "aces")):
        return "published"
    if current_candidate(cached, now):
        return "deploy-current"
    return "force-refresh"


def alert(step, recovery):
    # Owner decision 29.11: no Telegram alerts; log-only warning in the run.
    print(f"::warning::BlinQ morning | {step} | {recovery}", file=sys.stderr)


def runs(workflow):
    repo = os.environ["GITHUB_REPOSITORY"]
    result = subprocess.run(["gh", "api", f"repos/{repo}/actions/workflows/{workflow}/runs?branch=main&event=workflow_dispatch&per_page=100"],
                            check=True, capture_output=True, timeout=30)
    return json.loads(result.stdout)["workflow_runs"]


def dispatch(workflow, title, fields, *, exclude=()):
    def exists():
        return any(str(r["id"]) not in exclude and r.get("display_title") == title for r in runs(workflow))
    args = ["gh", "workflow", "run", workflow, "--repo", os.environ["GITHUB_REPOSITORY"], "--ref", "main"]
    for field in fields:
        args.extend(["-f", field])
    if exists():
        return
    for attempt in range(3):
        result = subprocess.run(args, capture_output=True, text=True, timeout=45)
        if result.returncode == 0:
            return
        if not re.search(r"HTTP (?:409|422|5\d{2})\b", result.stderr) or re.search(
                r"unexpected inputs|required input|invalid input", result.stderr, re.I):
            raise RuntimeError("Workflow dispatch rejected")
        # A server error can follow acceptance. Check the exact correlation title before retry.
        for _ in range(3):
            time.sleep(2 ** (attempt + 1))
            if exists():
                return
    raise RuntimeError("Child dispatch failed after three attempts")


def live_readback():
    req = Request(os.environ["PUBLIC_BASE"].rstrip("/") + "/api/v1/internal/serving-readback",
                  headers={"X-Blinq-Worker-Token": os.environ["WORKER_TOKEN"], "Cache-Control": "no-cache"})
    with urlopen(req, timeout=15) as response:
        payload = json.load(response)
    if not isinstance(payload, dict) or "visible_counts" not in payload:
        raise ValueError("Invalid live readback")
    return payload


def verify_new_offer_starts(feed, ledger, now):
    """Reject an unsafe prepared generation without changing its signed rows."""
    from _bootstrap import ROOT  # register application imports for the CLI
    from tbt.services.publication import (
        PUBLICATION_CUTOFF_MINUTES, _MARKET_SECTION_KEYS, _issued_exact_market_row, _market_ledger_index,
        _market_row_before_cutoff, _issued_offer_keys, _offer_match_market, validate_issued_offer_preserved,
    )
    from offer_start_check import _selection_boundary

    issued = _market_ledger_index(ledger)
    day = now.astimezone(ZONE).date().isoformat()
    validate_issued_offer_preserved(feed, ledger, day)
    occupied = _issued_offer_keys(ledger, day)
    supplement = bool(occupied)
    # Legacy ledger entries can predate canonical match IDs on the cards.
    for key in dict.fromkeys(_MARKET_SECTION_KEYS.values()):
        rows = feed.get(key, [])
        if isinstance(rows, list):
            occupied.update(_offer_match_market(row) for row in rows
                            if isinstance(row, dict) and _issued_exact_market_row(row, key, issued))
    boundary = _selection_boundary(day)
    for key in dict.fromkeys(_MARKET_SECTION_KEYS.values()):
        rows = feed.get(key, [])
        if not isinstance(rows, list):
            raise RuntimeError("Invalid offer section before upload")
        for row in rows:
            if not isinstance(row, dict):
                raise RuntimeError("Invalid offer card before upload")
            if _issued_exact_market_row(row, key, issued):
                continue
            # At 05:45 the 06:01 selection boundary still applies. At
            # recovery time the current wall clock can be the tighter bound.
            source = issued.get(str(row.get("event_id") or "")) or {}
            schedules = [row]
            if any(source.get(field) for field in ("scheduled_at", "start_at", "start_time")):
                schedules.append(source)
            if not all(_market_row_before_cutoff(record, now, PUBLICATION_CUTOFF_MINUTES, selection_boundary=boundary)
                       for record in schedules):
                raise RuntimeError("New offer card blocked by start-time guard")
            market_key = _offer_match_market(row)
            if supplement and (not market_key or market_key in occupied):
                raise RuntimeError("Duplicate supplementary match and market before upload")
            occupied.add(market_key)
    return 0


def current_winner_prices(feed, now, ledger=None):
    from _bootstrap import ROOT
    from tbt.services.publication import _issued_exact_market_row, _market_ledger_index
    issued = _market_ledger_index(ledger or [])

    for field in ("top_daily_picks", "value_picks", "prime_picks"):
        for row in feed.get(field, []):
            if issued and _issued_exact_market_row(row, field, issued):
                continue
            bet = row.get("betting") or {}
            allowed = {1} if os.getenv("BLINQ_PROPLINE_WINNER_FALLBACK", "true").strip().lower() == "false" else {1, 2}
            if bet.get("provider_id") not in allowed:
                return False
            stamp = bet.get("odds_price_at") or bet.get("captured_at")
            try:
                if not timedelta(0) <= now - datetime.fromisoformat(stamp.replace("Z", "+00:00")) <= timedelta(hours=3):
                    return False
            except (TypeError, ValueError, AttributeError):
                return False
    return True


def cached_readback(now):
    from tbt.services.feed import sanitize_public_results, serving_artifact_readback
    with TemporaryDirectory() as directory:
        env = dict(os.environ, GH_TOKEN=os.environ["DATA_TOKEN"])
        proc = subprocess.run(["gh", "release", "download", "tbt-predictions-v1", "--repo", os.environ["DATA_REPO"],
                               "--pattern", "feed.json", "--dir", directory], env=env, capture_output=True, timeout=90)
        if proc.returncode:
            if b"no assets match" in proc.stderr.lower() or b"release not found" in proc.stderr.lower():
                return {}
            raise RuntimeError("Private candidate readback failed")
        path = Path(directory) / "feed.json"
        try:
            feed = json.loads(path.read_bytes())
            if not isinstance(feed, dict):
                return {}
            if not current_winner_prices(feed, now):
                return {}
            sanitize_public_results(feed)
            path.write_text(json.dumps(feed, allow_nan=False), encoding="utf-8")
            return serving_artifact_readback(path, now=now)
        except (ValueError, TypeError, AttributeError):
            print("::warning::Private feed failed content validation; selecting a full refresh")
            return {}


def confirmed_run(live, now):
    """A confirmed generation can legitimately have zero selected markets."""
    digest = live.get("file_sha256", "")
    if not current_candidate(live, now) or not re.fullmatch(r"[a-f0-9]{64}", digest):
        return False
    repo = os.environ["GITHUB_REPOSITORY"]
    for run in runs("data.yml"):
        if not (run.get("display_title", "").startswith("BlinQ morning refresh ")
                and same_day(run.get("created_at"), now)):
            continue
        name = f"morning-confirmed-{digest}-{int(run['run_attempt'])}"
        endpoint = f"repos/{repo}/actions/runs/{int(run['id'])}/artifacts?name={name}"
        raw = subprocess.check_output(["gh", "api", endpoint], timeout=20)
        if any(a["name"] == name and not a["expired"] for a in json.loads(raw)["artifacts"]):
            return True
    return False


def watchdog(*, deadline=False):
    now = datetime.now(ZONE)
    live = live_readback()
    decision = action(now, live, {})
    if decision in ("wait", "published") or confirmed_run(live, now):
        return
    if deadline:
        raise RuntimeError("07:30 deadline expired without confirmed publication")
    decision = action(now, live, cached_readback(now))
    key = "recovery-" + now.date().isoformat()
    alert("06:50 watchdog", decision)
    if decision == "deploy-current":
        dispatch("data.yml", "BlinQ morning refresh " + key,
                 ["mode=deploy-current", "max_requests=1", "morning_parent_run_id=" + key])
    else:
        dispatch("morning-refresh.yml", "BlinQ forced morning " + key,
                 ["force=true", "recovery_key=" + key])


def supervise(deadline=False):
    try:
        watchdog(deadline=deadline)
    except Exception as exc:
        alert("07:30 deadline" if deadline else "06:50 watchdog", "manual recovery required")
        raise RuntimeError("Morning recovery failed: " + type(exc).__name__) from None


def fresh(feed_path, now, ledger_path=Path(".cache/tbt/deploy-predictions/ledger.json")):
    """Validate the exact prepared file immediately before Azure upload."""
    feed = json.loads(Path(feed_path).read_bytes())
    if not ledger_path.is_file():
        raise RuntimeError("Missing recovery issuance ledger")
    ledger = json.loads(ledger_path.read_bytes())
    if not isinstance(ledger, list):
        raise RuntimeError("Invalid recovery issuance ledger")
    verify_new_offer_starts(feed, ledger, now)
    if not current_winner_prices(feed, now, ledger):
        raise SystemExit("Winner quotes need a guarded fresh generation")
    if not same_day(feed.get("generated_at"), now):
        raise SystemExit("Morning candidate is stale, future-dated or undated")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("watchdog", "deadline", "alert", "dispatch", "fresh"))
    parser.add_argument("args", nargs="*")
    opts = parser.parse_args()
    if opts.command == "alert":
        alert(*opts.args)
    elif opts.command == "dispatch":
        workflow, title, before, *fields = opts.args
        dispatch(workflow, title, fields, exclude=set(Path(before).read_text().splitlines()))
    elif opts.command == "fresh":
        fresh(Path(opts.args[0]), datetime.now(ZONE))
    else:
        supervise(deadline=opts.command == "deadline")
