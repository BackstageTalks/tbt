"""Private, pre-deploy evidence for a specific player ACES O/U.

This version describes a provisional count distribution, not the calibrated
Most Aces confidence and not a signal that changes any offer or selector.
"""
from copy import deepcopy
from datetime import datetime, timezone
from math import erfc, floor, isfinite, sqrt

FIELD = "ace_ou_probability_evidence"
MODEL = "ace-count-projection-v4"
BASIS = "player-aces-discretized-normal-v1"


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if isfinite(result) else None


def _clock(value):
    if isinstance(value, datetime):
        result = value
    else:
        try:
            result = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None
    return result.astimezone(timezone.utc) if result.tzinfo is not None else None


def exact_ace_contract(row):
    """Retain the complete O/U identity even for unsupported scoring lines."""
    if row.get("market") == "aces" and row.get("price_contract") == "player_total_ou":
        return ("player_total_ou", str(row.get("ou_side") or "").strip().lower(),
                _number(row.get("market_line")))
    return ()


def win_push_loss(mean, line, side):
    mean, line = _number(mean), _number(line)
    if (mean is None or line is None or not 0 <= mean <= 100 or not 0 <= line <= 100
            or line * 2 != int(line * 2) or side not in {"over", "under"}):
        return None

    # Same variance as the existing provisional Aces O/U model. The two
    # continuity-corrected boundaries straddle the refund on whole lines.
    scale = sqrt(2 * max(1.20 ** 2, mean * 0.90))
    upper_boundary = floor(line) + 0.5
    over = 0.5 * erfc((upper_boundary - mean) / scale)
    if line == floor(line):
        under = 0.0 if line == 0 else 0.5 * erfc((mean - (line - 0.5)) / scale)
        push = max(0.0, 1.0 - over - under)
    else:
        under = 1.0 - over
        push = 0.0
    win, loss = (over, under) if side == "over" else (under, over)
    return {"win": win, "push": push, "loss": loss}


def _players(row):
    players = []
    for side in ("player1", "player2"):
        player = row.get(side)
        players.append(str(player.get("id") or "").strip() if isinstance(player, dict) else "")
    return sorted(players) if all(players) and players[0] != players[1] else []


def predeploy_ace_ou_evidence(card, source, publication, *, feed_generated_at, prepared_at):
    contract = exact_ace_contract(card)
    if not contract or contract != exact_ace_contract(publication):
        return None
    _, side, line = contract
    event = str(card.get("event_id") or "").strip()
    selected = str(card.get("selection_id") or "").strip()
    players = _players(card)
    scheduled = _clock(card.get("scheduled_at"))
    generated = _clock(feed_generated_at)
    prepared = _clock(prepared_at)
    if (not event or event != str(source.get("event_id") or "").strip()
            or selected not in players or players != _players(source)
            or selected != str(publication.get("selection_id") or "").strip()
            or card.get("projection_model") != MODEL
            or card.get("projection_scope") != "player" or card.get("projection_metric") != "aces"
            or scheduled is None or scheduled != _clock(source.get("scheduled_at"))
            or generated is None or prepared is None or not generated <= prepared < scheduled):
        return None
    mean = _number(card.get("projection"))
    if mean != _number(publication.get("projection")):
        return None
    probabilities = win_push_loss(mean, line, side)
    if probabilities is None:
        return None
    result = {
        "schema": 1, "basis": BASIS, "projection_model": MODEL,
        "calibration": "none_for_exact_ou", "event_id": event,
        "player_ids": players, "selection_id": selected, "side": side, "line": line,
        "scheduled_at": scheduled.isoformat(), "feed_generated_at": generated.isoformat(),
        "player_ace_mean": mean, "probabilities": probabilities,
    }
    raw_depth = _number(card.get("data_depth"))
    if raw_depth is not None and 0 <= raw_depth <= 1:
        result["input_depth"] = raw_depth

    # The canonical quote provenance stays in the existing publication. An
    # absent/local-statistical price is never described as a bookmaker quote.
    quote_time = _clock(publication.get("captured_at"))
    odds = _number(publication.get("odds"))
    provider_ids = {"rapidapi": 1, "propline": 2, "fortuna_sk": 4, "pulse_sk": 5}
    source_name = publication.get("odds_source")
    if (publication.get("price_status") == "priced_projection"
            and publication.get("odds_contract_version") == "ace_df_real_api_v1"
            and isinstance(source_name, str) and source_name in provider_ids
            and publication.get("provider_id") == provider_ids[source_name]
            and source_name == card.get("odds_source")
            and odds is not None and 1.50 <= odds <= 100 and odds != 2
            and quote_time is not None and quote_time == _clock(card.get("captured_at"))
            and quote_time <= generated):
        result["quote"] = {
            "decimal_odds": odds, "source": publication["odds_source"],
            "captured_at": quote_time.isoformat(),
        }
        result["expected_value_per_unit"] = probabilities["win"] * (odds - 1) - probabilities["loss"]
    return result


def public_market_publication(publication):
    """Copy the existing presentation without the new private calibration input."""
    result = deepcopy(publication)
    for key in ("prepared_snapshot", "issued_snapshot"):
        if isinstance(result.get(key), dict):
            result[key].pop(FIELD, None)
            result[key].pop("offer_clock", None)
    return result
