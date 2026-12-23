"""Admin-only reversible exclusions of settled TT and handball tips from Results and KPIs.

Same storage and rules as the tennis exclusions. The published boards never change:
the filter runs when Results are read, so a restored tip returns as it was.
"""
from datetime import datetime
import hashlib

from .result_exclusions import load_result_exclusions, set_result_exclusions
from .tt_board import TZ

PARTITIONS = {"tt": "tt-test-exclusions-v1", "hb": "hb-test-exclusions-v1"}


def _lists(board, sport):
    """(card, rows) of every stored betting day."""
    board = board or {}
    if sport == "hb":
        for card, days in (board.get("cards") or {}).items():
            for rows in days.values():
                yield card, rows
        return
    yield "daily", board.get("items") or []
    for card, days in (("daily", board.get("history") or {}), ("winner", board.get("winners") or {})):
        for rows in days.values():
            yield card, rows


def tip_id(sport, card, row):
    start = datetime.fromisoformat(row["start"]).timestamp()
    identity = "|".join(("v1", sport, card, str(int(start)), *row["players"], str(row["side"]), str(row.get("line", ""))))
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def _status(card, row):
    if row.get("excluded"):    # retired or voided by the publisher
        return "void"
    first, second = row["score"]
    edge = first + second - row["line"] if card == "goals" else first - second
    return "win" if (edge < 0 if row["side"] else edge > 0) else "loss"


def _odds(row):
    if row.get("price") is not None:
        return row["price"]
    prices = [b["price"] for b in row.get("books") or []]
    return round(sum(prices) / len(prices), 2) if prices else None


def candidates(board, sport):
    """Every settled tip, newest first. The same match in two cards is two tips."""
    found = {}
    for card, rows in _lists(board, sport):
        for r in rows:
            if r.get("score") is None and not r.get("excluded"):
                continue
            key = tip_id(sport, card, r)
            pick = f"{'Menej' if r['side'] else 'Viac'} ako {r['line']}" if card == "goals" else r["players"][r["side"]]
            found[key] = {
                "id": key, "event_id": "", "tour": r.get("league", ""), "section": card, "market": card,
                "scheduled_at": datetime.fromisoformat(r["start"]).astimezone(TZ).isoformat(),
                "player1": r["players"][0], "player2": r["players"][1],
                "selection": pick, "status": _status(card, r), "odds": _odds(r),
            }
    return sorted(found.values(), key=lambda r: (r["scheduled_at"], r["id"]), reverse=True)


def without(board, sport, excluded):
    """The board for Results without the excluded tips. Ranks and the stored board stay as published."""
    if not board or not excluded:
        return board

    def keep(card, days):
        return {day: [r for r in rows if tip_id(sport, card, r) not in excluded] for day, rows in days.items()}

    if sport == "hb":
        return {**board, "cards": {card: keep(card, days) for card, days in (board.get("cards") or {}).items()}}
    return {**board, "items": keep("daily", {"": board.get("items") or []})[""],
            "history": keep("daily", board.get("history") or {}), "winners": keep("winner", board.get("winners") or {})}


def load(sport):
    return load_result_exclusions(PARTITIONS[sport])


def save(sport, ids, excluded, actor_id):
    return set_result_exclusions(ids, excluded, actor_id, PARTITIONS[sport])
