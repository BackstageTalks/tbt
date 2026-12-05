"""Stable namespace and fail-closed admission for verified TennisAPI caches.

No transport, clock reads, CDB access, or provider calls in this module.
"""
from dataclasses import dataclass
import hashlib
import json
import re

from .tennis_response_cache import cache_identity

PERMANENT = "permanent"
STATISTICS_SETTLE_SECONDS = 6 * 3600
RECENT_STATISTICS_TTL = 10 * 60
STATISTICS_KINDS = frozenset({"verified_final_statistics_v2", "recent_final_statistics_v2"})
TTL = {
    "verified_final_detail_v2": PERMANENT,
    "verified_final_statistics_v2": PERMANENT,
    "recent_final_statistics_v2": RECENT_STATISTICS_TTL,
    "prematch_odds_v2": 600,
    "schedule_v2": 3600,
}
EVENT_ID = re.compile(r"[0-9]{1,32}\Z")


def _id(value):
    if type(value) not in (str, int):
        return None
    raw = str(value)
    return raw if EVENT_ID.fullmatch(raw) else None


@dataclass(frozen=True)
class FinalEventIdentity:
    event: str
    home: str
    away: str


def final_detail_identity(payload, expected_event):
    """Explicit final status and exact ordered provider identifiers required."""
    if not isinstance(payload, dict):
        return None
    event = payload.get("event", payload)
    if not isinstance(event, dict) or _id(event.get("id")) != _id(expected_event) or not _id(expected_event):
        return None
    status = event.get("status")
    if not isinstance(status, dict) or status.get("type") != "finished":
        return None
    teams = [event.get(field) for field in ("homeTeam", "awayTeam")]
    if not all(isinstance(team, dict) for team in teams):
        return None
    home, away = [_id(team.get("id")) for team in teams]
    if not home or not away or home == away:
        return None
    return FinalEventIdentity(_id(expected_event), home, away)


def _statistics_maturity_age(final_detail, requested_event, *, as_of):
    """Seconds since the provider's end time plus the stabilization window."""
    import math

    if final_detail_identity(final_detail, requested_event) is None:
        return None
    event = final_detail.get("event", final_detail)
    end = event.get("endTimestamp")
    start = event.get("startTimestamp")
    if type(end) is not int or end <= 0 or (type(start) is int and end < start):
        return None
    if type(as_of) not in (int, float) or not math.isfinite(as_of):
        return None
    return as_of - end - STATISTICS_SETTLE_SECONDS


def statistics_receipt_mature(final_detail, requested_event, *, as_of):
    age = _statistics_maturity_age(final_detail, requested_event, as_of=as_of)
    return age is not None and age >= 0


def legacy_statistics_ttl(final_detail, requested_event, *, as_of):
    """An old short-TTL receipt cannot become long-lived when the lookup ages."""
    age = _statistics_maturity_age(final_detail, requested_event, as_of=as_of)
    if age is None or age <= 0:
        return RECENT_STATISTICS_TTL
    return min(age, 45 * 86400)


def has_final_statistics(payload, authority, requested_event):
    """Stats have no final authority of their own; require it from exact detail."""
    if not isinstance(authority, FinalEventIdentity) or authority.event != _id(requested_event):
        return False
    if not isinstance(payload, dict) or any(payload.get(k) for k in ("error", "partial", "incomplete")):
        return False
    # If the provider echoes an event or players, an explicit conflict is a miss.
    for field in ("eventId", "event_id"):
        if field in payload and _id(payload[field]) != authority.event:
            return False
    for field, exact in (("homeTeam", authority.home), ("awayTeam", authority.away)):
        if field in payload:
            team = payload[field]
            if not isinstance(team, dict) or _id(team.get("id")) != exact:
                return False
    periods = payload.get("statistics")
    if not isinstance(periods, list):
        return False
    all_periods = [period for period in periods if isinstance(period, dict) and period.get("period") == "ALL"]
    if len(all_periods) != 1 or not isinstance(all_periods[0].get("groups"), list):
        return False
    return any(
        isinstance(group, dict) and isinstance(group.get("statisticsItems"), list)
        and any(isinstance(item, dict)
                and isinstance(item.get("name") or item.get("key"), str)
                and bool((item.get("name") or item.get("key")).strip())
                and (item.get("home") is not None or item.get("homeValue") is not None)
                and (item.get("away") is not None or item.get("awayValue") is not None)
                for item in group["statisticsItems"])
        for group in all_periods[0]["groups"]
    )


