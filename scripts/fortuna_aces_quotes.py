"""Read an independently replayable Fortuna archive as the last real-odds fallback.

Only an unissued, model-selected player Aces O/U contract can be enriched.
The reader performs no bookmaker request and never changes the selected fixture,
player, direction, line, card order, serving model, or an existing issued price.
"""
from __future__ import annotations

import base64
from collections import Counter
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math
import re
import subprocess

from ace_working_odds import eligible_local_ace_projection, local_player_aces_ou
from fortuna_aces_capture import TZ, decode_source_html, is_detail_url, parse_detail
from propline_evening_quotes import _event_identity, _same_person, _stamp, _tokens

DATA_REPO = "BackstageTalks/tbt-data"
ARCHIVE_PREFIX = "research/fortuna-aces"
MAX_ARCHIVE_BYTES = 24 * 1024 * 1024
MAX_AGE = timedelta(hours=24)
_ARCHIVE_NAME = re.compile(r"fortuna-([0-9]{20}Z)-([0-9]+)-([0-9]+)\.json")
_ARCHIVE_CLOCK_FORMAT = "%Y%m%d%H%M%S%fZ"
_EVENT_ID = re.compile(r"ufo:mtch:[A-Za-z0-9_-]+")
_SHA = re.compile(r"[0-9a-f]{64}")
_REPLAY_FIELDS = (
    "provider", "event_id", "players", "scheduled_at", "captured_at",
    "source_url", "source_sha256", "market_groups_seen", "aces_markets",
)


def _integer(value, minimum=0, maximum=99):
    return type(value) is int and minimum <= value <= maximum


