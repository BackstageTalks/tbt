"""Offline-only scoring of real, replay-verified Slovak player-aces lines.

Returns private research rows; no calls, writes, serving selection, or price
substitution. A confirmed line is not a confirmation of the current price.
"""
from collections import Counter
import math

from fortuna_aces_quotes import _card_identity, _half_line, _price, _same_person, _stamp, validated_events
from tbt.services.projection_odds import _player_ou_probability


def score_fortuna_lines(cards, report, *, now, betting_day):
    """Match both players and kickoff, then score each unique offered side."""
    events = validated_events(report, now=now, betting_day=betting_day)
    rows = [r for r in cards if isinstance(r, dict) and r.get("market") == "aces"]
    links = [[(e, m) for e in events if (m := _card_identity(e, row, now)) is not None]
             for row in rows]
    uses = Counter(e["event_id"] for matches in links for e, _ in matches)
    ids = Counter(str(row.get("event_id")) for row in rows)
    result = []
    for row, matches in zip(rows, links):
        if (row.get("issued_at") or row.get("published_at")
                or row.get("publication_status") == "published"
                or row.get("runtime_match_started") is True
                or row.get("projection_model") != "ace-count-projection-v4"
                or ids[str(row.get("event_id"))] != 1 or len(matches) != 1):
            continue
        event, mapping = matches[0]
        if uses[event["event_id"]] != 1 or _stamp(event["captured_at"]) >= _stamp(row["scheduled_at"]):
            continue
        players = (row["player1"], row["player2"])
        selection = str(row.get("selection_id") or "")
        if selection not in {str(p["id"]) for p in players}:
            continue
        contracts = []
        for market in event["aces_markets"]:
            if market.get("kind") != "player_aces_ou":
                continue
            for pair in market["verified_pairs"]:
                slots = [slot for i, slot in mapping.items()
                         if _same_person(pair.get("player"), event["players"][i])
                         and _same_person(pair.get("player"), players[slot]["name"])]
                if len(slots) != 1 or (line := _half_line(pair.get("line"))) is None:
                    continue
                contracts.append((slots[0], line, pair))
        counts = Counter((s, l) for s, l, _ in contracts)
        for slot, line, pair in contracts:
            if counts[slot, line] != 1:
                continue
            player = str(players[slot]["id"])
            raw = row.get("projection" if player == selection else "opponent_projection")
            try:
                mean = float(raw) if not isinstance(raw, bool) else math.nan
            except (TypeError, ValueError, OverflowError):
                continue
            if not math.isfinite(mean) or mean <= 0:
                continue
            over = _player_ou_probability(mean, "aces", line)
            for side, prob in (("over", over), ("under", 1.0 - over)):
                if (price := _price(pair.get(side))) is None:
                    continue
                result.append({"event_id": str(row["event_id"]), "player_id": player,
                               "market": "full_match_player_aces_ou", "line": line, "side": side,
                               "probability": prob, "decimal_price": price, "source": "fortuna_sk",
                               "captured_at": event["captured_at"], "offer_evidence": "replayed_exact_pair",
                               "market_id": pair["market_id"], "option_id": pair[side + "_option_id"],
                               "book_event_id": event["event_id"], "source_sha256": event["source_sha256"],
                               "shadow_only": True})
    return result
