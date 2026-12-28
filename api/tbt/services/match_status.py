"""Lightweight post-start status refresh for BlinQ daily prediction rows.

The public prediction feed is immutable between full data refreshes, but users do
not need to wait for that refresh to see a finished match.  This module performs
an inexpensive runtime-only reconciliation against the tennis provider:

* pre-start rows remain silent in the UI;
* scheduled rows are shown as STARTED by the browser once their start time passes;
* a small hourly worker checks only unresolved, already-started fixtures;
* settled fixtures are persisted as win / loss / retired and are never re-queried.

No model probabilities, odds, publication commitments or historical training data
are changed here.
"""
from __future__ import annotations

from copy import deepcopy
import math
from datetime import datetime, timedelta, timezone
import re
import time
from typing import Any
from zoneinfo import ZoneInfo

from tbt.services.bracket_observations import collect_bracket_events
from tbt.services.actual_start_receipts import (explicit, update as update_actual_start_receipt,
                                               clean_map as clean_actual_start_receipts, reconcile_rows, _mark_loss as mark_actual_start_incomplete)

TERMINAL_STATUSES = {"win", "loss", "retired", "void"}

def _explicitly_nonterminal_status(value: Any) -> bool:
    """Never settle live fixtures from an early/incomplete winnerCode."""
    status = str(value or "").strip().lower()
    return status.startswith((
        "inprogress", "in progress", "notstarted", "not started",
        "scheduled", "ongoing", "live", "suspended", "interrupted", "paused",
    ))

def verified_terminal_statuses(snapshot_statuses: Any) -> dict[str, dict[str, Any]]:
    """Fail closed when an older persisted winner was actually still live.

    This read-side guard prevents stale wrong results/KPI values between a
    runtime deployment and the next successful external scheduler check.
    The worker retains the raw prior snapshot to recheck and repair it.
    """
    if not isinstance(snapshot_statuses, dict):
        return {}
    return {
        str(event_id): row
        for event_id, row in snapshot_statuses.items()
        if isinstance(row, dict)
        and str(row.get("status") or "").strip().lower() in TERMINAL_STATUSES
        and not _explicitly_nonterminal_status(row.get("provider_status"))
    }


_PUBLIC_MATCH_WINNER_KEYS = (
    "top200_picks",
    "prime_picks",
    "top_daily_picks",
    "value_picks",
    "doubles_picks",
)
_PUBLIC_PROJECTION_KEYS = ("ace_picks", "sg_picks")
_PROJECTION_MARKETS = {"aces", "most_aces", "double_faults", "sets", "games"}
LEGACY_PENDING_CARRY_HOURS = 48

# Only confirmed public market rows are retained across the 06:00 boundary.
# Never carry generic model-board predictions, historical Results or stale prices.
ISSUED_ROLLOVER_SECTIONS = (
    "top_daily_picks", "prime_picks", "value_picks",
    "doubles_picks", "ace_picks", "sg_picks",
)
ISSUED_ROLLOVER_HOURS = 72
# The 72h verified-issuance window may span several daily 06:00 releases.
# Keep a bounded full set; never silently discard confirmed receipts on rollover.
ISSUED_ROLLOVER_LIMIT = 600


def confirmed_rollover_rows(
    feed: dict[str, Any], authority: dict[str, Any] | None,
    prior: dict[str, Any] | None = None, *, now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Preserve ONLY exact serving-authorized market commitments for late settlement.

    The immutable serving receipt is checked at capture time, then each compact
    saved row is identity-checked again on read. Never construct an O/U threshold
    or an odds value from the changed next-day feed.
    """
    import json
    import hashlib
    from .feed import _betting_day_key
    from .issued_authority import row_authority_key

    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    lower = now - timedelta(hours=ISSUED_ROLLOVER_HOURS)
    upper = now + timedelta(hours=36)
    current_day = _betting_day_key(now)
    exact: dict[tuple[str, str], dict[str, Any]] = {}

    def include(entry: Any) -> None:
        if not isinstance(entry, dict) or entry.get("confirmed_only") is not True:
            return
        section = str(entry.get("section") or "")
        row = entry.get("row")
        day = str(entry.get("betting_day") or "")
        receipt = str(entry.get("receipt_key") or "")
        payload_sha256 = str(entry.get("payload_sha256") or "")
        generated = _parse_time(entry.get("generated_at"))
        if section not in ISSUED_ROLLOVER_SECTIONS or not isinstance(row, dict):
            return
        scheduled = _parse_time(row.get("scheduled_at") or row.get("date"))
        if (scheduled is None or generated is None or not (lower <= scheduled <= upper)
                or generated >= scheduled):
            return
        if _betting_day_key(scheduled) != day or _betting_day_key(generated) != day:
            return
        eid = _event_id(row)
        p1, p2 = _player_id(row, "player1"), _player_id(row, "player2")
        if not eid or not p1 or not p2 or p1 == p2:
            return
        try:
            row_bytes = json.dumps(
                row, ensure_ascii=False, sort_keys=True, allow_nan=False,
                separators=(",", ":"),
            ).encode("utf-8")
            if (row_authority_key(row, section) != receipt
                    or hashlib.sha256(row_bytes).hexdigest() != payload_sha256):
                return
        except (ValueError, TypeError):
            return
        if len(json.dumps(entry, ensure_ascii=False, separators=(",", ":"))) > 20_000:
            return
        identity = (section, receipt)
        if identity in exact and exact[identity] != entry:
            # Conflicting supposed receipts are not merged or scored.
            exact.pop(identity)
            return
        exact[identity] = deepcopy(entry)

    for stored in (prior or {}).get("rollover_issued_rows") or []:
        include(stored)
    authorized = (
        isinstance(authority, dict)
        and authority.get("confirmed_only") is True
        and authority.get("betting_day") == current_day
        and isinstance(authority.get("keys"), list)
    )
    generated_at = _parse_time(feed.get("generated_at"))
    if authorized and generated_at and _betting_day_key(generated_at) == current_day:
        approved = set(authority["keys"])
        for section in ISSUED_ROLLOVER_SECTIONS:
            for row in feed.get(section) or []:
                if not isinstance(row, dict):
                    continue
                try:
                    receipt = row_authority_key(row, section)
                except (ValueError, TypeError):
                    continue
                if receipt in approved:
                    include({
                        "confirmed_only": True,
                        "receipt_key": receipt,
                        "payload_sha256": hashlib.sha256(
                            json.dumps(
                                row, ensure_ascii=False, sort_keys=True,
                                allow_nan=False, separators=(",", ":"),
                            ).encode("utf-8")
                        ).hexdigest(),
                        "betting_day": current_day,
                        "generated_at": str(feed["generated_at"]),
                        "section": section,
                        "row": row,
                    })
    if len(exact) > ISSUED_ROLLOVER_LIMIT:
        raise ValueError("Confirmed rollover issuance exceeds safe row limit")
    return [exact[key] for key in sorted(exact)]


def feed_with_issued_rollover(
    feed: dict[str, Any], entries: list[dict[str, Any]], *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Worker-only, never served as tomorrow's member offers."""
    from .feed import _betting_day_key
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    day = _betting_day_key(now)
    combined = dict(feed)
    for entry in entries:
        if entry["betting_day"] == day:
            continue
        section = entry["section"]
        row = deepcopy(entry["row"])
        existing = combined.get(section) or []
        # A reused provider event ID with changed identity must not be merged.
        if any(_event_id(other) == _event_id(row) for other in existing):
            continue
        row["_issued_rollover_generated_at"] = entry["generated_at"]
        combined[section] = [*existing, row]
    return combined



def _current_betting_day_bounds(now: datetime) -> tuple[datetime, datetime]:
    """Return the active 06:00 Europe/Bratislava betting-day UTC bounds."""
    local_now = now.astimezone(ZoneInfo("Europe/Bratislava"))
    start_local = local_now.replace(hour=6, minute=0, second=0, microsecond=0)
    if local_now < start_local:
        start_local -= timedelta(days=1)
    end_local = start_local + timedelta(days=1)
    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)


def _scheduled_in_current_betting_day(row: dict[str, Any], now: datetime) -> bool:
    scheduled = _parse_time(row.get("scheduled_at") or row.get("date"))
    if scheduled is None:
        return False
    start, end = _current_betting_day_bounds(now)
    return start <= scheduled < end


def _event_id(row: Any) -> str:
    if not isinstance(row, dict):
        return ""
    return str(row.get("event_id") or row.get("id") or row.get("match_id") or "").strip()


def _parse_time(value: Any) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        moment = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def _selection_id(row: dict[str, Any]) -> str:
    betting = row.get("betting") if isinstance(row.get("betting"), dict) else {}
    return str(
        betting.get("selection_id")
        or row.get("winner_id")
        or row.get("selection_id")
        or ""
    ).strip()


def _player_id(row: dict[str, Any], key: str) -> str:
    player = row.get(key) if isinstance(row.get(key), dict) else {}
    return str(player.get("id") or "").strip()


