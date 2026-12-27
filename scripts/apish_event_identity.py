"""API.SH ATP event evidence for the frozen history batch.

The caller independently verifies the two players, winner, and every set.
Event labels are directional ASH -> CDB pairs observed in that batch.
"""
from datetime import datetime
import json

from tbt.data.sackmann_stats import source_score


_EVENTS = {
    ("Almaty", "Almaty, Kazakhstan"),
    ("Australian Open", "Australian Open, Men"),
    ("Barcelona", "Barcelona, Spain"),
    ("Basel", "Basel, Switzerland"),
    ("Bastad", "Bastad, Sweden"),
    ("Beijing", "Beijing, China"),
    ("Brisbane", "Brisbane, Australia"),
    ("Brussels", "Brussels, Belgium"),
    ("Canada Masters", "Montreal"),
    ("Canada Masters", "Toronto"),
    ("Chengdu", "Chengdu, China"),
    ("Cincinnati Masters", "Cincinnati"),
    ("Cincinnati Masters", "Cincinnati, USA"),
    ("Doha", "Doha, Qatar"),
    ("Dubai", "Dubai, UAE"),
    ("Estoril", "Estoril, Portugal"),
    ("Gijon", "Gijon, Spain"),
    ("Gstaad", "Gstaad, Switzerland"),
    ("Halle", "Halle, Germany"),
    ("Hamburg", "Hamburg, Germany"),
    ("Hangzhou", "Hangzhou, China"),
    ("Hong Kong", "Hong Kong, Hong Kong"),
    ("Indian Wells Masters", "Indian Wells, USA"),
    ("Kitzbuhel", "Kitzbuhel, Austria"),
    ("Lyon", "Lyon, France"),
    ("Madrid Masters", "ATP Madrid Masters"),
    ("Madrid Masters", "Madrid, Spain"),
    ("Mallorca", "Mallorca, Spain"),
    ("Miami Masters", "Miami, USA"),
    ("Monte Carlo Masters", "Monte Carlo"),
    ("Monte Carlo Masters", "Monte Carlo, Monaco"),
    ("Montpellier", "Montpellier, France"),
    ("Munich", "Munich, Germany"),
    ("Newport", "Newport, USA"),
    ("Paris Masters", "Paris"),
    ("Paris Masters", "Paris, France"),
    ("Rio De Janeiro", "Rio de Janeiro"),
    ("Rio de Janeiro", "Rio de Janeiro, Brazil"),
    ("Roland Garros", "Roland Garros, Men"),
    ("Rome Masters", "ATP Rome Masters"),
    ("Rome Masters", "ATP Rome Masters, Italy"),
    ("Rome Masters", "Rome, Italy"),
    ("Rotterdam", "Rotterdam, Netherlands"),
    ("Shanghai Masters", "Shanghai, China"),
    ("Sydney", "ATP Sydney"),
    ("Tokyo", "Tokyo, Japan"),
    ("US Open", "US Open, Men"),
    ("US Open", "Us Open"),
    ("Vienna", "Vienna, Austria"),
    ("Washington", "Washington, USA"),
    ("Wimbledon", "Wimbledon, Men"),
    ("Winston-Salem", "Winston Salem"),
    ("Winston-Salem", "Winston Salem, USA"),
    ("s Hertogenbosch", "'s-Hertogenbosch"),
    ("s Hertogenbosch", "S-Hertogenbosch, Netherlands"),
}
_ROUNDS = {
    "f", "sf", "qf", "rr", "r16", "r32", "r64", "r128", "q1", "q2", "q3",
}
_ROUND_LABELS = {"round of 32": "r32", "round of 64": "r64", "round of 128": "r128"}
_SURFACES = {"Hard": "hard", "IHard": "hard", "Clay": "clay", "Grass": "grass", "Carpet": "carpet"}


def exact_event(m: dict, row: dict) -> bool:
    """Check ASH winner-first score evidence against canonical player order."""
    day = row.get("scheduled_at")
    if (row.get("tour") != "atp" or row.get("status") not in {"finished", "completed"}
            or not isinstance(day, datetime) or m.get("date") != day.date().isoformat()):
        return False

    event, label = m.get("tournament"), row.get("tournament")
    if (not isinstance(event, str) or not isinstance(label, str)
            or event.strip().lower() in {"", "unknown", "n/a", "na", "-"}
            or (event != label and (event, label) not in _EVENTS)):
        return False
    rd = str(m.get("round")).lower()
    target = str(row.get("round_name")).lower()
    if rd not in _ROUNDS or rd != _ROUND_LABELS.get(target, target):
        return False
    surface = _SURFACES.get(str(m.get("surface")))
    canonical = row.get("surface")
    if not surface or surface != ("hard" if canonical == "indoor_hard" else canonical):
        return False

    best = m.get("best_of")
    if type(best) is not int or best not in (3, 5) or row.get("best_of") not in (None, best):
        return False
    games = source_score(m)
    players = (row.get("player1_id"), row.get("player2_id"))
    if not games or not all(players) or players[0] == players[1] or row.get("winner_id") not in players:
        return False
    try:
        stats = json.loads(row["stats_json"])
    except (KeyError, TypeError, ValueError):
        return False
    if not isinstance(stats, dict):
        return False

    winner = players.index(row["winner_id"]) + 1
    for i, (token, (a, b)) in enumerate(zip(m["score"].split(), games), 1):
        if "(" not in token:
            continue
        loser = 3 - winner if a > b else winner
        points = int(token.split("(")[1][:-1])
        stored = stats.get(f"p{loser}_set{i}_tiebreak_points")
        if stored is not None and (type(stored) not in (int, float) or stored != points):
            return False
    return True
