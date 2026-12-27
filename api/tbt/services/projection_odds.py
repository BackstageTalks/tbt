"""Strict provider odds attachment for projection cards.

Projection models and bookmaker markets are deliberately separate.  This module
never invents a price or a line and never changes a model projection in order to
make it fit a provider market.  It only attaches provider-1 decimal odds when an
exact, two-sided market can be identified unambiguously.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import math
import os
import re
from typing import Any

from tbt.services.market_selection import _walk_market_rows, _outcome_text, _price, _match_side
from tbt.providers.budget import RequestBudgetExceeded
from tbt.providers.odds_quality import odds_unavailable
from tbt.services.ace_under_buffer import ace_under_eligible, ace_under_preferred


ACE_DF_REAL_ODDS_CONTRACT = "ace_df_real_api_v1"
# Existing DF publication floor (pipeline.publishable_api_price and Pulse SK).
DF_MIN_ODDS = 1.50


def _normal(value: Any) -> str:
    return " ".join(str(value or "").strip().casefold().replace("_", " ").split())


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _explicit_line(row: dict[str, Any], outcome: str = "") -> float | None:
    for key in ("line", "handicap", "total", "points", "threshold", "specifier", "choiceGroup", "choice_group"):
        value = row.get(key)
        if isinstance(value, str):
            match = re.search(r"[-+]?\d+(?:[.,]\d+)?", value)
            value = match.group(0).replace(",", ".") if match else None
        number = _number(value)
        if number is not None:
            return number
    # Outcome labels frequently carry the line: "Over 20.5" / "Under (20.5)".
    match = re.search(r"\b(?:over|under)\b[^0-9+-]*([-+]?\d+(?:[.,]\d+)?)", outcome, re.I)
    if match:
        return _number(match.group(1).replace(",", "."))
    return None


def _over_under(outcome: str, row: dict[str, Any]) -> str:
    text = _normal(outcome)
    if re.search(r"\bover\b", text):
        return "over"
    if re.search(r"\bunder\b", text):
        return "under"
    for key in ("choiceCode", "choice_code", "outcomeCode", "outcome_code", "type"):
        code = _normal(row.get(key))
        if code in {"o", "over"}:
            return "over"
        if code in {"u", "under"}:
            return "under"
    return ""


def _is_match_total_market(name: str, metric: str) -> bool:
    text = _normal(name)
    # Player-specific totals are not interchangeable with match totals.
    if any(token in text for token in ("player 1", "player 2", "home", "away", "team 1", "team 2", "player total")):
        return False
    if metric == "games":
        aliases = (
            "total games", "games total", "total number of games", "number of games",
            "total games won", "match games", "games in match",
        )
        return any(token in text for token in aliases) and "set" not in text
    if metric == "sets":
        aliases = (
            "total sets", "sets total", "total number of sets", "number of sets",
            "sets in match", "match sets",
        )
        return any(token in text for token in aliases) and "set winner" not in text
    return False


_TOTAL_CHOICES = ("choices", "outcomes", "options", "selections", "items", "rows")
_TOTAL_PRICES = ("fractionalValue", "currentFractionalValue", "odds", "price",
                 "decimalOdds", "decimal_odds", "decimalValue", "value")
_TOTAL_LINES = ("line", "handicap", "total", "points", "point", "threshold",
                "specifier", "choiceGroup", "choice_group")
_TOTAL_SCOPE = (
    ("provider_id", "providerId"),
    ("bookmaker", "bookmaker_key", "bookmakerKey"),
    ("bookmakerId", "bookmaker_id", "bookId"),
    ("odds_source", "source", "provider"),
    ("captured_at", "capturedAt"),
    ("observed_at", "observedAt"),
    ("snapshot_id", "snapshotId", "observation_id", "observationId"),
)
_TOTAL_SOURCE_ID = ("sourceId", "source_id")
_FULL_MATCH_PERIODS = {"match", "full match", "full time", "full game", "fulltime", "ft"}


def _total_name(row, *, container):
    name = row.get("marketName") or row.get("market_name") or row.get("market")
    if isinstance(name, dict):
        name = name.get("name") or name.get("label")
    if not name and container:
        name = row.get("name") or row.get("label")
    return str(name or "").strip()


def _total_available(node):
    return (not odds_unavailable(node)
            and all(node.get(k, False) is False for k in ("isLive", "is_live", "live", "in_play"))
            and node.get("winning") is not True)


def _full_match_period(nodes, market_name):
    label = _normal(market_name)
    if re.search(r"\b(?:first|second|third|fourth|fifth|[1-5](?:st|nd|rd|th)?)\s+set\b"
                 r"|\bset\s*[1-5]\b|\btie[- ]?break\b", label):
        return False
    for node in nodes:
        for key in ("marketPeriod", "market_period", "period", "periodName", "period_name"):
            if node.get(key) not in (None, "") and _normal(node[key]) not in _FULL_MATCH_PERIODS:
                return False
    return True


def _scope_value(value):
    if isinstance(value, dict):
        value = value.get("key") or value.get("id") or value.get("name")
    return str(value).strip().casefold() if value is not None else ""


def _total_scope(nodes, *, legacy_choice_source):
    families = _TOTAL_SCOPE + ((_TOTAL_SOURCE_ID,) if legacy_choice_source else ())
    out = []
    for keys in families:
        values = {_scope_value(node[k]) for node in nodes for k in keys if k in node}
        values.discard("")
        if len(values) > 1:
            return None
        out.append(next(iter(values), ""))
    return tuple(out)


def _strict_total_line(parent, choice, outcome):
    values = []
    for node in (parent, choice):
        for key in _TOTAL_LINES:
            if key not in node or node[key] in (None, ""):
                continue
            raw = node[key]
            if isinstance(raw, str):
                match = re.fullmatch(r"\s*([-+]?\d+(?:[.,]\d+)?)\s*", raw)
                raw = match[1].replace(",", ".") if match else None
            parsed = None if type(raw) is bool else _number(raw)
            if parsed is None:
                # A provider specifier may carry text instead of a line.
                # It is not evidence; valid numeric lines must still agree.
                if key == "specifier":
                    continue
                return None
            values.append(parsed)
    label = re.search(r"\b(?:over|under)\b[^0-9+-]*([-+]?\d+(?:[.,]\d+)?)", outcome, re.I)
    if label:
        values.append(float(label[1].replace(",", ".")))
    return values[0] if values and len(set(values)) == 1 else None


def _total_containers(node, scope=()):
    """Yield explicit nested markets or legacy flat rows within one sibling list."""
    if isinstance(node, list):
        flat = {}
        for child in node:
            if isinstance(child, dict) and any(k in child for k in _TOTAL_PRICES):
                name = _total_name(child, container=False)
                if name and not any(isinstance(child.get(k), (dict, list)) for k in _TOTAL_CHOICES):
                    flat.setdefault(_normal(name), (name, []))[1].append(child)
                    continue
            yield from _total_containers(child, scope)
        for name, choices in flat.values():
            yield {}, name, choices, scope, True
    elif isinstance(node, dict) and _total_available(node):
        priced_lists = [(key, node[key]) for key in _TOTAL_CHOICES
                        if isinstance(node.get(key), list)
                        and any(isinstance(c, dict) and any(k in c for k in _TOTAL_PRICES) for c in node[key])]
        name = _total_name(node, container=bool(priced_lists))
        if name and priced_lists:
            for _key, items in priced_lists:
                # Different lists are separate structural observations.
                yield node, name, items, scope, False
            return
        for child in node.values():
            if isinstance(child, (dict, list)):
                yield from _total_containers(child, (*scope, node))


def extract_match_total_odds(payload: Any, metric: str) -> list[dict[str, Any]]:
    """Return exact pairs without cross-market/period/source/observation joins."""
    metric = str(metric or "").strip().lower()
    markets: dict[float, list[dict[str, Any]]] = {}
    for parent, market_name, choices, ancestors, legacy in _total_containers(payload):
        if not _is_match_total_market(market_name, metric):
            continue
        if not _full_match_period((*ancestors, parent), market_name):
            continue
        # Only flat choices use sourceId as a provenance key. A nested
        # choice's sourceId can be a selection ID even without marketId/fid.
        if not legacy:
            parent_sources = {_scope_value(node[key]) for node in (*ancestors, parent)
                              for key in _TOTAL_SOURCE_ID if key in node}
            if len(parent_sources - {""}) > 1:
                continue
        buckets = {}
        for choice in choices:
            if not isinstance(choice, dict) or not _total_available(choice):
                continue
            if not _full_match_period((choice,), market_name):
                continue
            child_name = _total_name(choice, container=False)
            if child_name and _normal(child_name) != _normal(market_name):
                continue
            source_scope = _total_scope((*ancestors, parent, choice), legacy_choice_source=legacy)
            if source_scope is None:
                continue
            if legacy:
                # A flat native market type alone is not a physical market.
                # Legacy rows with separate market IDs/books stay separate.
                parts = tuple(_scope_value(choice.get(key)) for key in ("marketId", "market_id", "fid"))
                source_scope += parts
            outcome = _outcome_text(choice)
            side, price, line = _over_under(outcome, choice), _price(choice), _strict_total_line(parent, choice, outcome)
            if not side or price is None or line is None:
                continue
            if metric == "sets" and not (1.5 <= line <= 5.5):
                continue
            if metric == "games" and not (8.0 <= line <= 80.0):
                continue
            bucket = buckets.setdefault((line, source_scope), {})
            bucket.setdefault(side, set()).add(float(price))
        for (line, _scope), sides in buckets.items():
            if set(sides) == {"over", "under"} and all(len(prices) == 1 for prices in sides.values()):
                markets.setdefault(line, []).append({
                    "line": line, "market_name": market_name,
                    "over": next(iter(sides["over"])), "under": next(iter(sides["under"])),
                })
    return [rows[0] for _line, rows in sorted(markets.items())
            if len({(row["over"], row["under"]) for row in rows}) == 1]


def extract_player_superiority_odds(payload: Any, metric: str, player1: str, player2: str) -> dict[str, Any] | None:
    """Extract exact winner-style Most Aces / Most Double Faults odds.

    Player O/U totals are intentionally rejected: the current Ace/DF model predicts
    which player records more, not whether a player clears an arbitrary bookmaker line.
    Provider labels vary, so superiority aliases are intentionally broader while the
    two-player/two-price requirement remains strict.
    """
    metric = str(metric or "").strip().lower()
    prices: dict[int, float] = {}
    market_used = ""
    superiority_tokens = ("most", "winner", "more", "higher", "who", "to record more", "to serve more", "to make more")
    for row, market_name in _walk_market_rows(payload):
        text = _normal(market_name)
        if metric == "aces":
            exact = "ace" in text and any(token in text for token in superiority_tokens)
        elif metric == "double_faults":
            exact = ("double fault" in text or "doublefault" in text) and any(token in text for token in superiority_tokens)
        else:
            exact = False
        if not exact or any(token in text for token in ("total", "over", "under", "handicap")):
            continue
        # First-set and match prices describe different bets. A match-wide
        # projection must not silently acquire a partial-match price.
        if re.search(r"\bset\b|\bsets\b|\bperiod\b|\btie.?break\b", text):
            continue
        price = _price(row)
        if price is None:
            continue
        side = _match_side(_outcome_text(row), player1, player2)
        if side is None:
            side = _match_side(str(row.get("choiceCode") or row.get("outcomeCode") or row.get("type") or ""), player1, player2)
        if side not in {1, 2}:
            continue
        prices.setdefault(side, float(price))
        market_used = market_name
    if set(prices) != {1, 2}:
        return None
    return {"player1_odds": prices[1], "player2_odds": prices[2], "market_name": market_used}



def extract_player_total_ou(payload: Any, metric: str, player_name: str, *, player_slot: int | None = None,
                            allow_one_sided: bool = False) -> list[dict[str, Any]]:
    """Extract two-sided individual player Aces / Double Faults O/U markets.

    Only the named player's complete markets count. A match-total or Most Aces
    market is never a substitute; both sides must have prices for one line.
    """
    metric = str(metric or "").strip().lower()
    if metric not in {"aces", "double_faults"} or not player_name:
        return []
    subject = _normal(player_name)
    candidates: dict[tuple[str, float], dict[str, Any]] = {}
    for row, market_name in _walk_market_rows(payload):
        text = _normal(market_name)
        if metric == "aces":
            metric_matches = re.search(r"\baces?\b", text)
        else:
            metric_matches = "double fault" in text or "doublefault" in text
        if not metric_matches or any(token in text for token in (
            "most", "winner", "who", "more than", "set 1", "1st set",
            "first set", "set 2", "second set", "tiebreak", "tie break",
        )):
            continue
        # The market must explicitly identify this player's total. Generic
        # match totals contain no player identity and are excluded.
        player_field = _normal(row.get("playerName") or row.get("player_name") or
                               row.get("participantName") or row.get("participant_name"))
        named = subject in text or player_field == subject
        numbered = player_slot in {1, 2} and (
            f"player {player_slot}" in text or f"player{player_slot}" in text
        )
        if not (named or numbered):
            continue
        choice = _outcome_text(row)
        side = _over_under(choice, row)
        line = _explicit_line(row, choice)
        price = _price(row)
        if side not in {"over", "under"} or line is None or price is None:
            continue
        if not (0.5 <= line <= (40.5 if metric == "aces" else 20.5)):
            continue
        key = (text, float(line))
        item = candidates.setdefault(key, {
            "line": float(line), "market_name": market_name,
            "player_name": player_name,
        })
        item.setdefault(side, float(price))
    if allow_one_sided:
        return [item for item in candidates.values() if "over" in item or "under" in item]
    return [item for item in candidates.values() if "over" in item and "under" in item]


ENV_ACES_CUSHION_RULE = "TBT_ACES_CUSHION_RULE"
ACES_OVER_CUSHION = 1.5
ACES_MIN_ODDS = 1.50


def aces_cushion_rule_enabled() -> bool:
    """Owner-gated BlinQ rule: real line with >= 1.5 ace cushion, side by offer."""
    return str(os.environ.get(ENV_ACES_CUSHION_RULE, "")).strip().lower() in {"1", "true", "yes", "on"}


def choose_cushion_ace_line(mean: float, options: list[dict[str, Any]]) -> tuple[str, dict[str, Any], float] | None:
    """Symmetric 1.5-ace cushion: OVER if line <= projection-1.5, UNDER if
    line >= projection+1.5; among qualifying real offers the highest price >= 1.50."""
    best = None
    for option in options:
        line = float(option["line"])
        for side in ("over", "under"):
            odds = _number(option.get(side))
            if odds is None or odds < ACES_MIN_ODDS or odds == 2.0:
                continue
            if side == "over" and mean - line < ACES_OVER_CUSHION - 1e-9:
                continue
            if side == "under" and line - mean < ACES_OVER_CUSHION - 1e-9:
                continue
            if best is None or odds > best[2]:
                best = (side, option, float(odds))
    return best


def _player_ou_probability(mean: float, metric: str, line: float) -> float:
    """Provisional single-player count model; backtest before EV-led rollout."""
    floor = 1.20 ** 2 if metric == "aces" else 0.95 ** 2
    variance = max(floor, mean * (0.90 if metric == "aces" else 1.10))
    # Count is integer: Over N.5 corresponds to X >= floor(N.5)+1.
    threshold = math.floor(line) + 0.5
    return 0.5 * math.erfc((threshold - mean) / math.sqrt(2.0 * variance))


def _card_players(card: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    p1 = card.get("player1") if isinstance(card.get("player1"), dict) else {}
    p2 = card.get("player2") if isinstance(card.get("player2"), dict) else {}
    return p1, p2


def _attach_sg(card: dict[str, Any], payload: Any, captured_at: str, provider_id: int) -> tuple[dict[str, Any], bool, str]:
    out = deepcopy(card)
    metric = str(out.get("market") or "").strip().lower()
    markets = extract_match_total_odds(payload, metric)
    if not markets:
        return out, False, "no_exact_match_total_market"
    projection = _number(out.get("projection"))
    if projection is None:
        return out, False, "missing_projection"
    desired = "over" if projection > (_number(out.get("reference_projection")) or projection) else "under"
    if metric == "sets":
        sid = str(out.get("selection_id") or "").lower().split(":")
        if len(sid) >= 2 and sid[1] in {"over", "under"}:
            desired = sid[1]
    elif metric == "games":
        direction = _normal(out.get("projection_direction"))
        if direction in {"high", "over"}:
            desired = "over"
        elif direction in {"low", "under"}:
            desired = "under"

    reference = _number(out.get("reference_projection"))
    # Prefer the provider line closest to the model's pre-existing reference, but
    # never rewrite the model projection itself.
    target = reference if reference is not None else projection
    market = min(markets, key=lambda item: abs(float(item["line"]) - target))
    line = float(market["line"])
    tolerance = 0.55 if metric == "sets" else 2.0
    if reference is not None and abs(line - reference) > tolerance:
        return out, False, "provider_line_too_far_from_model_reference"
    # The bookmaker line must agree with the model direction; otherwise it is a
    # different bet and is not silently substituted.
    if (projection > line and desired != "over") or (projection < line and desired != "under") or projection == line:
        return out, False, "projection_direction_market_mismatch"
    odds = _number(market.get(desired))
    if odds is None or odds <= 1:
        return out, False, "missing_decimal_price"
    unit = "Sets" if metric == "sets" else "Games"
    out.update({
        "market_line": round(line, 2),
        "reference_projection": round(line, 2),
        "selection": f"{desired.title()} {line:.1f} {unit}",
        "pick": f"{desired.title()} {line:.1f} {unit}",
        "selection_id": f"{metric}:{desired}:{line:.1f}",
        "odds": round(float(odds), 3),
        "price_status": "priced_projection",
        "provider_id": int(provider_id),
        "captured_at": captured_at,
        "odds_market_name": market.get("market_name"),
    })
    return out, True, "priced"


# Single real price cannot identify bookmaker overround. Require a conservative
# 2 percentage-point safety buffer ABOVE raw break-even, not an invented fair p.
ONE_SIDED_SAFETY_MARGIN = .02


def _strict_clock(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo is not None else None
    except (TypeError, ValueError, OverflowError):
        return None


def _strict_half_line(value):
    if isinstance(value, bool) or not re.fullmatch(r"\d+(?:[.,]\d+)?", str(value).strip()):
        return None
    line = _number(str(value).replace(",", "."))
    return line if line is not None and .5 <= line <= 40.5 and line % 1 == .5 else None


def _strict_single_ace_options(payload, card, selected_name, selected_id):
    """Only explicit full-match named-player O/U; no N+ or numbered alias.

    The payload is bound to the exact event/provider request by the caller.
    Reject ambiguous prices and conflicting line/player metadata rather than
    using a first matching price. No cross-book or cross-market pairing.
    """
    subject = _normal(selected_name)
    if len(subject.split()) < 2:
        return []
    p1, p2 = _card_players(card)
    if (not all(str(p.get("id") or "").strip() and len(_normal(p.get("name")).split()) >= 2
                for p in (p1, p2)) or str(p1["id"]) == str(p2["id"])
            or _normal(p1["name"]) == _normal(p2["name"])):
        return []
    event = str(card.get("event_id") or "").strip()
    if not event:
        return []
    # The winner reader can leave a rejected wrong-event payload in its cache.
    if isinstance(payload, dict) and any(
            str(payload[k]) != event for k in ("eventId", "event_id")
            if payload.get(k) is not None):
        return []
    if isinstance(payload, dict) and any(
            str(payload[k]) != "1" for k in ("providerId", "provider_id")
            if payload.get(k) is not None):
        return []
    allowed = {subject + " total aces", subject + " aces",
               "total aces " + subject, "player aces " + subject,
               subject + " player aces"}
    groups, invalid = {}, set()
    for raw, market_name in _walk_market_rows(payload):
        name = _normal(market_name)
        if name not in allowed:
            continue
        label = re.fullmatch(r"(over|under)(?:\s+(\d+(?:[.,]\d+)?))?", _normal(_outcome_text(raw)))
        if not label:
            continue
        side = label.group(1)
        fields = [raw[k] for k in ("line", "handicap", "total", "points", "threshold",
                                    "specifier", "choiceGroup", "choice_group") if k in raw and raw[k] not in (None, "")]
        if label.group(2):
            fields.append(label.group(2))
        lines = [_strict_half_line(v) for v in fields]
        if not lines or any(v is None or v != lines[0] for v in lines):
            # An ambiguous explicit market cannot prove a missing opposite.
            invalid.add(name)
            continue
        line = lines[0]
        if any(_normal(raw[k]) != subject for k in ("playerName", "player_name",
                     "participantName", "participant_name") if raw.get(k) not in (None, "")):
            invalid.add(name)
            continue
        if any(str(raw[k]) != selected_id for k in ("playerId", "player_id", "participantId",
                     "participant_id") if raw.get(k) not in (None, "")):
            invalid.add(name)
            continue
        if any(str(raw[k]) != event for k in ("eventId", "event_id") if raw.get(k) not in (None, "")):
            invalid.add(name)
            continue
        if any(str(raw[k]) != "1" for k in ("providerId", "provider_id") if raw.get(k) not in (None, "")):
            invalid.add(name)
            continue
        codes = [_normal(raw[k]) for k in ("choiceCode", "choice_code", "outcomeCode", "outcome_code", "type")
                 if raw.get(k) not in (None, "")]
        if any(c in {"o", "over", "u", "under"} and c not in {side, side[0]} for c in codes):
            invalid.add(name)
            continue
        # Reject explicit post-start or future quote metadata later in timing check.
        odds = _price(raw)
        groups.setdefault((name, line), []).append((side, odds, raw))
    result = []
    for (name, line), items in sorted(groups.items()):
        if name in invalid or len(items) != 1:
            continue
        side, odds, raw = items[0]
        if odds is None or not 1.50 <= odds <= 100 or odds == 2:
            continue
        # Reuse the same native parser with its explicit one-sided switch,
        # only after strict contract/identity normalization.
        normalized = {"marketName": selected_name + " Total Aces",
                      "choiceName": side, "line": line, "decimalOdds": odds}
        parsed = extract_player_total_ou({"rows": [normalized]}, "aces",
                                         selected_name, allow_one_sided=True)
        if len(parsed) == 1 and set(parsed[0]) & {"over", "under"} == {side}:
            result.append((side, parsed[0], raw))
    return result


def _attach_single_ace(card, payload, captured_at, provider_id, selected_name, selected_id, mean):
    out = deepcopy(card)
    # No archive/alternate book or unproven receipt is admitted by this path.
    # In particular, PropLine milestone N+ settlement is not assumed equivalent.
    capture = _strict_clock(captured_at)
    start = _strict_clock(card.get("scheduled_at"))
    if (provider_id != 1 or capture is None or start is None or
            not capture < start or capture > datetime.now(timezone.utc) or
            card.get("issued_at") or card.get("publication_status") == "published"
            or _normal(card.get("status")) in {"live", "in progress", "started", "finished",
                                               "retired", "walkover", "cancelled", "canceled"}):
        return out, False, "one_sided_unverified_capture"
    eligible = []
    for side, option, raw in _strict_single_ace_options(payload, card, selected_name, selected_id):
        # If explicit quote timestamps exist, they must agree with the receipt
        # ordering. Do not repair invalid provider time with the fetch clock.
        stamps = [_strict_clock(raw[k]) for k in ("captured_at", "last_update", "updated_at",
                   "updatedAt", "odds_price_at", "timestamp") if raw.get(k) is not None]
        if any(t is None or t > capture or t >= start for t in stamps):
            continue
        if raw.get("live") is True or raw.get("isLive") is True:
            continue
        line, odds = option["line"], option[side]
        if card.get("market_line") is not None and _strict_half_line(card["market_line"]) != line:
            continue
        if card.get("ou_side") and _normal(card["ou_side"]) != side:
            continue
        if side == "under" and not ace_under_eligible(mean, line):
            continue
        if aces_cushion_rule_enabled() and (mean - line if side == "over" else line - mean) < ACES_OVER_CUSHION - 1e-9:
            continue
        over = _player_ou_probability(mean, "aces", line)
        p = over if side == "over" else 1 - over
        conservative = min(1., 1 / odds + ONE_SIDED_SAFETY_MARGIN)
        if p < .60 or p < conservative:
            continue
        eligible.append((p * odds - 1, p, odds, side, line, option))
    if not eligible:
        return out, False, "one_sided_no_verified_qualified_line"
    ev, p, odds, side, line, option = max(eligible, key=lambda x: (x[0], x[1], x[2], x[3], -x[4]))
    conservative = min(1., 1 / odds + ONE_SIDED_SAFETY_MARGIN)
    label = f"{selected_name} {side.title()} {line:.1f} Aces"
    out.update({"selection": label, "pick": label, "market_type": "Player Aces Over/Under",
                "projection_label": "Hráč · Aces O/U", "price_contract": "player_total_ou",
                "ou_side": side, "market_line": line, "model_probability": round(p, 4),
                "odds": round(odds, 3), "price_status": "priced_projection", "provider_id": provider_id,
                "captured_at": capture.isoformat(), "odds_market_name": option["market_name"],
                "odds_contract_version": ACE_DF_REAL_ODDS_CONTRACT,
                "one_sided": True, "one_sided_safety_margin": ONE_SIDED_SAFETY_MARGIN,
                "raw_implied_probability": 1 / odds, "fair_implied_probability": None,
                "conservative_market_probability": conservative, "edge": p - conservative,
                "expected_value": round(ev, 4), "one_sided_margin_basis": "safety_buffer_not_measured_overround"})
    if aces_cushion_rule_enabled():
        out.update({"ace_cushion": round(abs(mean-line), 2), "selection_rule": "blinq_cushion_v1"})
    return out, True, "priced_player_total_ou_one_sided"


def _strict_df_options(payload, *, player_name="", player_slot=None,
                       players=None, certified_flat=False, certified_book=""):
    """Read only complete DF contracts from one market/source observation.
    An unqualified flat envelope is allowed only from a concrete provider/book
    request; explicit conflicting scopes and separate containers never join.
    """
    markets = {}
    superiority = players is not None
    subject = _normal(player_name)
    for parent, name, choices, ancestors, legacy in _total_containers(payload):
        label = _normal(name)
        if not ("double fault" in label or "doublefault" in label):
            continue
        if not _full_match_period((*ancestors, parent), name):
            continue
        if superiority:
            if not any(t in label for t in ("most", "winner", "more", "higher", "who")):
                continue
            if any(t in label for t in ("total", "over", "under", "handicap")) or re.search(r"\bset\b|\bsets\b|\bperiod\b|\btie.?break\b", label):
                continue
        elif any(t in label for t in ("most", "winner", "who", "more than", "set 1", "1st set",
                                      "first set", "set 2", "second set", "tiebreak", "tie break")):
            continue
        if not legacy:
            parent_sources = {_scope_value(node[key]) for node in (*ancestors, parent)
                              for key in _TOTAL_SOURCE_ID if key in node}
            if len(parent_sources - {""}) > 1:
                continue
        candidates = []
        for choice in choices:
            if not isinstance(choice, dict) or not _total_available(choice):
                continue
            if not _full_match_period((choice,), name):
                continue
            child_name = _total_name(choice, container=False)
            if child_name and _normal(child_name) != label:
                continue
            scope = _total_scope((*ancestors, parent, choice), legacy_choice_source=legacy)
            if scope is None:
                continue
            if certified_book and scope[1] and scope[1] != _scope_value(certified_book):
                continue
            if legacy:
                scope += tuple(_scope_value(choice.get(key)) for key in ("marketId", "market_id", "fid"))
            scoped = bool(scope[1] or scope[2] or (legacy and any(scope[7:])))
            if legacy and not scoped and not certified_flat:
                continue
            outcome, price = _outcome_text(choice), _price(choice)
            if price is None:
                continue
            if superiority:
                side = _match_side(outcome, *players)
                if side is None:
                    side = _match_side(str(choice.get("choiceCode") or choice.get("outcomeCode") or choice.get("type") or ""), *players)
                if side not in (1, 2):
                    continue
                line = None
            else:
                player_field = _normal(choice.get("playerName") or choice.get("player_name") or
                                       choice.get("participantName") or choice.get("participant_name"))
                if player_field and player_field != subject:
                    continue
                named = bool(subject and (re.search(r"(?<!\w)" + re.escape(subject) + r"(?!\w)", label) or player_field == subject))
                numbered = set(map(int, re.findall(r"\bplayer\s*([12])\b", label)))
                if numbered and (len(numbered) != 1 or player_slot not in numbered):
                    continue
                if not (named or (player_slot in (1, 2) and player_slot in numbered)):
                    continue
                side, line = _over_under(outcome, choice), _strict_total_line(parent, choice, outcome)
                if side not in ("over", "under") or line is None or not 0.5 <= line <= 20.5:
                    continue
            candidates.append((line, scope, scoped, side, float(price)))
        defined = legacy and any(item[2] for item in candidates)
        buckets = {}
        for line, scope, scoped, side, price in candidates:
            if defined and not scoped:
                continue
            buckets.setdefault((line, scope), {}).setdefault(side, set()).add(price)
        required = {1, 2} if superiority else {"over", "under"}
        for (line, _scope), sides in buckets.items():
            if set(sides) != required or any(len(prices) != 1 for prices in sides.values()):
                continue
            if superiority:
                result = {"player1_odds": next(iter(sides[1])), "player2_odds": next(iter(sides[2])),
                          "market_name": name}
            else:
                result = {"line": line, "market_name": name, "player_name": player_name,
                          "over": next(iter(sides["over"])), "under": next(iter(sides["under"]))}
            markets.setdefault(line, []).append(result)
    keys = ("player1_odds", "player2_odds") if superiority else ("over", "under")
    return [rows[0] for _line, rows in sorted(markets.items())
            if len({tuple(row[k] for k in keys) for row in rows}) == 1]


def _attach_ace(card: dict[str, Any], payload: Any, captured_at: str, provider_id: int, *, single_capture=None, certified_book="") -> tuple[dict[str, Any], bool, str]:
    out = deepcopy(card)
    metric = str(out.get("market") or "").strip().lower()
    p1, p2 = _card_players(out)
    name1, name2 = str(p1.get("name") or ""), str(p2.get("name") or "")
    selected_id = str(out.get("selection_id") or "")
    if selected_id and selected_id == str(p1.get("id") or ""):
        slot, selected_name = 1, name1
    elif selected_id and selected_id == str(p2.get("id") or ""):
        slot, selected_name = 2, name2
    else:
        return out, False, "selection_not_resolved_to_market_side"

    # Most Aces is model insight only; a published Aces bet must be
    # an exact player-specific O/U contract with a verified line and price.
    # Preserve the pre-existing Most Double Faults behavior outside Aces.
    certified_flat = provider_id == 1 or bool(certified_book)
    if metric == "double_faults":
        exact = _strict_df_options(payload, players=(name1, name2), certified_flat=certified_flat,
                                   certified_book=certified_book)
        superiority = exact[0] if exact else None
    else:
        superiority = (extract_player_superiority_odds(payload, metric, name1, name2)
                       if metric != "aces" else None)
    df_below_publication_floor = False
    if superiority:
        odds = superiority["player1_odds"] if slot == 1 else superiority["player2_odds"]
        # Legacy exact-2.00 ACES feed values lack independently verified
        # bettable evidence; do not convert an Aces projection to this price.
        if metric == "aces" and float(odds) == 2.0:
            superiority = None
        if metric == "double_faults" and float(odds) < DF_MIN_ODDS:
            superiority = None
            df_below_publication_floor = True
    if superiority:
        out.update({
            "odds": round(float(odds), 3), "price_status": "priced_projection",
            "provider_id": int(provider_id), "captured_at": captured_at,
            "odds_market_name": superiority.get("market_name"),
            "price_contract": "player_superiority",
        })
        out["odds_contract_version"] = ACE_DF_REAL_ODDS_CONTRACT
        return out, True, "priced"

    # Otherwise convert the COUNT prediction, not the superiority confidence,
    # to a new player-specific O/U contract with a REAL provider price.
    options = (_strict_df_options(payload, player_name=selected_name, player_slot=slot,
                                  certified_flat=certified_flat, certified_book=certified_book)
               if metric == "double_faults" else
               extract_player_total_ou(payload, metric, selected_name, player_slot=slot))
    mean = _number(out.get("projection"))
    if mean is None or mean < 0:
        return out, False, "missing_player_count_projection"
    if metric == "aces" and not options:
        return _attach_single_ace(out, payload, single_capture, provider_id, selected_name, selected_id, mean)
    if metric == "aces" and aces_cushion_rule_enabled():
        one_sided = options  # Complete pairs retain the existing selection path.
        picked = choose_cushion_ace_line(mean, one_sided)
        if picked is None:
            if one_sided:
                out["real_ou_market_rejected"] = True
                out["real_ou_lines_seen"] = sorted({float(o["line"]) for o in one_sided})
            return out, False, "cushion_rule_no_qualifying_line" if one_sided else "no_exact_player_total_ou_market"
        direction, choice, odds = picked
        line = float(choice["line"])
        out.update({
            "selection": f"{selected_name} {direction.title()} {line:.1f} Aces",
            "pick": f"{selected_name} {direction.title()} {line:.1f} Aces",
            "market_type": "Player Aces Over/Under",
            "projection_label": "Hráč · Aces O/U",
            "price_contract": "player_total_ou", "ou_side": direction, "market_line": line,
            "ace_cushion": round(abs(mean - line), 2), "selection_rule": "blinq_cushion_v1",
            "model_probability": round(_player_ou_probability(mean, metric, line) if direction == "over"
                                       else 1 - _player_ou_probability(mean, metric, line), 4),
            "odds": round(odds, 3), "price_status": "priced_projection",
            "provider_id": int(provider_id), "captured_at": captured_at,
            "odds_market_name": choice["market_name"],
        })
        out["odds_contract_version"] = ACE_DF_REAL_ODDS_CONTRACT
        return out, True, "priced_player_total_ou_cushion"
    priced = []
    under_rejected_by_buffer = False
    for option in options:
        p_over = _player_ou_probability(mean, metric, option["line"])
        for direction in ("over", "under"):
            # This guards actual offered player-aces UNDER contracts, not the
            # projection itself or other betting markets. Fail closed.
            if metric == "aces" and direction == "under" and not ace_under_eligible(mean, option["line"]):
                under_rejected_by_buffer = True
                continue
            probability = p_over if direction == "over" else 1 - p_over
            odds = float(option[direction])
            if metric == "aces" and odds == 2.0:
                continue  # Unverified legacy 2.00; preserve local fallback.
            ev = probability * odds - 1
            if probability >= 0.60 and ev >= 0:
                if metric == "double_faults" and odds < DF_MIN_ODDS:
                    df_below_publication_floor = True
                    continue
                priced.append((ev, probability, odds, direction, option))
    if not priced:
        if options:
            # A real bookmaker O/U line existed for this player but did not
            # qualify. Downstream may refuse to replace it with a model line.
            out["real_ou_market_rejected"] = True
            out["real_ou_lines_seen"] = sorted({float(o["line"]) for o in options})
        reason = ("df_price_below_publication_floor" if df_below_publication_floor
                  else "no_exact_player_total_ou_market" if not options
                  else "ace_under_buffer_not_qualified" if metric == "aces" and under_rejected_by_buffer
                  else "player_total_ou_not_qualified")
        return out, False, reason
    if metric == "aces":
        # Among price/EV-qualified UNDER offers, use a preferred cushion if
        # available. Otherwise keep the best eligible minimum-cushion line.
        # OVER keeps its original EV ranking and can still win overall.
        under_offers = [item for item in priced if item[3] == "under"]
        if under_offers:
            preferred = [item for item in under_offers
                         if ace_under_preferred(mean, item[4]["line"])]
            best_under = max(preferred or under_offers, key=lambda x: (x[0], x[1]))
            priced = [item for item in priced if item[3] != "under"] + [best_under]
    _ev, probability, odds, direction, choice = max(priced, key=lambda x: (x[0], x[1]))
    line = float(choice["line"])
    stat = "Aces" if metric == "aces" else "Double Faults"
    out.update({
        "selection": f"{selected_name} {direction.title()} {line:.1f} {stat}",
        "pick": f"{selected_name} {direction.title()} {line:.1f} {stat}",
        "market_type": f"Player {stat} Over/Under",
        "projection_label": f"Hráč · {stat} O/U",
        # Preserve player ID as the selection identity and use explicit
        # contract fields for settlement; no retroactive changes to old picks.
        "price_contract": "player_total_ou",
        "ou_side": direction, "market_line": line,
        "model_probability": round(probability, 4),
        "expected_value": round(_ev, 4),
        "odds": round(odds, 3), "price_status": "priced_projection",
        "provider_id": int(provider_id), "captured_at": captured_at,
        "odds_market_name": choice["market_name"],
    })
    out["odds_contract_version"] = ACE_DF_REAL_ODDS_CONTRACT
    return out, True, "priced_player_total_ou"

def prefetch_projection_market_board(
    provider: Any, predictions: list[dict[str, Any]], *, now: datetime,
    max_events: int, provider_id: int = 1, captured_times: dict | None = None,
    initial_payloads: dict | None = None,
) -> tuple[dict[str, Any], dict[str, set[str]], dict[str, Any]]:
    """Discover REAL available projection contracts BEFORE running projection models.

    One request per eligible upcoming event. Market names alone never qualify:
    require a complete two-sided GAMES/SETS market or complete Most Aces/DF
    or player-specific O/U for ACES/DF. The returned payloads are reused by
    Match Winner and projection pricing; no second request is necessary.
    """
    eligible = []
    seen = set()
    for row in predictions:
        event_id = str(row.get("event_id") or "").strip()
        if not event_id or event_id in seen:
            continue
        scheduled = row.get("scheduled_at") or row.get("date")
        try:
            when = datetime.fromisoformat(str(scheduled).replace("Z", "+00:00"))
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            when = when.astimezone(timezone.utc)
        except (TypeError, ValueError):
            continue
        if when <= now:
            continue
        seen.add(event_id)
        eligible.append((when, event_id, row))
    # Soonest upcoming eligible matches first; no provider calls for past rows.
    eligible.sort(key=lambda item: (item[0], item[1]))
    requested = eligible[:max(0, int(max_events))]
    payloads: dict[str, Any] = {}
    markets_by_event: dict[str, set[str]] = {}
    errors = 0
    error_types = {}
    stopped_on_budget = False
    counts = {key: 0 for key in ("aces", "double_faults", "games", "sets")}
    for _scheduled, event_id, row in requested:
        # One exhausted quota must not turn the rest of the board into a storm
        # of retries or falsely report unavailable bookmaker markets.
        limit = getattr(provider, "request_limit", None)
        spent = getattr(provider, "request_count", 0)
        cached = initial_payloads is not None and event_id in initial_payloads
        if not cached and ((limit is not None and spent >= limit)
            or getattr(provider, "rate_limit_remaining", None) == 0):
            stopped_on_budget = True
            continue
        try:
            captured = None
            observed_fetch = getattr(type(provider), "event_odds_observed", None)
            if cached:
                payload = initial_payloads[event_id]
            elif (captured_times is not None and callable(observed_fetch)
                  and getattr(provider, "_verified_raw_cache", None) is not None):
                p1_id = (row.get("player1") or {}).get("id") if isinstance(row.get("player1"), dict) else None
                p2_id = (row.get("player2") or {}).get("id") if isinstance(row.get("player2"), dict) else None
                payload, captured = provider.event_odds_observed(
                    event_id, provider_id=provider_id, expected_players=(p1_id, p2_id))
            else:
                payload = provider.event_odds(event_id, provider_id=provider_id)
        except RequestBudgetExceeded:
            stopped_on_budget = True
            break
        except Exception as exc:
            errors += 1
            status = re.search(r"HTTP\s+(\d{3})\b", str(exc))
            category = "http_" + status.group(1) if status else type(exc).__name__
            error_types[category] = error_types.get(category, 0) + 1
            # Permanent authorization / unsupported-route errors are not a
            # reason to issue another identical guarded request in this run.
            payloads[event_id] = {} if category in {"http_401", "http_403", "http_404", "http_429"} else None
            continue
        payloads[event_id] = payload
        if not cached and captured_times is not None:
            captured_times[event_id] = captured if captured is not None else datetime.now(timezone.utc)
        supported = set()
        for metric in ("games", "sets"):
            if extract_match_total_odds(payload, metric):
                supported.add(metric)
        p1 = row.get("player1") if isinstance(row.get("player1"), dict) else {}
        p2 = row.get("player2") if isinstance(row.get("player2"), dict) else {}
        name1, name2 = str(p1.get("name") or ""), str(p2.get("name") or "")
        # DF attachment requires a complete exact-scope contract. Do not
        # mark a legacy cross-book/time/container pair as covered and thereby
        # suppress the already-budgeted optional PropLine fallback.
        if ((name1 and name2 and _strict_df_options(
                payload, players=(name1, name2), certified_flat=(provider_id == 1)))
            or (name1 and _strict_df_options(
                payload, player_name=name1, player_slot=1, certified_flat=(provider_id == 1)))
            or (name2 and _strict_df_options(
                payload, player_name=name2, player_slot=2, certified_flat=(provider_id == 1)))):
            supported.add("double_faults")
        # Existing ACE discovery remains unchanged.
        if ((name1 and name2 and extract_player_superiority_odds(
                payload, "aces", name1, name2))
            or (name1 and extract_player_total_ou(
                payload, "aces", name1, player_slot=1))
            or (name2 and extract_player_total_ou(
                payload, "aces", name2, player_slot=2))):
            supported.add("aces")
        if supported:
            markets_by_event[event_id] = supported
            for metric in supported:
                counts[metric] += 1
    return payloads, markets_by_event, {
        "schema": 1, "strategy": "odds_first_exact_two_sided_then_model",
        "eligible_upcoming": len(eligible), "events_requested": len(requested),
        "events_limited_out": max(0, len(eligible) - len(requested)),
        "events_with_projection_markets": len(markets_by_event),
        "events_without_projection_markets": max(
            0, len(payloads) - len(markets_by_event) - errors),
        "request_errors": errors, "request_error_types": error_types, "stopped_on_budget": stopped_on_budget,
        "provider_payloads_fetched": len(payloads) - errors,
        "complete_markets_by_type": counts,
        "provider_id": int(provider_id),
        "policy": "exact_pre_match_two_sided_only_no_synthetic_prices",
    }


_DFS_BOOKS = ("prizepicks", "underdog", "sleeper", "dabble", "parlayplay", "pick6")


def _is_dfs_book(name: Any) -> bool:
    text = str(name or "").lower().replace(" ", "")
    # Match the web DFS gate. Betr and BetRivers are different providers.
    return bool(re.search(r"betr(?![a-z])", str(name or "").lower())) or any(tag in text for tag in _DFS_BOOKS)


def enrich_projection_odds(provider: Any, ace_picks: list[dict[str, Any]], sg_picks: list[dict[str, Any]], *, max_events: int = 40, provider_id: int = 1, prefetched_payloads: dict[str, Any] | None = None, alternate_market_payloads: dict[str, dict[str, dict]] | None = None, prefetched_at: dict | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Attach exact provider prices to already-selected projection cards.

    Cards remain projection-only when no exact market is available.  This is a
    deliberate fail-closed behavior: BlinQ never substitutes confidence for odds.
    The report intentionally exposes observed provider market names and the exact
    reason a selected projection remained unpriced.
    """
    ace = [deepcopy(row) for row in (ace_picks or [])]
    sg = [deepcopy(row) for row in (sg_picks or [])]
    by_event: dict[str, list[tuple[str, int]]] = {}
    for kind, rows in (("ace", ace), ("sg", sg)):
        for index, row in enumerate(rows):
            event = str(row.get("event_id") or "").strip()
            if event:
                by_event.setdefault(event, []).append((kind, index))
    event_ids = list(by_event)[:max(0, int(max_events))]
    payloads: dict[str, Any] = dict(prefetched_payloads) if prefetched_payloads is not None else {}
    errors = 0
    single_captures = dict(prefetched_at or {})
    for event_id in event_ids:
        if event_id in payloads:
            continue
        # Odds-first mode never spends additional calls on cards from an
        # unprobed event. The prefetch budget is the single source of truth.
        if prefetched_payloads is not None:
            payloads[event_id] = None
            continue
        try:
            payloads[event_id] = provider.event_odds(event_id, provider_id=provider_id)
            single_captures[event_id] = datetime.now(timezone.utc).isoformat()
        except Exception:
            errors += 1
            payloads[event_id] = None
    captured_at = datetime.now(timezone.utc).isoformat()
    priced = {"aces": 0, "double_faults": 0, "sets": 0, "games": 0}
    eligible = {"aces": 0, "double_faults": 0, "sets": 0, "games": 0}
    reasons: dict[str, dict[str, int]] = {key: {} for key in eligible}
    observed_market_names: dict[str, int] = {}
    attached_by_provider = {"rapidapi": 0, "propline": 0}

    # Record what the provider actually exposed on the exact projection events.
    # This makes missing Sets/Aces/DF prices diagnosable without guessing market
    # availability from a different event or provider.
    for payload in payloads.values():
        if payload is None:
            continue
        for _row, market_name in _walk_market_rows(payload):
            name = str(market_name or "").strip()
            if name:
                observed_market_names[name] = observed_market_names.get(name, 0) + 1

    for event_id, refs in by_event.items():
        payload = payloads.get(event_id)
        for kind, index in refs:
            row = ace[index] if kind == "ace" else sg[index]
            metric = str(row.get("market") or "").strip().lower()
            if metric in eligible:
                eligible[metric] += 1
            if payload is None and not (alternate_market_payloads or {}).get(event_id, {}).get(metric):
                reason = "odds_payload_unavailable_or_request_failed"
                if metric in reasons:
                    reasons[metric][reason] = reasons[metric].get(reason, 0) + 1
                continue
            alternate = (alternate_market_payloads or {}).get(event_id, {}).get(metric)

            # Primary provider is authoritative when it exposes an exact
            # contract. PropLine is a true fallback, never an override.
            updated, ok, reason = (
                _attach_ace(row, payload, captured_at, provider_id, single_capture=single_captures.get(event_id))
                if kind == "ace" else
                _attach_sg(row, payload, captured_at, provider_id)
            ) if payload is not None else (deepcopy(row), False, "primary_payload_unavailable")

            used_alternate = False
            if not ok and alternate and str(alternate.get("source") or "propline").lower() == "propline":
                books = [alternate] + [b for b in (alternate.get("other_books") or []) if isinstance(b, dict)]
                if kind == "ace":
                    # Real sportsbooks before DFS pick'em boards.
                    books.sort(key=lambda b: _is_dfs_book(b.get("bookmaker")))
                for book in (books if kind == "ace" else books[:1]):
                    alt_payload = book.get("payload")
                    alt_provider = int(book.get("provider_id") or 2)
                    alt_captured = str(book.get("captured_at") or captured_at)
                    alt_updated, alt_ok, alt_reason = (
                        _attach_ace(row, alt_payload, alt_captured, alt_provider, certified_book=str(book.get("bookmaker") or "").strip())
                        if kind == "ace" else
                        _attach_sg(row, alt_payload, alt_captured, alt_provider)
                    )
                    if alt_ok:
                        alternate = book
                        break
                if alt_ok:
                    updated, ok, reason = alt_updated, True, alt_reason
                    used_alternate = True
                else:
                    reason = f"{reason};fallback:{alt_reason}"
                    if alt_updated.get("real_ou_market_rejected"):
                        updated["real_ou_market_rejected"] = True
                        updated["real_ou_lines_seen"] = sorted(set(
                            (updated.get("real_ou_lines_seen") or [])
                            + (alt_updated.get("real_ou_lines_seen") or [])))

            if ok:
                updated["odds_source"] = (str(alternate.get("source") or "propline") if used_alternate else "rapidapi")
                if used_alternate:
                    updated["odds_bookmaker"] = alternate.get("bookmaker")
                    updated["odds_provider_event_id"] = alternate.get("provider_event_id")
                attached_by_provider[updated["odds_source"]] += 1
            if kind == "ace":
                ace[index] = updated
            else:
                sg[index] = updated
            if metric in reasons:
                reasons[metric][reason] = reasons[metric].get(reason, 0) + 1
            if ok and metric in priced:
                priced[metric] += 1
    top_markets = dict(sorted(observed_market_names.items(), key=lambda item: (-item[1], item[0]))[:40])
    # Compact diagnostic on the *same events* as the projections. A provider
    # market name alone does not prove a complete pair of O/U prices exists.
    market_debug = []
    for event_id, refs in by_event.items():
        if len(market_debug) >= 80:
            break
        payload = payloads.get(event_id)
        if payload is None:
            continue
        requested_metrics = sorted({
            str((ace[i] if kind == "ace" else sg[i]).get("market") or "")
            for kind, i in refs
        })
        if not any(metric in {"games", "sets"} for metric in requested_metrics):
            continue
        total_rows = []
        for raw, name in _walk_market_rows(payload):
            if _is_match_total_market(name, "games") or _is_match_total_market(name, "sets"):
                total_rows.append({
                    "market": str(name)[:90],
                    "side": _over_under(_outcome_text(raw), raw),
                    "line": _explicit_line(raw, _outcome_text(raw)),
                    "priced": _price(raw) is not None,
                })
                if len(total_rows) >= 6:
                    break
        market_debug.append({
            "event_id": event_id,
            "projected_markets": requested_metrics,
            "total_market_sample": total_rows,
            "complete_games_lines": len(extract_match_total_odds(payload, "games")),
            "complete_sets_lines": len(extract_match_total_odds(payload, "sets")),
        })
    return ace, sg, {
        "schema": 2,
        "provider_id": int(provider_id),
        "events_considered": len(by_event),
        "events_requested": len(event_ids),
        "errors": errors,
        "attached_by_provider": attached_by_provider,
        "eligible_cards": eligible,
        "priced_cards": priced,
        "one_sided": any(row.get("one_sided") is True for row in ace),
        "one_sided_aces": sum(row.get("one_sided") is True and row.get("market") == "aces" for row in ace),
        "one_sided_safety_margin": ONE_SIDED_SAFETY_MARGIN,
        "fail_closed_unpriced": {key: max(0, eligible[key] - priced[key]) for key in eligible},
        "unpriced_reasons": reasons,
        "observed_market_names_top40": top_markets,
        "match_total_market_debug": market_debug,
        "policy": "exact_provider_market_only_no_confidence_as_odds",
    }