def _day(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _clock(now):
    return isinstance(now, datetime) and now.tzinfo is not None and now.utcoffset() is not None


def _betting_day(scheduled):
    local = scheduled.astimezone(TZ)
    return (local - timedelta(days=1) if local.hour < 6 else local).date().isoformat()


def _source_url(value):
    try:
        return isinstance(value, str) and is_detail_url(value)
    except ValueError:
        return False


def _pair_count(events):
    total = 0
    for event in events:
        if not isinstance(event, dict) or not isinstance(event.get("aces_markets"), list):
            return None
        for market in event["aces_markets"]:
            if (not isinstance(market, dict)
                    or not isinstance(market.get("verified_pairs"), list)):
                return None
            if market.get("kind") == "player_aces_ou":
                total += len(market["verified_pairs"])
    return total


def _valid_report(report, *, betting_day, now):
    """A partial, failed, stale, or incorrectly accounted scan is not usable."""
    if not _clock(now) or not _day(betting_day) or not isinstance(report, dict):
        return False
    if (report.get("schema"), report.get("source"), report.get("target_betting_day")) != (
            2, "public_fortuna_sk", betting_day):
        return False
    if any(type(report.get(key)) is not int or report[key] != 0 for key in (
            "cdb_writes", "published_picks_changed", "provider_paid_calls")):
        return False
    calls, catalogs, details = (report.get(key) for key in (
        "provider_requests", "catalog_requests", "detail_requests"))
    if (not _integer(calls, 1) or not _integer(catalogs, 1)
            or not _integer(details) or calls != catalogs + details
            or report.get("coverage_truncated") is not False
            or report.get("errors") != []):
        return False
    captured, completed = _stamp(report.get("captured_at")), _stamp(report.get("completed_at"))
    if (not captured or not completed or not captured <= completed <= now
            or not timedelta(0) <= now - captured <= MAX_AGE):
        return False
    events = report.get("events_in_target_window")
    count = report.get("exact_aces_pairs")
    if (not isinstance(events, list) or len(events) > details
            or type(count) is not int or count < 0 or _pair_count(events) != count):
        return False
    expected_status = "audited" if count else "no_exact_aces_market_available"
    return report.get("status") == expected_status


def validated_events(report, *, betting_day, now):
    """Reparse bounded original public HTML; never trust stored normalized prices."""
    if not _valid_report(report, betting_day=betting_day, now=now):
        return []
    first, last = _stamp(report["captured_at"]), _stamp(report["completed_at"])
    accepted = []
    for event in report["events_in_target_window"]:
        if not isinstance(event, dict) or event.get("provider") != "fortuna_sk":
            continue
        event_id = event.get("event_id")
        source_url, digest = event.get("source_url"), event.get("source_sha256")
        captured, scheduled = _stamp(event.get("captured_at")), _stamp(event.get("scheduled_at"))
        if (not isinstance(event_id, str) or not _EVENT_ID.fullmatch(event_id)
                or not isinstance(digest, str) or not _SHA.fullmatch(digest)
                or not _source_url(source_url)
                or not captured or not scheduled or not first <= captured <= last
                or captured >= scheduled or now >= scheduled
                or _betting_day(scheduled) != betting_day):
            continue
        players = event.get("players")
        if (not isinstance(players, list) or len(players) != 2
                or not all(isinstance(p, str) and len(_tokens(p)) >= 2 for p in players)
                or _tokens(players[0]) == _tokens(players[1])):
            continue
        try:
            html = decode_source_html(event)
            if hashlib.sha256(html.encode("utf-8")).hexdigest() != digest:
                continue
            replay = parse_detail(html, source_url, captured)
        except (OSError, EOFError, ValueError, TypeError, KeyError, OverflowError):
            continue
        if any(replay.get(key) != event.get(key) for key in _REPLAY_FIELDS):
            continue
        accepted.append(event)
    # A duplicated native ID or exact fixture cannot be resolved by list order.
    # Even a corrupted duplicate invalidates the identity; do not silently
    # choose the one record whose raw evidence still replays.
    ids = Counter(e.get("event_id") for e in report["events_in_target_window"]
                  if isinstance(e.get("event_id"), str))
    signatures = Counter(_fixture_signature(e) for e in report["events_in_target_window"])
    return [e for e in accepted if ids[e["event_id"]] == 1
            and signatures[_fixture_signature(e)] == 1]


def _fixture_signature(event):
    players, scheduled = event.get("players"), _stamp(event.get("scheduled_at"))
    if (not isinstance(players, list) or len(players) != 2 or not scheduled
            or not all(isinstance(p, str) for p in players)):
        return None
    return (tuple(sorted(tuple(_tokens(p)) for p in players)), scheduled)


def _decode_content(item, runner):
    if not isinstance(item, dict):
        return None
    if item.get("size") is not None and (
            type(item["size"]) is not int or not 0 < item["size"] <= MAX_ARCHIVE_BYTES):
        return None
    if item.get("encoding") == "none":
        sha = item.get("sha")
        if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
            return None
        item = json.loads(runner(["gh", "api", f"repos/{DATA_REPO}/git/blobs/{sha}"]))
    if not isinstance(item, dict) or item.get("encoding") != "base64":
        return None
    content = item.get("content")
    # Bound before decoding, and permit only GitHub's base64 line wrapping.
    if not isinstance(content, str) or len(content) > MAX_ARCHIVE_BYTES * 2:
        return None
    raw = base64.b64decode("".join(content.split()), validate=True)
    return raw if 0 < len(raw) <= MAX_ARCHIVE_BYTES else None


def load_evening_report(*, betting_day, now, repo=DATA_REPO, runner=None):
    """Read only the newest capture; an empty/new invalid capture invalidates old odds.

    Choosing an older positive snapshot after a newer empty/failed snapshot would
    resurrect a bookmaker market that may have been removed or suspended.
    The filename records UTC completion time before the run/attempt identity:
    a rerun of an older Actions run can be the newest actual observation.
    """
    if repo != DATA_REPO or not _day(betting_day) or not _clock(now):
        return None, "invalid_source"
    runner = runner or (lambda args: subprocess.check_output(args, timeout=20))
    path = f"repos/{repo}/contents/{ARCHIVE_PREFIX}/{betting_day}"
    try:
        entries = json.loads(runner(["gh", "api", path]))
        if not isinstance(entries, list):
            return None, "invalid_directory"
        candidates = [item for item in entries if isinstance(item, dict)
                      and item.get("type") == "file"
                      and _ARCHIVE_NAME.fullmatch(str(item.get("name") or ""))]
        if not candidates:
            return None, "no_evening_snapshot"
        def observation_order(item):
            terminal, run_id, attempt = _ARCHIVE_NAME.fullmatch(item["name"]).groups()
            return terminal, int(run_id), int(attempt)

        newest = max(candidates, key=observation_order)
        source = json.loads(runner(["gh", "api", path + "/" + newest["name"]]))
        raw = _decode_content(source, runner)
        if raw is None:
            return None, "invalid_latest_snapshot"
        report = json.loads(raw)
        # The ordering claim must match the report, not an arbitrary filename.
        # Startup failures may only have captured_at; they still invalidate
        # prior positive odds and are rejected by _valid_report below.
        if not isinstance(report, dict):
            return None, "invalid_latest_snapshot"
        terminal = _stamp(report.get("completed_at") or report.get("captured_at"))
        if (not terminal or terminal.strftime(_ARCHIVE_CLOCK_FORMAT)
                != _ARCHIVE_NAME.fullmatch(newest["name"])[1]):
            return None, "invalid_latest_snapshot"
        if not _valid_report(report, betting_day=betting_day, now=now):
            return None, "invalid_latest_snapshot"
        return report, "loaded"
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        return None, "unavailable:" + type(exc).__name__


def _price(value):
    if isinstance(value, bool):
        return None
    try:
        price = float(value)
        return price if math.isfinite(price) and 1.01 <= price <= 100 else None
    except (TypeError, ValueError, OverflowError):
        return None


def _half_line(value):
    if isinstance(value, bool):
        return None
    try:
        line = float(value)
        return line if math.isfinite(line) and 0.5 <= line <= 99.5 and line % 1 == 0.5 else None
    except (TypeError, ValueError, OverflowError):
        return None


def _card_identity(event, row, now):
    if not isinstance(row, dict) or row.get("market") != "aces":
        return None
    p1, p2 = row.get("player1"), row.get("player2")
    scheduled = _stamp(row.get("scheduled_at"))
    if (not isinstance(p1, dict) or not isinstance(p2, dict)
            or str(p1.get("id") or "") == str(p2.get("id") or "")
            or not row.get("event_id") or not scheduled or now >= scheduled):
        return None
    return _event_identity(event, row)


def _model_contract(row):
    if not eligible_local_ace_projection(row):
        return None
    # Preserve an explicit issuer contract, including UNDER. A partial or
    # incompatible explicit contract must not fall back to a different line.
    if (row.get("market_line") is not None or row.get("ou_side")
            or row.get("price_contract") == "player_total_ou"):
        if (row.get("price_contract") != "player_total_ou"
                or _half_line(row.get("market_line")) is None
                or row.get("ou_side") not in ("over", "under")):
            return None
        return deepcopy(row)
    if row.get("price_contract") not in (None, ""):
        return None
    return local_player_aces_ou(row)


def attach_prices(ace_picks, report, *, now, betting_day):
    """Preserve model choice and already priced cards; attach one exact O/U pair."""
    events = validated_events(report, betting_day=betting_day, now=now)
    rows = list(ace_picks)
    stats = {"source": "fortuna_aces_archive", "eligible_events": len(events),
             "matched_aces": 0, "ambiguous_fixtures": 0, "ambiguous_market": 0,
             "unmatched_aces": 0, "unverified_most_aces_attached": 0}
    if not _clock(now):
        return deepcopy(rows), stats
    counts = Counter(str(r.get("event_id") or "") for r in rows
                     if isinstance(r, dict) and r.get("market") == "aces")
    links = [[(e, mapping) for e in events
              if (mapping := _card_identity(e, row, now)) is not None] for row in rows]
    reverse = Counter(e["event_id"] for linked in links for e, _ in linked)
    result = []
    for row, fixtures in zip(rows, links):
        original = deepcopy(row)
        if (not isinstance(row, dict) or row.get("market") != "aces"
                or row.get("price_status") != "projection_only"
                or row.get("odds") is not None or row.get("issued_at")
                or row.get("published_at") or row.get("publication_status") == "published"):
            result.append(original)
            continue
        contract = _model_contract(row)
        if contract is None:
            result.append(original)
            stats["unmatched_aces"] += 1
            continue
        if (len(fixtures) != 1 or counts[str(row.get("event_id") or "")] != 1
                or reverse[fixtures[0][0]["event_id"]] != 1):
            result.append(original)
            stats["ambiguous_fixtures" if fixtures else "unmatched_aces"] += 1
            continue
        event, mapping = fixtures[0]
        players = (row["player1"], row["player2"])
        selected_id = str(row.get("selection_id") or "")
        slots = [i for i, player in enumerate(players) if str(player.get("id") or "") == selected_id]
        if len(slots) != 1:
            result.append(original)
            stats["unmatched_aces"] += 1
            continue
        slot = slots[0]
        source_player = event["players"][next(i for i, mapped in mapping.items() if mapped == slot)]
        offered = []
        for market in event["aces_markets"]:
            if market.get("kind") != "player_aces_ou":
                continue
            for pair in market.get("verified_pairs") or []:
                if (not isinstance(pair, dict)
                        or not _same_person(pair.get("player"), source_player)
                        or not _same_person(pair.get("player"), players[slot]["name"])
                        or _half_line(pair.get("line")) != _half_line(contract["market_line"])):
                    continue
                over, under = _price(pair.get("over")), _price(pair.get("under"))
                option_ids = (pair.get("over_option_id"), pair.get("under_option_id"))
                if (over is None or under is None or not str(pair.get("market_id") or "").strip()
                        or not all(isinstance(v, str) and v.strip() for v in option_ids)
                        or option_ids[0] == option_ids[1]):
                    continue
                offered.append((market, pair, over if contract["ou_side"] == "over" else under))
        if len(offered) != 1:
            result.append(original)
            stats["ambiguous_market" if offered else "unmatched_aces"] += 1
            continue
        market, pair, price = offered[0]
        if price < 1.50 or price == 2.0:
            result.append(original)
            stats["unmatched_aces"] += 1
            continue
        updated = deepcopy(contract)
        updated.update({
            "odds": price, "price_status": "priced_projection", "provider_id": 4,
            "captured_at": event["captured_at"], "odds_source": "fortuna_sk",
            "odds_bookmaker": "Fortuna SK", "odds_provider_event_id": event["event_id"],
            "odds_market_name": market["market_name"], "odds_market_id": pair["market_id"],
            "odds_source_url": event["source_url"], "odds_source_sha256": event["source_sha256"],
            "odds_scheduled_at": event["scheduled_at"],
            "odds_contract_version": "ace_df_real_api_v1", "price_contract": "player_total_ou",
            "odds_pair": {"over": _price(pair["over"]), "under": _price(pair["under"])},
            "odds_over_option_id": pair["over_option_id"],
            "odds_under_option_id": pair["under_option_id"],
        })
        result.append(updated)
        stats["matched_aces"] += 1
    return result, stats
