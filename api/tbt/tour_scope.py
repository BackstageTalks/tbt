"""Forward-only paid-provider scope: ATP 250+ / WTA 250+ singles and doubles.

Source category IDs are TennisApi-native. Unknown or contradictory grades
fail closed for *new* collection; canonical historical records are never deleted.
"""
from __future__ import annotations

import re

_MAIN_CATEGORY = {"atp": 3, "wta": 6}
_SLAM_CATEGORY = -100
_BELOW_250_CATEGORY = {72, 213, 785, 871}  # Challenger, ITF W/M, WTA 125
_BELOW_250 = re.compile(
    r"\b(?:itf|futures?|challengers?|utr|juniors?|wheelchair|"
    r"exhibitions?|next[\s_-]*gen)\b|\b(?:atp|wta)[\s_-]*(?:15|25|35|50|60|75|80|100|110|125|150|175)\b",
    re.I,
)
_EXPLICIT_250_PLUS = re.compile(
    r"\b(?:atp|wta)[\s_-]*(?:250|500|1000|finals)\b|"
    r"\bmasters[\s_-]*1000\b|\bgrand[\s_-]*slams?\b|"
    r"\bwta[\s_-]*(?:international|premier(?:[\s_-]*(?:mandatory|5))?)\b",
    re.I,
)
_SLAMS = re.compile(
    r"\b(?:australian open|roland garros|french open|wimbledon|us open)\b",
    re.I,
)


def is_250_plus(tour: str, *, category_id=None, labels=()) -> bool:
    """Require a native main-tour ID or explicit event-grade evidence.

    Reject explicit lower-grade signals before any positive category evidence
    to handle mislabelled ATP/WTA cards and mixed provider payloads.
    """
    tour = str(tour or "").strip().casefold()
    if tour not in _MAIN_CATEGORY:
        return False
    try:
        category = int(category_id) if category_id not in (None, "") else None
    except (TypeError, ValueError):
        category = None
    text = " ".join(str(label or "") for label in labels).casefold()
    if category in _BELOW_250_CATEGORY or _BELOW_250.search(text):
        return False
    if category in set(_MAIN_CATEGORY.values()) and category != _MAIN_CATEGORY[tour]:
        return False
    if category == _MAIN_CATEGORY[tour] or category == _SLAM_CATEGORY:
        return True
    if _EXPLICIT_250_PLUS.search(text) or _SLAMS.search(text):
        return True
    return False


def match_is_250_plus(match) -> bool:
    """Eligibility for *new API requests*, using preserved native provenance."""
    raw = match.provider_payload if isinstance(match.provider_payload, dict) else {}
    tournament = raw.get("tournament") if isinstance(raw.get("tournament"), dict) else {}
    category = tournament.get("category") if isinstance(tournament.get("category"), dict) else {}
    rank = tournament.get("rank") if isinstance(tournament.get("rank"), dict) else {}
    source_id = raw.get("_tbt_source_category_id")
    if source_id in (None, ""):
        source_id = category.get("id")
    labels = (
        match.tournament, match.tournament_level,
        raw.get("_tbt_source_category_name"),
        category.get("name"), category.get("slug"),
        rank.get("name"), rank.get("slug"),
        raw.get("tournamentLevel"), raw.get("rankName"),
    )
    return is_250_plus(match.tour, category_id=source_id, labels=labels)


# Keep the original 250+ predicate for doubles and existing cohort policies.
# Explicit ITF singles intake is separate from those policies and from staged
# crosswalk/import. Native category IDs alone do not prove player identity.
_UNSAFE_WINNER_LEVEL = re.compile(
    r"\b(?:itf|futures?|utr|juniors?|wheelchair|exhibitions?|next[\s_-]*gen)\b", re.I
)
_CHALLENGER_LABEL = re.compile(r"\bchallengers?\b", re.I)
_WTA125_LABEL = re.compile(r"\bwta[\s_-]*125\b", re.I)


def team_cup_tour(*labels) -> str | None:
    text = re.sub(r"[\s_-]+", " ", " ".join(str(x or "") for x in labels).casefold())
    if re.search(r"\b(?:billie jean king cup|bjk cup|fed cup)\b", text):
        return "wta"
    if re.search(r"\bdavis cup\b", text):
        return "atp"
    return None


