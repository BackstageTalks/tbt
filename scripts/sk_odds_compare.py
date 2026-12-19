"""Compare prices and lines of the same match between Slovak bookmakers.

Pure function over one stored PulseScore collection: no provider call, no publication.
"""
from collections import defaultdict
from datetime import datetime
import re
import unicodedata

TWO_WAY = {"TOTAL_GAMES", "TOTAL_SETS", "HOME_OVER_UNDER", "AWAY_OVER_UNDER", "MATCH_RESULT", "SET_WINNER",
           "HOME_ACES", "AWAY_ACES", "TOTAL_ACES", "HOME_DOUBLE_FAULTS", "AWAY_DOUBLE_FAULTS", "TOTAL_DOUBLE_FAULTS"}
PAIRS = ({"OVER", "UNDER"}, {"HOME", "AWAY"})


def words(name):
    text = unicodedata.normalize("NFKD", str(name).casefold())
    return re.findall(r"[a-z]+", "".join(c for c in text if not unicodedata.combining(c)))


def same_player(a, b):
    """A shared full surname and no contradicting first name or initial."""
    left, right = words(a), words(b)
    common = [w for w in left if len(w) > 2 and w in right]
    if not common:
        return False
    left, right = ([w for w in side if w not in common] for side in (left, right))
    return not left or not right or any(x.startswith(y) or y.startswith(x) for x in left for y in right)


def same_match(a, b):
    """1 same order, -1 swapped players, 0 another match."""
    if a.get("betradar") and b.get("betradar"):
        if a["betradar"] != b["betradar"]:
            return 0
    gap = abs((datetime.fromisoformat(a["scheduled_at"]) - datetime.fromisoformat(b["scheduled_at"])).total_seconds())
    if gap > 3 * 3600:
        return 0
    if all(same_player(x, y) for x, y in zip(a["players"], b["players"])):
        return 1
    return -1 if all(same_player(x, y) for x, y in zip(a["players"], b["players"][::-1])) else 0


def group(rows):
    """Matches in the order of the first book; swapped or ambiguous pairs are left out."""
    groups = []
    for row in rows:
        hits = [g for g in groups if row["book"] not in {m["book"] for m in g} and same_match(g[0], row)]
        if len(hits) > 1 or any(same_match(g[0], row) == -1 for g in hits):
            continue
        hits[0].append(row) if hits else groups.append([row])
    return [g for g in groups if len(g) > 1]


def two_way(row):
    """{(market, period, line): {outcome: odds}} with exactly one price on both sides."""
    cells = defaultdict(lambda: defaultdict(list))
    for market, period, outcome, line, _, odds in row["prices"]:
        if market in TWO_WAY:
            cells[market, period, line][outcome].append(odds)
    return {key: {side: prices[0] for side, prices in sides.items()} for key, sides in cells.items()
            if set(sides) in PAIRS and all(len(prices) == 1 for prices in sides.values())}


def compare(rows):
    """(same bet priced by two or more books, main line of each book where they differ)."""
    prices, lines = [], []
    for matches in group(rows):
        head = {"players": matches[0]["players"], "league": matches[0].get("league"),
                "scheduled_at": matches[0]["scheduled_at"]}
        offers = {m["book"]: two_way(m) for m in matches}
        for key in sorted({k for offer in offers.values() for k in offer}, key=str):
            books = {book: offer[key] for book, offer in offers.items() if key in offer}
            if len(books) < 2:
                continue
            for side in sorted(next(iter(books.values()))):
                quoted = {book: sides[side] for book, sides in books.items() if side in sides}
                if len(quoted) < 2:
                    continue
                top, average = max(quoted.values()), sum(quoted.values()) / len(quoted)
                best = [book for book, odds in quoted.items() if odds == top]
                prices.append({**head, "market": key[0], "period": key[1], "line": key[2], "outcome": side,
                               "odds": quoted, "best_books": [] if len(best) == len(quoted) else best,
                               "best_odds": top, "gain_pct": round(100 * (top / average - 1), 1)})
        for market, period in sorted({(k[0], k[1]) for offer in offers.values() for k in offer if k[2] is not None}, key=str):
            main = {}
            for book, offer in offers.items():
                options = [(abs(sides["OVER"] - sides["UNDER"]), key[2]) for key, sides in offer.items()
                           if key[:2] == (market, period) and key[2] is not None and set(sides) == {"OVER", "UNDER"}]
                if options:
                    main[book] = min(options)[1]
            if len(set(main.values())) > 1:
                lines.append({**head, "market": market, "period": period, "main_line": main})
    prices.sort(key=lambda row: -row["gain_pct"])
    return prices, lines
