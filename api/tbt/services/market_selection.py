"""Odds-backed current-market selection for BlinQ dashboard sections.

This module never creates a new model probability. It only combines already
published Match Winner probabilities with a current provider-1 odds snapshot.
Aces/DF and Sets/Games remain separate model outputs and are intentionally not
fabricated here.
"""
from __future__ import annotations

import os

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import math
import re
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from ..providers.budget import RequestBudgetExceeded
from ..providers.native_winner import WinnerRejectReason, winner_markets
from ..providers.odds_quality import odds_unavailable
from .match_winner_quote import PROVENANCE_FIELDS, provenance, quote_time, oldest_time, newest_time
from .price_integrity import (
    extreme_winner_price_inversion, post_start_winner_quote,
    unsubstantiated_high_confidence_winner,
)
from .market_blend import blend_gate_view
from .market_anchored_rank import (
    EMERGENCY_TIER, MODE_MARKET, TOP_REJECT_REASON,
    annotate_rank_probability, emergency_fill, emergency_pool_member,
    rank_mode, rank_value, top_market_side_violation, top_min_picks,
)


MATCH_WINNER_MARKET_NAMES = {
    "full time",
    "fulltime",
    "match winner",
    "matchwinner",
    "winner",
    "moneyline",
}

# Match Winner publication policy v8 (BlinQ probability-first, 2026-09-11).
#
# Product rule: model probability and evidence quality decide whether a pick is
# publishable. Odds decide the public section. Edge/EV are diagnostics only.
# The active champion/model features and probability shrink are unchanged.
# ACCA and VALUE retain their 0.50 historical-depth floors. TOP alone uses
# 0.30 with a separate approved-competition TOP quote-discovery lane.
# Surface/price/identity guards and historical issued records stay unchanged.
# The ACCA public name uses legacy prime keys in JSON and Python.
#
# VALUE has assignment priority because close-odds candidates are scarce.
# TOP receives remaining >=1.50 selections; ACCA is the short-price (<1.50)
# branch.
SECTION_PRIORITY = ("value", "top_daily", "prime")

PUBLICATION_MIN_PROBABILITY = 0.60

PRIME_TOP_CORE_PROBABILITY = 0.68
PRIME_TOP_FALLBACK_PROBABILITY = 0.65
TOP_DYNAMIC_FALLBACK_MIN_PROBABILITY = 0.60
TOP_DYNAMIC_FALLBACK_TIERS = ()

# ACCA (legacy internal key: prime): decimal odds below 1.50 (no lower bound).
PRIME_MIN_PROBABILITY = PRIME_TOP_CORE_PROBABILITY
PRIME_DAILY_FLOOR = PRIME_TOP_FALLBACK_PROBABILITY
PRIME_PREFERRED_PROBABILITY = 0.80
PRIME_FALLBACK_PROBABILITIES = (0.78, 0.76, 0.74, 0.72, 0.70, 0.68)
PRIME_TARGET_COUNT = 10
PRIME_MIN_COUNT = 5
PRIME_MIN_DATA_DEPTH = 0.50
PRIME_MIN_SURFACE_MATCHES = 5
PRIME_MAX_NEGATIVE_EV = -1.0  # compatibility only; EV is not a publication gate
PRIME_MIN_ODDS = 1.20  # owner, 28 Dec 2026: the legs members combine, 1.20 to 1.49
PRIME_PREFERRED_MIN_ODDS = PRIME_MIN_ODDS
PRIME_PREFERRED_MAX_ODDS = 1.49
PRIME_MAX_ODDS_EXCLUSIVE = 1.50
PRIME_LIMIT = 30

# TOP BETS: >=1.50, excluding selections already claimed by Value.
TOP_PREFERRED_PROBABILITY = 0.80
TOP_SECONDARY_PROBABILITY = 0.78
TOP_STANDARD_PROBABILITY = 0.75
TOP_FALLBACK_PROBABILITIES = ()
TOP_MIN_PROBABILITY = TOP_DYNAMIC_FALLBACK_MIN_PROBABILITY
TOP_TARGET_COUNT = 3
TOP_MIN_COUNT = 3
TOP_MIN_DATA_DEPTH = 0.30
TOP_MIN_SURFACE_MATCHES = 5
TOP_MIN_ODDS: float | None = 1.50
TOP_FALLBACK_MIN_ODDS = 1.50
TOP_MIN_EDGE: float | None = None
TOP_MIN_EXPECTED_VALUE: float | None = None
TOP_LIMIT: int | None = 5
TOP_BACKUP_MIN_DATA_DEPTH = TOP_MIN_DATA_DEPTH
TOP_BACKUP_MIN_SURFACE_MATCHES = TOP_MIN_SURFACE_MATCHES

# VALUE: >=1.80 and a close two-way market. "15% odds difference" is measured
# symmetrically as abs(o1-o2) / mean(o1,o2), avoiding home/away asymmetry.
VALUE_MIN_PROBABILITY = PUBLICATION_MIN_PROBABILITY
VALUE_MIN_DATA_DEPTH = 0.50
VALUE_MIN_SURFACE_MATCHES = 3
VALUE_MIN_ODDS = 1.80  # exclusive; exactly 1.80 remains TOP
VALUE_MAX_ODDS_DIFFERENCE = 0.05  # owner 2026-12-22: 5 % at most (3 % left VALUE mostly empty)
VALUE_MIN_EDGE = 0.0  # compatibility only; not used for qualification
VALUE_MIN_EXPECTED_VALUE = -1.0  # compatibility only; not used for qualification
VALUE_LIMIT: int | None = 3  # owner 2026-12-20
VALUE_TARGET_COUNT = 10
VALUE_MIN_COUNT = 5
VALUE_FALLBACK_TIERS = ()


def _normal(value: Any) -> str:
    return " ".join(str(value or "").strip().casefold().replace("_", " ").split())


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def decimal_odds(value: Any) -> float | None:
    """Convert provider odds representations to decimal odds conservatively."""
    if value in (None, ""):
        return None
    if isinstance(value, str):
        text = value.strip()
        fraction = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*/\s*([0-9]+(?:\.[0-9]+)?)", text)
        if fraction:
            numerator, denominator = map(float, fraction.groups())
            if denominator <= 0:
                return None
            result = 1.0 + numerator / denominator
            return result if 1.01 <= result <= 1000 else None
    number = _number(value)
    if number is None:
        return None
    # TennisApi's *FractionalValue fields may be exposed as already-decimal
    # numbers in some wrappers. Values <= 1 cannot be safe decimal prices.
    return number if 1.01 <= number <= 1000 else None


def _walk_market_rows(
    value: Any, inherited_market: str = "", *, reasons: set[WinnerRejectReason] | None = None,
) -> Iterable[tuple[dict[str, Any], str]]:
    if isinstance(value, list):
        for item in value:
            yield from _walk_market_rows(item, inherited_market, reasons=reasons)
        return
    if not isinstance(value, dict):
        return
    if odds_unavailable(value):
        if reasons is not None and _is_match_winner_market(
            str(value.get("marketName") or value.get("market_name") or value.get("market") or inherited_market)
        ):
            reasons.add(WinnerRejectReason.UNAVAILABLE)
        return

    explicit_market = value.get("marketName") or value.get("market_name") or value.get("market")
    if isinstance(explicit_market, dict):
        explicit_market = explicit_market.get("name") or explicit_market.get("label")
    if not explicit_market and not inherited_market and not any(
        key in value for key in ("fractionalValue", "currentFractionalValue", "odds", "price", "decimalOdds", "decimal_odds", "value")
    ):
        # Some provider envelopes call the market container simply `name` and
        # put priced choices one level below it. Never reinterpret a priced
        # outcome's own `name` as a market name.
        if any(isinstance(value.get(key), (dict, list)) for key in ("choices", "outcomes", "options", "selections", "items", "rows")):
            explicit_market = value.get("name") or value.get("label")
    market = str(explicit_market or inherited_market or "").strip()

    # Yield dicts that can plausibly be a priced outcome.
    if any(
        key in value
        for key in (
            "fractionalValue", "currentFractionalValue", "odds", "price",
            "decimalOdds", "decimal_odds", "value",
        )
    ):
        yield value, market
    elif (reasons is not None and _is_match_winner_market(market)
          and not any(isinstance(value.get(key), (dict, list))
                      for key in ("choices", "outcomes", "options", "selections", "items", "rows"))
          and (_outcome_text(value) or any(value.get(key) for key in ("choiceCode", "outcomeCode", "type")))):
        reasons.add(WinnerRejectReason.MISSING_PRICE)

    for key, child in value.items():
        if key in {
            "marketName", "market_name", "market", "fractionalValue",
            "currentFractionalValue", "initialFractionalValue", "odds", "price",
            "decimalOdds", "decimal_odds", "value",
        }:
            continue
        if isinstance(child, (dict, list)):
            yield from _walk_market_rows(child, market, reasons=reasons)


def _is_match_winner_market(name: str) -> bool:
    normalized = _normal(name)
    compact = normalized.replace(" ", "")
    if "first set" in normalized or "set winner" in normalized or "tie break" in normalized:
        return False
    return normalized in MATCH_WINNER_MARKET_NAMES or compact in {x.replace(" ", "") for x in MATCH_WINNER_MARKET_NAMES}


def _outcome_text(row: dict[str, Any]) -> str:
    for key in (
        "choiceName", "choice_name", "outcomeName", "outcome_name", "label",
        "name", "choice", "outcome", "selection", "participantName", "teamName",
    ):
        value = row.get(key)
        if isinstance(value, dict):
            value = value.get("name") or value.get("label") or value.get("shortName")
        if value not in (None, ""):
            return str(value).strip()
    for key in ("team", "player", "participant"):
        value = row.get(key)
        if isinstance(value, dict):
            name = value.get("name") or value.get("shortName")
            if name:
                return str(name).strip()
    return ""


_WINNER_PRICE_KEYS = (
    "fractionalValue", "currentFractionalValue", "decimalOdds",
    "decimal_odds", "odds", "price", "value",
)


def _note_winner_reject(reasons, reason: WinnerRejectReason) -> None:
    if reasons is not None:
        reasons.add(reason)


def _has_winner_price(row):
    return any(key in row and row[key] is not None and row[key] != "" for key in _WINNER_PRICE_KEYS)


def _price(row: dict[str, Any]) -> float | None:
    for key in _WINNER_PRICE_KEYS:
        value = decimal_odds(row.get(key))
        if value is not None:
            return value
    return None


def _opening_price(row: dict[str, Any]) -> float | None:
    for key in ("initialFractionalValue", "openingOdds", "opening_odds"):
        value = decimal_odds(row.get(key))
        if value is not None:
            return value
    return None


def _match_side(label: str, player1: str, player2: str) -> int | None:
    text = _normal(label)
    if not text:
        return None
    p1 = _normal(player1)
    p2 = _normal(player2)
    aliases1 = {"1", "home", "home team", "player 1", "player1", p1}
    aliases2 = {"2", "away", "away team", "player 2", "player2", p2}
    # No substring fallback: "Ann" must never identify "Anna", and short
    # provider labels must not guess a player on a Match Winner quote.
    if text in aliases1 and text in aliases2:
        return None
    if text in aliases1:
        return 1
    if text in aliases2:
        return 2
    return None


def extract_match_winner_odds(
    payload: Any, player1_name: str, player2_name: str, *,
    reject_reasons: set[WinnerRejectReason] | None = None,
) -> dict[str, Any] | None:
    """Extract a two-way Full time / Match Winner market from provider payload.

    An optional diagnostic set receives fixed reason codes only on rejection.
    A valid quote is returned unchanged even when other candidates were rejected.
    """
    reasons: set[WinnerRejectReason] | None = set() if reject_reasons is not None else None
    native = winner_markets(payload, reasons=reasons)
    if native is None:
        quote = _extract_legacy_winner(payload, player1_name, player2_name, reasons)
    else:
        # Each explicit native market remains authoritative and isolated.
        valid = [quote for item in native if (
            quote := _extract_legacy_winner(item, player1_name, player2_name, reasons)
        ) is not None]
        if len(valid) > 1:
            _note_winner_reject(reasons, WinnerRejectReason.MULTIPLE_PAIRS)
        quote = valid[0] if len(valid) == 1 else None
    if quote is None and reject_reasons is not None:
        reject_reasons.update(reasons or {WinnerRejectReason.OTHER})
    return quote


def _container_sources(value: Any, out: dict[int, str] | None = None) -> dict[int, str]:
    """Map id(choice) -> provenance of the market container that holds it.

    In the native shape the bookmaker/feed provenance lives on the MARKET
    (``sourceId``/``fid``); each choice carries its own selection
    ``sourceId``, which differs per side and is not a bookmaker identity.
    """
    out = {} if out is None else out
    if isinstance(value, list):
        for item in value:
            _container_sources(item, out)
    elif isinstance(value, dict):
        market_source = value.get("sourceId", value.get("fid"))
        for key in ("choices", "outcomes", "options", "selections"):
            children = value.get(key)
            if isinstance(children, list) and market_source not in (None, ""):
                for child in children:
                    if isinstance(child, dict):
                        out[id(child)] = str(market_source)
        for child in value.values():
            if isinstance(child, (dict, list)):
                _container_sources(child, out)
    return out


