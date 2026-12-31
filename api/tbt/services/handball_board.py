"""Handball page (#handball): display cache and access rules, isolated from tennis and TT.

The page is off for members until Admin sets dashboard.handball_hub.enabled.
HBT publishes only the cards that passed its own checks; a missing card stays off the web.
"""
from datetime import date, datetime, timezone
from math import isfinite
import json
import re

from .tt_board import BOOKS, ISSUER, KEEP_DAYS, KPI_DAYS, MAX_DAILY, PLANS, betting_day, page_open, trusted_source

AUDIENCE = "blinq-hbt-board-v1"
PICKS = ("winner", "daily", "goals")     # surest winners, priced TOP, total goals
CARDS = (*PICKS, "results")
KPI_METRICS = ("today_picks", "success", "settled", "avg_odds", "roi", "units")  # "settled": no longer offered, still in saved settings
LEAGUE = re.compile(r"[a-z0-9-]{2,40}")
BLOB = "hbt/board-v1.json"


def _hub(ui):
    return ((ui or {}).get("dashboard") or {}).get("handball_hub") or {}


def validate_cards(hub):
    """Admin settings of the handball page: dashboard.handball_hub."""
    from .entitlements import RESULT_HISTORY_WINDOW_OPTIONS
    fields = {"enabled", "tabs", "kpi_cards", "kpi_captions", "fourth_card", "access", "history", "verified_yield"}
    if (not isinstance(hub, dict) or not set(hub) <= fields or type(hub.get("enabled", False)) is not bool
            or not isinstance(hub.get("tabs", {}), dict) or not set(hub.get("tabs", {})) <= set(CARDS)):
        raise ValueError("Invalid handball page configuration")
    access, history = hub.get("access", {}), hub.get("history", {})
    if (not isinstance(access, dict) or not set(access) <= set(PLANS)
            or any(type(v) is not bool for v in access.values())):
        raise ValueError("Invalid handball page access")
    if (not isinstance(history, dict) or not set(history) <= set(PLANS)
            or any(not isinstance(v, str) or v not in RESULT_HISTORY_WINDOW_OPTIONS for v in history.values())):
        raise ValueError("Invalid handball results history")
    cards, captions = hub.get("kpi_cards"), hub.get("kpi_captions")
    if cards is not None and not (isinstance(cards, list) and len(cards) == 4 and all(
            isinstance(c, dict) and set(c) == {"metric", "period"} and c["metric"] in KPI_METRICS
            and c["period"] in (("today",) if c["metric"] == "today_picks" else ("auto", *KPI_DAYS)) for c in cards)):
        raise ValueError("Invalid handball KPI cards")
    if (captions is not None and not (isinstance(captions, list) and len(captions) == 4
                                      and all(type(c) is bool for c in captions))
            or type(hub.get("fourth_card", False)) is not bool or type(hub.get("verified_yield",False)) is not bool):
        raise ValueError("Invalid handball KPI display")
    for card, row in hub.get("tabs", {}).items():
        if (not isinstance(row, dict) or not set(row) <= {"enabled", "label", "plans"}
                or type(row.get("enabled", True)) is not bool
                or not isinstance(row.get("label", ""), str) or len(row.get("label", "")) > 24
                or not isinstance(row.get("plans", {}), dict) or not set(row.get("plans", {})) <= set(PLANS)):
            raise ValueError(f"Invalid handball card: {card}")
        for rule in row.get("plans", {}).values():
            if not (rule in ("all", "locked", "hidden") if isinstance(rule, str)
                    else card in PICKS and type(rule) is int and 0 <= rule <= MAX_DAILY):
                raise ValueError(f"Invalid handball card access: {card}")


def card_rule(ui, card, plan):
    """'all', 'locked', 'hidden' or a number of rows. The whole page is hidden until Admin turns it on."""
    hub = _hub(ui)
    row = (hub.get("tabs") or {}).get(card) or {}
    if row.get("enabled", True) is False:
        return "hidden"
    if plan == "admin":
        return "all"
    if hub.get("enabled") is not True:
        return "hidden"
    rule = (row.get("plans") or {}).get(plan)
    rule = "all" if rule is None else rule
    if not page_open(hub, plan):
        return "hidden" if rule == "hidden" else "locked"
    return rule


def history_hours(ui, plan, tennis):
    """Results history of the page. A level without its own setting follows tennis."""
    from .entitlements import RESULT_HISTORY_WINDOW_OPTIONS
    own = (_hub(ui).get("history") or {}).get(plan if plan in PLANS else PLANS[0])
    if plan == "admin" or own not in RESULT_HISTORY_WINDOW_OPTIONS:
        return tennis
    return RESULT_HISTORY_WINDOW_OPTIONS[own]


def offer_view(board, rules, now):
    """Today's cards cut to the member's rules; only the number of locked rows is revealed."""
    day, cards, matches = str(betting_day(now)), {}, set()
    for card, days in ((board or {}).get("cards") or {}).items():
        rule = rules[card]
        if rule == "hidden":
            continue
        rows = days.get(day, [])
        shown = rows if rule == "all" else rows[:rule] if type(rule) is int else []
        cards[card] = {"items": shown, "locked": len(rows) - len(shown)}
        matches |= {(r["start"], *r["players"]) for r in rows}
    return {"day": day, "generated": (board or {}).get("generated"), "cards": cards, "total": len(matches)}


