"""Small allowlisted explanation for the confirmed day's TOP and VALUE picks."""
from .pick_evidence import SECTIONS, pick_evidence_key
from .top_policy import competition_group, number, timestamp

_TIERS = {"sports_0.60", "ranked_core", "emergency_fill", "low_odds_fill"}


def _block(value):
    return value if isinstance(value, dict) else {}


def _text(value):
    return str(value)[:200] if isinstance(value, (str, int)) else ""


def _in_range(value, minimum=0.0, maximum=1.0):
    value = number(value)
    return value if value is not None and minimum <= value <= maximum else None


def _iso(value):
    instant = timestamp(value)
    return instant.isoformat() if instant else None


def _numeric_evidence(row, betting):
    raw = _in_range(betting.get("model_probability"), .5)
    public = _in_range(betting.get("blinq_probability"), .5)
    depth = _in_range(row.get("data_depth"))
    # Do not approximate absent original fields using later or alternate feed scores.
    consistent = None
    if raw is not None and public is not None and depth is not None:
        consistent = abs(.5 + (raw - .5) * depth - public) <= .005
    return raw, public, depth, consistent


def _pick(row, section):
    bet = _block(row.get("betting"))
    players = [_block(row.get(side)) for side in ("player1", "player2")]
    ids = [_text(player.get("id")) for player in players]
    selection = _text(bet.get("selection_id"))
    event = _text(row.get("event_id"))
    if (bet.get("market") != "match_winner" or not event or len(set(ids)) != 2
            or not all(ids) or selection not in ids):
        return None
    start = timestamp(row.get("scheduled_at"))
    capture = timestamp(bet.get("captured_at"))
    created = timestamp(row.get("created_at"))
    raw, public, depth, consistent = _numeric_evidence(row, bet)
    quality = _block(row.get("quality"))
    coverage = _block(quality.get("feature_evidence"))
    market = _block(row.get("match_winner_market"))
    two_way = [_in_range(market.get(key), 1.0, 10000.0) for key in ("player1_odds", "player2_odds")]
    gap = abs(two_way[0] - two_way[1]) / (sum(two_way) / 2) if all(n and n > 1 for n in two_way) else None
    tier = row.get("selection_tier")
    signals = []
    for signal in (row.get("signals") if isinstance(row.get("signals"), list) else [])[:3]:
        signal = _block(signal)
        side = _text(signal.get("player_id"))
        if side in ids and signal.get("label"):
            signals.append({"label": _text(signal["label"]), "selected_side": side == selection})
    return {
        "section": section, "event_id": event,
        "players": [_text(player.get("name")) for player in players],
        "selection": _text(players[ids.index(selection)].get("name")),
        "competition": competition_group(row), "tournament": _text(row.get("tournament")),
        "surface": _text(row.get("surface")), "scheduled_at": _iso(row.get("scheduled_at")),
        "created_at": _iso(row.get("created_at")), "model_version": _text(row.get("model_version")),
        "tier": tier if isinstance(tier, str) and tier in _TIERS else None,
        "odds": _in_range(bet.get("odds"), 1.0, 10000.0),
        "two_way_odds_gap": gap if section == "VALUE" else None,
        "odds_source": _text(bet.get("odds_source")),
        "captured_at": _iso(bet.get("captured_at")),
        "prematch_times": bool(start > max(capture, created)) if start and capture and created else None,
        "raw_probability": raw, "display_probability": public, "depth": depth,
        "adjustment_consistent": consistent,
        "surface_matches": [
            _in_range(_block(quality.get(side)).get("surface_matches"), 0, 1_000_000)
            for side in ("player1", "player2")
        ],
        "feature_availability": {key: coverage.get(key) if type(coverage.get(key)) is bool else None for key in
                                 ("serve_return_known_both", "surface_serve_return_known_both", "rank_values_known_both")},
        "signals": signals,
    }


def confirmed_pick_diagnostics(feed, *, read_evidence=None):
    """Never fabricate rule snapshots or model attribution from heuristics."""
    if feed.get("publication_authority_status") != "confirmed":
        return {"status": "unconfirmed", "betting_day": feed.get("daily_offer_day"), "items": []}
    items, seen = [], set()
    for section, key, _ in SECTIONS:
        rows = feed.get(key)
        for row in rows if isinstance(rows, list) else []:
            item = _pick(_block(row), section)
            if not item:
                continue
            try:
                exact_key = pick_evidence_key(row, key)
            except (KeyError, TypeError, ValueError):
                exact_key = None
            identity = exact_key or (section, item["event_id"], item["selection"], item["captured_at"])
            if identity in seen:
                continue
            seen.add(identity)
            record = read_evidence(exact_key) if read_evidence and exact_key else None
            item["model_inputs"] = record.get("model_inputs") if record else None
            item["missing_inputs"] = record.get("missing_inputs") if record else None
            item["selector"] = record.get("selector") if record else None
            items.append(item)
    return {"status": "confirmed", "betting_day": feed.get("daily_offer_day"),
            "generated_at": _iso(feed.get("generated_at")), "items": items}