def _extract_legacy_winner(payload, player1_name, player2_name, reasons):
    if reasons is not None and payload is None:
        reasons.add(WinnerRejectReason.EMPTY_RESPONSE)
    if reasons is not None and isinstance(payload, dict) and odds_unavailable(payload):
        reasons.add(WinnerRejectReason.UNAVAILABLE)
    # Group by bookmaker source: a two-way book must come from ONE source.
    # Keeping only the first row per side (old behaviour) paired side 1 of
    # source A with side 2 of source B, rejected it as SOURCE_CONFLICT and
    # threw away complete single-source pairs later in the same response.
    by_source: dict[str, dict[int, dict[str, Any]]] = {}
    source_order: list[str] = []
    saw_winner_row = False
    containers = _container_sources(payload)
    for row, market_name in _walk_market_rows(payload, reasons=reasons):
        if not _is_match_winner_market(market_name):
            continue
        saw_winner_row = True
        price = _price(row)
        if price is None:
            _note_winner_reject(reasons, WinnerRejectReason.INVALID_PRICE if _has_winner_price(row)
                                else WinnerRejectReason.MISSING_PRICE)
            continue
        side = _match_side(_outcome_text(row), player1_name, player2_name)
        if side is None:
            # Some provider shapes expose explicit home/away selector fields.
            selector = row.get("choiceCode") or row.get("outcomeCode") or row.get("type")
            side = _match_side(str(selector or ""), player1_name, player2_name)
        if side is None:
            _note_winner_reject(reasons, WinnerRejectReason.SIDE_MISMATCH)
            continue
        # Market-level provenance wins; a choice's own sourceId is only a
        # selection id when the container carries one.
        raw_source = containers.get(id(row)) or row.get("sourceId", row.get("source_id"))
        source_key = "" if raw_source in (None, "") else str(raw_source)
        if source_key not in by_source:
            by_source[source_key] = {}
            source_order.append(source_key)
        # First current price per side WITHIN one source; never across sources.
        by_source[source_key].setdefault(
            side,
            {
                "odds": price,
                "opening_odds": _opening_price(row),
                "change": row.get("change"),
                "source_id": raw_source,
                "price_at": quote_time(row),
                "bookmaker": row.get("bookmakerName") or row.get("bookmaker_name"),
            },
        )

    sides_seen = {side for group in by_source.values() for side in group}
    if 1 not in sides_seen or 2 not in sides_seen:
        if saw_winner_row or (reasons is not None and WinnerRejectReason.MISSING_PRICE in reasons):
            _note_winner_reject(reasons, WinnerRejectReason.INCOMPLETE_PAIR)
        elif not reasons:
            _note_winner_reject(reasons, WinnerRejectReason.NO_WINNER_MARKET)
        return None
    # Use the first source (response order) that prices BOTH sides itself.
    complete = [key for key in source_order if 1 in by_source[key] and 2 in by_source[key]]
    if not complete:
        # Both sides exist only across different sources: never mix them.
        # One-sided provenance is also insufficient to attribute the pair.
        known = {key != "" for key in source_order}
        _note_winner_reject(reasons, WinnerRejectReason.SOURCE_MISSING_ONE_SIDE
                            if known == {True, False} and len(source_order) == 2
                            else WinnerRejectReason.SOURCE_CONFLICT)
        return None
    prices = by_source[complete[0]]
    source1 = prices[1].get("source_id")
    known1 = known2 = source1 not in (None, "")
    o1, o2 = prices[1]["odds"], prices[2]["odds"]
    raw1, raw2 = 1.0 / o1, 1.0 / o2
    total = raw1 + raw2
    if not math.isfinite(total) or total <= 0:
        _note_winner_reject(reasons, WinnerRejectReason.INVALID_IMPLIED_TOTAL)
        return None
    return {
        "player1_odds": o1,
        "player2_odds": o2,
        "player1_opening_odds": prices[1].get("opening_odds"),
        "player2_opening_odds": prices[2].get("opening_odds"),
        "player1_implied_probability": raw1 / total,
        "player2_implied_probability": raw2 / total,
        "raw_overround": total - 1.0,
        "player1_change": prices[1].get("change"),
        "player2_change": prices[2].get("change"),
        "source_id": source1 if known1 else None,
        "source_id_known": known1 and known2,
        "odds_source_id": source1 if known1 else None,
        "odds_price_at": oldest_time(prices[i].get("price_at") for i in (1, 2)),
        "odds_price_latest_at": newest_time(prices[i].get("price_at") for i in (1, 2)),
        "odds_bookmaker": (prices[1].get("bookmaker") if prices[1].get("bookmaker")
                           and prices[1].get("bookmaker") == prices[2].get("bookmaker") else None),
        "odds_bookmakers": ([prices[1]["bookmaker"]] if prices[1].get("bookmaker")
                             and prices[1].get("bookmaker") == prices[2].get("bookmaker") else None),
        "odds_bookmaker_count": (1 if (prices[1].get("bookmaker") and
                                   prices[1].get("bookmaker") == prices[2].get("bookmaker")) else None),
        "odds_price_basis": "primary_single_source_pair",
    }


def betting_day_bounds(
    now: datetime,
    *,
    timezone_name: str = "Europe/Bratislava",
    start_hour: int = 6,
) -> tuple[datetime, datetime, str]:
    if now.tzinfo is None:
        raise ValueError("betting_day_bounds requires timezone-aware now")
    if not 0 <= int(start_hour) <= 23:
        raise ValueError("start_hour must be 0..23")
    zone = ZoneInfo(timezone_name)
    local = now.astimezone(zone)
    start = local.replace(hour=int(start_hour), minute=0, second=0, microsecond=0)
    if local < start:
        start -= timedelta(days=1)
    end = start + timedelta(days=1)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc), start.date().isoformat()