def deployed_priced_projection(row: dict[str, Any], feed: dict[str, Any]) -> dict[str, Any] | None:
    """Recover an immutable, already-served priced projection without a nested ledger.

    Daily serving rows can carry the complete frozen bookmaker contract while
    the private publication ledger is stored separately. A public row is enough
    evidence ONLY if both its quote capture and the serving feed generation
    strictly precede the match. Never turn arbitrary model-board projections
    or post-start captures into published Results.
    """
    if (
        not isinstance(row, dict) or not isinstance(feed, dict)
        or row.get("excluded_reason") or row.get("market_publications")
        or str(row.get("publication_status") or "published").lower() != "published"
        or str(row.get("price_status") or "").lower() != "priced_projection"
    ):
        return None
    # An exact frozen BlinQ Most Aces price is a regular issued 1u bet.
    # Unlike bookmaker prices it has no fictitious provider capture timestamp.
    # Authenticate its source, price calculation, two-player contract and
    # original pre-start serving generation before deriving a result overlay.
    if str(row.get("market") or "").lower() == "most_aces":
        from .most_aces_pricing import (
            verified_frozen_local_most_aces_odds,
            verified_api_pro_most_aces_odds,
        )
        local = verified_frozen_local_most_aces_odds(row)
        external = verified_api_pro_most_aces_odds(row) if local is None else None
        odds = local if local is not None else external
        if (odds is None or row.get("price_contract") != "player_superiority"
                or row.get("market_line") not in (None, "")
                or row.get("ou_side") not in (None, "")):
            return None
        scheduled = _parse_time(row.get("scheduled_at") or row.get("date"))
        issued = _parse_time(row.get("issued_at") or feed.get("generated_at"))
        p1, p2 = _player_id(row, "player1"), _player_id(row, "player2")
        selected = str(row.get("selection_id") or "")
        if (scheduled is None or issued is None or not issued < scheduled
                or not p1 or not p2 or p1 == p2 or selected not in {p1, p2}):
            return None
        return {
            "section": "ace_winner", "market": "most_aces",
            "selection_id": selected,
            "selection": row.get("selection") or row.get("pick"),
            "issued_at": issued.isoformat(),
            "publication_status": "published",
            "runtime_publication_evidence": "deployed_daily_offer_row",
            "price_status": "priced_projection",
            "price_contract": "player_superiority",
            "odds": odds,
            "odds_source": row.get("odds_source"),
            "odds_bookmaker": row.get("odds_bookmaker"),
            "price_basis": row.get("price_basis"),
            "odds_contract_version": row.get("odds_contract_version"),
            "captured_at": row.get("captured_at"),
            "provider_id": row.get("provider_id"),
            "publication_key": row.get("publication_key"),
            "projection": row.get("projection"),
            "opponent_projection": row.get("opponent_projection"),
            "projection_scope": row.get("projection_scope") or "player",
            "projection_metric": "most_aces",
            "data_depth": row.get("data_depth"),
        }
    scheduled = _parse_time(row.get("scheduled_at") or row.get("date"))
    issued = _parse_time(row.get("issued_at") or feed.get("generated_at"))
    captured = _parse_time(row.get("captured_at"))
    if not scheduled or not issued or not captured or not (captured <= issued < scheduled):
        return None
    try:
        odds = float(row.get("odds"))
        provider_id = int(row.get("provider_id"))
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(odds) or odds < 1.5 or provider_id <= 0:
        return None

    raw_market = str(row.get("market") or row.get("projection_metric") or "").lower()
    market = {"ace": "aces", "double-faults": "double_faults"}.get(raw_market, raw_market)
    sections = {"aces": "ace", "double_faults": "double_faults",
                "sets": "sets", "games": "games"}
    if market not in sections:
        return None
    p1, p2 = _player_id(row, "player1"), _player_id(row, "player2")
    if not p1 or not p2 or p1 == p2:
        return None

    selection_text = str(row.get("selection") or row.get("pick") or "").strip()
    match = re.search(r"\b(over|under)\s+(\d+(?:[.,]\d+)?)\b", selection_text, re.I)
    published_side = match.group(1).lower() if match else ""
    published_line = float(match.group(2).replace(",", ".")) if match else None
    betting = row.get("betting") if isinstance(row.get("betting"), dict) else {}
    raw_side = str(
        row.get("side") or row.get("prediction_side") or row.get("selection_side")
        or row.get("projection_direction") or betting.get("side") or ""
    ).strip().lower()
    sides = {"o": "over", "high": "over", "above": "over", "higher": "over",
             "u": "under", "low": "under", "below": "under", "lower": "under"}
    side = sides.get(raw_side, raw_side) if raw_side else published_side
    if side not in {"over", "under"} or (published_side and side != published_side):
        return None

    line = None
    for raw in (
        row.get("line"), row.get("market_line"), row.get("betting_line"),
        row.get("bookmaker_line"), row.get("over_under_line"), row.get("total_line"),
        row.get("threshold"), betting.get("line"), betting.get("market_line"),
        published_line,
    ):
        if raw is None or raw == "":
            continue
        try:
            candidate = float(str(raw).replace(",", "."))
        except (TypeError, ValueError):
            continue
        if math.isfinite(candidate) and candidate > 0:
            line = candidate
            break
    if line is None or (published_line is not None and abs(line - published_line) > 0.0001):
        return None

    source_selection = str(
        betting.get("selection_id") or row.get("projection_subject_id")
        or row.get("selection_id") or ""
    ).strip()
    if market in {"aces", "double_faults"}:
        if source_selection not in {p1, p2}:
            return None
        selection_id = source_selection
    elif market == "sets":
        selection_id = f"sets:{side}:{line:g}"
    else:
        selection_id = f"games:{'high' if side == 'over' else 'low'}"

    pub = {
        "section": sections[market], "market": market, "selection_id": selection_id,
        "selection": selection_text, "issued_at": issued.isoformat(),
        "publication_status": "published",
        "runtime_publication_evidence": "deployed_daily_offer_row",
        "price_status": "priced_projection", "odds": odds,
        "provider_id": provider_id, "captured_at": captured.isoformat(),
        "projection_scope": row.get("projection_scope") or (
            "player" if market in {"aces", "most_aces", "double_faults"} else "match_total"
        ),
        "projection_metric": market,
    }
    for name in ("projection", "data_depth", "model_probability", "betting_day",
                 "opponent_projection", "publication_key"):
        if row.get(name) is not None:
            pub[name] = deepcopy(row[name])
    if market in {"aces", "double_faults"}:
        pub.update(price_contract="player_total_ou", ou_side=side, market_line=line)
    elif market == "games":
        pub.update(projection_direction="high" if side == "over" else "low",
                   reference_projection=line)
    return pub