def is_united_cup(*labels) -> bool:
    """The mixed ATP/WTA team event has its own provider category, so its name does not say the tour."""
    return bool(re.search(r"\bunited[\s_-]+cup\b", " ".join(str(x or "") for x in labels), re.I))


def is_match_winner_offer_scope(tour: str, *, category_id=None, labels=()) -> bool:
    """Allow ATP/WTA 250+, ATP Challenger 50+, WTA 125, native ITF and team-cup singles.

    Unknown grades do not bypass native category/tour identity. Davis Cup and
    Billie Jean King Cup are accepted by explicit names, not generic teams.
    """
    if is_250_plus(tour, category_id=category_id, labels=labels):
        return True
    tour = str(tour or "").strip().casefold()
    if tour not in _MAIN_CATEGORY:
        return False
    try:
        category = int(category_id) if category_id not in (None, "") else None
    except (TypeError, ValueError):
        category = None
    label = " ".join(str(item or "") for item in labels).casefold()
    if category in {785, 213}:
        return is_native_itf_singles_scope(tour, category_id=category, labels=labels)
    if _UNSAFE_WINNER_LEVEL.search(label):
        return False
    if tour == "atp" and category in (None, 3, 72) and _CHALLENGER_LABEL.search(label):
        return True
    if tour == "wta" and category in (None, 6, 871) and _WTA125_LABEL.search(label):
        return True
    if category in {72, 871, 213, 785}:
        return False
    return team_cup_tour(label) == tour or is_united_cup(label)


_ITF_CATEGORY = {"atp": 785, "wta": 213}
_ITF_UNSAFE = re.compile(
    r"\b(?:utr|juniors?|wheelchair|exhibitions?|doubles?|mixed|next[\s_-]*gen|"
    r"challengers?|davis cup|billie jean king cup|fed cup|teams?)\b|"
    r"\b(?:atp|wta)[\s_-]*(?:125|250|500|1000|finals)\b|"
    r"\b(?:u|under)[\s_-]*(?:12|14|16|18)\b",
    re.I,
)
_ITF_LABEL = re.compile(r"\b(?:itf|futures?)\b|\b[mw][\s_-]?(?:15|25|35|50|60|75|80|100)\b", re.I)


def is_native_itf_singles_scope(tour, *, category_id=None, labels=()):
    """Only native 785/213 adult singles; contradictory explicit labels veto."""
    tour = str(tour or "").strip().casefold()
    if type(category_id) not in (str, int):
        return False
    if str(category_id).strip() != str(_ITF_CATEGORY.get(tour, -1)) or tour not in _ITF_CATEGORY:
        return False
    text = " ".join(str(x or "") for x in labels).casefold()
    if _ITF_UNSAFE.search(text):
        return False
    wrong = (r"\b(?:women|woman|female|wta|w[\s_-]?(?:15|25|35|50|60|75|80|100))\b"
             if tour == "atp" else
             r"\b(?:men|man|male|atp|m[\s_-]?(?:15|25|35|50|60|75|80|100))\b")
    return not re.search(wrong, text)


_DOUBLES_UNSAFE = re.compile(
    r"\b(?:mixed|legends?|wheelchairs?|juniors?|utr|exhibitions?)\b", re.I
)


def doubles_scope(tour, *, category_id=None, labels=()) -> str | None:
    """"offer" (250+, Challenger, WTA 125), "shadow" (native ITF: stored and measured, never shown) or None."""
    text = " ".join(str(item or "") for item in labels)
    if _DOUBLES_UNSAFE.search(text):
        return None
    if is_250_plus(tour, category_id=category_id, labels=labels):
        return "offer"
    # The ITF rule is written for singles; only the word "doubles" itself may differ here.
    bare = re.sub(r"\bdoubles?\b", " ", text, flags=re.I)
    if is_native_itf_singles_scope(tour, category_id=category_id, labels=(bare,)):
        return "shadow"
    if team_cup_tour(text) is None and not is_united_cup(text) and is_match_winner_offer_scope(tour, category_id=category_id, labels=(bare,)):
        return "offer"
    return None


def doubles_match_scope(match) -> str | None:
    """Scope stamped by the provider client. A row without the stamp stays out of the offer."""
    payload = match.provider_payload if isinstance(match.provider_payload, dict) else {}
    return payload.get("_tbt_doubles_scope")


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _native_id(value):
    text = str(value).strip() if type(value) in (str, int) else ""
    return text if re.fullmatch(r"[1-9][0-9]*", text) else ""