def _prediction_time(row: dict[str, Any]) -> datetime | None:
    try:
        value = datetime.fromisoformat(str(row.get("scheduled_at") or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if value.tzinfo is None:
        return None
    return value.astimezone(timezone.utc)


def _depth(row: dict[str, Any]) -> float:
    value = _number(row.get("data_depth"))
    if value is None:
        return 0.0
    return max(0.0, min(1.0, value))


def _surface_samples(row: dict[str, Any]) -> tuple[int, int]:
    """Return observed surface-history counts for both players.

    Missing/invalid quality metadata is intentionally treated as zero. The
    selector must fail closed rather than promoting a row whose surface depth
    cannot be demonstrated from the published point-in-time quality block.
    """
    quality = row.get("quality") if isinstance(row.get("quality"), dict) else {}
    p1 = quality.get("player1") if isinstance(quality.get("player1"), dict) else {}
    p2 = quality.get("player2") if isinstance(quality.get("player2"), dict) else {}

    def count(value: Any) -> int:
        number = _number(value)
        if number is None or number < 0:
            return 0
        return int(number)

    return count(p1.get("surface_matches")), count(p2.get("surface_matches"))


def _overall_samples(row: dict[str, Any]) -> tuple[int, int]:
    """Return point-in-time overall match counts for both players."""
    quality = row.get("quality") if isinstance(row.get("quality"), dict) else {}
    p1 = quality.get("player1") if isinstance(quality.get("player1"), dict) else {}
    p2 = quality.get("player2") if isinstance(quality.get("player2"), dict) else {}

    def count(value: Any) -> int:
        number = _number(value)
        if number is None or number < 0:
            return 0
        return int(number)

    return count(p1.get("matches")), count(p2.get("matches"))


def _prime_display_rank(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rank ACCA for presentation without changing the eligible radar pool."""
    if not cards:
        return []

    def percentile(values: list[float], value: float) -> float:
        ordered = sorted(values)
        if len(ordered) <= 1:
            return 1.0
        first = ordered.index(value)
        last = len(ordered) - 1 - ordered[::-1].index(value)
        return ((first + last) / 2.0) / (len(ordered) - 1)

    probabilities = [float(rank_value(card)) for card in cards]
    odds_values = [float(_number(card.get("odds")) or 0.0) for card in cards]
    ranked = []
    for card in cards:
        item = deepcopy(card)
        p = float(rank_value(card))
        odds = float(_number(card.get("odds")) or 0.0)
        probability_percentile = percentile(probabilities, p)
        odds_percentile = percentile(odds_values, odds)
        item["prime_display_score"] = 0.75 * probability_percentile + 0.25 * odds_percentile
        item["prime_probability_percentile"] = probability_percentile
        item["prime_odds_percentile"] = odds_percentile
        ranked.append(item)

    ranked.sort(
        key=lambda card: (
            _number(card.get("prime_display_score")) or 0.0,
            rank_value(card),
            _number(card.get("odds")) or 0.0,
            _depth(card),
            min(_surface_samples(card)),
            min(_overall_samples(card)),
        ),
        reverse=True,
    )
    return ranked


def _top_rank_key(card: dict[str, Any]) -> tuple[float, float, int, int, float]:
    """Confidence-first Top Bets ranking.

    Elo, surface Elo, H2H and form already contribute to model probability.
    The remaining terms measure how well-supported that probability is; price is
    deliberately only the final tiebreaker and edge/EV are not ranking inputs.
    """
    p1_surface, p2_surface = _surface_samples(card)
    p1_matches, p2_matches = _overall_samples(card)
    return (
        rank_value(card),
        _depth(card),
        min(p1_surface, p2_surface),
        min(p1_matches, p2_matches),
        _number(card.get("odds")) or 0.0,
    )




def _top_cascade_select(
    cards: list[dict[str, Any]],
    *,
    minimum_probability: float = TOP_MIN_PROBABILITY,
    target_count: int = TOP_TARGET_COUNT,
) -> tuple[list[dict[str, Any]], float | None, dict[str, int]]:
    """Select all cards in the first confidence tier that reaches the target.

    The input must already exclude Prime selections. This makes the cascade match
    the public product semantics: Top Bets are the strongest *remaining* picks.
    Lower tiers are fallback inventory, not mandatory filler.
    """
    minimum = float(minimum_probability)
    thresholds = [
        TOP_PREFERRED_PROBABILITY,
        TOP_SECONDARY_PROBABILITY,
        TOP_STANDARD_PROBABILITY,
        *TOP_FALLBACK_PROBABILITIES,
        minimum,
    ]
    thresholds = sorted({max(minimum, float(value)) for value in thresholds}, reverse=True)
    counts: dict[str, int] = {}
    selected: list[dict[str, Any]] = []
    applied_floor: float | None = None
    for threshold in thresholds:
        selected = [card for card in cards if (_number(card.get("probability")) or 0.0) >= threshold]
        counts[f"{threshold:.2f}"] = len(selected)
        applied_floor = threshold
        if len(selected) >= int(target_count):
            break
    return selected, applied_floor, counts


def _confidence_cascade_select(
    cards: list[dict[str, Any]],
    *,
    thresholds: Iterable[float],
    minimum_probability: float,
    target_count: int,
) -> tuple[list[dict[str, Any]], float | None, dict[str, int]]:
    """Return the strongest daily inventory, relaxing confidence only as needed.

    Quality/sample/odds gates must already have been applied by the caller. The
    cascade is therefore a ranking/fill policy, not a bypass around data quality.
    """
    minimum = float(minimum_probability)
    ordered = sorted({max(minimum, float(v)) for v in thresholds} | {minimum}, reverse=True)
    counts: dict[str, int] = {}
    selected: list[dict[str, Any]] = []
    applied_floor: float | None = None
    for threshold in ordered:
        selected = [card for card in cards if (_number(card.get("probability")) or 0.0) >= threshold]
        counts[f"{threshold:.2f}"] = len(selected)
        applied_floor = threshold
        if len(selected) >= int(target_count):
            break
    return selected, applied_floor, counts


def _value_tier_candidates(cards: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int], tuple[float, float, float] | None]:
    """Expand Value inventory through auditable positive-edge tiers."""
    counts: dict[str, int] = {}
    selected: list[dict[str, Any]] = []
    applied: tuple[float, float, float] | None = None
    for min_odds, min_edge, min_ev in VALUE_FALLBACK_TIERS:
        selected = [
            card for card in cards
            if _passes_price_guardrails(
                card, min_odds=min_odds, min_edge=min_edge, min_expected_value=min_ev
            )
        ]
        counts[f"odds{min_odds:.2f}_edge{min_edge:.2f}_ev{min_ev:.2f}"] = len(selected)
        applied = (min_odds, min_edge, min_ev)
        if len(selected) >= VALUE_TARGET_COUNT:
            break
    return selected, counts, applied

def _market_odds_difference(row: dict[str, Any]) -> float | None:
    """Symmetric relative difference between both current Match Winner prices."""
    market = row.get("match_winner_market") if isinstance(row.get("match_winner_market"), dict) else {}
    o1 = _number(market.get("player1_odds"))
    o2 = _number(market.get("player2_odds"))
    if o1 is None or o2 is None or o1 <= 1.0 or o2 <= 1.0:
        return None
    mean = (o1 + o2) / 2.0
    return abs(o1 - o2) / mean if mean > 0 else None


def _is_close_odds_value(row: dict[str, Any], max_difference: float | None = None) -> bool:
    limit = VALUE_MAX_ODDS_DIFFERENCE if max_difference is None else max_difference
    difference = _market_odds_difference(row)
    return difference is not None and difference <= float(limit) + 1e-12


def _value_qualification_audit(
    predictions: list[dict[str, Any]],
    *,
    min_probability: float,
    min_data_depth: float,
    min_surface_matches: int,
    min_odds: float,
    max_odds_difference: float,
) -> dict[str, Any]:
    """Explain why current Match Winner rows did or did not reach Value.

    Failure counts are intentionally non-exclusive: one row may fail more than
    one gate. This is diagnostics only and never changes selection.
    """
    model_rows = [
        row for row in predictions
        if isinstance(row, dict) and row.get("prediction_family") != "doubles"
    ]
    quoted = []
    missing_quote = 0
    for row in model_rows:
        card = _market_card(row)
        if card is None:
            missing_quote += 1
        else:
            quoted.append(card)

    failures = {
        "probability_below_min": 0,
        "data_depth_below_min": 0,
        "surface_sample_below_min": 0,
        "odds_below_min": 0,
        "missing_two_way_market": 0,
        "odds_spread_above_max": 0,
    }
    qualified = 0
    for card in quoted:
        probability_ok = _confidence(card) + 1e-12 >= float(min_probability)
        depth_ok = _depth(card) + 1e-12 >= float(min_data_depth)
        p1_surface, p2_surface = _surface_samples(card)
        surface_ok = (
            p1_surface >= int(min_surface_matches)
            and p2_surface >= int(min_surface_matches)
        )
        odds = _number(card.get("odds"))
        odds_ok = odds is not None and odds > max(VALUE_MIN_ODDS, float(min_odds))
        difference = _market_odds_difference(card)
        two_way_ok = difference is not None
        spread_ok = two_way_ok and difference <= float(max_odds_difference) + 1e-12

        if not probability_ok:
            failures["probability_below_min"] += 1
        if not depth_ok:
            failures["data_depth_below_min"] += 1
        if not surface_ok:
            failures["surface_sample_below_min"] += 1
        if not odds_ok:
            failures["odds_below_min"] += 1
        if not two_way_ok:
            failures["missing_two_way_market"] += 1
        elif not spread_ok:
            failures["odds_spread_above_max"] += 1

        if probability_ok and depth_ok and surface_ok and odds_ok and spread_ok:
            qualified += 1

    return {
        "model_rows": len(model_rows),
        "real_match_winner_quote_attached": len(quoted),
        "missing_real_match_winner_quote": missing_quote,
        "qualified": qualified,
        "failure_counts_nonexclusive": failures,
        "thresholds": {
            "min_probability": float(min_probability),
            "min_data_depth": float(min_data_depth),
            "min_surface_matches_each": int(min_surface_matches),
            "min_odds": float(min_odds),
            "max_two_way_odds_difference": float(max_odds_difference),
        },
        "selection_unchanged": True,
    }


def _passes_candidate_gate(
    row: dict[str, Any],
    *,
    min_probability: float,
    min_data_depth: float,
    min_surface_matches: int,
) -> bool:
    p1_surface, p2_surface = _surface_samples(row)
    return (
        _confidence(row) >= float(min_probability)
        and _depth(row) >= float(min_data_depth)
        and p1_surface >= int(min_surface_matches)
        and p2_surface >= int(min_surface_matches)
    )


def _raw_confidence(row: dict[str, Any]) -> float:
    value = _number(row.get("confidence"))
    if value is not None and 0 < value < 1:
        return max(value, 1.0 - value)
    players = [row.get("player1") or {}, row.get("player2") or {}]
    probabilities = [_number(player.get("probability")) for player in players if isinstance(player, dict)]
    probabilities = [p for p in probabilities if p is not None and 0 < p < 1]
    return max(probabilities, default=0.0)


def _blinq_probability(row: dict[str, Any]) -> float:
    """Evidence-adjusted public probability.

    The calibrated model probability is shrunk toward 50/50 in direct
    proportion to observed data depth. This keeps the model signal intact while
    preventing a high raw probability from being presented as equally certain
    when the historical sample is shallow. Surface history remains a separate
    hard gate and is not double-counted here.
    """
    raw = _raw_confidence(row)
    if not 0.5 <= raw < 1.0:
        return 0.0
    reliability = _depth(row)
    return 0.5 + (raw - 0.5) * reliability


def _confidence(row: dict[str, Any]) -> float:
    explicit = _number(row.get("blinq_probability"))
    if explicit is not None and 0.5 <= explicit < 1.0:
        return explicit
    return _blinq_probability(row)


def attach_match_winner_market(
    row: dict[str, Any],
    market: dict[str, Any],
    *,
    captured_at: datetime,
    provider_id: int = 1,
    betting_day: str | None = None,
) -> dict[str, Any]:
    result = deepcopy(row)
    p1 = result.get("player1") if isinstance(result.get("player1"), dict) else {}
    p2 = result.get("player2") if isinstance(result.get("player2"), dict) else {}
    winner_id = str(result.get("winner_id") or "")
    p1_id, p2_id = str(p1.get("id") or ""), str(p2.get("id") or "")
    if winner_id == p1_id:
        model_probability = _number(p1.get("probability")) or 0.0
        odds = market["player1_odds"]
        implied = market["player1_implied_probability"]
        selection = p1.get("name") or "Player 1"
    elif winner_id == p2_id:
        model_probability = _number(p2.get("probability")) or 0.0
        odds = market["player2_odds"]
        implied = market["player2_implied_probability"]
        selection = p2.get("name") or "Player 2"
    else:
        return result

    blinq_probability = 0.5 + (model_probability - 0.5) * _depth(result)
    edge = model_probability - implied
    expected_value = model_probability * odds - 1.0
    quote_provenance = provenance(market, int(provider_id))
    result["match_winner_market"] = {
        **market, **quote_provenance,
        "provider_id": int(provider_id),
        "source": {2: "propline", 5: "pulse_sk"}.get(int(provider_id), "tennisapi_provider_1"),
        "captured_at": captured_at.astimezone(timezone.utc).isoformat(),
        "betting_day": betting_day,
    }
    result["betting"] = {
        **quote_provenance,
        "market": "match_winner",
        "selection": selection,
        "selection_id": winner_id,
        "odds": odds,
        "fair_implied_probability": implied,
        "model_probability": model_probability,
        "blinq_probability": blinq_probability,
        "historical_count_depth": _depth(result),
        "probability_reliability": None,
        "reliability_status": "not_established_by_history_count",
        # Freeze model-time ranks from the predictor's point-in-time row.
        # Presentation may fill player ranks later; it is never evidence for
        # authorizing an originally unsupported high-confidence bet.
        "model_time_ranks": {
            "player1": rank if (rank := _number(p1.get("rank"))) is not None and rank > 0 else None,
            "player2": rank if (rank := _number(p2.get("rank"))) is not None and rank > 0 else None,
        },
        "edge": edge,
        "expected_value": expected_value,
        "provider_id": int(provider_id),
        "captured_at": captured_at.astimezone(timezone.utc).isoformat(),
        "betting_day": betting_day,
    }
    return result


def enrich_current_betting_day_odds(
    provider: Any,
    predictions: list[dict[str, Any]],
    *,
    now: datetime,
    max_events: int = 150,
    provider_id: int = 1,
    timezone_name: str = "Europe/Bratislava",
    start_hour: int = 6,
    candidate_min_probability: float = min(VALUE_MIN_PROBABILITY, TOP_MIN_PROBABILITY),
    candidate_min_data_depth: float = VALUE_MIN_DATA_DEPTH,
    candidate_min_surface_matches: int = VALUE_MIN_SURFACE_MATCHES,
    quarantine=None,
    prefetched_payloads: dict[str, Any] | None = None,
    prefetched_at: dict[str, datetime] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fetch provider-1 odds only for plausible published betting candidates.

    Odds calls are intentionally *not* spent on the entire upcoming board.
    Discovery uses the lower TOP/Value probability floor so morning TOP can
    cover supported Match Winner candidates. The existing provider quota, 6/s throttle and common budget
    guard remain the only paid API path. Final market gates stay independent.
    """
    start, end, day_key = betting_day_bounds(
        now, timezone_name=timezone_name, start_hour=start_hour
    )
    indexed = {str(row.get("event_id") or ""): deepcopy(row) for row in predictions}
    candidates = []
    started_predictions_skipped = 0
    # Mutually exclusive first failures on the standard lane, only after
    # both lanes declined the row. These events made no primary request here.
    gate_skips = dict(probability=0, depth=0, surface=0)
    outside_window = 0
    for row in indexed.values():
        scheduled = _prediction_time(row)
        if scheduled is None or not start <= scheduled < end:
            outside_window += 1
            continue
        # Never spend quote budget or attach a fresh actionable Match Winner
        # price to an event whose scheduled start has already passed.
        if scheduled <= now:
            started_predictions_skipped += 1
            continue
        # Retain the old VALUE/ACCA pre-price gate; admit shallower rows only
        # through the approved singles TOP lane (not generic ITF/UTR).
        from .top_policy import competition_group
        standard_candidate = _passes_candidate_gate(
            row,
            min_probability=candidate_min_probability,
            min_data_depth=candidate_min_data_depth,
            min_surface_matches=candidate_min_surface_matches,
        )
        top_candidate = (
            competition_group(row) in {"ATP", "WTA", "Challenger", "WTA 125", "BJK Cup", "Davis Cup"}
            and _passes_candidate_gate(
                row,
                min_probability=max(TOP_MIN_PROBABILITY, candidate_min_probability),
                min_data_depth=TOP_MIN_DATA_DEPTH,
                min_surface_matches=TOP_MIN_SURFACE_MATCHES,
            )
        )
        if not (standard_candidate or top_candidate):
            if _confidence(row) < float(candidate_min_probability):
                gate_skips["probability"] += 1
            elif _depth(row) < float(candidate_min_data_depth):
                gate_skips["depth"] += 1
            else:
                gate_skips["surface"] += 1
            continue
        candidates.append(row)
    # Spend scarce odds calls on the strongest/data-richest predictions first.
    candidates.sort(key=lambda row: (_confidence(row), _depth(row)), reverse=True)
    eligible_candidates = len(candidates)
    if max_events > 0:
        candidates = candidates[:max_events]

    report = {
        "betting_day": day_key,
        "timezone": timezone_name,
        "start_hour": int(start_hour),
        "candidates": len(candidates),
        "eligible_candidates": eligible_candidates,
        "input_rows": len(predictions),
        "indexed_rows": len(indexed),
        "outside_window_or_unscheduled": outside_window,
        "started_predictions_skipped": started_predictions_skipped,
        "ineligible_standard_first_failure": gate_skips,
        "missing_event_id_skipped": 0,
        "limited_out": max(0, eligible_candidates - len(candidates)),
        "max_events": int(max_events),
        "odds_requested": 0,
        "odds_available": 0,
        "odds_unavailable": 0,
        "errors": 0,
        "error_types": {},
        "unavailable_reasons": {},
        "primary_winner_reject_reasons": {},  # nonexclusive response counts (provider 1 only)
        "failed_prefetch_retried": 0,
        "provider_call_attempts": 0,
        "cache_hits": 0,
        "stopped_on_budget": False,
        "skipped_budget": 0,
        "provider_id": int(provider_id),
        "candidate_gate": {
            "min_probability": float(candidate_min_probability),
            "min_data_depth": float(candidate_min_data_depth),
            "min_surface_matches_each": int(candidate_min_surface_matches),
            "top_only_lane": {
                "min_probability": max(TOP_MIN_PROBABILITY, float(candidate_min_probability)),
                "min_data_depth": TOP_MIN_DATA_DEPTH,
                "min_surface_matches_each": TOP_MIN_SURFACE_MATCHES,
                "approved_competitions_only": True,
            },
        },
    }
    for row in candidates:
        event_id = str(row.get("event_id") or "").strip()
        if not event_id:
            report["missing_event_id_skipped"] += 1
            continue
        p1 = row.get("player1") if isinstance(row.get("player1"), dict) else {}
        p2 = row.get("player2") if isinstance(row.get("player2"), dict) else {}
        # A failed projection prefetch stores None, not a valid negative market.
        # One ordinary guarded winner request may recover it; no unmetered retry.
        has_prefetch = prefetched_payloads is not None and event_id in prefetched_payloads
        cached = has_prefetch and prefetched_payloads[event_id] is not None
        if report["stopped_on_budget"] and not cached:
            report["skipped_budget"] += 1
            continue
        try:
            report["odds_requested"] += 1
            # Share the initial odds-first provider response with Match Winner
            # to avoid querying the same event twice in a refresh.
            if cached:
                report["cache_hits"] += 1
                payload = prefetched_payloads[event_id]
            else:
                if has_prefetch:
                    report["failed_prefetch_retried"] += 1
                observed_fetch = getattr(type(provider), "event_odds_observed", None)
                use_receipt = (prefetched_at is not None and callable(observed_fetch)
                               and getattr(provider, "_verified_raw_cache", None) is not None)
                if use_receipt:
                    before = provider.request_count
                    try:
                        payload, capture_at = provider.event_odds_observed(
                            event_id, provider_id=provider_id, expected_players=(p1.get("id"), p2.get("id")))
                    finally:
                        count = max(0, provider.request_count - before)
                        report["provider_call_attempts"] += count
                    if count == 0:
                        report["cache_hits"] += 1
                else:
                    report["provider_call_attempts"] += 1
                    payload = provider.event_odds(event_id, provider_id=provider_id)
                    capture_at = datetime.now(timezone.utc)
                if prefetched_payloads is not None:
                    prefetched_payloads[event_id] = payload
                if prefetched_at is not None:
                    prefetched_at[event_id] = capture_at
            # If the provider echoes the event identity, it must match the
            # requested fixture. Do not treat a wrong-event response as a price.
            if isinstance(payload, dict) and payload.get("eventId", payload.get("event_id")) is not None and str(payload.get("eventId", payload.get("event_id"))) != event_id:
                report["odds_unavailable"] += 1
                reasons = report["unavailable_reasons"]
                reasons["provider_event_identity_mismatch"] = reasons.get("provider_event_identity_mismatch", 0) + 1
                if provider_id == 1:
                    typed = report["primary_winner_reject_reasons"]
                    key = WinnerRejectReason.EVENT_MISMATCH.value
                    typed[key] = typed.get(key, 0) + 1
                continue
            typed_rejections = set() if provider_id == 1 else None
            market = extract_match_winner_odds(
                payload,
                str(p1.get("name") or ""),
                str(p2.get("name") or ""),
                reject_reasons=typed_rejections,
            )
        except RequestBudgetExceeded:
            # Quota exhaustion is not a bookmaker/provider error. Reuse cached
            # responses for later candidates, but stop further outbound attempts.
            report["stopped_on_budget"] = True
            report["skipped_budget"] += 1
            continue
        except Exception as exc:
            if prefetched_payloads is not None:
                prefetched_payloads[event_id] = None
            report["errors"] += 1
            # Aggregate categories only: never put provider response bodies or
            # potentially sensitive exception text into published diagnostics.
            status = re.search(r"HTTP\s+(\d{3})\b", str(exc))
            category = "http_" + status.group(1) if status else type(exc).__name__
            report["error_types"][category] = report["error_types"].get(category, 0) + 1
            continue
        if market is None:
            report["odds_unavailable"] += 1
            typed = report["primary_winner_reject_reasons"]
            for code in sorted(typed_rejections or (), key=lambda item: item.value):
                typed[code.value] = typed.get(code.value, 0) + 1
            if payload is None:
                reason = "empty_response"
            elif isinstance(payload, dict) and odds_unavailable(payload):
                reason = "suspended_payload"
            elif isinstance(payload, dict) and isinstance(payload.get("markets"), list) and any(isinstance(m, dict) and "marketId" in m for m in payload["markets"]):
                reason = ("invalid_or_incomplete_native_winner" if any(isinstance(m, dict) and str(m.get("marketId")) == "1" for m in payload["markets"]) else "no_native_winner_market")
            elif not any(_is_match_winner_market(name) for _, name in _walk_market_rows(payload)):
                reason = "no_match_winner_market"
            else:
                reason = "invalid_or_incomplete_two_way_quote"
            reasons = report["unavailable_reasons"]
            reasons[reason] = reasons.get(reason, 0) + 1
            if reason == "invalid_or_incomplete_native_winner":
                samples = report.setdefault("native_winner_shape_samples", [])
                if len(samples) < _NATIVE_SHAPE_SAMPLE_LIMIT:
                    try:
                        samples.append(_native_winner_shape(payload))
                    except Exception:
                        # Optional diagnostics must never change enrichment or
                        # emit provider payloads/exception text on failure.
                        samples.append({"diagnostic_unavailable": True})
            continue
        # Runtime passes the real fetch clock separately from the betting-day
        # selection clock. Legacy pure callers retain their supplied clock;
        # odds_price_at remains NULL unless the provider supplies evidence.
        capture = prefetched_at.get(event_id) if prefetched_at is not None else now
        if capture is None:
            report["odds_unavailable"] += 1
            reasons = report["unavailable_reasons"]
            reasons["missing_fetch_timestamp"] = reasons.get("missing_fetch_timestamp", 0) + 1
            continue
        if capture >= _prediction_time(row):
            report["odds_unavailable"] += 1
            reasons = report["unavailable_reasons"]
            reasons["post_start_fetch"] = reasons.get("post_start_fetch", 0) + 1
            continue
        try:
            indexed[event_id] = attach_match_winner_market(
                row,
                market,
                captured_at=capture,
                provider_id=provider_id,
                betting_day=day_key,
            )
            report["odds_available"] += 1
        except Exception as exc:
            if quarantine is None:
                raise
            quarantine.append({"event_id": event_id, "stage": "odds", "reason": type(exc).__name__})
            indexed[event_id] = None


    enriched = [indexed.get(str(row.get("event_id") or ""), deepcopy(row)) for row in predictions]
    enriched = [row for row in enriched if row is not None]
    report["coverage"] = (
        report["odds_available"] / report["odds_requested"]
        if report["odds_requested"] else 0.0
    )
    return enriched, report


def _market_card(row: dict[str, Any]) -> dict[str, Any] | None:
    betting = row.get("betting") if isinstance(row.get("betting"), dict) else {}
    if betting.get("market") != "match_winner":
        return None
    # Only authenticated primary prices enter new Match Winner selections.
    market = row.get("match_winner_market") or {}
    import os as _os
    primary_only = _os.getenv("BLINQ_PROPLINE_WINNER_FALLBACK", "true").strip().lower() == "false"
    if primary_only and (not isinstance(market, dict) or str(betting.get("provider_id")) != "1"
            or str(market.get("provider_id", 1)) != "1"
            or betting.get("odds_source") not in (None, "primary")
            or market.get("source") not in (None, "tennisapi_provider_1", "primary")):
        return None
    card = deepcopy(row)
    # Publication candidates are private ledger state and must never be exposed
    # in the serving feed.
    card.pop("market_publication_candidates", None)
    card["market"] = "match_winner"
    card["market_type"] = "Match Winner"
    card["pick"] = betting.get("selection")
    card["selection"] = betting.get("selection")
    card["odds"] = betting.get("odds")
    card["edge"] = betting.get("edge")
    card["expected_value"] = betting.get("expected_value")
    raw_probability = _number(betting.get("model_probability"))
    adjusted_probability = _number(betting.get("blinq_probability"))
    if adjusted_probability is None:
        adjusted_probability = _blinq_probability(card)
    card["raw_model_probability"] = raw_probability
    card["blinq_probability"] = adjusted_probability
    card["historical_count_depth"] = _depth(card)
    card["probability_reliability"] = None
    card["reliability_status"] = "not_established_by_history_count"
    card["probability"] = adjusted_probability
    card["fair_implied_probability"] = betting.get("fair_implied_probability")
    card["betting_day"] = betting.get("betting_day")
    if rank_mode() == MODE_MARKET:
        # Ordering-only annotation, never a public probability/eligibility edit.
        annotate_rank_probability(card)
    return card


def _selection_identity(row: dict[str, Any]) -> str:
    betting = row.get("betting") if isinstance(row.get("betting"), dict) else {}
    event_id = str(row.get("event_id") or row.get("id") or "").strip()
    selection_id = str(betting.get("selection_id") or row.get("selection_id") or "").strip()
    market = str(betting.get("market") or row.get("market") or "match_winner").strip()
    betting_day = str(betting.get("betting_day") or row.get("betting_day") or "").strip()
    if not event_id or not selection_id:
        return ""  # AUD-02: incomplete identity never claims a public slot
    return f"{market}:{betting_day}:{event_id}:{selection_id}"


def _passes_price_guardrails(
    card: dict[str, Any],
    *,
    min_odds: float | None = None,
    min_edge: float | None = None,
    min_expected_value: float | None = None,
    min_expected_value_inclusive: float | None = None,
) -> bool:
    odds = _number(card.get("odds"))
    edge = _number(card.get("edge"))
    expected_value = _number(card.get("expected_value"))
    if min_odds is not None and (odds is None or odds < float(min_odds)):
        return False
    if min_edge is not None and (edge is None or edge < float(min_edge)):
        return False
    if min_expected_value is not None and (
        expected_value is None or expected_value < float(min_expected_value)
    ):
        return False
    if min_expected_value_inclusive is not None and (
        expected_value is None
        or expected_value < float(min_expected_value_inclusive)
    ):
        return False
    return True


def _exclusive_section_assignment(
    qualified: dict[str, list[dict[str, Any]]],
    *,
    priority: tuple[str, ...] = SECTION_PRIORITY,
    limits: dict[str, int | None] | None = None,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, int], dict[str, int]]:
    """Assign every *published* selection to at most one public section.

    Limits are applied during priority assignment, not afterwards. A row that is
    #11 for Top Bets is therefore not reserved/hidden from Value merely because
    it qualified for Top; only actually selected public offers consume identity.
    """
    selected = {name: [] for name in qualified}
    used: set[str] = set()
    removed = {name: 0 for name in qualified}
    limited_out = {name: 0 for name in qualified}
    limits = limits or {}

    def assign(section: str, cards: list[dict[str, Any]]) -> None:
        raw_limit = limits.get(section)
        limit = None if raw_limit is None or raw_limit < 0 else int(raw_limit)
        for card in cards:
            identity = _selection_identity(card)
            if not identity or identity in used:
                removed[section] = removed.get(section, 0) + 1
                continue
            if limit is not None and len(selected.setdefault(section, [])) >= limit:
                limited_out[section] = limited_out.get(section, 0) + 1
                # Do not reserve identity: a lower-priority strategy may still
                # publish this row if it independently qualifies there.
                continue
            used.add(identity)
            item = deepcopy(card)
            item["primary_section"] = section
            selected.setdefault(section, []).append(item)

    for section in priority:
        assign(section, qualified.get(section, []))

    # Keep forward compatibility if a future caller supplies a section that is
    # not yet present in SECTION_PRIORITY.
    for section, cards in qualified.items():
        if section in priority:
            continue
        assign(section, cards)
    return selected, removed, limited_out


def _fill_to_minimum(
    core: list[dict[str, Any]],
    fallback_pool: list[dict[str, Any]],
    *,
    minimum_count: int,
    rank_key,
) -> tuple[list[dict[str, Any]], int]:
    """ACCA compatibility helper: fill from its existing fallback pool."""
    selected = list(core)
    if len(selected) >= int(minimum_count):
        selected.sort(key=rank_key, reverse=True)
        return selected, 0
    used = {_selection_identity(card) for card in selected}
    added = 0
    for card in sorted(fallback_pool, key=rank_key, reverse=True):
        identity = _selection_identity(card)
        if identity in used:
            continue
        selected.append(card)
        used.add(identity)
        added += 1
        if len(selected) >= int(minimum_count):
            break
    selected.sort(key=rank_key, reverse=True)
    return selected, added


def _top_quality_rank(card: dict[str, Any]) -> tuple:
    """Sports evidence tie-break only. Counts are not calibrated confidence."""
    return (_depth(card),
            min(_surface_samples(card)), min(_overall_samples(card)),
            _selection_identity(card))


def _low_odds_fill_floor() -> float | None:
    """Conditional TOP fill below 1.50. The admin 'Ponuka' key
    TBT_TOP_LOW_ODDS_FILL wins; TBT_TOP_LOW_ODDS_FLOOR is the workflow default."""
    for key in ("TBT_TOP_LOW_ODDS_FILL", "TBT_TOP_LOW_ODDS_FLOOR"):
        try:
            v = float(os.environ.get(key, "") or 0)
        except ValueError:
            continue
        if 1.30 <= v < 1.50:
            return v
    return None


def value_level_ok(card: dict[str, Any]) -> bool:
    """Admin 'Ponuka': Value only in listed competitions (empty = all).
    ITF is split by tour: ITF-M (ATP tour) / ITF-W (WTA tour)."""
    raw = str(os.environ.get("TBT_VALUE_LEVELS", "")).strip()
    from .top_policy import competition_group
    group = competition_group(card)
    if group == "ITF":
        # Owner 4 Dec: only ITF-M may be eligible for new VALUE, subject to
        # the configured list. Do not modify the admin settings themselves.
        if str(card.get("tour") or "").upper() != "ATP":
            return False
        group = "ITF-M"
    if not raw:
        return True
    from .tiers import TIERS, tier_of
    allowed = {x.strip() for x in raw.split(",") if x.strip()}
    if group in allowed:
        return True
    if group not in ("ATP", "WTA"):
        return False
    tier = tier_of(card)
    return tier in TIERS and tier not in ("ITF-W", "doubles") and tier in allowed


def _rank_full_slate_top(core: list[dict[str, Any]], backup: list[dict[str, Any]],
                         *, target: int | None = None,
                         minimum: int = TOP_MIN_COUNT) -> tuple[list[dict[str, Any]], int, dict[str, Any]]:
    """Rank approved Match Winner categories with main tours first; never force fill.

    Identity, competition and quote guards run before this stage.
    Odds and outcomes never contribute to ranking.
    """
    from .top_policy import competition_group
    selected = []
    seen = set()
    tier = {"ATP": 0, "WTA": 0, "Challenger": 1, "WTA 125": 1,
            "BJK Cup": 1, "Davis Cup": 1}
    ranked = sorted(core, key=lambda card: (
        tier.get(competition_group(card), 99),
        -float(rank_value(card)),
        str(card.get("event_id") or "")))
    for card in ranked:
        event = str(card.get("event_id") or "")
        group = competition_group(card)
        if group not in tier:
            continue
        probability = _number(card.get("probability")) or 0
        if probability < TOP_MIN_PROBABILITY:
            continue
        if not event or event in seen or (target is not None and len(selected) >= target):
            continue
        item = deepcopy(card)
        item["selection_tier"] = "sports_0.60"
        selected.append(item)
        seen.add(event)
    return selected, 0, {
        "step": 0, "min_probability": TOP_MIN_PROBABILITY,
        "min_odds": TOP_FALLBACK_MIN_ODDS, "target": target, "minimum": minimum,
        "core_pool": len(core), "backup_pool": 0, "backup_selected": 0,
        "shortfall": max(0, minimum - len(selected)), "applied_tiers": [],
        "rank": "competition_tier_then_probability_desc_then_event_id",
    }


def _fill_top_dynamic(
    core: list[dict[str, Any]],
    fallback_pool: list[dict[str, Any]],
    *,
    minimum_count: int,
    rank_key,
    minimum_probability: float = TOP_DYNAMIC_FALLBACK_MIN_PROBABILITY,
) -> tuple[list[dict[str, Any]], int, dict[str, Any]]:
    """Publish ALL above the first qualifying 80/78/75/70 tier; odds >=1.50."""
    selected = list(core)
    selected.sort(key=rank_key, reverse=True)
    if len(selected) >= int(minimum_count):
        return selected, 0, {"step": 0, "min_probability": TOP_PREFERRED_PROBABILITY, "min_odds": TOP_MIN_ODDS}

    used = {_selection_identity(card) for card in selected}
    added = 0
    applied = {"step": 0, "min_probability": TOP_PREFERRED_PROBABILITY, "min_odds": TOP_MIN_ODDS}
    pool = sorted(fallback_pool, key=rank_key, reverse=True)
    for step, (prob_floor, odds_floor) in enumerate(TOP_DYNAMIC_FALLBACK_TIERS, start=1):
        if prob_floor + 1e-12 < minimum_probability:
            continue
        eligible = [card for card in pool if (_number(card.get("probability")) or 0.0) + 1e-12 >= prob_floor and (_number(card.get("odds")) or 0.0) + 1e-12 >= odds_floor]
        for card in eligible:
            identity = _selection_identity(card)
            if not identity or identity in used:
                continue
            item = deepcopy(card)
            item["selection_tier"] = "fallback"
            item["fallback_step"] = step
            item["fallback_min_probability"] = prob_floor
            item["fallback_min_odds"] = odds_floor
            selected.append(item)
            used.add(identity)
            added += 1
        applied = {"step": step, "min_probability": prob_floor, "min_odds": odds_floor}
        if len(selected) >= int(minimum_count):
            break
    selected.sort(key=rank_key, reverse=True)
    return selected, added, applied


def _local_offer_start(row: dict[str, Any]) -> datetime | None:
    raw = row.get("scheduled_at") or row.get("start_at") or row.get("start_time") or row.get("date")
    try:
        starts_at = datetime.fromisoformat(str(raw or "").replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if starts_at.tzinfo is None:
        return None
    return starts_at.astimezone(ZoneInfo("Europe/Bratislava"))


def _belongs_to_public_offer_day(row: dict[str, Any], day: str) -> bool:
    """Betting day of visible_feed: 06:00 to the next 06:00 in Bratislava.

    Night matches (Australia, America) belong to the day that opened before them.
    Filter before section limits: the next day's candidates must not consume
    today's TOP slots. Invalid/naive timestamps fail closed.
    """
    local = _local_offer_start(row)
    return local is not None and _offer_day(local) == day


def _offer_day(local: datetime) -> str:
    return (local.date() - timedelta(days=local.hour < 6)).isoformat()


def winner_input_audit(rows, day):
    """Count ledger rows before card validation, without disclosing identities."""
    counts = dict(invalid_row=0, doubles=0, invalid_start=0, other_date=0,
                  before_open=0, eligible_with_odds=0, eligible_without_odds=0)
    for row in rows:
        if not isinstance(row, dict):
            key = "invalid_row"
        elif row.get("prediction_family") == "doubles":
            key = "doubles"
        elif day is not None and (start := _local_offer_start(row)) is None:
            key = "invalid_start"
        elif day is not None and _offer_day(start) != day:
            key = "before_open" if start.date().isoformat() == day else "other_date"
        else:
            bet = row.get("betting")
            priced = isinstance(bet, dict) and bet.get("market") == "match_winner" and bet.get("odds")
            key = "eligible_with_odds" if priced else "eligible_without_odds"
        counts[key] += 1
    return counts


def select_market_sections(
    predictions: list[dict[str, Any]],
    *,
    prime_min_probability: float = PRIME_MIN_PROBABILITY,
    prime_min_data_depth: float = PRIME_MIN_DATA_DEPTH,
    prime_min_surface_matches: int = PRIME_MIN_SURFACE_MATCHES,
    prime_max_negative_ev: float = PRIME_MAX_NEGATIVE_EV,
    prime_limit: int | None = PRIME_LIMIT,
    top_min_probability: float = TOP_MIN_PROBABILITY,
    top_min_data_depth: float = TOP_MIN_DATA_DEPTH,
    top_min_surface_matches: int = TOP_MIN_SURFACE_MATCHES,
    top_min_odds: float | None = TOP_MIN_ODDS,
    top_min_edge: float | None = TOP_MIN_EDGE,
    top_min_expected_value: float | None = TOP_MIN_EXPECTED_VALUE,
    top_limit: int | None = TOP_LIMIT,
    value_min_probability: float = VALUE_MIN_PROBABILITY,
    value_min_data_depth: float = VALUE_MIN_DATA_DEPTH,
    value_min_surface_matches: int = VALUE_MIN_SURFACE_MATCHES,
    value_min_odds: float = VALUE_MIN_ODDS,
    value_min_edge: float = VALUE_MIN_EDGE,
    value_min_expected_value: float = VALUE_MIN_EXPECTED_VALUE,
    value_limit: int | None = -1,
    _legacy_low_odds_shadow: bool = False,
    _value_stress_shadow: bool = False,
    section_priority: tuple[str, ...] = SECTION_PRIORITY,
    ace_picks: list[dict[str, Any]] | None = None,
    sg_picks: list[dict[str, Any]] | None = None,
    doubles_picks: list[dict[str, Any]] | None = None,
    public_offer_day: str | None = None,
    winner_quotes: dict | None = None,
    top_late_context: dict | None = None,
) -> dict[str, Any]:
    """Publish existing TOP/ACCA/VALUE with unchanged markets and price contracts.

    TOP ranks the entire safe priced Match Winner slate, aiming for three
    quality-qualified picks. VALUE remains higher priority; ACES is untouched.
    """
    from . import top_blend
    blend_top = top_blend.enabled() and winner_quotes is not None
    slate = [
        row for row in predictions
        if isinstance(row, dict)
        and row.get("prediction_family") != "doubles"
        and (public_offer_day is None or _belongs_to_public_offer_day(row, public_offer_day))
    ]
    cards = [card for row in slate if (card := _market_card(row)) is not None]

    prime_core_floor = max(PRIME_TOP_CORE_PROBABILITY, float(prime_min_probability))
    top_core_floor = max(TOP_MIN_PROBABILITY, float(top_min_probability))
    fallback_floor = PRIME_TOP_FALLBACK_PROBABILITY
    top_fallback_floor = max(TOP_DYNAMIC_FALLBACK_MIN_PROBABILITY, float(top_min_probability))
    value_limit = VALUE_LIMIT if value_limit == -1 else value_limit
    value_floor = max(PUBLICATION_MIN_PROBABILITY, float(value_min_probability))
    value_audit = _value_qualification_audit(
        predictions,
        min_probability=value_floor,
        min_data_depth=value_min_data_depth,
        min_surface_matches=value_min_surface_matches,
        min_odds=value_min_odds,
        max_odds_difference=VALUE_MAX_ODDS_DIFFERENCE,
    )

    value_qualified: list[dict[str, Any]] = []
    prime_core: list[dict[str, Any]] = []
    prime_fallback: list[dict[str, Any]] = []
    top_core: list[dict[str, Any]] = []
    top_fallback: list[dict[str, Any]] = []
    top_rejection_counts: dict[str, int] = {}
    top_emergency_pool: list[dict[str, Any]] = []
    # Historical research only. Saved admin values cannot lower the live floor.
    _fill_floor = _low_odds_fill_floor() if _legacy_low_odds_shadow else None
    top_low_odds_pool: list[dict[str, Any]] = []
    # Daily TOP minimum: champion 3, or owner-approved TBT_TOP_MIN_PICKS (3-10).
    _top_min = top_min_picks(TOP_MIN_COUNT)

    extreme_inversion_quarantined = 0
    market_conflict_missing_rank_quarantined = 0
    post_start_quote_quarantined = 0
    winner_cards = []
    for card in cards:
        odds = _number(card.get("odds"))
        if odds is None:
            continue
        probability = _number(card.get("probability")) or 0.0
        # A >50 percentage-point disagreement is an integrity exception,
        # not a change to model probability or bookmaker source priority.
        if extreme_winner_price_inversion(probability, odds):
            extreme_inversion_quarantined += 1
            continue
        if post_start_winner_quote(card):
            post_start_quote_quarantined += 1
            continue
        if unsubstantiated_high_confidence_winner(card):
            market_conflict_missing_rank_quarantined += 1
            continue

        winner_cards.append(card)
        value_card = card
        if (
            (_number(value_card.get("odds")) or 0.0) > max(VALUE_MIN_ODDS, float(value_min_odds))
            and _passes_candidate_gate(
                value_card, min_probability=value_floor,
                min_data_depth=value_min_data_depth,
                min_surface_matches=value_min_surface_matches,
            )
            and _is_close_odds_value(value_card)
            and value_level_ok(value_card)
            # Offline sensitivity test only, before exclusivity so released slots
            # can still qualify for TOP. No production caller enables this.
            and (not _value_stress_shadow or
                 ((_number(value_card.get("raw_model_probability")) or 0.0) - .05) * odds > 1.05)
        ):
            value_qualified.append(value_card)

    if winner_quotes is not None:
        # A complete Pulse pair can price even a model-only row. Keep the
        # original VALUE pool entirely separate from these new observations.
        winner_cards = [
            priced for row in slate
            if (quote := winner_quotes.get(str(row.get("event_id") or "")))
            and (priced := _market_card({**row, **quote})) is not None
            and not post_start_winner_quote(priced)
            and not extreme_winner_price_inversion(priced.get("probability"), priced.get("odds"))
            and not unsubstantiated_high_confidence_winner(priced)
        ]
    for card in winner_cards:
        odds = _number(card.get("odds"))
        # LOCKS/ACCA (legacy key: prime): restore the pre-#1753 universe.
        # #1753 limited ACCA to ATP/WTA main tour by mistake (its comment
        # claimed that was the original scope; the original had no competition
        # filter). Off-season that emptied LOCKS from 22. 11. Ledger evidence:
        # ITF 86.6 %, Challenger 83.1 %, WTA 125 86.8 % (Wilson lower >= 79 %).
        # PR #2507 (owner-gated): the market blend only orders TOP and LOCKS.
        if winner_quotes is None:
            card, gate = blend_gate_view(card)
        else:
            card["blend_probability"] = card["issued_probability"]
            gate = card
        probability = _number(gate.get("probability")) or 0.0
        if (PRIME_MIN_ODDS <= odds < PRIME_MAX_ODDS_EXCLUSIVE
                and _passes_candidate_gate(
            gate, min_probability=fallback_floor,
            min_data_depth=prime_min_data_depth,
            min_surface_matches=prime_min_surface_matches,
        )):
            (prime_core if probability >= prime_core_floor else prime_fallback).append(card)

        from .top_policy import rejection_reasons
        reasons = rejection_reasons(
            gate, min_probability=top_core_floor,
            min_depth=max(TOP_MIN_DATA_DEPTH, float(top_min_data_depth)),
            min_surface=max(TOP_MIN_SURFACE_MATCHES, int(top_min_surface_matches)),
            min_odds=max(TOP_FALLBACK_MIN_ODDS, float(top_min_odds or 1.50)),
            require_model_floor=not blend_top,
        )
        if blend_top and (winner_quotes is None or _number(card.get("issued_probability")) is None
                          or not 0 < float(card["issued_probability"]) < 1):
            reasons.append("no_verified_market_pair")
        if top_market_side_violation(card):
            # Optional, owner-gated TOP-only veto; VALUE and PRIME unchanged.
            # This rule may reduce the day's TOP count. It never adds picks.
            reasons = list(reasons) + [TOP_REJECT_REASON]
        for reason in reasons:
            top_rejection_counts[reason] = top_rejection_counts.get(reason, 0) + 1
        if not reasons:
            tagged = deepcopy(card)
            tagged["selection_tier"] = "ranked_core"
            top_core.append(tagged)
        elif reasons == ["missing_or_low_odds"] and _fill_floor is not None \
                and (_number(card.get("odds")) or 0.0) + 1e-12 >= _fill_floor:
            top_low_odds_pool.append(deepcopy(card))
        elif emergency_pool_member(card, reasons):
            # Rejected ONLY by model floor; never include unless separate
            # emergency-fill owner flag is explicitly enabled.
            top_emergency_pool.append(deepcopy(card))

    rank = lambda card: (
        rank_value(card),
        _depth(card),
        min(_surface_samples(card)),
        min(_overall_samples(card)),
    )
    value_qualified.sort(key=rank, reverse=True)

    # VALUE retains exclusive priority. TOP ranks the remaining full priced slate.
    # AUD-01: reserve only the Value picks that will actually be issued.
    issued_value = value_qualified if value_limit is None else value_qualified[:max(0, int(value_limit))]
    value_ids = {_selection_identity(card) for card in issued_value}
    top_core = [card for card in top_core if _selection_identity(card) not in value_ids]
    top_fallback = [card for card in top_fallback if _selection_identity(card) not in value_ids]

    prime_qualified, prime_fallback_added = _fill_to_minimum(
        prime_core, prime_fallback, minimum_count=PRIME_MIN_COUNT, rank_key=rank
    )
    if blend_top:
        top_qualified = top_blend.ranked(top_core, limit=top_limit, late=top_late_context)
        top_fallback_added, top_fallback_applied = 0, {"step": 0, "rank": top_blend.POLICY, "min_probability": 0, "min_odds": TOP_FALLBACK_MIN_ODDS}
    else:
        top_qualified, top_fallback_added, top_fallback_applied = _rank_full_slate_top(
            top_core, top_fallback, target=top_limit, minimum=_top_min,
        )
    # Legacy shadow only: 1.40-1.49 TOP only when the >=1.50 slate is below minimum.
    if not blend_top and len(top_qualified) < _top_min and top_low_odds_pool:
        used = {_selection_identity(card) for card in top_qualified}
        for card in sorted(top_low_odds_pool, key=rank, reverse=True):
            if len(top_qualified) >= _top_min:
                break
            ident = _selection_identity(card)
            if ident in used or ident in value_ids:
                continue
            card["selection_tier"] = "low_odds_fill"
            top_qualified.append(card)
            used.add(ident)
    if not blend_top:
        top_qualified = emergency_fill(
            top_qualified,
            # The public board hides TOP below the floor; never issue a pick members cannot see.
            [card for card in top_emergency_pool if _selection_identity(card) not in value_ids
             and (_number(card.get("probability")) or 0.0) + 1e-12 >= PUBLICATION_MIN_PROBABILITY],
            minimum=_top_min, identity=_selection_identity, rank_key=rank,
        )

    selected, duplicate_removed, limited_out = _exclusive_section_assignment(
        {"value": value_qualified, "prime": prime_qualified, "top_daily": top_qualified},
        priority=section_priority,
        limits={"value": value_limit, "prime": prime_limit, "top_daily": None if blend_top else top_limit},
    )
    value = selected.get("value", [])
    prime = _prime_display_rank(selected.get("prime", []))
    top = selected.get("top_daily", [])

    selected_identities = [_selection_identity(card) for card in (prime + top + value)]
    if len(selected_identities) != len(set(selected_identities)):
        raise ValueError("Market section exclusivity invariant failed")
    if any((_number(card.get("probability")) or 0.0) + 1e-12 < PRIME_TOP_FALLBACK_PROBABILITY for card in prime):
        raise ValueError("ACCA fallback probability floor invariant failed")
    if not blend_top and any((_number(card.get("probability")) or 0.0) + 1e-12 < top_core_floor
           and card.get("selection_tier") != EMERGENCY_TIER for card in top):
        raise ValueError("Top fallback probability floor invariant failed")
    if any((_number(card.get("probability")) or 0.0) + 1e-12 < PUBLICATION_MIN_PROBABILITY for card in value):
        raise ValueError("Value probability floor invariant failed")
    if any(not PRIME_MIN_ODDS <= (_number(card.get("odds")) or 0.0) < PRIME_MAX_ODDS_EXCLUSIVE for card in prime):
        raise ValueError("ACCA odds bucket invariant failed")
    if any((_number(card.get("odds")) or 0.0) < TOP_FALLBACK_MIN_ODDS
           and not (card.get("selection_tier") == "low_odds_fill" and _fill_floor is not None
                    and (_number(card.get("odds")) or 0.0) + 1e-12 >= _fill_floor)
           for card in top):
        # Legacy shadow only: 1.40-1.49 low-odds fill is allowed only via that tier.
        raise ValueError("Top odds floor invariant failed")

    value_diffs = [_market_odds_difference(card) for card in value]
    return {
        "top200_picks": [],  # Retired product: empty compatibility field; never issue new picks.
        "top_daily_picks": top,
        "prime_picks": prime,
        "value_picks": value,
        "ace_picks": deepcopy(ace_picks or []),
        "sg_picks": deepcopy(sg_picks or []),
        "doubles_picks": deepcopy(doubles_picks or []),
        "market_selection": {
            "schema": 16,
            "selection_policy": ("offline_value_stress_v1" if _value_stress_shadow else
                                 top_blend.POLICY if blend_top else "sports_tiered_top5_60_v26"),
            "selection_counts": {
                "priced_match_winner_rows": len(cards),
                "extreme_price_inversion_quarantined": extreme_inversion_quarantined,
                "market_conflict_missing_rank_quarantined": market_conflict_missing_rank_quarantined,
                "post_start_quote_quarantined": post_start_quote_quarantined,
                "prime_core_68_plus": len(prime_core),
                "top_core_80_plus_after_value_priority": sum((_number(c.get("probability")) or 0.0) >= 0.80 for c in top_core),
                "top_core_68_plus_after_value_priority": len(top_core),  # legacy metadata key
                "prime_fallback_65_679_added": prime_fallback_added,
                "top_fallback_added": top_fallback_added,
                "top_fallback_applied": top_fallback_applied,
                "value_qualified_before_exclusivity": len(value_qualified),
                "prime": len(prime), "top_daily": len(top), "value": len(value),
                "duplicates_removed": sum(duplicate_removed.values()),
                "limited_out": sum(limited_out.values()),
                "daily_minimum_target": _top_min,
                "daily_preferred_target": _top_min,
                "all_qualifying_above_active_tier": top_limit is None,
                "active_top_probability_floor": top_fallback_applied["min_probability"],
                "top_daily_shortfall": max(0, _top_min-len(top)),
                "minimum_shortfall": {
                    "prime": max(0, PRIME_MIN_COUNT-len(prime)),
                    "top_daily": max(0, _top_min-len(top)),
                    "value": max(0, VALUE_MIN_COUNT-len(value)),
                },
            },
            "exclusive_assignment": {
                "enabled": True,
                "priority": list(section_priority),
                "dedupe_key": "market:betting_day:event_id:selection_id",
                "duplicates_removed_by_section": duplicate_removed,
                "limited_out_by_section": limited_out,
                "limit_aware": True,
            },
            "current_outputs": (["match_winner"] + (["doubles_match_winner"] if doubles_picks else []) + (["aces_projection", "double_faults_projection"] if ace_picks else []) + (["most_aces_projection"] if any(isinstance(p, dict) and p.get("market") == "most_aces" for p in (ace_picks or [])) else []) + (["sets_projection", "games_projection"] if sg_picks else [])),
            "pending_outputs": ["aces_odds", "double_faults_odds", "sets_odds", "games_odds"],
            "odds_backed": True,
            "odds_backed_outputs": ["match_winner"] + (["doubles_match_winner"] if doubles_picks else []),
            "projection_only_outputs": ((["aces_projection", "double_faults_projection"] if ace_picks else []) + (["most_aces_projection"] if any(isinstance(p, dict) and p.get("market") == "most_aces" for p in (ace_picks or [])) else []) + (["sets_projection", "games_projection"] if sg_picks else [])),
            "main_candidate_rule": {
                "core_probability": PRIME_TOP_CORE_PROBABILITY,
                "prime_fallback_probability": PRIME_TOP_FALLBACK_PROBABILITY,
                "top_fallback_probability_floor": TOP_MIN_PROBABILITY,
                "top_probability_tiers": [TOP_MIN_PROBABILITY],
                "top_competition_order": ["ATP/WTA 250+", "Challenger 50+", "WTA 125", "BJK/Davis Cup singles"],
                "secondary_competition_probability_floor": TOP_MIN_PROBABILITY,
                "top_dynamic_fallback_tiers": [
                    {"min_probability": p, "min_odds": o} for p, o in TOP_DYNAMIC_FALLBACK_TIERS
                ],
                "fallback_only_if_section_below": _top_min,
                "probability_basis": "blinq_probability=data_depth_shrunk_calibrated_model_probability",
                "edge_filter": False,
            },
            "prime_rule": {
                "objective": "75pct_probability_percentile_25pct_odds_percentile",
                "probability_basis": "blinq_probability",
                "display_ranking_only": True,
                "display_weights": {"probability_percentile": 0.75, "odds_percentile": 0.25},
                "eligibility_pool_unchanged": True,
                "core_min_probability": prime_core_floor,
                "fallback_min_probability": fallback_floor,
                "fallback_only_if_core_count_below": PRIME_MIN_COUNT,
                "min_data_depth": float(prime_min_data_depth),
                "min_surface_matches_each": int(prime_min_surface_matches),
                "min_odds": PRIME_MIN_ODDS,
                "max_odds_exclusive": PRIME_MAX_ODDS_EXCLUSIVE,
                "edge_ev_role": "diagnostic_only",
                "limit": prime_limit,
                "sort": "probability_desc_then_data_depth_then_sample_depth",
            },
            "top_daily_rule": {
                "product_label": "Top Bets",
                "objective": "competition_tier_then_probability_desc",
                "probability_basis": "blinq_probability",
                "core_min_probability": top_core_floor,
                "fallback_min_probability": top_fallback_floor,
                "probability_tiers": [TOP_MIN_PROBABILITY],
                "competition_tiers": [
                    {"group": "ATP/WTA", "thresholds": [TOP_MIN_PROBABILITY]},
                    {"group": "Challenger/WTA125/BJK/Davis", "thresholds": [TOP_MIN_PROBABILITY]},
                ],
                "daily_minimum_target": _top_min,
                "all_qualifying_above_active_tier": top_limit is None,
                "no_forced_fill": True,
                "observed_pick_count": len(top),
                "fallback_only_if_core_count_below": None,
                "dynamic_fallback": False,
                "tiered_priority_fallback": False,
                "dynamic_fallback_tiers": [
                    {"min_probability": p, "min_odds": o} for p, o in TOP_DYNAMIC_FALLBACK_TIERS
                ],
                "applied_fallback": top_fallback_applied,
                "min_data_depth": float(top_min_data_depth),
                "min_surface_matches_each": int(top_min_surface_matches),
                "requires_odds": True,
                "core_min_odds": float(top_min_odds or TOP_MIN_ODDS or 1.50),
                "fallback_min_odds": TOP_FALLBACK_MIN_ODDS,
                "min_odds": TOP_FALLBACK_MIN_ODDS,
                "excluded_competitions": ["ITF", "UTR", "other", "unknown"],
                "value_priority_exclusion": True,
                "edge_ev_role": "diagnostic_only",
                "limit": top_limit,
                "sort": "competition_tier_then_probability_desc_then_event_id",
                "ranked_full_slate": True,
                "policy": top_blend.POLICY if blend_top else "sports_tiered_top5_60_v26",
                **({"core_min_probability": 0, "fallback_min_probability": 0,
                    "probability_tiers": [], "competition_tiers": [],
                    "objective": "blend_probability_desc_then_event_id",
                    "sort": "blend_probability_desc_then_event_id",
                    "probability_basis": "frozen_winner_blend",
                    "added_limit": top_blend.ADDED_TOP_LIMIT} if blend_top else {}),
                "competition_priority": [] if blend_top else [["ATP", "WTA"], ["Challenger", "WTA 125", "BJK Cup", "Davis Cup"]],
                "quality_fallback": False,
                "daily_preferred_count": TOP_TARGET_COUNT,
                "backup_min_data_depth": TOP_BACKUP_MIN_DATA_DEPTH,
                "backup_min_surface_matches_each": TOP_BACKUP_MIN_SURFACE_MATCHES,
            },
            "doubles_rule": {
                "model": "DOUBLES-ELO-v1",
                "separate_from_singles": True,
                "requires_member_identity": True,
                "requires_real_match_winner_odds": True,
                "published": len(doubles_picks or []),
            },
            "top_rejection_counts": top_rejection_counts,
            "value_audit": value_audit,
            "value_rule": {
                "objective": "probability_plus_close_odds",
                "probability_basis": "blinq_probability",
                "min_probability": value_floor,
                "min_data_depth": float(value_min_data_depth),
                "min_surface_matches_each": int(value_min_surface_matches),
                "min_odds": 1.80 if value_min_odds == VALUE_MIN_ODDS else float(value_min_odds),
                "min_odds_inclusive": False,
                "max_two_way_odds_difference": VALUE_MAX_ODDS_DIFFERENCE,
                "odds_difference_formula": "abs(o1-o2)/mean(o1,o2)",
                "edge_ev_role": "diagnostic_only",
                "assignment_priority": 1,
                "limit": value_limit,
                "sort": "probability_desc_then_data_depth_then_sample_depth",
                "max_selected_odds_difference": max((d for d in value_diffs if d is not None), default=None),
            },
        },
    }


def build_selection_candidate_snapshot(
    predictions: list[dict[str, Any]], *, generated_at: datetime,
    public_offer_day: str | None = None,
) -> dict[str, Any]:
    """Freeze the full singles selector input before public section assignment.

    Private replay evidence only: no outcomes, settlements or post-match stats.
    Selected and unselected candidates are both retained so future policy tests
    can preserve historical daily capacity.
    """
    sections = select_market_sections(predictions, public_offer_day=public_offer_day)
    assigned: dict[str, str] = {}
    tier: dict[str, str | None] = {}
    for section, key in (
        ("top200", "top200_picks"), ("value", "value_picks"),
        ("top_daily", "top_daily_picks"), ("prime", "prime_picks"),
    ):
        for card in sections.get(key, []) or []:
            identity = _selection_identity(card)
            if identity:
                assigned[identity] = section
                tier[identity] = card.get("selection_tier")

    from .sports_prediction_audit import sports_prediction_audit
    sports_audit = sports_prediction_audit(predictions, generated_at)
    rows = []
    for source in predictions:
        if not isinstance(source, dict) or source.get("prediction_family") == "doubles":
            continue
        betting = source.get("betting") if isinstance(source.get("betting"), dict) else {}
        market = source.get("match_winner_market") if isinstance(source.get("match_winner_market"), dict) else {}
        card = _market_card(source)
        player1 = source.get("player1") if isinstance(source.get("player1"), dict) else {}
        player2 = source.get("player2") if isinstance(source.get("player2"), dict) else {}
        quality = source.get("quality") if isinstance(source.get("quality"), dict) else {}
        q1 = quality.get("player1") if isinstance(quality.get("player1"), dict) else {}
        q2 = quality.get("player2") if isinstance(quality.get("player2"), dict) else {}
        identity = _selection_identity(card or source) if (card is not None or betting) else ""
        from .top_policy import rejection_reasons
        reasons = rejection_reasons(card) if card else ["missing_match_winner_quote"]
        if assigned.get(identity) == "value":
            reasons.append("assigned_to_value")
        rows.append({
            "top_rejection_reasons": reasons,
            "event_id": str(source.get("event_id") or source.get("id") or ""),
            "scheduled_at": source.get("scheduled_at"),
            "created_at": source.get("created_at"),
            "competition": source.get("competition"),
            "tournament_level": source.get("tournament_level"),
            "round": source.get("round"),
            "tour": source.get("tour"),
            "tournament": source.get("tournament"),
            "surface": source.get("surface"),
            "model_version": source.get("model_version"),
            "winner_id": source.get("winner_id"),
            "player1": {
                "id": player1.get("id"), "name": player1.get("name"),
                "rank": player1.get("rank"), "probability": player1.get("probability"),
            },
            "player2": {
                "id": player2.get("id"), "name": player2.get("name"),
                "rank": player2.get("rank"), "probability": player2.get("probability"),
            },
            "raw_model_probability": (
                betting.get("model_probability") if betting else _raw_confidence(source)
            ),
            "blinq_probability": (
                betting.get("blinq_probability") if betting else _blinq_probability(source)
            ),
            "data_depth": _depth(source),
            # Count depth does not certify that point-in-time performance
            # statistics exist. Keep the original evidence for independent audits.
            "feature_evidence": deepcopy(quality.get("feature_evidence")),
            "statistics_evidence": {
                "player1": deepcopy(q1.get("statistics_evidence")),
                "player2": deepcopy(q2.get("statistics_evidence")),
            },
            "samples": {
                "player1_matches": q1.get("matches"), "player2_matches": q2.get("matches"),
                "player1_surface_matches": q1.get("surface_matches"),
                "player2_surface_matches": q2.get("surface_matches"),
            },
            "priced": bool(card is not None),
            "betting": ({
                "selection": betting.get("selection"),
                "selection_id": betting.get("selection_id"),
                "odds": betting.get("odds"),
                "fair_implied_probability": betting.get("fair_implied_probability"),
                "edge": betting.get("edge"),
                "expected_value": betting.get("expected_value"),
                **{key: deepcopy(betting.get(key)) for key in PROVENANCE_FIELDS},
                "provider_id": betting.get("provider_id"),
                "captured_at": betting.get("captured_at"),
                "betting_day": betting.get("betting_day"),
                "model_time_ranks": deepcopy(betting.get("model_time_ranks")),
            } if betting else None),
            "two_way_market": ({
                "player1_odds": market.get("player1_odds"),
                "player2_odds": market.get("player2_odds"),
                "player1_implied_probability": market.get("player1_implied_probability"),
                "player2_implied_probability": market.get("player2_implied_probability"),
                "captured_at": market.get("captured_at"),
                "provider_id": market.get("provider_id"),
            } if market else None),
            "selected_section": assigned.get(identity),
            "selection_tier": tier.get(identity),
        })
    return {
        "schema": 1,
        "generated_at": generated_at.astimezone(timezone.utc).isoformat(),
        "selection_policy": (sections.get("market_selection") or {}).get("selection_policy"),
        "selection_counts": (sections.get("market_selection") or {}).get("selection_counts"),
        "sports_prediction_audit": sports_audit,
        "rows": rows,
        "scope": {
            "all_singles_selector_inputs": len(rows),
            "priced_match_winner_inputs": sum(bool(row.get("priced")) for row in rows),
            "selected_public_sections": sum(bool(row.get("selected_section")) for row in rows),
            "post_match_fields_excluded": True,
        },
    }


def annotate_market_publication_candidates(
    predictions: list[dict[str, Any]],
    *,
    ace_picks: list[dict[str, Any]] | None = None,
    sg_picks: list[dict[str, Any]] | None = None,
    doubles_picks: list[dict[str, Any]] | None = None,
    **selection_kwargs: Any,
) -> list[dict[str, Any]]:
    """Attach one pending betting-section publication per underlying pick.

    A Match Winner selection can qualify for several internal strategies, but
    `select_market_sections()` resolves it to a single primary public section.
    The ledger therefore mirrors the dashboard: one selection, one offer.
    """
    sections = select_market_sections(predictions, **selection_kwargs)
    membership: dict[str, str] = {}
    winner_quotes = selection_kwargs.get("winner_quotes")
    top_added = {_selection_identity(card): card["added"] for card in sections["top_daily_picks"]
                 if type(card.get("added")) is bool}
    for section_name, key in (
        ("prime", "prime_picks"),
        ("top_daily", "top_daily_picks"),
        ("value", "value_picks"),
    ):
        for item in sections.get(key, []):
            identity = _selection_identity(item)
            if identity:
                if identity in membership:
                    raise ValueError("Selection assigned to multiple public market sections")
                membership[identity] = section_name

    ace_by_event: dict[str, list[dict[str, Any]]] = {}
    for card in ace_picks or []:
        if not isinstance(card, dict):
            continue
        event = str(card.get("event_id") or "").strip()
        market = str(card.get("market") or "").strip()
        selection_id = str(card.get("selection_id") or "").strip()
        if event and market in {"aces", "double_faults", "most_aces"} and selection_id:
            ace_by_event.setdefault(event, []).append(card)

    sg_by_event: dict[str, list[dict[str, Any]]] = {}
    for card in sg_picks or []:
        if not isinstance(card, dict):
            continue
        event = str(card.get("event_id") or "").strip()
        market = str(card.get("market") or "").strip().lower()
        selection_id = str(card.get("selection_id") or "").strip()
        if event and market in {"sets", "games"} and selection_id:
            sg_by_event.setdefault(event, []).append(card)

    doubles_by_event: dict[str, list[dict[str, Any]]] = {}
    for card in doubles_picks or []:
        if not isinstance(card, dict):
            continue
        event = str(card.get("event_id") or "").strip()
        betting = card.get("betting") if isinstance(card.get("betting"), dict) else {}
        selection_id = str(betting.get("selection_id") or card.get("selection_id") or "").strip()
        market = str(betting.get("market") or card.get("market") or "match_winner").strip()
        if event and selection_id and market:
            doubles_by_event.setdefault(event, []).append(card)

    annotated: list[dict[str, Any]] = []
    for source in predictions:
        row = deepcopy(source)
        betting = row.get("betting") if isinstance(row.get("betting"), dict) else {}
        publications: list[dict[str, Any]] = []
        identity = _selection_identity(row)
        section_name = membership.get(identity)
        issued = {}
        if section_name != "value" and winner_quotes is not None:
            quote = winner_quotes.get(str(row.get("event_id") or ""))
            if quote and row.get("prediction_family") != "doubles":
                section_name = membership.get(_selection_identity({**row, **quote}))
                if section_name in ("prime", "top_daily"):
                    betting = quote["betting"]
                    issued["issued_probability"] = quote["issued_probability"]
                    ident = _selection_identity({**row, **quote})
                    if section_name == "top_daily" and ident in top_added:
                        issued["added"] = top_added[ident]
        if betting.get("market") == "match_winner" and section_name:
            event_id = str(row.get("event_id") or "").strip()
            selection_id = str(betting.get("selection_id") or "").strip()
            betting_day = str(betting.get("betting_day") or "").strip()
            p1 = row.get("player1") if isinstance(row.get("player1"), dict) else {}
            p2 = row.get("player2") if isinstance(row.get("player2"), dict) else {}
            canonical_selection = (
                p1.get("name") if selection_id and selection_id == str(p1.get("id") or "")
                else p2.get("name") if selection_id and selection_id == str(p2.get("id") or "")
                else betting.get("selection")
            )
            if event_id and selection_id:
                selection_key = f"match_winner:{betting_day}:{event_id}:{selection_id}"
                publications.append({
                    "schema": 1,
                    "publication_key": f"{section_name}:{selection_key}",
                    "selection_key": selection_key,
                    "section": section_name,
                    "primary_section": section_name,
                    "selection_policy": sections.get("market_selection", {}).get("selection_policy"),
                    "market": "match_winner",
                    "selection": canonical_selection,
                    "selection_id": selection_id,
                    **issued,
                    "odds": betting.get("odds"),
                    "fair_implied_probability": betting.get("fair_implied_probability"),
                    "model_probability": betting.get("model_probability"),
                    "edge": betting.get("edge"),
                    "expected_value": betting.get("expected_value"),
                    **{key: deepcopy(betting.get(key)) for key in PROVENANCE_FIELDS},
                    "provider_id": betting.get("provider_id"),
                    "captured_at": betting.get("captured_at"),
                    "betting_day": betting_day or None,
                    "issued_at": None,
                    "publication_status": "pending",
                    "result": None,
                })
        event_id = str(row.get("event_id") or "").strip()
        for card in ace_by_event.get(event_id, []):
            market = str(card.get("market") or "").strip()
            selection_id = str(card.get("selection_id") or "").strip()
            scope = str(card.get("projection_scope") or "player").strip() or "player"
            # A newly priced player O/U is a DIFFERENT bet from the original
            # "Most Aces / Most DF" superiority projection on the same player.
            # Old publication keys omitted the contract, causing immutable
            # issued legacy snapshots to consume the new O/U candidate's key
            # and silently quarantine the only real-price ACES rows.
            # Retain historic identity for older/superiority publications.
            selection_key = f"projection:{market}:{scope}:{event_id}:{selection_id}"
            if card.get("price_contract") == "player_total_ou":
                side = str(card.get("ou_side") or "").strip().lower()
                try:
                    line = float(card.get("market_line"))
                except (TypeError, ValueError):
                    raise ValueError("Priced player total missing exact O/U line")
                if side not in {"over", "under"} or not 0 <= line <= 100:
                    raise ValueError("Priced player total missing valid O/U contract")
                selection_key += f":total:{side}:{line:.1f}"
            projection_section = "ace" if market == "aces" else "ace_winner" if market == "most_aces" else "double_faults"
            publications.append({
                "schema": 3,
                "publication_key": f"{projection_section}:{selection_key}",
                "selection_key": selection_key,
                "section": projection_section,
                "primary_section": projection_section,
                "market": market,
                "selection": card.get("selection") or card.get("pick"),
                "selection_id": selection_id,
                "odds": card.get("odds"),
                "model_probability": None,
                "edge": card.get("edge"),
                "expected_value": card.get("expected_value"),
                "provider_id": card.get("provider_id"),
                "captured_at": card.get("captured_at"),
                "odds_market_name": card.get("odds_market_name"),
                "odds_source": card.get("odds_source"),
                "odds_bookmaker": card.get("odds_bookmaker"),
                "odds_provider_event_id": card.get("odds_provider_event_id"),
                **{key: deepcopy(card[key]) for key in (
                    "odds_market_id", "odds_source_url", "odds_source_sha256",
                    "odds_scheduled_at", "odds_pair", "odds_over_option_id", "odds_under_option_id",
                ) if key in card},
                "price_basis": card.get("price_basis"),
                "odds_contract_version": card.get("odds_contract_version"),
                "betting_day": None,
                "price_status": card.get("price_status") or "projection_only",
                "price_contract": card.get("price_contract"),
                "ou_side": card.get("ou_side"),
                "market_line": card.get("market_line"),
                "projection": card.get("projection"),
                "opponent_projection": card.get("opponent_projection"),
                "projection_gap": card.get("projection_gap"),
                "projection_scope": scope,
                "projection_metric": card.get("projection_metric") or market,
                "projection_kind": card.get("projection_kind"),
                "projection_subject": card.get("projection_subject"),
                "projection_label": card.get("projection_label"),
                "projection_confidence": card.get("projection_confidence"),
                "projection_samples": deepcopy(card.get("projection_samples")),
                "data_depth": card.get("data_depth"),
                "issued_at": None,
                "publication_status": "pending",
                "result": None,
            })
        for card in sg_by_event.get(event_id, []):
            market = str(card.get("market") or "").strip().lower()
            selection_id = str(card.get("selection_id") or "").strip()
            scope = str(card.get("projection_scope") or "match_total").strip() or "match_total"
            selection_key = f"projection:{market}:{scope}:{event_id}:{selection_id}"
            publications.append({
                "schema": 2,
                "publication_key": f"{market}:{selection_key}",
                "selection_key": selection_key,
                "section": market,
                "primary_section": market,
                "market": market,
                "selection": card.get("selection") or card.get("pick"),
                "selection_id": selection_id,
                "odds": card.get("odds"),
                "model_probability": None,
                "edge": card.get("edge"),
                "expected_value": card.get("expected_value"),
                "provider_id": card.get("provider_id"),
                "captured_at": card.get("captured_at"),
                "odds_market_name": card.get("odds_market_name"),
                "odds_source": card.get("odds_source"),
                "odds_bookmaker": card.get("odds_bookmaker"),
                "odds_provider_event_id": card.get("odds_provider_event_id"),
                **{k: deepcopy(card[k]) for k in ("odds_scheduled_at", "odds_market_id", "odds_bookmaker_count", "odds_price_basis") if card.get(k) is not None},
                "betting_day": None,
                "price_status": card.get("price_status") or "projection_only",
                "projection": card.get("projection"),
                "reference_projection": card.get("reference_projection") or card.get("baseline_projection"),
                "market_line": card.get("market_line"),
                "projection_gap": card.get("projection_gap"),
                "projection_scope": scope,
                "projection_metric": card.get("projection_metric") or market,
                "projection_direction": card.get("projection_direction"),
                "projection_label": card.get("projection_label"),
                "projection_confidence": card.get("projection_confidence"),
                "projection_samples": deepcopy(card.get("projection_samples")),
                "projection_unit": card.get("projection_unit"),
                "best_of": card.get("best_of"),
                "data_depth": card.get("data_depth"),
                "issued_at": None,
                "publication_status": "pending",
                "result": None,
            })
        for card in doubles_by_event.get(event_id, []):
            betting = card.get("betting") if isinstance(card.get("betting"), dict) else {}
            selection_id = str(betting.get("selection_id") or card.get("selection_id") or "").strip()
            market = str(betting.get("market") or card.get("market") or "match_winner").strip()
            betting_day = str(betting.get("betting_day") or card.get("betting_day") or "").strip()
            selection_key = f"doubles:{market}:{betting_day}:{event_id}:{selection_id}"
            publications.append({
                "schema": 1,
                "publication_key": f"doubles:{selection_key}",
                "selection_key": selection_key,
                "section": "doubles",
                "primary_section": "doubles",
                "market": market,
                "selection": betting.get("selection") or card.get("selection") or card.get("pick"),
                "selection_id": selection_id,
                "odds": betting.get("odds") if betting else card.get("odds"),
                "fair_implied_probability": betting.get("fair_implied_probability") if betting else card.get("fair_implied_probability"),
                "model_probability": betting.get("model_probability") if betting else card.get("probability"),
                "edge": betting.get("edge") if betting else card.get("edge"),
                "expected_value": betting.get("expected_value") if betting else card.get("expected_value"),
                **({key: deepcopy((betting or card).get(key)) for key in PROVENANCE_FIELDS} if market == "match_winner" else {}),
                "provider_id": betting.get("provider_id") if betting else card.get("provider_id"),
                "captured_at": betting.get("captured_at") if betting else card.get("captured_at"),
                "betting_day": betting_day or None,
                "issued_at": None,
                "publication_status": "pending",
                "result": None,
            })
        row["market_publication_candidates"] = publications
        annotated.append(row)
    return annotated


def attach_market_sections_to_feed(
    feed: dict[str, Any],
    enriched_predictions: list[dict[str, Any]],
    odds_report: dict[str, Any] | None = None,
    *,
    ace_picks: list[dict[str, Any]] | None = None,
    ace_report: dict[str, Any] | None = None,
    sg_picks: list[dict[str, Any]] | None = None,
    sg_report: dict[str, Any] | None = None,
    doubles_picks: list[dict[str, Any]] | None = None,
    doubles_report: dict[str, Any] | None = None,
    public_offer_day: str | None = None,
    winner_quotes: dict | None = None,
    top_late_context: dict | None = None,
) -> dict[str, Any]:
    """Attach live market presentation without changing prediction commitments."""
    result = deepcopy(feed)
    by_event = {
        str(row.get("event_id") or ""): row
        for row in enriched_predictions
        if isinstance(row, dict)
    }
    upcoming = []
    for base in result.get("upcoming", []):
        row = deepcopy(base)
        enriched = by_event.get(str(row.get("event_id") or ""))
        if enriched:
            for key in ("match_winner_market", "betting"):
                if isinstance(enriched.get(key), dict):
                    row[key] = deepcopy(enriched[key])
        upcoming.append(row)
    result["upcoming"] = upcoming

    sections = select_market_sections(
        enriched_predictions, ace_picks=ace_picks, sg_picks=sg_picks, doubles_picks=doubles_picks,
        public_offer_day=public_offer_day, winner_quotes=winner_quotes, top_late_context=top_late_context,
    )
    result.update(sections)
    result["market_selection"] = {
        **result.get("market_selection", {}),
        "publication_schema": 1,
    }
    if odds_report is not None:
        result["market_selection"] = {
            **result.get("market_selection", {}),
            "odds_report": deepcopy(odds_report),
        }
    if ace_report is not None:
        result["market_selection"] = {
            **result.get("market_selection", {}),
            "ace_projection_report": deepcopy(ace_report),
        }
    if sg_report is not None:
        result["market_selection"] = {
            **result.get("market_selection", {}),
            "sg_projection_report": deepcopy(sg_report),
        }
    if doubles_report is not None:
        result["market_selection"] = {
            **result.get("market_selection", {}),
            "doubles_report": deepcopy(doubles_report),
        }
    return result


_NATIVE_SHAPE_SAMPLE_LIMIT = 5
_NATIVE_SHAPE_MARKET_SCAN_LIMIT = 64
_NATIVE_SHAPE_WINNER_LIMIT = 3
_NATIVE_SHAPE_CHOICE_LIMIT = 8
_NATIVE_SHAPE_COUNT_LIMIT = 999
_NATIVE_SHAPE_TOP_KEYS = (
    "bookmaker", "bookmakerId", "bookmakers", "eventId", "event_id",
    "isLive", "markets", "odds", "suspended",
)
_NATIVE_SHAPE_MARKET_KEYS = (
    "bookmaker", "bookmakerId", "choiceGroup", "choices", "isLive",
    "marketId", "marketName", "marketPeriod", "suspended",
)
_NATIVE_SHAPE_CHOICE_KEYS = (
    "bookmaker", "bookmakerId", "choiceCode", "choiceName", "decimalOdds",
    "decimalValue", "fractionalValue", "initialFractionalValue", "isLive",
    "name", "odds", "outcomeCode", "price", "suspended",
)
_NATIVE_SHAPE_PERIODS = {
    "match": "match", "full time": "match", "ft": "match",
    "set": "set", "first set": "first_set", "second set": "second_set",
    "third set": "third_set", "extra time": "extra_time",
}
_NATIVE_SHAPE_GROUPS = {"match": "match", "winner": "winner", "match winner": "winner", "1x2": "1x2"}
_NATIVE_SHAPE_SELECTORS = {"1": "1", "2": "2", "x": "X"}


def _shape_bool(value: Any) -> bool | None:
    return value if type(value) is bool else None


def _shape_enum(value: Any, known: dict[str, str]) -> str | None:
    if value is None:
        return None
    # Never stringify arbitrary provider values or normalize unbounded strings.
    if type(value) is str and len(value) <= 24:
        return known.get(value.strip().lower(), "other")
    return "other"


def _shape_selector(value: Any) -> str:
    if type(value) is int and value in (1, 2):
        return "1" if value == 1 else "2"
    return _shape_enum(value, _NATIVE_SHAPE_SELECTORS) or "other"


def _shape_keys(row: dict, allowed: tuple[str, ...]) -> tuple[list[str], int]:
    # Iterate trusted schema names only. Arbitrary provider keys are counted,
    # never traversed, sorted, returned, or sent to a string converter.
    keys = [key for key in allowed if key in row]
    return keys, min(len(row) - len(keys), _NATIVE_SHAPE_COUNT_LIMIT)


def _native_winner_shape(payload: Any) -> dict[str, Any]:
    """Bounded structural sample of rejected native winner markets, no raw values."""
    top = payload if type(payload) is dict else {}
    keys, unknown = _shape_keys(top, _NATIVE_SHAPE_TOP_KEYS)
    markets = top.get("markets")
    markets = markets if type(markets) is list else []
    out = {
        "top_keys": keys, "unknown_top_key_count": unknown,
        "payload_isLive": _shape_bool(top.get("isLive")),
        "payload_suspended": _shape_bool(top.get("suspended")),
        "market_count": min(len(markets), _NATIVE_SHAPE_COUNT_LIMIT),
        "market_scan_truncated": len(markets) > _NATIVE_SHAPE_MARKET_SCAN_LIMIT,
        "winner_markets_truncated": False,
        "winner_markets": [],
    }
    for market in markets[:_NATIVE_SHAPE_MARKET_SCAN_LIMIT]:
        if type(market) is not dict:
            continue
        market_id = market.get("marketId")
        if not ((type(market_id) is int and market_id == 1) or
                (type(market_id) is str and market_id == "1")):
            continue
        if len(out["winner_markets"]) == _NATIVE_SHAPE_WINNER_LIMIT:
            out["winner_markets_truncated"] = True
            break
        keys, unknown = _shape_keys(market, _NATIVE_SHAPE_MARKET_KEYS)
        raw_choices = market.get("choices")
        choices = raw_choices if type(raw_choices) is list else []
        choices_shape = "list" if type(raw_choices) is list else "non_list" if "choices" in market else "missing"
        inspected = choices[:_NATIVE_SHAPE_CHOICE_LIMIT]
        objects = [choice for choice in inspected if type(choice) is dict]
        choice_keys: set[str] = set()
        unknown_choice_keys = 0
        selector_conflicts = 0
        for choice in objects:
            present, extra = _shape_keys(choice, _NATIVE_SHAPE_CHOICE_KEYS)
            choice_keys.update(present)
            unknown_choice_keys += extra
            name = _shape_selector(choice.get("name"))
            if name in ("1", "2"):
                other = "2" if name == "1" else "1"
                selector_conflicts += any(
                    _shape_selector(choice.get(key)) == other
                    for key in ("choiceName", "choiceCode", "outcomeCode")
                )
        out["winner_markets"].append({
            "keys": keys, "unknown_key_count": unknown,
            "isLive": _shape_bool(market.get("isLive")),
            "suspended": _shape_bool(market.get("suspended")),
            "marketPeriod": _shape_enum(market.get("marketPeriod"), _NATIVE_SHAPE_PERIODS),
            "choiceGroup": _shape_enum(market.get("choiceGroup"), _NATIVE_SHAPE_GROUPS),
            "choices": min(len(choices), _NATIVE_SHAPE_COUNT_LIMIT),
            "choices_shape": choices_shape,
            "choice_scan_truncated": len(choices) > _NATIVE_SHAPE_CHOICE_LIMIT,
            "choice_keys": sorted(choice_keys),
            "unknown_choice_key_occurrences": min(unknown_choice_keys, _NATIVE_SHAPE_COUNT_LIMIT),
            "non_object_choices_seen": len(inspected) - len(objects),
            "selector_conflicts_seen": selector_conflicts,
            "choice_name_values": [_shape_selector(choice.get("name")) for choice in objects],
            "choice_suspended": [_shape_bool(choice.get("suspended")) for choice in objects],
        })
    return out