def published_ace_statistic_targets(feed: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Identify only issued Aces/DF offers eligible for terminal provider stats.

    Production can serve priced projections as flat daily rows rather than
    embedded market_publications. Recover those via the *same* frozen-contract
    validation used by runtime Results; otherwise the retirement collector
    would never request their actual aces.
    """
    targets: dict[str, dict[str, Any]] = {}
    if not isinstance(feed, dict):
        return targets
    for row in feed.get("ace_picks") or []:
        if not isinstance(row, dict) or row.get("excluded_reason"):
            continue
        eid = _event_id(row)
        scheduled = _parse_time(row.get("scheduled_at") or row.get("date"))
        p1, p2 = _player_id(row, "player1"), _player_id(row, "player2")
        if not eid or scheduled is None or not p1 or not p2 or p1 == p2:
            continue
        supplied = row.get("market_publications")
        if isinstance(supplied, list) and supplied:
            publications = [p for p in supplied if isinstance(p, dict)]
        else:
            deployed = deployed_priced_projection(row, feed)
            publications = [deployed] if deployed is not None else []
        markets: set[str] = set()
        for pub in publications:
            if not isinstance(pub, dict):
                continue
            market = str(pub.get("market") or "").lower()
            issued = _parse_time(pub.get("issued_at"))
            selected = str(pub.get("selection_id") or "").strip()
            if (market in {"aces", "most_aces", "double_faults"}
                    and str(pub.get("publication_status") or "").lower() == "published"
                    and issued is not None and issued < scheduled
                    and selected in {p1, p2}):
                markets.add(market)
        if not markets:
            continue
        existing = targets.get(eid)
        if existing is None:
            targets[eid] = {"row": row, "markets": markets}
        elif {_player_id(existing["row"], "player1"), _player_id(existing["row"], "player2")} == {p1, p2}:
            existing["markets"].update(markets)
    return targets


def prediction_rows(
    feed: dict[str, Any], *, now: datetime | None = None
) -> dict[str, dict[str, Any]]:
    """Return published Match Winner rows that need runtime settlement.

    Production feeds are restricted to the active 06:00–06:00 Bratislava
    betting day. Historical results rows and stale prior-day snapshots are
    never part of the hourly queue. The legacy upcoming fallback remains
    unrestricted only for focused compatibility tests / old payloads.
    """
    out: dict[str, dict[str, Any]] = {}
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)

    def add_rows(rows: Any) -> None:
        if not isinstance(rows, list):
            return
        for row in rows:
            if not isinstance(row, dict):
                continue
            eid = _event_id(row)
            if not eid:
                continue
            existing = out.get(eid)
            # Prefer rows that carry both a selection and player identity.
            quality = int(bool(_selection_id(row))) + int(bool(_player_id(row, "player1")))
            old_quality = (
                int(bool(_selection_id(existing))) + int(bool(_player_id(existing, "player1")))
                if isinstance(existing, dict)
                else -1
            )
            if existing is None or quality > old_quality:
                out[eid] = row

    public_contract_present = any(key in feed for key in (_PUBLIC_MATCH_WINNER_KEYS + _PUBLIC_PROJECTION_KEYS))
    if public_contract_present:
        for key in _PUBLIC_MATCH_WINNER_KEYS:
            rows = feed.get(key)
            if isinstance(rows, list):
                add_rows([
                    row for row in rows
                    if isinstance(row, dict) and _scheduled_in_current_betting_day(row, now)
                ])
    else:
        # Compatibility fallback for focused tests/legacy payloads that predate
        # the public market-section contract. Production feeds carry the public
        # keys above, so generic model-board rows are never queued there.
        add_rows(feed.get("upcoming"))

    # Stat-only published fixtures must enter the same bounded finished-event
    # lookup. Prefer existing winner rows, and never treat an O/U selection ID
    # (e.g. sets:over:2.5) as the predicted match winner.
    if public_contract_present:
        for key in _PUBLIC_PROJECTION_KEYS:
            for row in feed.get(key, []) or []:
                if not isinstance(row, dict) or not _scheduled_in_current_betting_day(row, now):
                    continue
                eid = _event_id(row)
                if not eid or eid in out:
                    continue
                publications = row.get("market_publications") or []
                issued_projection = any(
                    isinstance(p, dict)
                    and str(p.get("market") or "").lower() in _PROJECTION_MARKETS
                    and p.get("issued_at")
                    and str(p.get("publication_status") or "") == "published"
                    for p in publications
                )
                if not issued_projection and deployed_priced_projection(row, feed) is None:
                    continue
                p1, p2 = _player_id(row, "player1"), _player_id(row, "player2")
                anchor = str(row.get("winner_id") or "").strip()
                if not p1 or not p2 or p1 == p2 or anchor not in {p1, p2}:
                    continue
                safe_row = dict(row)
                safe_row["betting"] = {}
                safe_row["selection_id"] = anchor
                out[eid] = safe_row

    return out


def event_ids_from_feed(feed: dict[str, Any]) -> set[str]:
    return set(prediction_rows(feed))


_RUNTIME_RESULT_SOURCE_KEYS = (
    "top200_picks",
    "daily_picks",
    "prime_picks",
    "top_daily_picks",
    "value_picks",
    "doubles_picks",
    "ace_picks",
    "sg_picks",
)

_RUNTIME_RESULT_SOURCE_SECTIONS = {
    "top200_picks": "top200",
    "daily_picks": "top_daily",
    "prime_picks": "prime",
    "top_daily_picks": "top_daily",
    "value_picks": "value",
    "doubles_picks": "doubles",
}


def _projection_contract_identity(publication: dict[str, Any]) -> str:
    """Do not deduplicate distinct player O/U lines on the same fixture."""
    explicit = str(publication.get("publication_key") or "").strip()
    if explicit:
        return "|" + explicit
    return "|" + "|".join((
        str(publication.get("price_contract") or ""),
        str(publication.get("ou_side") or publication.get("projection_direction") or ""),
        str(publication.get("market_line") if publication.get("market") in {"aces", "double_faults"}
            else publication.get("reference_projection")),
    ))


def _runtime_result_identity(
    row: dict[str, Any], publication: dict[str, Any], index: int = 0
) -> str:
    """Semantic result identity, independent of lifecycle timestamps."""
    event_id = _event_id(row)
    section = str(publication.get("section") or "").strip().lower()
    market = str(publication.get("market") or "match_winner").strip().lower()
    scope = str(publication.get("projection_scope") or "").strip().lower()
    metric = str(publication.get("projection_metric") or "").strip().lower()
    selection = str(
        publication.get("selection_id")
        or publication.get("winner_id")
        or publication.get("pick_id")
        or ""
    ).strip()
    if event_id and section and market and selection:
        base = f"{event_id}|{section}|{market}|{scope}|{metric}|{selection}"
        return base + _projection_contract_identity(publication) if market in _PROJECTION_MARKETS else base
    return f"{event_id}|{section}|{market}|{scope}|{metric}|{selection}|{index}"


def _deployed_match_winner_publication(
    row: dict[str, Any], source_key: str
) -> dict[str, Any] | None:
    """Derive the exact already-deployed Match Winner card for runtime settlement.

    The private serving release intentionally keeps immutable publication history
    in the separate ledger, so current daily section rows do not embed publication
    objects. Once such a row is being served by the production feed, the row
    itself is the exact public commitment. Runtime settlement may therefore copy
    its immutable market fields without inventing an issuance timestamp or
    changing any price/probability.
    """
    if row.get("excluded_reason"):
        return None
    section = _RUNTIME_RESULT_SOURCE_SECTIONS.get(source_key)
    selection = _selection_id(row)
    if not section or not selection:
        return None
    betting = row.get("betting") if isinstance(row.get("betting"), dict) else {}

    publication: dict[str, Any] = {
        "section": section,
        "market": "match_winner",
        "selection_id": selection,
        "publication_status": "published",
        "runtime_publication_evidence": "deployed_daily_offer_row",
    }
    selection_text = (
        betting.get("selection")
        or row.get("selection")
        or row.get("pick")
        or row.get("prediction")
    )
    if selection_text not in (None, ""):
        publication["selection"] = deepcopy(selection_text)

    field_sources = {
        "issued_probability": (row.get("issued_probability"),),
        "odds": (betting.get("odds"), row.get("odds")),
        "model_probability": (
            betting.get("model_probability"),
            row.get("blinq_probability"),
            row.get("probability"),
        ),
        "edge": (betting.get("edge"), row.get("edge")),
        "expected_value": (
            betting.get("expected_value"),
            row.get("expected_value"),
        ),
        "fair_implied_probability": (
            betting.get("fair_implied_probability"),
            row.get("fair_implied_probability"),
        ),
        "captured_at": (betting.get("captured_at"), row.get("captured_at")),
        "provider_id": (betting.get("provider_id"), row.get("provider_id")),
        "betting_day": (betting.get("betting_day"), row.get("betting_day")),
    }
    for field, candidates in field_sources.items():
        for value in candidates:
            if value not in (None, ""):
                publication[field] = deepcopy(value)
                break

    if type(row.get("added")) is bool:
        publication["added"] = row["added"]
    # Preserve a real issuance marker if an older/newer serving schema happens
    # to carry it, but never manufacture one merely to make Results render.
    issued_at = row.get("issued_at")
    if issued_at:
        publication["issued_at"] = deepcopy(issued_at)
    return publication


def _runtime_publication_key(
    row: dict[str, Any], publication: dict[str, Any], index: int = 0
) -> str:
    event_id = _event_id(row)
    section = str(publication.get("section") or "").strip().lower()
    market = str(publication.get("market") or "match_winner").strip().lower()
    selection = str(
        publication.get("selection_id")
        or publication.get("winner_id")
        or publication.get("pick_id")
        or ""
    ).strip()
    issued_at = str(publication.get("issued_at") or "").strip()
    extra = _projection_contract_identity(publication) if market in _PROJECTION_MARKETS else ""
    if event_id and selection and issued_at:
        return f"{event_id}|{section}|{market}|{selection}|{issued_at}{extra}"
    return f"{event_id}|{section}|{market}|{selection}|{issued_at}{extra}|{index}"


def _finite_count(raw: Any) -> float | None:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        n = float(raw)
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) and n >= 0 else None


def verified_aces_ou_publication(publication: dict[str, Any]) -> bool:
    """Require the actual frozen player-total Aces direction and threshold."""
    return (
        isinstance(publication, dict)
        and str(publication.get("market") or "").strip().lower() == "aces"
        and str(publication.get("price_contract") or "").strip().lower() == "player_total_ou"
        and str(publication.get("ou_side") or "").strip().lower() in {"over", "under"}
        and _finite_count(publication.get("market_line")) is not None
    )


def attach_confirmed_aces_ou_sidecar(feed: dict[str, Any], sidecar: Any) -> dict[str, Any]:
    """Overlay immutable pre-match O/U issuance without editing canonical feed.

    The sidecar is built solely from already SENT, superseding Telegram receipts.
    Do not infer a historical line from a projection or an opponent's ace count.
    """
    if (not isinstance(feed, dict) or not isinstance(sidecar, dict)
            or sidecar.get("schema") != 1
            or not isinstance(sidecar.get("issued_aces_ou"), list)):
        return feed
    indexed: dict[tuple[str, str], dict[str, Any]] = {}
    conflicted: set[tuple[str, str]] = set()
    for item in sidecar["issued_aces_ou"]:
        if not isinstance(item, dict) or not isinstance(item.get("publication"), dict):
            continue
        key = (str(item.get("event_id") or ""), str(item.get("selection_id") or ""))
        if not all(key):
            continue
        if key in indexed:
            conflicted.add(key)
        indexed[key] = item
    amended = []
    for row in feed.get("ace_picks") or []:
        if not isinstance(row, dict):
            amended.append(row)
            continue
        betting = row.get("betting") if isinstance(row.get("betting"), dict) else {}
        # Aces selection_id is the picked player. winner_id may instead be
        # a match-winner field; do not let it shadow the frozen Aces identity.
        selected = str(
            betting.get("selection_id") or row.get("selection_id")
            or row.get("projection_subject_id") or row.get("winner_id") or ""
        ).strip()
        key = (_event_id(row), selected)
        item = indexed.get(key)
        if not item or key in conflicted:
            amended.append(row)
            continue
        pub = item["publication"]
        scheduled = _parse_time(row.get("scheduled_at"))
        issued = _parse_time(pub.get("issued_at"))
        # The live row's model projection can drift after the confirmed morning
        # Telegram issue. The ORIGINAL sidecar projection must match the frozen
        # publication, not a later model refresh of the same exact fixture.
        frozen_projection = _finite_count(item.get("projection"))
        original_projection = _finite_count(pub.get("projection"))
        line = _finite_count(pub.get("market_line"))
        side = str(pub.get("ou_side") or "").lower()
        frozen_key = (
            f"local-aces-ou-v1:{key[0]}:{key[1]}:{side}:{line:.1f}"
            if line is not None and side in {"over", "under"} else ""
        )
        if (not scheduled or not issued or issued >= scheduled
                or str(item.get("scheduled_at") or "") != str(row.get("scheduled_at") or "")
                or frozen_projection is None or original_projection is None
                or abs(original_projection - frozen_projection) > 0.011
                or not frozen_key or str(pub.get("publication_key") or "") != frozen_key
                or str(pub.get("selection_id") or "") != key[1]
                or key[1] not in {_player_id(row, "player1"), _player_id(row, "player2")}
                or not verified_aces_ou_publication(pub)
                or pub.get("source") != "confirmed_telegram_ou_reissue"
                or pub.get("price_basis") != "local_aces_statistical_v1"
                or pub.get("price_status") != "priced_projection"
                or (_finite_count(pub.get("odds")) or 0) <= 1
                or str(pub.get("publication_status") or "") != "published"):
            amended.append(row)
            continue
        current = [p for p in row.get("market_publications") or [] if isinstance(p, dict)]
        if any(p.get("price_contract") == "player_total_ou" and p.get("market") == "aces"
               and p.get("publication_key") != pub.get("publication_key") for p in current):
            amended.append(row)
            continue
        if any(p.get("publication_key") == pub.get("publication_key") for p in current):
            amended.append(row)
            continue
        amended.append({**row, "market_publications": [*deepcopy(current), deepcopy(pub)]})
    return {**feed, "ace_picks": amended}


def _grade_runtime_projection(
    row: dict[str, Any], publication: dict[str, Any], status_row: dict[str, Any]
) -> dict[str, Any] | None:
    """Apply the frozen offline market rules without importing ML dependencies.

    Only verified terminal evidence from the same event can settle a market.
    During retirement, only an already-crossed player Aces O/U line is final;
    partial/missing counts and unpriced projections never invent betting ROI.
    """
    market = str(publication.get("market") or "").lower()
    scheduled = _parse_time(row.get("scheduled_at"))
    issued = _parse_time(publication.get("issued_at"))
    if scheduled is None or issued is None or issued >= scheduled:
        return None
    # The 2 Nov reissue superseded the old player-superiority Aces pick.
    # Reject a post-cutover legacy publication before retirement VOID grading:
    # otherwise the same fixture produces a fake SKREC card next to the
    # correctly issued O/U win/loss, and the UI may display the older one.
    if (market == "aces"
            and issued >= datetime(2026, 11, 1, 5, tzinfo=timezone.utc)
            and not verified_aces_ou_publication(publication)):
        return None
    state = str(status_row.get("status") or "").lower()
    if state not in TERMINAL_STATUSES:
        return None
    players = {_player_id(row, "player1"), _player_id(row, "player2")}
    provider_players = {str(status_row.get("provider_home_id") or ""), str(status_row.get("provider_away_id") or "")}
    if "" in players or players != provider_players:
        return None
    base = {
        "settled_at": status_row.get("checked_at") or scheduled.isoformat(),
        "scheduled_at": scheduled.isoformat(),
        "runtime_overlay": True,
        "runtime_source": "match_status_snapshot",
    }

    # An aces Over/Under can be irrevocably decided before retirement.
    # Use only a pre-start frozen player-total contract and terminal,
    # player-identity-matched provider counts; never infer missing statistics.
    retired_aces_decided = False
    if state == "retired" and market == "aces" and (
        str(publication.get("price_contract") or "").lower() == "player_total_ou"
        and str(publication.get("ou_side") or "").lower() in {"over", "under"}
    ):
        stats = status_row.get("projection_stats")
        p1, p2 = _player_id(row, "player1"), _player_id(row, "player2")
        selected = str(publication.get("selection_id") or "")
        line = _finite_count(publication.get("market_line"))
        if (
            isinstance(stats, dict) and line is not None
            and selected in {p1, p2} and p1 != p2
            and str(status_row.get("projection_stats_p1_id") or "") == p1
            and str(status_row.get("projection_stats_p2_id") or "") == p2
        ):
            own = "p1" if selected == p1 else "p2"
            actual = _finite_count(stats.get(f"{own}_aces"))
            retired_aces_decided = actual is not None and actual > line
    if state in {"retired", "void"} and not retired_aces_decided:
        result = {**base, "status": "void", "reason": state,
                  "correct": None, "void": True,
                  "staked_units": 0.0, "return_units": 0.0, "profit_units": 0.0}
    else:
        stats = status_row.get("projection_stats")
        if not isinstance(stats, dict):
            return None
        actual = other = reference = None
        selected = str(publication.get("selection_id") or "")
        if market in {"aces", "most_aces", "double_faults"}:
            p1, p2 = _player_id(row, "player1"), _player_id(row, "player2")
            if not p1 or not p2 or p1 == p2 or selected not in {p1, p2}:
                return None
            if (str(status_row.get("projection_stats_p1_id") or "") != p1
                    or str(status_row.get("projection_stats_p2_id") or "") != p2):
                return None
            own = "p1" if selected == p1 else "p2"
            opponent = "p2" if own == "p1" else "p1"
            metric = "aces" if market == "most_aces" else market
            actual = _finite_count(stats.get(f"{own}_{metric}"))
            other = _finite_count(stats.get(f"{opponent}_{metric}"))
            if actual is None:
                return None
            contract = str(publication.get("price_contract") or "").lower()
            if contract == "player_total_ou":
                direction = str(publication.get("ou_side") or "").lower()
                reference = _finite_count(publication.get("market_line"))
                if reference is None or direction not in {"over", "under"}:
                    return None
                correct = actual > reference if direction == "over" else actual < reference
                equal = actual == reference
            elif (
                (market == "most_aces"
                 and contract == "player_superiority"
                 and publication.get("market_line") in (None, "")
                 and publication.get("ou_side") in (None, ""))
                or (market != "most_aces" and contract in {"", "player_superiority"}
                    and (market != "aces" or (
                        issued < datetime(2026, 11, 1, 5, tzinfo=timezone.utc)
                        and publication.get("market_line") in (None, "")
                        and publication.get("ou_side") in (None, "")
                        and not re.search(r"\b(?:over|under)\s+\d", str(publication.get("selection") or ""), re.I)
                    )))
            ):
                # Legacy pre-cutover comparison only. Current Aces are player O/U;
                # missing/contradictory lines must NEVER win by beating the rival.
                if other is None:
                    return None
                correct = actual > other
                from .most_aces_pricing import slovak_three_way
                equal = actual == other and not slovak_three_way(publication)
            else:
                return None
        elif market in {"sets", "games"}:
            actual = _finite_count(stats.get("total_sets" if market == "sets" else "total_games"))
            if actual is None or actual <= 0:
                return None
            if market == "sets":
                parts = selected.lower().split(":")
                if len(parts) < 3 or parts[0] != "sets" or parts[1] not in {"over", "under"}:
                    return None
                direction = parts[1]
                reference = _finite_count(parts[2])
            else:
                direction = str(publication.get("projection_direction") or "").lower()
                if not direction and selected.lower().startswith("games:"):
                    direction = selected.lower().split(":", 1)[1]
                reference = _finite_count(publication.get("reference_projection"))
                if direction not in {"high", "low"}:
                    return None
            if reference is None:
                return None
            correct = actual > reference if direction in {"over", "high"} else actual < reference
            equal = actual == reference
        else:
            return None
        status = "void" if equal else "hit" if correct else "miss"
        result = {
            **base, "status": status, "correct": None if equal else correct,
            "void": equal, "actual_count": actual,
            "projection": publication.get("projection"),
            "projection_scope": publication.get("projection_scope") or (
                "player" if market in {"aces", "most_aces", "double_faults"} else "match_total"
            ),
            "projection_metric": publication.get("projection_metric") or market,
            "data_depth": publication.get("data_depth"),
        }
        if market == "most_aces" and equal:
            result["reason"] = "aces_equal"
        if other is not None:
            result["opponent_actual_count"] = other
        if market in {"aces", "most_aces", "double_faults"}:
            result["opponent_projection"] = publication.get("opponent_projection")
        else:
            result["reference_projection"] = reference
        if retired_aces_decided:
            result["retirement_line_decided"] = True
            result["reason"] = "retired_after_ou_decided"
        if equal:
            result.update(staked_units=0.0, return_units=0.0, profit_units=0.0)
        elif str(publication.get("price_status") or "").lower() == "priced_projection":
            odds = _finite_count(publication.get("odds"))
            if odds is not None and odds > 1:
                result.update(
                    staked_units=1.0,
                    return_units=odds if correct else 0.0,
                    profit_units=odds - 1.0 if correct else -1.0,
                )
    scored = deepcopy(publication)
    scored["result"] = result
    return scored


def runtime_settled_results(
    feed: dict[str, Any], statuses: dict[str, Any] | None,
    *, already_detached: bool = False,
) -> list[dict[str, Any]]:
    """Overlay verified match-winner settlements onto an already-authorized feed.

    The durable prediction ledger and deployed feed remain immutable. This helper
    only builds response-time Results rows from the external match-status snapshot,
    and only for issued match-winner publications visible to this account.
    Projection markets (ACES/DF/Games/Sets) are intentionally never settled from
    a match-winner outcome.
    """
    # The authenticated feed already separated authorized Results from the
    # immutable source. Only its internal caller can borrow those rows: this
    # helper never modifies them, and the final category gate re-copies them.
    # Direct callers retain independent defensive copies by default.
    existing_results = [
        row if already_detached else deepcopy(row)
        for row in (feed.get("results") or []) if isinstance(row, dict)
    ]
    statuses = verified_terminal_statuses(statuses)
    if not statuses:
        return existing_results

    seen: set[str] = set()
    seen_identities: set[str] = set()
    for row in existing_results:
        for index, publication in enumerate(row.get("market_publications") or []):
            if isinstance(publication, dict):
                seen.add(_runtime_publication_key(row, publication, index))
                seen_identities.add(_runtime_result_identity(row, publication, index))

    runtime_rows: list[dict[str, Any]] = []
    runtime_seen: set[str] = set()
    runtime_seen_identities: set[str] = set()
    for source_key in _RUNTIME_RESULT_SOURCE_KEYS:
        rows = feed.get(source_key)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            event_id = _event_id(row)
            status_row = statuses.get(event_id)
            if not isinstance(status_row, dict):
                continue
            status = str(status_row.get("status") or "").strip().lower()
            if status not in TERMINAL_STATUSES:
                continue

            expected_selection = _selection_id(row)
            overlay_publications: list[dict[str, Any]] = []
            source_publications = [
                publication
                for publication in (row.get("market_publications") or [])
                if isinstance(publication, dict)
            ]
            if not source_publications:
                deployed = (
                    deployed_priced_projection(row, feed)
                    if source_key in _PUBLIC_PROJECTION_KEYS
                    else _deployed_match_winner_publication(row, source_key)
                )
                if deployed is not None:
                    source_publications = [deployed]

            for index, publication in enumerate(source_publications):
                runtime_evidence = (
                    publication.get("runtime_publication_evidence")
                    == "deployed_daily_offer_row"
                )
                if (
                    (not publication.get("issued_at") and not runtime_evidence)
                    or publication.get("excluded_reason")
                ):
                    continue
                section = str(publication.get("section") or "").strip().lower()
                market = str(publication.get("market") or "").strip().lower()
                if not market and section in {"top200", "top_daily", "prime", "value", "doubles"}:
                    market = "match_winner"
                projection = market in _PROJECTION_MARKETS
                if market != "match_winner" and not projection:
                    continue
                publication_status = str(
                    publication.get("publication_status") or "published"
                ).strip().lower()
                if publication_status != "published":
                    continue
                selection = str(
                    publication.get("selection_id")
                    or publication.get("winner_id")
                    or publication.get("pick_id")
                    or ""
                ).strip()
                if not projection and expected_selection and selection and selection != expected_selection:
                    continue

                key = _runtime_publication_key(row, publication, index)
                identity = _runtime_result_identity(row, publication, index)
                if (
                    key in seen
                    or key in runtime_seen
                    or identity in seen_identities
                    or identity in runtime_seen_identities
                ):
                    continue

                if projection:
                    scored = _grade_runtime_projection(row, publication, status_row)
                    if scored is None:
                        continue
                    overlay_publications.append(scored)
                    runtime_seen.add(key)
                    runtime_seen_identities.add(identity)
                    continue

                result = publication.get("result")
                result = deepcopy(result) if isinstance(result, dict) else {}
                checked_at = str(status_row.get("checked_at") or "").strip()
                scheduled_at = str(row.get("scheduled_at") or row.get("date") or "").strip()
                odds_raw = publication.get("odds")
                try:
                    odds = float(odds_raw)
                except (TypeError, ValueError):
                    odds = 0.0

                if status in {"retired", "void"}:
                    result.update({
                        "status": "retired" if status == "retired" else "void",
                        "correct": None,
                        "void": True,
                        "reason": "retired" if status == "retired" else (
                            str(status_row.get("provider_status") or "void")[:120]
                        ),
                        "staked_units": 0.0,
                        "return_units": 0.0,
                        "profit_units": 0.0,
                    })
                else:
                    correct = status == "win"
                    result.update({
                        "status": "hit" if correct else "miss",
                        "correct": correct,
                    })
                    # A live status can settle W/L without odds, but financial
                    # fields are created only when the issued publication has a
                    # genuine price. This keeps ROI fail-closed.
                    if odds > 1:
                        result.update({
                            "staked_units": 1.0,
                            "return_units": odds if correct else 0.0,
                            "profit_units": (odds - 1.0) if correct else -1.0,
                        })
                for context_key in (
                    "first_set_outcome", "first_set_score",
                    "max_live_odds", "max_live_odds_at",
                    "live_odds_observations", "live_odds_scope",
                ):
                    context_value = status_row.get(context_key)
                    if context_value not in (None, ""):
                        result[context_key] = deepcopy(context_value)
                result.update({
                    "settled_at": checked_at or scheduled_at,
                    "scheduled_at": scheduled_at,
                    "runtime_overlay": True,
                    "runtime_source": "match_status_snapshot",
                })
                copy = deepcopy(publication)
                copy["result"] = result
                overlay_publications.append(copy)
                runtime_seen.add(key)
                runtime_seen_identities.add(identity)

            if overlay_publications:
                copy = deepcopy(row)
                copy["market_publications"] = overlay_publications
                copy["runtime_result_overlay"] = True
                runtime_rows.append(copy)

    combined = existing_results + runtime_rows
    combined.sort(
        key=lambda row: _parse_time(row.get("scheduled_at") or row.get("date"))
        or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )
    return combined


def _provider_rows(payload: Any) -> list[dict[str, Any]]:
    """Extract event-shaped rows from common TennisApi wrappers."""
    found: list[dict[str, Any]] = []

    def walk(value: Any, depth: int = 0) -> None:
        if depth > 5:
            return
        if isinstance(value, list):
            for item in value:
                walk(item, depth + 1)
            return
        if not isinstance(value, dict):
            return
        if (
            value.get("id") is not None
            and isinstance(value.get("homeTeam"), dict)
            and isinstance(value.get("awayTeam"), dict)
        ):
            found.append(value)
            return
        for key in ("events", "data", "result", "results", "response", "matches",
                    "previousEvent", "previous", "lastEvent", "lastMatch",
                    "previousMatch", "event", "near", "last"):
            child = value.get(key)
            if isinstance(child, (list, dict)):
                walk(child, depth + 1)

    walk(payload)
    return found


def _provider_event_id(event: dict[str, Any]) -> str:
    return str(event.get("id") or event.get("eventId") or event.get("event_id") or "").strip()


def bracket_fixture_context(event, match, verified_at):
    """Only explicit fixture metadata bound to the bracket participants."""
    from tbt.match_format import explicit_best_of_from_event
    from tbt.utils import clay_hall, event_hall_witnesses, normalize_surface

    event_id = _provider_event_id(event)
    if not event_id or event_id != str(match.get("event_id") or ""):
        return None
    sides = [str((event.get(side) or {}).get("id") or "") for side in ("homeTeam", "awayTeam")]
    players = [str(player.get("id") or "") for player in match.get("players", [])]
    if len(players) != 2 or len(set(sides)) != 2 or "" in sides or set(sides) != set(players):
        return None
    tournament = event.get("tournament") or {}
    unique = tournament.get("uniqueTournament") or {}
    category = tournament.get("category") or unique.get("category") or {}
    labels = {
        "atp": "atp", "atp challenger": "atp", "challenger men": "atp",
        "wta": "wta", "wta 125": "wta", "wta challenger": "wta",
    }
    tour = labels.get(str(category.get("name") or "").strip().casefold())
    surface = normalize_surface(event.get("groundType") or event.get("surface")
                                or tournament.get("groundType") or unique.get("groundType"))
    best_of = explicit_best_of_from_event(event)
    raw = next((event[key] for key in ("startTimestamp", "startTime", "scheduledAt", "scheduled_at")
                if event.get(key) not in (None, "")), None)
    try:
        if type(raw) in (int, float) or isinstance(raw, str) and raw.isdigit():
            stamp = float(raw)
            scheduled = datetime.fromtimestamp(stamp / 1000 if stamp > 1e12 else stamp, timezone.utc)
        else:
            scheduled = _parse_time(raw)
    except (OverflowError, OSError, ValueError, TypeError):
        return None
    if (not tour or surface not in {"hard", "clay", "grass", "indoor_hard"}
            or best_of not in (3, 5) or scheduled is None):
        return None
    return {"tour": tour, "surface": surface, "best_of": best_of,
            "scheduled_at": scheduled.isoformat(), "verified_at": verified_at.isoformat(),
            **clay_hall(surface, *event_hall_witnesses(event))}


def _status_text(event: dict[str, Any]) -> str:
    status = event.get("status")
    parts: list[str] = []
    if isinstance(status, dict):
        parts.extend(
            str(status.get(key) or "")
            for key in ("type", "description", "name", "reason")
        )
    elif status is not None:
        parts.append(str(status))
    parts.extend(
        str(event.get(key) or "")
        for key in (
            "statusDescription",
            "status_description",
            "reason",
            "retirementReason",
            "retirement_reason",
        )
    )
    return " ".join(parts).strip().lower()


def explicit_actual_start(event):
    """Read explicit kickoff evidence separately from the fixture schedule."""
    return explicit(event)[1]


def classify_finished_event(
    row: dict[str, Any],
    event: dict[str, Any],
    *,
    checked_at: datetime | None = None,
) -> dict[str, Any] | None:
    """Classify a provider event as win/loss/retired for the predicted side."""
    checked_at = checked_at or datetime.now(timezone.utc)
    status_text = _status_text(event)
    retirement_markers = (
        "retired",
        "retirement",
        "ret.",
        "retd",
        "abandoned due to injury",
    )
    retired = any(marker in status_text for marker in retirement_markers)
    void = any(marker in status_text for marker in (
        "cancelled", "canceled", "walkover", "walk over", "w/o",
    ))

    winner_code = event.get("winnerCode")
    try:
        winner_code = int(winner_code)
    except (TypeError, ValueError):
        winner_code = 0

    # Some provider events expose winnerCode while the match is still live.
    # Require a confirmed terminal provider status before issuing W/L.
    if _explicitly_nonterminal_status(status_text):
        return None
    finished = any(
        marker in status_text
        for marker in ("finished", "ended", "completed", "full time")
    )
    if not finished and not retired and not void:
        return None

    base = {
        "checked_at": checked_at.isoformat(),
        "provider_status": status_text[:120],
    }
    home = event.get("homeTeam") if isinstance(event.get("homeTeam"), dict) else {}
    away = event.get("awayTeam") if isinstance(event.get("awayTeam"), dict) else {}
    # A recycled or incorrectly mapped provider ID must never mark an
    # unrelated published pick as a loss (or retirement).
    feed_players = {_player_id(row, "player1"), _player_id(row, "player2")}
    provider_players = {str(home.get("id") or "").strip(), str(away.get("id") or "").strip()}
    if "" in feed_players or "" in provider_players or feed_players != provider_players:
        return None
    base["provider_home_id"] = str(home.get("id") or "")
    base["provider_away_id"] = str(away.get("id") or "")
    # Preserve the classifier compatibility field; this is not independently
    # bound CLV evidence and the terminal storage allowlist still omits it.
    actual_start = explicit_actual_start(event)
    if actual_start is not None and actual_start <= checked_at:
        base["actual_started_at"] = actual_start.isoformat()
    if retired:
        return {**base, "status": "retired"}
    if void:
        return {**base, "status": "void"}

    provider_winner = ""
    if winner_code == 1:
        provider_winner = str(home.get("id") or "").strip()
    elif winner_code == 2:
        provider_winner = str(away.get("id") or "").strip()
    # A verified direct winner identifier is valid evidence when winnerCode is
    # absent. If both signals exist but disagree, quarantine instead of scoring.
    direct_winner = str(
        event.get("winnerId") or event.get("winner_id") or event.get("winnerTeamId") or ""
    ).strip()
    if direct_winner and direct_winner not in provider_players:
        return None
    if direct_winner and provider_winner and direct_winner != provider_winner:
        return None
    provider_winner = provider_winner or direct_winner
    if not provider_winner:
        return None

    predicted = _selection_id(row)
    if not predicted:
        return None

    verified_final_score = _verified_final_score_stats(row, event)

    first_set_outcome = ""
    first_set_score = ""
    home_score = event.get("homeScore") if isinstance(event.get("homeScore"), dict) else {}
    away_score = event.get("awayScore") if isinstance(event.get("awayScore"), dict) else {}
    try:
        home_set1 = int(home_score.get("period1"))
        away_set1 = int(away_score.get("period1"))
    except (TypeError, ValueError):
        home_set1 = away_set1 = -1
    hi, lo = max(home_set1, away_set1), min(home_set1, away_set1)
    if ((hi == 6 and 0 <= lo <= 4) or (hi == 7 and lo in {5, 6})):
        first_set_winner = (
            str(home.get("id") or "").strip()
            if home_set1 > away_set1
            else str(away.get("id") or "").strip()
        )
        if first_set_winner:
            first_set_outcome = "win" if predicted == first_set_winner else "loss"
            predicted_home = predicted == str(home.get("id") or "").strip()
            predicted_games = home_set1 if predicted_home else away_set1
            opponent_games = away_set1 if predicted_home else home_set1
            first_set_score = f"{predicted_games}:{opponent_games}"

    return {
        **base,
        "status": "win" if predicted == provider_winner else "loss",
        "winner_id": provider_winner,
        "provider_home_id": str(home.get("id") or ""),
        "provider_away_id": str(away.get("id") or ""),
        "projection_stats": verified_final_score,
        **({"first_set_outcome": first_set_outcome, "first_set_score": first_set_score}
           if first_set_outcome else {}),
    }


def _verified_final_score_stats(row: dict[str, Any], event: dict[str, Any]) -> dict[str, int]:
    """Require a complete, identity-matched, terminal tennis score.

    Incomplete period data and super-tiebreak ambiguity are left ungraded.
    Match winner and publisher identities were checked by classify_finished_event.
    """
    home = event.get("homeScore") if isinstance(event.get("homeScore"), dict) else {}
    away = event.get("awayScore") if isinstance(event.get("awayScore"), dict) else {}
    home_team = event.get("homeTeam") if isinstance(event.get("homeTeam"), dict) else {}
    away_team = event.get("awayTeam") if isinstance(event.get("awayTeam"), dict) else {}
    home_id, away_id = str(home_team.get("id") or ""), str(away_team.get("id") or "")
    if not home_id or not away_id or home_id == away_id:
        return {}
    if {home_id, away_id} != {_player_id(row, "player1"), _player_id(row, "player2")}:
        return {}
    direct_winner = str(
        event.get("winnerId") or event.get("winner_id") or event.get("winnerTeamId") or ""
    ).strip()
    try:
        winner_code = int(event.get("winnerCode"))
    except (TypeError, ValueError):
        winner_code = 0
    if winner_code not in (1, 2):
        winner_code = 1 if direct_winner == home_id else 2 if direct_winner == away_id else 0
    elif direct_winner and (home_id if winner_code == 1 else away_id) != direct_winner:
        return {}
    if winner_code not in (1, 2):
        return {}
    sets = []
    seen_gap = False
    for index in range(1, 6):
        a, b = home.get(f"period{index}"), away.get(f"period{index}")
        if a is None and b is None:
            seen_gap = True
            continue
        if seen_gap or a is None or b is None:
            return {}
        try:
            ga, gb = int(a), int(b)
        except (TypeError, ValueError):
            return {}
        if ga < 0 or gb < 0 or ga == gb:
            return {}
        high, low = max(ga, gb), min(ga, gb)
        if not ((high == 6 and low <= 4) or (high == 7 and low in (5, 6))):
            return {}
        sets.append((ga, gb))
    if len(sets) not in (2, 3, 4, 5):
        return {}
    home_wins = sum(a > b for a, b in sets)
    away_wins = len(sets) - home_wins
    target = 3 if len(sets) >= 4 or str(row.get("best_of") or "") == "5" or max(home_wins, away_wins) == 3 else 2
    if max(home_wins, away_wins) != target:
        return {}
    if (home_wins > away_wins) != (winner_code == 1):
        return {}
    if str(row.get("best_of") or "") == "3" and len(sets) > 3:
        return {}
    return {"total_sets": len(sets), "total_games": sum(a+b for a, b in sets)}


def _second_set_outcome(row: dict[str, Any], event: dict[str, Any]) -> str:
    """Return win/loss for the predicted player once set 2 is complete."""
    home_score = event.get("homeScore") if isinstance(event.get("homeScore"), dict) else {}
    away_score = event.get("awayScore") if isinstance(event.get("awayScore"), dict) else {}
    try:
        home = int(home_score.get("period2"))
        away = int(away_score.get("period2"))
    except (TypeError, ValueError):
        return ""
    hi, lo = max(home, away), min(home, away)
    if not ((hi == 6 and lo <= 4) or (hi == 7 and lo in {5, 6})):
        return ""
    home_team = event.get("homeTeam") if isinstance(event.get("homeTeam"), dict) else {}
    away_team = event.get("awayTeam") if isinstance(event.get("awayTeam"), dict) else {}
    home_id = str(home_team.get("id") or "").strip()
    away_id = str(away_team.get("id") or "").strip()
    predicted = _selection_id(row)
    if not predicted or predicted not in {home_id, away_id}:
        return ""
    set_winner = home_id if home > away else away_id
    return "win" if predicted == set_winner else "loss"



# A confirmed fixture start-time correction is presentation evidence and can
# outlive a single worker pass. A LIVE marker needs much fresher evidence.
_SCHEDULE_FRESHNESS = timedelta(hours=24)
_LIVE_FRESHNESS = timedelta(minutes=75)
_SCHEDULE_MAX_MOVE = timedelta(days=14)


def provider_event_schedule(event):
    raw = next((
        event[key] for key in ("startTimestamp", "startTime", "scheduledAt", "scheduled_at")
        if event.get(key) not in (None, "")
    ), None)
    scheduled = None
    try:
        if type(raw) in (int, float) or (
            isinstance(raw, str) and raw.strip().isdigit()
        ):
            number = float(raw)
            if number > 1e12:
                number /= 1000
            scheduled = datetime.fromtimestamp(number, tz=timezone.utc)
        else:
            scheduled = _parse_time(raw)
    except (OverflowError, OSError, ValueError, TypeError):
        return None
    return scheduled


def verified_schedule_observation(
    row: dict[str, Any], event: dict[str, Any], now: datetime
) -> dict[str, str] | None:
    """Display-only timing evidence, bound to exact provider event AND two player IDs.

    Do not interpret a stale scheduled time or a winnerCode as proof of kickoff.
    Published pick/odds/ledger timestamps remain immutable.
    """
    if _provider_event_id(event) != _event_id(row):
        return None
    home = event.get("homeTeam") if isinstance(event.get("homeTeam"), dict) else {}
    away = event.get("awayTeam") if isinstance(event.get("awayTeam"), dict) else {}
    identity = {_player_id(row, "player1"), _player_id(row, "player2")}
    provider_identity = {str(home.get("id") or ""), str(away.get("id") or "")}
    if "" in identity or "" in provider_identity or identity != provider_identity:
        return None
    original = _parse_time(row.get("scheduled_at") or row.get("date"))
    if original is None:
        return None
    scheduled = provider_event_schedule(event)
    if scheduled is None or abs(scheduled - original) > _SCHEDULE_MAX_MOVE:
        return None
    raw_status = event.get("status")
    status_type = (
        str(raw_status.get("type") or "").strip().lower()
        if isinstance(raw_status, dict)
        else str(raw_status or "").strip().lower()
    )
    # Only an explicit tennis-provider live/finished state proves kickoff.
    # In particular, time passing, 'notstarted' and 'postponed' do NOT.
    state = (
        "live" if status_type.startswith(("inprogress", "in progress", "live", "started"))
        else "finished" if status_type in {"finished", "ended", "completed"}
        else "scheduled"
    )
    # Contradictory provider data cannot claim kickoff hours before its own
    # updated scheduled time. Prefer showing the reschedule, not false LIVE.
    if state == "live" and scheduled > now + timedelta(minutes=5):
        state = "scheduled"
    return {
        "scheduled_at": scheduled.isoformat(),
        "status": state,
        "checked_at": now.isoformat(),
        "source": "tennis_api_pro",
    }


START_OBSERVATION_STATES = frozenset({"live", "finished", "notstarted", "unknown"})
START_OBSERVATION_FRESH = timedelta(minutes=15)


def start_observation(
    row: dict[str, Any], event: dict[str, Any], now: datetime
) -> dict[str, str] | None:
    """C-017 shadow: the provider's explicit start state for one issued event.

    Bound to the exact provider event ID AND both player IDs. Unlike the
    display overlay, a 'live' state is NEVER downgraded because the provider's
    scheduled time is in the future: that contradiction is exactly what the
    pre-send guard must see. Absence from a live list is not 'notstarted'.
    Shadow only: nothing reads this to block, settle or display.
    """
    if _provider_event_id(event) != _event_id(row):
        return None
    home = event.get("homeTeam") if isinstance(event.get("homeTeam"), dict) else {}
    away = event.get("awayTeam") if isinstance(event.get("awayTeam"), dict) else {}
    identity = {_player_id(row, "player1"), _player_id(row, "player2")}
    provider_identity = {str(home.get("id") or ""), str(away.get("id") or "")}
    if "" in identity or "" in provider_identity or identity != provider_identity:
        return None
    raw_status = event.get("status")
    status_type = (
        str(raw_status.get("type") or "").strip().lower()
        if isinstance(raw_status, dict)
        else str(raw_status or "").strip().lower()
    )
    state = (
        "live" if status_type.startswith(("inprogress", "in progress", "live", "started"))
        else "finished" if status_type in {"finished", "ended", "completed"}
        else "notstarted" if status_type in {"notstarted", "not started"}
        else "unknown"
    )
    observation = {
        "state": state,
        "observed_at": now.isoformat(),
        "source": "tennis_api_pro",
    }
    scheduled = provider_event_schedule(event)
    if scheduled is not None:
        observation["provider_scheduled_at"] = scheduled.isoformat()
    return observation


def _fresh_start_observation(value: Any, *, now: datetime) -> dict[str, str] | None:
    if not isinstance(value, dict) or value.get("source") != "tennis_api_pro":
        return None
    if value.get("state") not in START_OBSERVATION_STATES:
        return None
    observed = _parse_time(value.get("observed_at"))
    if observed is None or observed > now + timedelta(minutes=2):
        return None
    if now - observed > timedelta(hours=24):
        return None
    return dict(value)


def start_observation_coverage(
    rows: dict[str, dict[str, Any]],
    observations: dict[str, dict[str, str]],
    terminal_ids: set[str],
    now: datetime,
    *,
    schedule_updates: dict[str, dict[str, str]] | None = None,
) -> dict[str, int]:
    """Aggregate counts only; no event IDs. Measures whether a pre-send veto
    would have fresh evidence for every issued card that appears not started.

    Use the same verified schedule freshness policy as the display, but keep
    the explicit provider start observation independent of the display state.
    """
    schedule_updates = schedule_updates or {}
    open_rows = observed = live_future = notstarted = unknown = 0
    for eid, row in rows.items():
        if eid in terminal_ids:
            continue
        corrected = _fresh_verified_schedule(schedule_updates.get(eid), now=now)
        scheduled = _parse_time(
            (corrected or {}).get("scheduled_at") or row.get("scheduled_at") or row.get("date")
        )
        if scheduled is None or scheduled <= now:
            continue
        open_rows += 1
        item = observations.get(eid)
        when = _parse_time((item or {}).get("observed_at"))
        if item is None or when is None or now - when > START_OBSERVATION_FRESH:
            continue
        observed += 1
        state = item.get("state")
        if state in {"live", "finished"}:
            live_future += 1
        elif state == "notstarted":
            notstarted += 1
        else:
            unknown += 1
    return {
        "open_future": open_rows,
        "fresh_observed": observed,
        "fresh_missing": open_rows - observed,
        "started_while_scheduled_future": live_future,
        "explicit_notstarted": notstarted,
        "unknown_state": unknown,
    }


def _fresh_verified_schedule(
    value: Any, *, now: datetime
) -> dict[str, str] | None:
    if not isinstance(value, dict) or value.get("source") != "tennis_api_pro":
        return None
    checked = _parse_time(value.get("checked_at"))
    scheduled = _parse_time(value.get("scheduled_at"))
    if (
        checked is None or scheduled is None
        or checked > now + timedelta(minutes=2)
        or now - checked > _SCHEDULE_FRESHNESS
    ):
        return None
    if value.get("status") not in {"scheduled", "live", "finished"}:
        return None
    # Retain the verified rescheduled time for a day, but never keep calling
    # a match LIVE just because a previous poll saw it in progress.
    status = value["status"]
    if status == "live" and now - checked > _LIVE_FRESHNESS:
        status = "scheduled"
    return {
        "scheduled_at": scheduled.isoformat(),
        "status": status,
        "checked_at": checked.isoformat(),
        "source": "tennis_api_pro",
    }


def apply_verified_schedule_overlay(
    feed: dict[str, Any],
    observations: Any,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Patch only authorized RESPONSE presentation rows, never a release or ledger.

    The caller supplies an already entitlement-filtered feed. Ignore arbitrary
    generic/unpublished board events not in its published pick sections.
    """
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    allowed = set(prediction_rows(feed, now=now))
    verified = {
        str(eid): fresh for eid, value in (observations or {}).items()
        if str(eid) in allowed
        and (fresh := _fresh_verified_schedule(value, now=now)) is not None
    } if isinstance(observations, dict) else {}
    if not verified:
        return feed
    for key in (
        "top200_picks", "prime_picks", "top_daily_picks", "daily_picks",
        "value_picks", "doubles_picks", "ace_picks", "sg_picks", "upcoming",
    ):
        rows = feed.get(key)
        if not isinstance(rows, list):
            continue
        updated = []
        for row in rows:
            entry = verified.get(_event_id(row))
            if not isinstance(row, dict) or entry is None:
                updated.append(row)
                continue
            updated.append({
                **row,
                "scheduled_at": entry["scheduled_at"],
                "runtime_schedule_checked_at": entry["checked_at"],
                "runtime_schedule_source": entry["source"],
                "runtime_match_started": entry["status"] in {"live", "finished"},
            })
        feed[key] = updated
    return feed

def _provider_error_code(error: Exception) -> str:
    """Only report a safe exception class and HTTP status, never URLs or payloads."""
    kind = type(error).__name__[:48]
    code = re.search(r"\bHTTP\s+([1-5]\d\d)\b", str(error))
    return f"{kind}_HTTP_{code.group(1)}" if code else kind


def scan_match_statuses(
    feed: dict[str, Any],
    provider: Any,
    previous_snapshot: dict[str, Any] | None = None,
    *,
    now: datetime | None = None,
    max_checks: int = 30,
    max_near_checks: int = 30,
    max_wall_seconds: float | None = None,
    issued_rollover_rows: list[dict[str, Any]] | None = None,
    bracket_events: dict[str, dict[str, Any]] | None = None,
    point_events: dict[str, dict[str, Any]] | None = None,
    receipt_clock: Any = None,
) -> dict[str, Any]:
    """Settle verified events without trusting a consistently 404ing history route.

    TennisApi's /player/{id}/events/near is an alternate compact source for
    the closest previous/next match. It is NOT guaranteed to contain every
    historical match, so a missing event is left pending, never scored.
    """
    # Explicit test/replay clocks remain deterministic; live scans record response time.
    clock = receipt_clock or ((lambda: now) if now is not None else (lambda: datetime.now(timezone.utc)))
    now = (now or clock()).astimezone(timezone.utc)
    # Stop before the Azure HTTP gateway deadline; defer, never discard, unfinished rows.
    deadline = (time.monotonic() + max(0.0, max_wall_seconds)
                if max_wall_seconds is not None else None)
    time_budget_exhausted = False
    public_contract_present = any(key in feed for key in (_PUBLIC_MATCH_WINNER_KEYS + _PUBLIC_PROJECTION_KEYS))
    rows = prediction_rows(feed, now=now)
    # The worker supplies only revalidated, serving-confirmed prior-day rows.
    # Ignore fresh/untrusted board history; cap the time horizon and never
    # replace a current-day event with an older identity.
    from .feed import _betting_day_key
    for entry in issued_rollover_rows or []:
        if not isinstance(entry, dict) or entry.get("confirmed_only") is not True:
            continue
        if entry.get("betting_day") == _betting_day_key(now):
            continue
        row = entry.get("row")
        if not isinstance(row, dict):
            continue
        scheduled = _parse_time(row.get("scheduled_at") or row.get("date"))
        if scheduled is None or not (now - timedelta(hours=ISSUED_ROLLOVER_HOURS) <= scheduled < now):
            continue
        eid = _event_id(row)
        if eid and eid not in rows:
            rows[eid] = row
    prior = previous_snapshot if isinstance(previous_snapshot, dict) else {}
    prior_pending = prior.get("pending")
    prior_pending = prior_pending if isinstance(prior_pending, dict) else {}

    # Production must evaluate only the currently published betting-day cohort.
    # Never carry yesterday's pending rows into today's worker. The historical
    # fallback is retained only for legacy payloads that do not have public
    # market-section keys.
    if not public_contract_present:
        carry_cutoff = now - timedelta(hours=LEGACY_PENDING_CARRY_HOURS)
        for eid, saved in prior_pending.items():
            if eid in rows or not isinstance(saved, dict):
                continue
            scheduled = _parse_time(saved.get("t"))
            if (
                str(saved.get("p") or "") != "1"
                or scheduled is None
                or scheduled < carry_cutoff
                or not (saved.get("s") and saved.get("a") and saved.get("b"))
            ):
                continue
            rows[eid] = {
                "event_id": eid, "scheduled_at": saved["t"], "winner_id": saved["s"],
                "player1": {"id": saved["a"]}, "player2": {"id": saved["b"]},
            }

    existing = prior.get("statuses")
    existing = existing if isinstance(existing, dict) else {}
    tracked_ids = set(rows)
    prior_schedule = prior.get("schedule_updates")
    prior_schedule = prior_schedule if isinstance(prior_schedule, dict) else {}
    schedule_updates = {
        str(eid): fresh for eid, value in prior_schedule.items()
        if str(eid) in tracked_ids
        and (fresh := _fresh_verified_schedule(value, now=now)) is not None
    }
    schedule_verified_this_run = 0
    prior_start = prior.get("start_observations")
    prior_start = prior_start if isinstance(prior_start, dict) else {}
    start_observations = {
        str(eid): fresh for eid, value in prior_start.items()
        if str(eid) in tracked_ids
        and (fresh := _fresh_start_observation(value, now=now)) is not None
    }
    actual_start_receipts = clean_actual_start_receipts(prior.get("actual_start_receipts"), now, tracked_ids)
    reconcile_rows(actual_start_receipts, rows, now)
    def observed_rows(payload):
        candidates = _provider_rows(payload)
        # Share the fresh response with the independent draw tracker. Generic
        # fixtures remain outside issued-pick settlement and its KPI cohort.
        if bracket_events is not None:
            collect_bracket_events(bracket_events, candidates)
        if point_events is not None:
            for candidate in candidates:
                key = _provider_event_id(candidate)
                if key:
                    point_events[key] = candidate
        return candidates

    receipt_observations = []
    last_receipt_time = now
    receipt_clock_regressed = False
    def receipt_time() -> datetime:
        nonlocal last_receipt_time, receipt_clock_regressed
        observed_at = clock().astimezone(timezone.utc)
        if observed_at < last_receipt_time:
            receipt_clock_regressed = True
        last_receipt_time = max(last_receipt_time, observed_at)
        return observed_at
    near_observed_at = {}
    daily_observed_at = {}
    def daily_receipt_time(payload, event, fallback):
        if daily_single_response:
            return fallback
        if not isinstance(payload, dict):
            return None
        events = payload.get("events")
        stamps = payload.get("_clv_category_observed_at")
        if not isinstance(events, list) or not isinstance(stamps, list) or len(events) != len(stamps):
            return None
        # A backward category clock (including mixed older cache responses) is
        # not a trustworthy chronology. Do not repair it with the batch clock.
        known_stamps = [v for v in stamps if type(v) in (int, float)]
        if any(a > b for a, b in zip(known_stamps, known_stamps[1:])):
            return None
        for candidate, value in zip(events, stamps):
            if candidate is event and type(value) in (int, float):
                try:
                    witness = datetime.fromtimestamp(value, timezone.utc)
                except (ValueError, OverflowError, OSError):
                    return None
                return witness if now <= witness <= fallback else None
        return None

    def observe(eid: str, row: dict[str, Any], event: dict[str, Any], observed_at: datetime | None) -> None:
        nonlocal schedule_verified_this_run
        if bracket_events is not None and _provider_event_id(event) == eid:
            bracket_events[eid] = event
        observed = verified_schedule_observation(row, event, now)
        if observed is not None:
            schedule_updates[eid] = observed
            schedule_verified_this_run += 1
        if observed_at is not None:
            receipt_observations.append((observed_at, row, event))
        elif explicit(event)[0] or eid in actual_start_receipts:
            # Missing/older/untrusted category timing cannot create or contradict a receipt.
            mark_actual_start_incomplete(actual_start_receipts, now)
        started = start_observation(row, event, now)
        if started is not None:
            start_observations[eid] = started

    statuses: dict[str, dict[str, Any]] = {
        str(eid): dict(value)
        for eid, value in existing.items()
        if isinstance(value, dict)
        and str(value.get("status") or "") in TERMINAL_STATUSES
        # Repair snapshots prematurely settled from 'inprogress 2nd set'.
        # They must return to the due queue for verified final evidence.
        and not _explicitly_nonterminal_status(value.get("provider_status"))
        and (not public_contract_present or str(eid) in tracked_ids)
    }

    due: list[tuple[datetime, str, dict[str, Any]]] = []
    pending: dict[str, dict[str, str]] = {}
    for eid, row in rows.items():
        if eid in statuses:
            continue
        # A recently verified postponement must supersede the old feed ETA
        # when deciding which matches merit result lookups.
        corrected = schedule_updates.get(eid)
        scheduled = _parse_time((corrected or {}).get("scheduled_at") or row.get("scheduled_at") or row.get("date"))
        player1 = _player_id(row, "player1")
        player2 = _player_id(row, "player2")
        selection = _selection_id(row)
        if scheduled is None or not (player1 and player2 and selection):
            continue
        old = prior_pending.get(eid)
        old = old if isinstance(old, dict) else {}
        previous_side = str(old.get("n") or "").strip()
        if previous_side not in {"1", "2"}:
            # Older snapshots did not persist which participant had last been
            # queried. If the row was already checked, start with player2 on
            # the next run so a tight near-call cap cannot starve that side.
            previous_side = "2" if str(old.get("c") or "").strip() else "1"
        compact = {
            "t": scheduled.isoformat(), "s": selection,
            "a": player1, "b": player2, "c": str(old.get("c") or "")[:64],
            "p": "1", "n": previous_side,
        }
        # Keep postponed fixtures in the queue, without querying future starts.
        if eid in prior_pending:
            pending[eid] = compact
        if scheduled >= now:
            continue
        due.append((scheduled, eid, row))
        pending[eid] = compact

    # Preserve the full backlog, but under severe backlog pressure prioritize
    # the current Bratislava betting day (06:00–06:00) without increasing the
    # provider-request budget. At least one history slot remains available for
    # older pending fixtures so the backlog still drains.
    due.sort(key=lambda item: (item[0], item[1]))
    priority_limit = max(0, min(120, int(max_checks)))
    local_now = now.astimezone(ZoneInfo("Europe/Bratislava"))
    betting_day_start_local = local_now.replace(hour=6, minute=0, second=0, microsecond=0)
    if local_now < betting_day_start_local:
        betting_day_start_local -= timedelta(days=1)
    betting_day_start = betting_day_start_local.astimezone(timezone.utc)
    recent_due = [item for item in due if item[0] >= betting_day_start]
    backlog_due = [item for item in due if item[0] < betting_day_start]
    priority_mode = bool(
        recent_due and backlog_due and priority_limit >= 2
        and len(due) > max(40, priority_limit * 20)
    )

    def fairness_key(item: tuple[datetime, str, dict[str, Any]]):
        _, eid, _ = item
        old = prior_pending.get(eid)
        old = old if isinstance(old, dict) else {}
        last_checked = _parse_time(old.get("c"))
        return (
            last_checked or datetime.min.replace(tzinfo=timezone.utc),
            item[0],
            eid,
        )

    prior_errors = prior.get("provider_errors")
    prior_errors = prior_errors if isinstance(prior_errors, dict) else {}
    known_history_404 = int(prior_errors.get("ProviderError_HTTP_404") or 0) >= 2
    prefer_near = prior.get("preferred_route") == "near" or (
        known_history_404 and int(prior.get("successful_history") or 0) == 0
    )
    near_method = getattr(provider, "near_player_matches_for_status", None)
    daily_method = getattr(provider, "events_for_status_day", None)
    daily_single_response = not callable(daily_method)
    if not callable(daily_method):
        daily_method = getattr(provider, "events_with_odds_for_status_day", None)
    near_cache: dict[str, Any] = {}
    daily_cache: dict[str, Any] = {}
    max_near_checks = max(0, min(30, int(max_near_checks)))

    provider_errors: dict[str, int] = {}
    live_by_id: dict[str, dict[str, Any]] = {}
    nominal_requests = 0
    budget_paused = False
    request_count_before = getattr(provider, "request_count", None)
    if due:
        try:
            nominal_requests += 1
            live_events = provider.live_events()
            live_observed_at = receipt_time()
            live_by_id = {
                _provider_event_id(event): event
                for event in live_events
                if isinstance(event, dict) and _provider_event_id(event)
            }
            if bracket_events is not None:
                bracket_events.update(live_by_id)
            # C-017 shadow, zero extra requests: the live list already fetched
            # also covers issued rows that are NOT yet due. Record only the
            # start observation; display overlay and settlement stay unchanged.
            for live_eid, live_event in live_by_id.items():
                live_row = rows.get(live_eid)
                if live_row is None or live_eid in statuses:
                    continue
                receipt_observations.append((live_observed_at, live_row, live_event))
                started = start_observation(live_row, live_event, now)
                if started is not None:
                    start_observations[live_eid] = started
        except Exception as exc:
            code = _provider_error_code(exc)
            provider_errors[code] = provider_errors.get(code, 0) + 1
            if type(exc).__name__ == "SharedBudgetExhausted":
                # The shared daily quota guard stopped the call before it reached
                # the tennis provider. Preserve every pending fixture and exit
                # cleanly instead of retrying the same exhausted reservation.
                budget_paused = True

    checked = skipped_live = successful_history = matched_events = 0
    newly_resolved = consecutive_errors = near_attempts = unmatched = 0
    daily_attempts = daily_matches = 0
    daily_errors: dict[str, int] = {}
    next_due_id = ""
    settled_events: dict[str, dict[str, str]] = {}
    max_checks = priority_limit
    cursor = str(prior.get("next_due_id") or "")
    if priority_mode:
        recent_ordered = sorted(recent_due, key=fairness_key)
        backlog_ordered = sorted(backlog_due, key=fairness_key)
        recent_quota = min(len(recent_ordered), max(1, max_checks - 1))
        backlog_quota = min(len(backlog_ordered), max_checks - recent_quota)
        # If the current day has fewer candidates than the request budget,
        # give the unused slots back to the backlog.
        if recent_quota + backlog_quota < max_checks:
            backlog_quota = min(
                len(backlog_ordered), max_checks - recent_quota
            )
        ordered = (
            recent_ordered[:recent_quota]
            + backlog_ordered[:backlog_quota]
            + recent_ordered[recent_quota:]
            + backlog_ordered[backlog_quota:]
        )
    else:
        offset = next((i for i, (_, eid, _) in enumerate(due) if eid == cursor), 0)
        ordered = due[offset:] + due[:offset]

    # One live request can settle every due fixture, including those beyond
    # the per-event request budget of thirty.
    for _, eid, row in due:
        live_event = live_by_id.get(eid)
        if live_event is None:
            continue
        observe(eid, row, live_event, live_observed_at)
        result = classify_finished_event(row, live_event, checked_at=now)
        if result:
            statuses[eid] = result
            pending.pop(eid, None)
            newly_resolved += 1
            settled_events[eid] = {
                "event_id": eid,
                "match_status": str(result.get("status") or ""),
                "second_set_status": _second_set_outcome(row, live_event),
                "checked_at": now.isoformat(),
            }
        else:
            skipped_live += 1

    runtime_limited = False
    if budget_paused and ordered:
        next_due_id = ordered[0][1]
    for position, (scheduled, eid, row) in enumerate(ordered):
        if budget_paused:
            break
        if eid in statuses or eid in live_by_id:
            continue
        if deadline is not None and time.monotonic() >= deadline:
            runtime_limited = True
            time_budget_exhausted = True
            next_due_id = eid
            break
        if checked >= max_checks:
            next_due_id = eid
            break
        if prefer_near and near_attempts >= max_near_checks:
            next_due_id = eid
            break
        # Leave time for one provider call and durable snapshot persistence.
        if deadline is not None and time.monotonic() + 5.0 >= deadline:
            runtime_limited = True
            time_budget_exhausted = True
            next_due_id = eid
            break
        next_due_id = ordered[(position + 1) % len(ordered)][1]

        pending_state = pending.get(eid) if isinstance(pending.get(eid), dict) else {}
        near_side = str(pending_state.get("n") or "1")
        # Participant rotation is only for the compact near route. The legacy
        # previous-match route intentionally keeps player1 semantics because
        # existing backlog snapshots/tests rely on that stable lookup path.
        primary_key = (
            "player2" if prefer_near and near_side == "2" else "player1"
        )
        secondary_key = "player1" if primary_key == "player2" else "player2"
        player_id = _player_id(row, primary_key)
        checked += 1
        previous_checked_at = ""
        if eid in pending:
            previous_checked_at = str(pending[eid].get("c") or "")
            pending[eid]["c"] = now.isoformat()
        payload = None
        near_used = False

        # Prefer one exact daily event listing over two player-near calls.
        # A single cached response can settle every pick from the same date.
        event = None
        if callable(daily_method):
            day_key = scheduled.date().isoformat()
            try:
                if day_key not in daily_cache:
                    daily_attempts += 1
                    nominal_requests += 1
                    target_ids = {
                        target_eid for target_scheduled, target_eid, _ in due
                        if target_scheduled.date() == scheduled.date()
                    }
                    try:
                        daily_cache[day_key] = daily_method(
                            scheduled.date(), target_event_ids=target_ids,
                            max_category_requests=min(8, max_near_checks),
                        )
                    except TypeError:
                        # Compatibility with older/fake providers and the
                        # pre-match odds fallback while deployments roll.
                        daily_cache[day_key] = daily_method(scheduled.date())
                    daily_observed_at[day_key] = receipt_time()
                    if bracket_events is not None:
                        bracket_events.update(
                            (event_id, candidate)
                            for candidate in observed_rows(daily_cache[day_key])
                            if (event_id := _provider_event_id(candidate))
                        )
                daily_payload = daily_cache.get(day_key)
                event = next(
                    (candidate for candidate in observed_rows(daily_payload)
                     if _provider_event_id(candidate) == eid),
                    None,
                )
                if event is not None:
                    daily_matches += 1
                    successful_history += 1
            except Exception as exc:
                # This route is an optimization/fallback source, not a reason to
                # degrade the worker. Quota exhaustion remains authoritative.
                if type(exc).__name__ == "SharedBudgetExhausted":
                    budget_paused = True
                    checked = max(0, checked - 1)
                    if eid in pending:
                        pending[eid]["c"] = previous_checked_at
                    next_due_id = eid
                    break
                if type(exc).__name__ == "RequestBudgetExceeded":
                    next_due_id = eid
                    break
                daily_code = _provider_error_code(exc)
                daily_errors[daily_code] = daily_errors.get(daily_code, 0) + 1
                daily_cache[day_key] = None

        if event is not None:
            observe(eid, row, event, daily_receipt_time(daily_payload, event, daily_observed_at[day_key]))
            consecutive_errors = 0
            matched_events += 1
            result = classify_finished_event(row, event, checked_at=now)
            if result:
                statuses[eid] = result
                pending.pop(eid, None)
                newly_resolved += 1
                settled_events[eid] = {
                    "event_id": eid,
                    "match_status": str(result.get("status") or ""),
                    "second_set_status": _second_set_outcome(row, event),
                    "checked_at": now.isoformat(),
                }
                continue
            # The exact daily schedule is authoritative for a nonterminal
            # fixture ONLY after the provider player IDs match the issued
            # prediction. Do not spend two further /near calls every 30 min
            # for a postponed/interrupted match already seen on the calendar.
            # Keep it pending: the next worker run will recheck its state.
            home = event.get("homeTeam") if isinstance(event.get("homeTeam"), dict) else {}
            away = event.get("awayTeam") if isinstance(event.get("awayTeam"), dict) else {}
            feed_ids = {_player_id(row, "player1"), _player_id(row, "player2")}
            provider_ids = {str(home.get("id") or "").strip(),
                            str(away.get("id") or "").strip()}
            if (
                "" not in feed_ids and "" not in provider_ids
                and feed_ids == provider_ids
                and _explicitly_nonterminal_status(_status_text(event))
            ):
                continue

        try:
            if prefer_near:
                if player_id in near_cache:
                    payload = near_cache[player_id]
                else:
                    if near_attempts >= max_near_checks:
                        checked -= 1
                        next_due_id = eid
                        break
                    if not callable(near_method):
                        raise RuntimeError("NearStatusRouteUnavailable")
                    near_attempts += 1
                    nominal_requests += 1
                    payload = near_method(player_id)
                    near_cache[player_id] = payload
                    near_observed_at[player_id] = receipt_time()
                payload_observed_at = near_observed_at[player_id]
                near_used = True
            else:
                nominal_requests += 1
                payload = provider.previous_player_matches(player_id, 0)
                payload_observed_at = receipt_time()
        except Exception as exc:
            error_code = _provider_error_code(exc)
            provider_errors[error_code] = provider_errors.get(error_code, 0) + 1
            if type(exc).__name__ == "SharedBudgetExhausted":
                budget_paused = True
                checked = max(0, checked - 1)
                if eid in pending:
                    pending[eid]["c"] = previous_checked_at
                next_due_id = eid
                break
            if (
                not prefer_near and error_code.endswith("_HTTP_404")
                and callable(near_method) and near_attempts < max_near_checks
            ):
                # Do not start a second slow provider call near the deadline.
                if deadline is not None and time.monotonic() + 5.0 >= deadline:
                    runtime_limited = True
                    time_budget_exhausted = True
                    next_due_id = eid
                    break
                # Stop repeating the known 404 route once the documented
                # near-match endpoint succeeds for one real player.
                try:
                    near_attempts += 1
                    nominal_requests += 1
                    payload = near_method(player_id)
                    near_cache[player_id] = payload
                    near_observed_at[player_id] = receipt_time()
                    payload_observed_at = near_observed_at[player_id]
                    prefer_near = True
                    near_used = True
                except Exception as fallback_exc:
                    code = _provider_error_code(fallback_exc)
                    provider_errors[code] = provider_errors.get(code, 0) + 1
                    if type(fallback_exc).__name__ == "SharedBudgetExhausted":
                        budget_paused = True
                        checked = max(0, checked - 1)
                        if eid in pending:
                            pending[eid]["c"] = previous_checked_at
                        next_due_id = eid
                        break
                    if type(fallback_exc).__name__ == "RequestBudgetExceeded":
                        break
            elif type(exc).__name__ == "RequestBudgetExceeded":
                break

        if payload is None:
            consecutive_errors += 1
            if consecutive_errors >= 3:
                break
            continue

        consecutive_errors = 0
        successful_history += 1
        event = next(
            (candidate for candidate in observed_rows(payload)
             if _provider_event_id(candidate) == eid),
            None,
        )
        # The near endpoint only returns the closest previous/next event for one
        # player. If player1 has already played again, the target event can fall
        # out of that tiny window even though it is still the closest event for
        # player2. Try the other participant before leaving a finished match
        # permanently pending. The existing near/request caps still bound cost.
        if event is None and near_used:
            second_player_id = _player_id(row, secondary_key)
            if (
                second_player_id
                and second_player_id != player_id
                and near_attempts < max_near_checks
                and callable(near_method)
            ):
                try:
                    if second_player_id in near_cache:
                        second_payload = near_cache[second_player_id]
                    else:
                        near_attempts += 1
                        nominal_requests += 1
                        second_payload = near_method(second_player_id)
                        near_cache[second_player_id] = second_payload
                        near_observed_at[second_player_id] = receipt_time()
                    payload_observed_at = near_observed_at[second_player_id]
                    successful_history += 1
                    event = next(
                        (candidate for candidate in observed_rows(second_payload)
                         if _provider_event_id(candidate) == eid),
                        None,
                    )
                except Exception as exc:
                    error_code = _provider_error_code(exc)
                    provider_errors[error_code] = provider_errors.get(error_code, 0) + 1
                    if type(exc).__name__ == "SharedBudgetExhausted":
                        budget_paused = True
                        next_due_id = eid
                        break
                    if type(exc).__name__ == "RequestBudgetExceeded":
                        next_due_id = eid
                        break
        if event is None:
            if eid in pending:
                # Rotate the primary participant for the next scheduler run.
                # This guarantees both sides eventually get queried even when
                # BLINQ_MATCH_STATUS_NEAR_MAX_CHECKS equals the due-row count,
                # without increasing the per-run API ceiling.
                pending[eid]["n"] = "1" if primary_key == "player2" else "2"
            unmatched += 1
            continue
        matched_events += 1
        observe(eid, row, event, payload_observed_at)
        result = classify_finished_event(row, event, checked_at=now)
        if result:
            statuses[eid] = result
            pending.pop(eid, None)
            newly_resolved += 1
            settled_events[eid] = {
                "event_id": eid,
                "match_status": str(result.get("status") or ""),
                "second_set_status": _second_set_outcome(row, event),
                "checked_at": now.isoformat(),
            }

    # Reuse settlement calendars for the public, issued prediction sections.
    # This one shared, bounded pass also verifies fixture times BEFORE kickoff:
    # never poll generic tournament-board events that are not on the site.
    prestart_checked = prestart_verified = prestart_attempts = 0
    if callable(daily_method) and not budget_paused:
        candidates_by_day: dict[str, set[str]] = {}
        for eid, row in rows.items():
            if eid in statuses or not _scheduled_in_current_betting_day(row, now):
                continue
            original = _parse_time(row.get("scheduled_at") or row.get("date"))
            if original is not None:
                # Calendar requests are date-scoped; group by the local match
                # date to handle UTC/local midnight without losing fixtures.
                match_day = original.astimezone(ZoneInfo("Europe/Bratislava")).date()
                candidates_by_day.setdefault(match_day.isoformat(), set()).add(eid)
        day_order = sorted(candidates_by_day, key=lambda day: (-len(candidates_by_day[day]), day))
        # At most ONE optional new day per worker tick; due-event calendars
        # already fetched above are reused at zero additional provider cost.
        optional_calls = 0
        for day in day_order:
            if day not in daily_cache:
                if optional_calls >= 1 or deadline is None or time.monotonic() + 7 >= deadline:
                    continue
                limit = getattr(provider, "request_limit", None)
                count = getattr(provider, "request_count", 0)
                if isinstance(limit, int) and isinstance(count, int) and count + 7 >= limit:
                    break
                optional_calls += 1
                prestart_attempts += 1
                try:
                    nominal_requests += 1
                    target_day = datetime.fromisoformat(day).date()
                    try:
                        daily_cache[day] = daily_method(
                            target_day, target_event_ids=candidates_by_day[day],
                            max_category_requests=5,
                        )
                    except TypeError:
                        daily_cache[day] = daily_method(target_day)
                    daily_observed_at[day] = receipt_time()
                except Exception as exc:
                    if type(exc).__name__ in {"SharedBudgetExhausted", "SharedBudgetUnavailable"}:
                        budget_paused = True
                        break
                    code = _provider_error_code(exc)
                    daily_errors[code] = daily_errors.get(code, 0) + 1
                    daily_cache[day] = None
            if daily_cache.get(day) is None:
                continue
            prestart_checked += len(candidates_by_day[day])
            for event in observed_rows(daily_cache.get(day)):
                eid = _provider_event_id(event)
                row = rows.get(eid)
                if row is not None and eid in candidates_by_day[day]:
                    previously_observed = schedule_verified_this_run
                    observe(eid, row, event, daily_receipt_time(daily_cache[day], event, daily_observed_at[day]))
                    if schedule_verified_this_run > previously_observed:
                        prestart_verified += 1

    request_count_after = getattr(provider, "request_count", None)
    if isinstance(request_count_before, int) and isinstance(request_count_after, int):
        provider_requests = max(0, request_count_after - request_count_before)
    else:
        provider_requests = nominal_requests

    failed_history = checked - successful_history
    degraded = (
        checked > 0 and successful_history == 0 and failed_history > 0
        and not budget_paused
    )
    # Cached responses may be consumed out of order. Replay only the explicit
    # evidence in response-time order; the normal settlement clock is unchanged.
    completion_at = receipt_time()
    snapshot_at = now
    if not receipt_clock_regressed:
        for observed_at, row, event in sorted(receipt_observations, key=lambda item: item[0]):
            update_actual_start_receipt(actual_start_receipts, row, event, observed_at)
        snapshot_at = completion_at
    elif receipt_observations:
        # A dropped contradictory response may also settle the match; do not
        # attest completeness or permit earlier evidence after losing chronology.
        mark_actual_start_incomplete(actual_start_receipts, now)
    # Preserve a successful near-route preference, but never store private
    # provider payloads, player names or error text.
    return {
        "schema": 1,
        "updated_at": snapshot_at.isoformat(),
        "statuses": statuses,
        "tracked": len(rows),
        "due": len(due),
        "window_candidates": len(due),  # Legacy diagnostic, no window cutoff.
        "window_min_age_minutes": 0,
        "window_max_age_minutes": 0,
        "priority_mode": priority_mode,
        "betting_day_start": betting_day_start.isoformat(),
        "current_betting_day_due": len(recent_due),
        "backlog_due": len(backlog_due),
        "pending_count": len(pending),
        "pending": pending,
        "checked": checked,
        "skipped_live": skipped_live,
        "provider_requests": provider_requests,
        "time_budget_exhausted": time_budget_exhausted,
        "terminal": len(statuses),
        "newly_resolved": newly_resolved,
        "successful_history": successful_history,
        "failed_history": failed_history,
        "matched_events": matched_events,
        "provider_errors": provider_errors,
        "budget_paused": budget_paused,
        "degraded": degraded,
        "preferred_route": "near" if prefer_near else "history",
        "near_attempts": near_attempts,
        "daily_attempts": daily_attempts,
        "daily_matches": daily_matches,
        "daily_errors": daily_errors,
        "unmatched": unmatched,
        "next_due_id": next_due_id if len(due) > 1 else "",
        "runtime_limited": runtime_limited,
        "settled_events": list(settled_events.values()),
        "schedule_updates": schedule_updates,
        "schedule_verified": len(schedule_updates),
        "schedule_observations_this_run": schedule_verified_this_run,
        "prestart_checked": prestart_checked,
        "prestart_verified": prestart_verified,
        "prestart_attempts": prestart_attempts,
        "actual_start_receipts": clean_actual_start_receipts(actual_start_receipts, snapshot_at),
        "start_observations": start_observations,
        "start_observation_coverage": start_observation_coverage(
            rows, start_observations, set(statuses), now,
            schedule_updates=schedule_updates,
        ),
    }
