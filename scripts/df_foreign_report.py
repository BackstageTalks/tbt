"""Double faults against stored bet365 and Betfair prices: read-only research, counts only.

Joins three private sources that already exist: the model's silent double-fault rows (selection_candidates_*.json.gz),
the price archive of pulse_results.py (feed `events`) and finished matches (history-YYYY.parquet).
No provider call, no write, no publication; the foreign price never reaches a pick.

    python scripts/df_foreign_report.py --candidates DIR --prices DIR --history history-2026.parquet
"""
import argparse
from collections import defaultdict
import gzip
import json
from pathlib import Path

from propline_evening_quotes import _event_identity
from pulse_sk_offer import MIN_PROBABILITY, _clock, _number, markets_of

BOOKS = ("bet365", "betfair-sb")
MIN_ODDS = 1.5  # the owner's minimum for a published pick
SLOTS = {"HOME_DOUBLE_FAULTS": 0, "AWAY_DOUBLE_FAULTS": 1}


def lines_of(event):
    """{(book slot, side, line): odds} of open player totals. `3+` is Over 2.5 and has no Under."""
    found = {}
    for market in markets_of(event):
        slot = SLOTS.get(market.get("canonicalMarket"))
        if slot is None or market.get("isActive") is not True or market.get("suspended") is True:
            continue
        for choice in market.get("selections") or []:
            side = {"OVER": "over", "UNDER": "under"}.get(choice.get("canonicalOutcome"))
            line, odds = _number(choice.get("line")), _number(choice.get("odds"))
            if side is None and line is not None and str(choice.get("rawName")).strip() == f"{line:g}+":
                side, line = "over", line - 0.5
            if (side and line is not None and line % 1 == 0.5 and odds is not None and 1.01 <= odds <= 100
                    and choice.get("isActive") is True and choice.get("suspended") is not True):
                found[slot, side, line] = odds
    return found


def quotes(documents):
    """The last stored price of every match read before its start, per bookmaker."""
    last = {}
    for document in documents:
        if document.get("book") not in BOOKS or document.get("feed") != "events":
            continue
        for page in document["pages"]:
            read = _clock(page.get("received_at"))
            for row in page["rows"]:
                start, names = _clock(row.get("startTime")), [str(row.get(side) or "") for side in ("home", "away")]
                if not read or not start or read >= start or row.get("live") is True or any("/" in name for name in names):
                    continue
                key = document["book"], str(row.get("eventId"))
                if key not in last or last[key]["read"] < read:
                    last[key] = {"book": key[0], "players": names, "scheduled_at": start.isoformat(), "read": read,
                                 "lines": lines_of(row)}
    return [row for row in last.values() if row["lines"]]


def silent_rows(snapshots):
    """The first stored model row of every match and player."""
    found = {}
    for snapshot in sorted(snapshots, key=lambda item: str(item.get("generated_at"))):
        for rows in ((snapshot.get("offer_shadow") or {}).get("variants") or {}).values():
            for row in rows if isinstance(rows, list) else []:
                if row.get("section") == "double_faults" and _number(row.get("projection")) is not None:
                    found.setdefault((row["match_id"], str(row["selected_player_id"])), row)
    return list(found.values())


def best_pick(mean, slot, lines):
    """The rule of the live double-fault pick (60 %, no negative value) with its odds minimum."""
    from tbt.services.projection_odds import _player_ou_probability
    options = []
    for (own, side, line), odds in lines.items():
        over = _player_ou_probability(mean, "double_faults", line)
        chance = over if side == "over" else 1 - over
        if own == slot and odds >= MIN_ODDS and chance >= MIN_PROBABILITY and chance * odds >= 1:
            options.append((chance * odds, chance, side, line, odds))
    return max(options) if options else None


def report(rows, prices, finished):
    """`finished` = {match_id: {names: (p1, p2), faults: (p1, p2)}}; a match without a count is left out."""
    total = defaultdict(lambda: {"priced": 0, "picks": 0, "won": 0, "profit": 0.0, "expected": 0.0})
    for row in rows:
        match = finished.get(row["match_id"])
        if match is None:
            continue
        ids = [str(row["player1_id"]), str(row["player2_id"])]
        card = {"scheduled_at": row["scheduled_at"], **{
            f"player{i + 1}": {"id": ids[i], "name": match["names"][i]} for i in (0, 1)}}
        slot = ids.index(str(row["selected_player_id"]))
        for book in BOOKS:
            hits = [(event, order) for event in prices if event["book"] == book
                    and (order := _event_identity(event, card)) is not None]
            if len(hits) != 1:
                continue
            event, order = hits[0]
            sums = total[book]
            sums["priced"] += 1
            pick = best_pick(row["projection"], next(own for own, model in order.items() if model == slot), event["lines"])
            if pick is None:
                continue
            _, chance, side, line, odds = pick
            won = (match["faults"][slot] > line) == (side == "over")
            sums["picks"] += 1
            sums["won"] += won
            sums["expected"] = round(sums["expected"] + chance, 3)
            sums["profit"] = round(sums["profit"] + (odds - 1 if won else -1), 3)
    return {"silent_rows": len(rows), "finished": sum(row["match_id"] in finished for row in rows),
            "matches_with_prices": {book: sum(event["book"] == book for event in prices) for book in BOOKS},
            "books": dict(total)}


def load_history(path):
    import pandas as pd
    table = pd.read_parquet(path, columns=["match_id", "status", "player1_id", "player1_name", "player2_name", "stats_json"])
    found = {}
    for item in table[(table.status == "finished") & table.stats_json.notna()].itertuples():
        stats = json.loads(item.stats_json)
        faults = tuple(_number(stats.get(f"p{i}_double_faults")) for i in (1, 2))
        if None not in faults:
            found[item.match_id] = {"names": (item.player1_name, item.player2_name), "faults": faults,
                                    "player1_id": str(item.player1_id)}
    return found


def read_gz(folder, pattern):
    return [json.loads(gzip.decompress(path.read_bytes())) for path in sorted(Path(folder).glob(pattern))]


def main():
    args = argparse.ArgumentParser()
    for name in ("--candidates", "--prices", "--history"):
        args.add_argument(name, required=True)
    args = args.parse_args()
    months = read_gz(args.candidates, "selection_candidates_*.json.gz")
    rows = silent_rows([snapshot for month in months for snapshot in month["snapshots"]])
    finished = load_history(args.history)
    # The same player order in both sources, otherwise the counts would belong to the opponent.
    rows = [row for row in rows if row["match_id"] not in finished
            or finished[row["match_id"]]["player1_id"] == str(row["player1_id"])]
    print(json.dumps(report(rows, quotes(read_gz(args.prices, "*.json.gz")), finished), indent=1))


if __name__ == "__main__":
    main()