def _full_name(value):
    name = " ".join(str(value or "").casefold().split())
    return name if len(name.split()) >= 2 and "/" not in name else ""


def native_itf_event_identity(raw, tour, category_id, *, labels=()):
    """Exact native event plus two named, distinct individual IDs.

    Prefer native home/away records; never derive a provider ID from a canonical
    hist-js ID or infer a crosswalk. Conflicting aliases fail closed.
    """
    raw = _mapping(raw)
    tournament = _mapping(raw.get("tournament"))
    nested = _mapping(tournament.get("category"))
    nested_id = nested.get("id")
    if nested_id not in (None, "") and str(nested_id) != str(category_id):
        return None
    if not is_native_itf_singles_scope(tour, category_id=category_id,
            labels=(*labels, raw.get("gender"), tournament.get("name"),
                    nested.get("name"), nested.get("slug"))):
        return None
    if str(raw.get("matchType") or raw.get("eventType") or "").casefold() in {
            "team", "tie", "doubles", "double", "mixed doubles"}:
        return None
    event_ids = [_native_id(raw[k]) for k in ("id", "eventId", "event_id", "_tbt_provider_event_id", "provider_event_id")
                 if raw.get(k) not in (None, "")]
    if not event_ids or not event_ids[0] or len(set(event_ids)) != 1:
        return None
    players = []
    for side, n in (("homeTeam", 1), ("awayTeam", 2)):
        native = _mapping(raw.get(side))
        player = _native_id(native.get("id"))
        name = _full_name(native.get("name"))
        if (not player or not name or native.get("national") is True
                or str(native.get("type") or "").casefold() in {"team", "country", "national", "2"}
                or any(isinstance(native.get(k), list) and len(native[k]) > 1
                       for k in ("players", "members", "subTeams"))):
            return None
        for key in (f"player{n}", f"participant{n}", f"player_{n}"):
            alias = _mapping(raw.get(key))
            if alias and (_native_id(alias.get("id")) != player or _full_name(alias.get("name")) != name):
                return None
        for key in (f"player{n}Id", f"player{n}_id", f"participant{n}Id",
                    f"{side}Id", "home_team_id" if n == 1 else "away_team_id"):
            if raw.get(key) not in (None, "") and _native_id(raw[key]) != player:
                return None
        for key in (f"player{n}Name", f"player{n}_name", f"participant{n}Name",
                    f"{side}Name", "home_team_name" if n == 1 else "away_team_name"):
            if raw.get(key) not in (None, "") and _full_name(raw[key]) != name:
                return None
        players.append((player, name))
    if players[0][0] == players[1][0] or players[0][1] == players[1][1]:
        return None
    return event_ids[0], tuple(players)


def match_is_itf_like(match):
    raw = _mapping(getattr(match, "provider_payload", None))
    nested = _mapping(_mapping(raw.get("tournament")).get("category"))
    labels = " ".join(str(x or "") for x in (
        getattr(match, "tournament", None), getattr(match, "tournament_level", None),
        raw.get("_tbt_source_category_name"), nested.get("name"), nested.get("slug")))
    return (str(raw.get("_tbt_source_category_id")) in {"785", "213"}
            or str(nested.get("id")) in {"785", "213"} or bool(_ITF_LABEL.search(labels)))


def match_is_native_itf_singles(match):
    """Paid history/enrichment only when canonical identities match native proof."""
    raw = _mapping(getattr(match, "provider_payload", None))
    proof = native_itf_event_identity(raw, match.tour, raw.get("_tbt_source_category_id"),
             labels=(match.tournament, match.tournament_level, raw.get("_tbt_source_category_name")))
    if proof is None:
        return False
    event, players = proof
    canonical = tuple((_native_id(getattr(match, f"player{n}_id", None)),
                       _full_name(getattr(match, f"player{n}_name", None))) for n in (1, 2))
    if set(canonical) != set(players):
        return False
    marker = _mapping(raw.get("_tbt_event_identity"))
    if marker and (str(marker.get("event_id")) != event
                   or {str(marker.get("home")), str(marker.get("away"))} != {p[0] for p in players}):
        return False
    return True


def match_is_250_plus_or_native_itf(match):
    # Do not let a contradictory main-tour label bypass ITF provenance.
    if match_is_itf_like(match):
        return match_is_native_itf_singles(match)
    return match_is_250_plus(match)
