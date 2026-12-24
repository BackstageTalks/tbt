"""Display-only fixture context resolved from the caller's authorized feed."""
from datetime import datetime
import math

from tbt.data.court_speed import court_speed_venue_key


def _time(value):
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return stamp if stamp.tzinfo else None
    except ValueError:
        return None


def _number(value, low, high):
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return value if math.isfinite(value) and low <= value <= high else None


def fixture_hall(feed, event_id, players):
    """{"indoor": True} when every row of this exact clay fixture that states the setting says indoor."""
    said = set()
    for section in ("daily_picks", "prime_picks", "top_daily_picks", "value_picks", "upcoming", "board_upcoming"):
        for row in (feed or {}).get(section) or []:
            fixture = row.get("fixture") or row
            sides = {str((fixture.get(side) or row.get(side) or {}).get("id") or "") for side in ("player1", "player2")}
            if (str(row.get("event_id") or fixture.get("event_id") or row.get("id") or "") == event_id
                    and sides == set(players) and type(fixture.get("indoor")) is bool
                    and (fixture.get("surface") or row.get("surface")) == "clay"):
                said.add(fixture["indoor"])
    return {"indoor": True} if said == {True} else {}


def match_card_context(result, *, feed=None, event_id="", now, point_analysis=False):
    context = {"setting": "indoor" if result.get("surface") == "indoor_hard" else None,
               "court_speed": None, "blinq_probability": None, "odds": None, "selection_id": None}
    if not event_id or not isinstance(feed, dict):
        return context
    if event_id in (feed.get("match_statuses") or {}):
        return context
    section_names = ("daily_picks", "prime_picks", "top_daily_picks", "value_picks")
    pair = {str((result.get(side) or {}).get("player_id") or "") for side in ("player1", "player2")}
    if len(pair) != 2 or "" in pair:
        return context
    witnesses, quotes = set(), set()
    for section in (*section_names, "upcoming", "board_upcoming"):
        for row in feed.get(section) or []:
            fixture = row.get("fixture") or row
            if str(row.get("event_id") or fixture.get("event_id") or row.get("id") or "") != event_id:
                continue
            sides = {str((fixture.get(side) or row.get(side) or {}).get("id") or "") for side in ("player1", "player2")}
            start = _time(fixture.get("scheduled_at") or row.get("scheduled_at"))
            tour = str(fixture.get("tour") or row.get("tour") or "").lower()
            surface = str(fixture.get("surface") or row.get("surface") or "").lower().replace(" ", "_")
            state = fixture.get("status") or row.get("status")
            if isinstance(state, dict):
                state = state.get("type")
            if str(state or "").lower() in {"live", "inprogress", "finished", "completed", "cancelled"}:
                continue
            if sides != pair or not start or start <= now or tour != result["tour"] or surface != result["surface"]:
                continue
            venue_key = court_speed_venue_key(tour, fixture.get("tournament") or row.get("tournament"), surface)
            indoor = fixture.get("indoor")
            witnesses.add((start, venue_key, indoor if type(indoor) is bool else None))
            if section not in section_names or row.get("market", "match_winner") != "match_winner":
                continue
            issued = _time(row.get("issued_at"))
            selection = str(row.get("selection_id") or (row.get("betting") or {}).get("selection_id") or row.get("winner_id") or "")
            if row.get("publication_status") != "published" or not issued or issued > now or selection not in pair:
                continue
            betting = row.get("betting") or {}
            probability = _number(row.get("blinq_probability", betting.get("blinq_probability")), 0, 1)
            model = _number(betting.get("model_probability", row.get("raw_model_probability", row.get("model_probability"))), 0, 1)
            odds = _number(row.get("odds", betting.get("odds")), 1, math.inf)
            sides = [(row.get(side) or fixture.get(side) or {}) for side in ("player1", "player2")]
            side_probs = tuple(sorted((str(side.get("id")), _number(side.get("probability"), 0, 1))
                                      for side in sides))
            quotes.add((selection, probability, odds if odds and odds > 1 else None, model, side_probs))
    if not witnesses or len({row[0] for row in witnesses}) > 1:
        return context
    if point_analysis:
        from .point_model_shadow import snapshot_cards
        start = next(iter(witnesses))[0]
        try:
            snapshot = snapshot_cards()
        except (OSError, ValueError):
            snapshot = {}
        cards = [card for card in snapshot.values()
                 if card.get("schema") == 3 and str(card.get("event_id")) == event_id
                 and card.get("competition") in {"ATP", "WTA", "Challenger"}
                 and set(card.get("players") or []) == pair and _time(card.get("scheduled_at")) == start]
        if len(cards) == 1:
            keys = ("players", "favorite", "set_score", "scenarios", "exact_score", "serve_return",
                    "predicted_stats", "other_projections", "form_vs_elo", "head_to_head", "opponent_style", "court_speed")
            context["analysis_v2"] = {k: cards[0].get(k) for k in keys}
            if cards[0].get("weather"):
                context["analysis_v2"]["weather"] = cards[0]["weather"]
    if len(quotes) == 1:
        context["selection_id"], context["blinq_probability"], context["odds"], model, side_probs = quotes.pop()
        if model is not None:
            context["model_probability"] = model
            if all(p is not None for _, p in side_probs) and dict(side_probs).get(context["selection_id"]) == model:
                context["player_probabilities"] = dict(side_probs)
    known_settings = {row[2] for row in witnesses if row[2] is not None}
    if result["surface"] != "indoor_hard" and len(known_settings) == 1:
        context["setting"] = "indoor" if known_settings.pop() else "outdoor"
    keys = {row[1] for row in witnesses if row[1]}
    speed = result.get("_court_speed_display") or {}
    cutoff = _time(speed.get("as_of"))
    start = next(iter(witnesses))[0]
    if len(keys) == 1 and cutoff and cutoff <= now < start:
        prior = (speed.get("venues") or {}).get(keys.pop())
        if prior:
            context["court_speed"] = {**prior, "as_of": speed["as_of"]}
    return context

def apply_issued_probabilities(result, context):
    """Use the issued model line only on the authorized fixture response."""
    selected = context.get("selection_id")
    probability = context.get("model_probability")
    if probability is None:
        return result
    out = dict(result)
    for side in ("player1", "player2"):
        player = result[side]
        value = probability if str(player["player_id"]) == selected else round(1 - probability, 15)
        value = context.get("player_probabilities", {}).get(str(player["player_id"]), value)
        out[side] = {**player, "probability": value, "fair_odds": round(1 / value, 3) if value else None}
    winner = max((out["player1"], out["player2"]), key=lambda player: player["probability"])
    out["winner"] = {key: winner.get(key) for key in ("player_id", "name")}
    out["confidence"] = {**result.get("confidence", {}), "model_probability": winner["probability"]}
    return out
