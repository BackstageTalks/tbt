"""Frozen ~24h-before Match Winner quotes ("T24") for the TOP Istota steam rule.

One RapidAPI call per run (/events/odds/{tomorrow}). The first quote seen for an
event is frozen; later runs only add new events. Stored as a small JSON file per
match date in the private tbt-data repo (odds_t24/YYYY-MM-DD.json). Read-only for
the selector: it only adds player{1,2}_t24_odds to match_winner_market.
"""
from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from .market_selection import decimal_odds

TZ = ZoneInfo("Europe/Bratislava")
GH_API = "https://api.github.com"


def parse_bulk(payload: Any) -> dict[str, list[float]]:
    """{event_id: [player1_odds, player2_odds]} from the bulk odds payload."""
    odds = payload.get("odds") if isinstance(payload, dict) else None
    out: dict[str, list[float]] = {}
    if not isinstance(odds, dict):
        return out
    for event_id, market in odds.items():
        choices = market.get("choices") if isinstance(market, dict) else None
        if not isinstance(choices, list):
            continue
        prices = {}
        for choice in choices:
            if not isinstance(choice, dict):
                continue
            name = str(choice.get("name") or "").strip()
            price = decimal_odds(choice.get("fractionalValue"))
            if name in ("1", "2") and price is not None:
                prices[name] = price
        if len(prices) == 2:
            out[str(event_id)] = [prices["1"], prices["2"]]
    return out


def merge_frozen(existing: dict[str, Any], fresh: dict[str, list[float]], captured_at: str) -> tuple[dict, int]:
    """First quote wins; only new events are added."""
    merged = dict(existing)
    added = 0
    for event_id, (o1, o2) in fresh.items():
        if event_id not in merged:
            merged[event_id] = [o1, o2, captured_at]
            added += 1
    return merged, added


def _gh(path: str, method: str = "GET", data: dict | None = None):
    token = os.getenv("TBT_DATA_GH_TOKEN", "").strip()
    repo = os.getenv("TBT_DATA_REPOSITORY", "BackstageTalks/tbt-data")
    if not token:
        raise RuntimeError("TBT_DATA_GH_TOKEN missing")
    req = urllib.request.Request(
        f"{GH_API}/repos/{repo}/contents/{path}", method=method,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                 "Content-Type": "application/json", "X-GitHub-Api-Version": "2022-11-28"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        if exc.code == 404 and method == "GET":
            return None
        raise


def _path(day: date) -> str:
    return f"odds_t24/{day.isoformat()}.json"


def load_day(day: date) -> tuple[dict, str | None]:
    found = _gh(_path(day))
    if not found:
        return {}, None
    return json.loads(base64.b64decode(found["content"])), found.get("sha")


def capture(client, now: datetime) -> dict:
    """Snapshot tomorrow's (Bratislava) board. Exactly one provider call."""
    day = now.astimezone(TZ).date() + timedelta(days=1)
    fresh = parse_bulk(client.events_with_odds_for_status_day(day))
    existing, sha = load_day(day)
    merged, added = merge_frozen(existing, fresh, now.isoformat())
    if added:
        body = {"message": f"odds_t24 {day} +{added}",
                "content": base64.b64encode(json.dumps(merged, separators=(",", ":")).encode()).decode()}
        if sha:
            body["sha"] = sha
        _gh(_path(day), "PUT", body)
        saved, _ = load_day(day)  # read-back
        if len(saved) != len(merged):
            raise RuntimeError("odds_t24 read-back mismatch")
    return {"day": day.isoformat(), "board": len(fresh), "added": added, "stored": len(merged)}


def attach_t24(predictions: list[dict], snapshots: dict[str, list]) -> int:
    """Add frozen quotes to each row's match_winner_market. Returns rows touched."""
    touched = 0
    for row in predictions or []:
        if not isinstance(row, dict):
            continue
        quote = snapshots.get(str(row.get("event_id") or ""))
        market = row.get("match_winner_market")
        if not quote or not isinstance(market, dict):
            continue
        market["player1_t24_odds"], market["player2_t24_odds"] = quote[0], quote[1]
        market["t24_captured_at"] = quote[2] if len(quote) > 2 else None
        touched += 1
    return touched


def load_for_predictions(predictions: list[dict]) -> dict[str, list]:
    days = set()
    for row in predictions or []:
        try:
            start = datetime.fromisoformat(str(row.get("scheduled_at")).replace("Z", "+00:00"))
            days.add(start.astimezone(TZ).date())
        except (TypeError, ValueError):
            continue
    out: dict[str, list] = {}
    for day in sorted(days):
        out.update(load_day(day)[0])
    return out