def results_view(board, rules, now, hours):
    """Open picks travel only to a level that sees the whole card."""
    today, keep = betting_day(now), KEEP_DAYS if hours is None else max(1, -(-hours // 24))
    cards = {}
    for card, days in ((board or {}).get("cards") or {}).items():
        rule = rules[card]
        if rule == "hidden":
            continue
        rows = [r for day, items in days.items() if 0 <= (today - date.fromisoformat(day)).days < keep
                for r in items if rule == "all" or r["score"] is not None or r.get("excluded")]
        cards[card] = sorted(rows, key=lambda r: r["start"], reverse=True)
    return {"day": str(today), "hours": hours, "generated": (board or {}).get("generated"), "cards": cards}


# Exact pairs of repository ID and name. hbt stays until the switch to the public HBT2 is proved.
SOURCES = {("1505307224", "BackstageTalks/hbt"), ("1513028887", "BackstageTalks/HBT2")}


def publisher(token):
    import jwt
    key = jwt.PyJWKClient(ISSUER + "/.well-known/jwks", timeout=5).get_signing_key_from_jwt(token)
    claims = jwt.decode(token, key.key, algorithms=["RS256"], audience=AUDIENCE, issuer=ISSUER,
                        options={"require": ["exp", "iat", "sub"]})
    return trusted_source(claims, SOURCES)


def _number(value, low):
    return type(value) in (int, float) and isfinite(value) and value > low


def _goals(value):
    return type(value) is int and 0 <= value <= 100


def _validate_row(r, card, day, rank, stamp):
    need = {"start", "league", "players", "side", "probability", "price", "rank", "observed", "score"}
    if not isinstance(r, dict) or set(r) - {"added", "excluded", "book"} != need | ({"line"} if card == "goals" else set()):
        raise ValueError("fields")
    if "book" in r and (r["book"] not in BOOKS or r["price"] is None):
        raise ValueError("book")
    start, seen = datetime.fromisoformat(r["start"]), datetime.fromisoformat(r["observed"])
    if (start.tzinfo is None or seen.tzinfo is None or str(betting_day(start)) != day
            or not seen < start or seen > stamp or r["rank"] != rank
            or type(r["side"]) is not int or r["side"] not in (0, 1)
            or type(r.get("added", False)) is not bool or type(r.get("excluded", False)) is not bool
            or not isinstance(r["league"], str) or not LEAGUE.fullmatch(r["league"])
            or not isinstance(r["players"], list) or len(r["players"]) != 2
            or any(not isinstance(p, str) or not 0 < len(p) <= 100 for p in r["players"])
            or not _number(r["probability"], 0) or r["probability"] > 1
            # Winner odds are information only; the other cards are priced picks.
            or not (_number(r["price"], 1) or card == "winner" and r["price"] is None)
            or r["score"] is not None and not (isinstance(r["score"], list) and len(r["score"]) == 2
                                               and all(map(_goals, r["score"])))
            or card == "goals" and (not _number(r["line"], 0) or r["line"] % 1 != .5)):
        raise ValueError("row")


def validate(board, now):
    if not isinstance(board, dict) or set(board) != {"day", "generated", "cards"}:
        raise ValueError("board")
    today, stamp = betting_day(now), datetime.fromisoformat(board["generated"])
    if board["day"] != str(today) or stamp.tzinfo is None or stamp > now:
        raise ValueError("day")
    if not isinstance(board["cards"], dict) or not set(board["cards"]) <= set(PICKS):
        raise ValueError("cards")
    for card, days in board["cards"].items():
        if not isinstance(days, dict) or len(days) > KEEP_DAYS:
            raise ValueError("days")
        for day, rows in days.items():
            if (not 0 <= (today - date.fromisoformat(day)).days < KEEP_DAYS
                    or not isinstance(rows, list) or len(rows) > MAX_DAILY):
                raise ValueError("window")
            for n, row in enumerate(rows, 1):
                _validate_row(row, card, day, n, stamp)
    return board


def added_board(board, now):
    """Today's rows of every card for the notices. A match in more cards stays in each of them,
    so the added flag and the access of each card count; the claim keeps it to one notice."""
    day = str(betting_day(now))
    return {"day": day, "items": [{**r, "card": card} for card, days in (board.get("cards") or {}).items()
                                  for r in days.get(day, [])]}


def sees(ui, plan, row):
    """The same cut as offer_view: the first rows of the card up to the level's rule."""
    rule = card_rule(ui, row["card"], plan)
    return rule == "all" or type(rule) is int and row["rank"] <= rule


def snapshot(incoming=None):
    from .media_storage import _blob_service, _container_name
    from azure.core import MatchConditions
    from azure.core.exceptions import ResourceNotFoundError
    blob = _blob_service().get_blob_client(_container_name(), BLOB)
    if incoming is not None:
        validate(incoming, datetime.now(timezone.utc))
    try:
        stream = blob.download_blob()
        old = json.loads(stream.readall())
    except ResourceNotFoundError:
        old = None
    if incoming is None:
        return old
    if old is None:
        blob.upload_blob(json.dumps(incoming).encode(), overwrite=False)
    elif datetime.fromisoformat(old["generated"]) < datetime.fromisoformat(incoming["generated"]):
        blob.upload_blob(json.dumps(incoming).encode(), overwrite=True, etag=stream.properties.etag,
                         match_condition=MatchConditions.IfNotModified)
    return json.loads(blob.download_blob().readall())