def verified_cache_identity(provider, host, endpoint, params=None, *, kind, final_identity=None,
                            required_fields=(), scheduled_at=None):
    if kind not in TTL:
        raise ValueError("Unknown verified cache kind")
    key, canonical = cache_identity(provider, host, endpoint, params)
    if kind in STATISTICS_KINDS:
        matched = re.fullmatch(r"/api/tennis/event/([0-9]{1,32})/statistics", endpoint)
        if not matched or not isinstance(final_identity, FinalEventIdentity) or matched[1] != final_identity.event:
            raise ValueError("Statistics cache needs matching final event authority")
        identity = [final_identity.event, final_identity.home, final_identity.away, normalize_required_fields(required_fields)]
    elif kind == "prematch_odds_v2":
        matched = re.fullmatch(r"/api/tennis/event/([0-9]{1,32})/odds/([1-9][0-9]*)/all", endpoint)
        if (not matched or not isinstance(final_identity, FinalEventIdentity)
                or matched[1] != final_identity.event or type(scheduled_at) is not int
                or scheduled_at <= 0 or required_fields):
            raise ValueError("Odds cache needs exact pre-match authority")
        identity = [final_identity.event, final_identity.home, final_identity.away, scheduled_at]
    elif final_identity is not None or required_fields or scheduled_at is not None:
        raise ValueError("Inapplicable final authority")
    else:
        identity = None
    raw = json.dumps(["verified-tennis-response-v2", kind, key, identity], separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest(), canonical


def parse_cache_age(kind, requested=None):
    """Permanent is an explicit class, never an arbitrarily long legacy TTL."""
    import math

    if kind not in TTL:
        raise ValueError("Unknown verified cache kind")
    allowed = TTL[kind]
    if allowed == PERMANENT:
        if requested is None or requested == PERMANENT:
            return PERMANENT
        # A caller can explicitly ask for a bounded revalidation window.
        maximum = 45 * 86400
    else:
        if requested is None:
            return allowed
        maximum = allowed
    if type(requested) not in (int, float) or not math.isfinite(requested) or not 0 < requested <= maximum:
        raise ValueError("Invalid verified cache max-age")
    return requested


def recorded_time(fetched_at, *, now, age):
    """Return only a finite original provider-receipt clock inside the window."""
    import math

    if (type(fetched_at) not in (int, float) or type(now) not in (int, float)
            or not math.isfinite(fetched_at) or not math.isfinite(now)
            or fetched_at <= 0 or fetched_at > now):
        return None
    if age != PERMANENT and (type(age) not in (int, float) or not math.isfinite(age)
                             or not 0 < age or now - fetched_at >= age):
        return None
    return fetched_at


def normalize_required_fields(required_fields):
    if (not isinstance(required_fields, (list, tuple, set, frozenset)) or len(required_fields) > 64
            or any(not isinstance(name, str) or not name.strip() or len(name) > 80
                   for name in required_fields)):
        raise ValueError("Invalid required cache coverage")
    return sorted({" ".join(name.casefold().split()) for name in required_fields})


def covered_stat_names(payload):
    """Conservative names of available two-player fields in the match ALL block."""
    periods = payload.get("statistics") if isinstance(payload, dict) else None
    if not isinstance(periods, list):
        return frozenset()
    complete = [row for row in periods if isinstance(row, dict) and row.get("period") == "ALL"]
    if len(complete) != 1 or not isinstance(complete[0].get("groups"), list):
        return frozenset()
    seen = {}
    conflict = set()
    for group in complete[0]["groups"]:
        if not isinstance(group, dict) or not isinstance(group.get("statisticsItems"), list):
            continue
        for item in group["statisticsItems"]:
            if not isinstance(item, dict):
                continue
            raw_name = item.get("name") or item.get("key")
            if not isinstance(raw_name, str):
                continue
            name = " ".join(raw_name.casefold().split())
            if not name or len(name) > 80:
                continue
            values = (item.get("home", item.get("homeValue")), item.get("away", item.get("awayValue")))
            if any(type(value) not in (int, float, str) or str(value).strip() in ("", "-", "—")
                   for value in values):
                continue
            if name in seen and seen[name] != values:
                conflict.add(name)
            seen[name] = values
    return frozenset(seen) - conflict


def has_required_final_statistics(payload, authority, requested_event, required_fields):
    """A final response must satisfy declared coverage, not merely one stat."""
    if not has_final_statistics(payload, authority, requested_event):
        return False
    try:
        names = set(normalize_required_fields(required_fields))
    except ValueError:
        return False
    if not names:
        return False
    canonical = {name.removeprefix("canonical:") for name in names if name.startswith("canonical:")}
    noncanonical = {name for name in names if not name.startswith("canonical:")}
    if not noncanonical.issubset(covered_stat_names(payload)):
        return False
    if canonical:
        from ..providers.statistics import parse_statistics
        from ..errors import ProviderError

        try:
            values = parse_statistics(payload, home_is_player1=True)
        except (ProviderError, ValueError, TypeError):
            return False
        import math
        if any(type(values.get(field)) not in (int, float) or not math.isfinite(values[field])
               for field in canonical):
            return False
    return True


def prematch_context(context, event_id, *, now):
    """Validate a separately observed not-started identity and scheduled cutoff."""
    if type(context) is not dict or set(context) != {"detail", "observed_at"}:
        return None
    detail = context["detail"]
    event = detail.get("event", detail) if isinstance(detail, dict) else None
    if not isinstance(event, dict) or not isinstance(event.get("status"), dict):
        return None
    if (event["status"].get("type") != "notstarted" or _id(event.get("id")) != _id(event_id)
            or not _id(event_id) or event.get("actual_started_at") or event.get("actualStartTimestamp")):
        return None
    start = event.get("startTimestamp")
    if type(start) is not int or not now < start or recorded_time(context["observed_at"], now=now, age=60) is None:
        return None
    teams = [event.get(field) for field in ("homeTeam", "awayTeam")]
    if not all(isinstance(team, dict) for team in teams):
        return None
    home, away = [_id(team.get("id")) for team in teams]
    if not home or not away or home == away:
        return None
    return FinalEventIdentity(_id(event_id), home, away), start


def verified_schedule(payload, endpoint):
    """Only the existing categorical schedule endpoints, not live status."""
    from datetime import date

    categories = re.fullmatch(r"/api/tennis/calendar/(\d{1,2}/\d{1,2}/\d{4})/categories", endpoint)
    events = re.fullmatch(r"/api/tennis/category/([0-9]{1,32})/events/(\d{1,2}/\d{1,2}/\d{4})", endpoint)
    if not (categories or events):
        return False
    day, month, year = map(int, (categories[1] if categories else events[2]).split("/"))
    try:
        date(year, month, day)
    except ValueError:
        return False
    key = "categories" if categories else "events"
    aliases = (key, "data", "result", "results", "response")
    for _ in range(6):
        if isinstance(payload, list):
            break
        if (not isinstance(payload, dict) or payload.get("error") or payload.get("success") is False
                or payload.get("partial") or payload.get("incomplete") or payload.get("hasMore")):
            return False
        options = [payload[k] for k in aliases if isinstance(payload.get(k), (list, dict))]
        if len(options) != 1:
            return False
        payload = options[0]
    if not isinstance(payload, list) or not payload:
        return False
    ids = set()
    for node in payload:
        if not isinstance(node, dict):
            return False
        row = node.get("category" if categories else "event", node)
        if not isinstance(row, dict) or not _id(row.get("id")) or _id(row["id"]) in ids:
            return False
        if events and (type(row.get("startTimestamp")) is not int or row["startTimestamp"] <= 0):
            return False
        ids.add(_id(row["id"]))
    return True


def verified_prematch_payload(payload, *, event_id, provider_id):
    from ..providers.native_winner import winner_markets
    from fractions import Fraction

    if (not isinstance(payload, dict) or _id(payload.get("eventId")) != event_id
            or any(payload.get(k) for k in ("error", "partial", "incomplete"))
            or payload.get("success") is False):
        return False
    for field in ("providerId", "provider_id"):
        if field in payload and _id(payload[field]) != provider_id:
            return False
    winners = winner_markets(payload)
    if not isinstance(winners, list) or len(winners) != 1:
        return False
    for choice in winners[0]["choices"]:
        if choice.get("isLive", False) is not False or choice.get("winning") is True:
            return False
        try:
            raw = choice.get("decimalValue")
            price = float(raw) if raw is not None else 1 + float(Fraction(choice["fractionalValue"]))
            if not 1 < price <= 100:
                return False
        except (KeyError, TypeError, ValueError, ZeroDivisionError, OverflowError):
            return False
    return True


def verified_envelope(kind, key, envelope, *, now, max_receipt_age=900):
    """Validate v2 final data against embedded raw event identity and request key.

    This is a private cache envelope, not a CDB or model schema. Fall through
    only after validating both timestamps and the original endpoint identity.
    """
    from urllib.parse import urlsplit

    fields = {"schema", "provider", "host", "endpoint", "params", "fetched_at", "payload",
              "final_detail", "required_fields"}
    if type(envelope) is not dict or set(envelope) != fields or type(envelope["schema"]) is not int or envelope["schema"] != 2:
        raise ValueError("Invalid verified raw cache envelope")
    host = envelope["host"]
    # Only this provider namespace can use these evidence rules.
    if (envelope["provider"] != "tennisapi1" or not isinstance(host, str)
            or urlsplit("https://" + host).hostname != host
            or not host.endswith(".p.rapidapi.com") or type(envelope["params"]) is not dict):
        raise ValueError("Invalid verified raw cache origin")
    endpoint = envelope["endpoint"]
    if not isinstance(endpoint, str):
        raise ValueError("Invalid verified raw cache endpoint")
    fetched = recorded_time(envelope["fetched_at"], now=now, age=max_receipt_age)
    if fetched is None:
        raise ValueError("Invalid provider receipt clock")
    args = (envelope["provider"], host, endpoint, envelope["params"])
    if kind == "verified_final_detail_v2":
        matched = re.fullmatch(r"/api/tennis/event/([0-9]{1,32})", endpoint)
        if (not matched or envelope["final_detail"] is not None or envelope["required_fields"] != []
                or final_detail_identity(envelope["payload"], matched[1]) is None):
            raise ValueError("Unverified final event detail")
        expected, _ = verified_cache_identity(*args, kind=kind)
    elif kind in STATISTICS_KINDS:
        matched = re.fullmatch(r"/api/tennis/event/([0-9]{1,32})/statistics", endpoint)
        proof = final_detail_identity(envelope["final_detail"], matched[1]) if matched else None
        if (proof is None or not has_required_final_statistics(envelope["payload"], proof, proof.event,
                                                               envelope["required_fields"])):
            raise ValueError("Unverified final event statistics")
        if kind == "verified_final_statistics_v2" and not statistics_receipt_mature(
                envelope["final_detail"], proof.event, as_of=fetched):
            raise ValueError("Permanent statistics receipt is not six hours after provider endTimestamp")
        expected, _ = verified_cache_identity(*args, kind=kind, final_identity=proof,
                                              required_fields=envelope["required_fields"])
    elif kind == "schedule_v2":
        if envelope["final_detail"] is not None or envelope["required_fields"] != [] or not verified_schedule(envelope["payload"], endpoint):
            raise ValueError("Unverified schedule response")
        expected, _ = verified_cache_identity(*args, kind=kind)
    elif kind == "prematch_odds_v2":
        matched = re.fullmatch(r"/api/tennis/event/([0-9]{1,32})/odds/([1-9][0-9]*)/all", endpoint)
        proof = prematch_context(envelope["final_detail"], matched[1], now=fetched) if matched else None
        if (proof is None or now >= proof[1] or envelope["required_fields"] != []
                or not verified_prematch_payload(envelope["payload"], event_id=matched[1], provider_id=matched[2])):
            raise ValueError("Unverified or started pre-match odds")
        expected, _ = verified_cache_identity(*args, kind=kind, final_identity=proof[0], scheduled_at=proof[1])
    else:
        raise ValueError("Unsupported verified raw cache envelope kind")
    if expected != key:
        raise ValueError("Verified raw cache key does not match request identity")
    return fetched
