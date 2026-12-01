from functools import lru_cache
import json
import math

from tbt.services.countries import normalize_country_code


def build_index(profiles, feed):
    players = {}
    prices = {}

    def add_player(pid, player):
        if not pid:
            return
        meta = players.setdefault(pid, {})
        code = normalize_country_code(player.get("country_code") or player.get("country_code3"))
        if code:
            meta["country_code"] = code
        rank = player.get("rank")
        if type(rank) is int and rank > 0:
            meta["rank"] = rank

    for pid, profile in profiles.items():
        add_player(pid, profile)
    for row in feed.get("upcoming") or []:
        sides = [row.get("player1") or {}, row.get("player2") or {}]
        ids = [str(player.get("id") or "") for player in sides]
        for pid, player in zip(ids, sides):
            add_player(pid, player)
        event_id = str(row.get("event_id") or "")
        if not event_id or not all(ids) or ids[0] == ids[1]:
            continue
        market = row.get("match_winner_market") or {}
        quotes = {}
        for side, pid in enumerate(ids, 1):
            price = market.get(f"player{side}_odds")
            quotes[pid] = price if type(price) in (float, int) and math.isfinite(price) and price > 1 else None
        if any(quotes.values()):
            prices[event_id] = quotes
    return {"players": players, "prices": prices}


@lru_cache(maxsize=1)
def load_index(path):
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def enrich_draws(payload, index):
    players = index.get("players", {})
    prices = index.get("prices", {})
    for tournament in payload["tournaments"]:
        for draw in tournament["draws"]:
            for stage in draw["rounds"]:
                for match in stage["matches"]:
                    sides = match["players"]
                    quotes = prices.get(str(match.get("event_id")), {})
                    pair = {str(player.get("id")) for player in sides}
                    for player in sides:
                        pid = str(player.get("id"))
                        player.update(players.get(pid, {}))
                        if not match.get("winner_id") and quotes.keys() == pair and quotes.get(pid):
                            player["match_winner_odds"] = quotes[pid]
