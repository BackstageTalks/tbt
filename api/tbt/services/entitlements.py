"""Server-owned BlinQ membership entitlements.

Runtime admin configuration controls the visible row count inside a hard
server-side cap.  Repository defaults remain conservative when runtime storage
is unavailable, while published admin rules may explicitly set 0..10 rows.
"""
from __future__ import annotations

from copy import deepcopy as _std_deepcopy

_ATOMS = (str, int, float, bool, type(None))


def deepcopy(value):
    """Fast exact copy for JSON-shaped feed data (dict/list/str/number/None).

    Feed rows are plain JSON trees; copy.deepcopy's generic memo/dispatch was
    ~85 % of access_filter time (Codex report 12). Any other type falls back
    to copy.deepcopy, so results stay identical and detached.
    """
    if isinstance(value, _ATOMS):
        return value
    if type(value) is dict:
        return {k: (v if isinstance(v, _ATOMS) else deepcopy(v)) for k, v in value.items()}
    if type(value) is list:
        return [v if isinstance(v, _ATOMS) else deepcopy(v) for v in value]
    return _std_deepcopy(value)
import json
from functools import lru_cache
from pathlib import Path
from datetime import datetime, timedelta, timezone
import hashlib
import re
from zoneinfo import ZoneInfo

from .price_integrity import (
    extreme_winner_price_inversion, post_start_winner_quote,
    unsubstantiated_high_confidence_winner,
)


SECTION_TO_FEED_KEY = {
    "top200": "top200_picks",
    "prime": "prime_picks",
    "top_daily": "top_daily_picks",
    "value": "value_picks",
    "doubles": "doubles_picks",
    "ace": "ace_picks",
    "sg": "sg_picks",
}

_POLICY = {
    "expired": {
        "daily": (0, False), "top200": (0, False), "prime": (0, False), "top_daily": (0, False), "value": (0, False),
        "doubles": (0, False), "ace": (0, False), "sg": (0, False),
    },
    "rookie": {
        "daily": (1, False), "top200": (1, False), "prime": (1, False), "top_daily": (1, False), "value": (1, False),
        "doubles": (0, False), "ace": (0, False), "sg": (0, False),
    },
    "pro": {
        "daily": (3, False), "top200": (3, False), "prime": (3, False), "top_daily": (3, False), "value": (3, False),
        "doubles": (0, False), "ace": (0, False), "sg": (0, False),
    },
    "elite": {key: ("ALL", True) for key in ["daily", *SECTION_TO_FEED_KEY]},
    "legend": {key: ("ALL", True) for key in ["daily", *SECTION_TO_FEED_KEY]},
    "goat": {key: ("ALL", True) for key in ["daily", *SECTION_TO_FEED_KEY]},
    "admin": {key: ("ALL", True) for key in ["daily", *SECTION_TO_FEED_KEY]},
}

# ACES and DOUBLE FAULTS share one physical feed for backward compatibility,
# but access is enforced independently per public panel.
for _plan_policy in _POLICY.values():
    _plan_policy["double_faults"] = _plan_policy.get("ace", (0, False))
    _plan_policy["ace_winner"] = _plan_policy.get("ace", (0, False))

# Admin may explicitly configure 0..10 visible picks for every category.  The
# server remains the authorization boundary: runtime values are capped here.
_RUNTIME_PICK_CAP = 10

# BlinQ Board is an advanced, non-public model workspace. It is intentionally
# independent of bookmaker price: rows qualify on model confidence and evidence
# quality only, then expose odds merely as optional context when a snapshot exists.
BOARD_MIN_PROBABILITY = 0.65
BOARD_MIN_DATA_DEPTH = 0.80
BOARD_MIN_SURFACE_MATCHES = 5
BOARD_PLANS = {"legend", "goat", "admin"}

RESULT_HISTORY_HOURS = {
    "rookie": 0,
    "pro": 0,
    "elite": 0,
    "legend": None,
    "goat": None,
    "admin": None,
    "expired": 0,
}

RESULT_HISTORY_WINDOW_OPTIONS = {
    "24h": 24,
    "48h": 48,
    "3d": 72,
    "7d": 168,
    "14d": 336,
    "30d": 720,
    "all": None,
}

def _results_history_hours(ui_config: dict | None, plan: str):
    if plan == "admin":
        return None
    default = RESULT_HISTORY_HOURS.get(plan, 0)
    if not isinstance(ui_config, dict):
        return default
    dashboard = ui_config.get("dashboard") or {}
    windows = dashboard.get("results_history_window") or {}
    value = str(windows.get(plan) or (windows.get("rookie") if plan == "trial" else "")).strip().lower()
    return RESULT_HISTORY_WINDOW_OPTIONS.get(value, default)

def _results_access_allowed(ui_config: dict | None, plan: str) -> bool:
    if plan == "admin":
        return True
    if not isinstance(ui_config, dict):
        return RESULT_HISTORY_HOURS.get(plan, 0) != 0
    item = ((ui_config.get("elements") or {}).get("SIDEBAR_RESULTS") or {})
    access = item.get("access") or {}
    state = str(access.get(plan) or (access.get("rookie") if plan == "trial" else "active")).strip().lower()
    return state == "active"


def _parse_datetime(value) -> datetime | None:
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value or "").strip()
        if not text:
            return None
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _result_timestamp(row: dict) -> datetime | None:
    for key in ("scheduled_at", "date", "start_time", "start_at", "settled_at"):
        dt = _parse_datetime(row.get(key))
        if dt is not None:
            return dt
    return None


PUBLIC_RESULT_SECTIONS = {"top_daily", "prime", "value", "doubles", "ace", "ace_winner", "double_faults", "sets", "games"}
PUBLIC_RESULT_MARKETS = {"aces", "most_aces", "double_faults"}


def _public_result_publication_refs(row: dict) -> list[dict]:
    """Borrow public publications from a Results row already detached by a gate."""
    out = []
    for publication in row.get("market_publications", []) or []:
        if not isinstance(publication, dict):
            continue
        section = str(publication.get("section") or "").strip().lower()
        market = str(publication.get("market") or "").strip().lower()
        if section in PUBLIC_RESULT_SECTIONS or market in PUBLIC_RESULT_MARKETS:
            out.append(publication)
    return out


def _public_result_publications(row: dict) -> list[dict]:
    # Preserve independent objects for all ordinary/direct callers.
    return [deepcopy(publication) for publication in _public_result_publication_refs(row)]


RESULT_CATEGORY_ORDER = ("top_daily", "prime", "value", "doubles", "ace", "ace_winner", "double_faults", "sets", "games")


def _result_publication_category(publication: dict) -> str:
    # Projection market takes precedence over a stale legacy section label.
    market = str(publication.get("market") or "").strip().lower()
    if market in {"aces", "most_aces", "double_faults", "sets", "games"}:
        return "ace" if market == "aces" else "ace_winner" if market == "most_aces" else market
    return str(publication.get("section") or "").strip().lower()


def _allowed_result_categories(manifest: dict) -> list[str]:
    if manifest.get("plan") == "admin":
        return list(RESULT_CATEGORY_ORDER)
    sections = manifest.get("sections") or {}
    allowed = []
    for category in RESULT_CATEGORY_ORDER:
        # TOP is the same daily entitlement, not an independently unlocked feed.
        ent = sections.get("daily") if category == "top_daily" else sections.get(category)
        if not isinstance(ent, dict) or not ent.get("enabled") or ent.get("display_state") != "active":
            continue
        visible = ent.get("visible_picks", 0)
        has_slots = str(visible).upper() == "ALL"
        if not has_slots:
            try:
                has_slots = int(visible) > 0
            except (ValueError, TypeError):
                pass
        # An explicit active position remains an entitlement with a zero base.
        overrides = ent.get("row_overrides") or {}
        if isinstance(overrides, dict):
            has_slots = has_slots or any(str(v).lower() == "active" for v in overrides.values())
        if has_slots:
            allowed.append(category)
    return allowed


_BRATISLAVA = ZoneInfo("Europe/Bratislava")


def _betting_day_window_start(now: datetime, hours: int) -> datetime:
    """Start (UTC) of the oldest betting day in an N-day 06:00 window."""
    days = max(1, -(-int(hours) // 24))
    local = now.astimezone(_BRATISLAVA)
    day = local.date() if local.hour >= 6 else local.date() - timedelta(days=1)
    first = day - timedelta(days=days - 1)
    start = datetime(first.year, first.month, first.day, 6, tzinfo=_BRATISLAVA)
    return start.astimezone(timezone.utc)


def _filter_result_history(
    rows: list, hours: int | None, now: datetime | None = None,
    allowed_categories: set[str] | None = None, *, already_detached: bool = False,
) -> list:
    if hours is not None and hours <= 0:
        return []
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    # Same window as Results UI with Betting day on: N whole Bratislava
    # betting days (06:00-06:00, DST-safe), N = ceil(hours / 24). Previously
    # a rolling now-hours cutoff cut history differently than Admin/UI.
    cutoff = None if hours is None else _betting_day_window_start(now, hours)
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if cutoff is not None:
            ts = _result_timestamp(row)
            if ts is None or not (cutoff <= ts <= now + timedelta(hours=6)):
                continue
        # Select public, authorized publications before copying the row.
        # The previous path deep-copied every publication, then deep-copied
        # the full row (including private publications) a second time.
        publications = [
            publication for publication in (row.get("market_publications") or [])
            if isinstance(publication, dict)
            and (
                str(publication.get("section") or "").strip().lower() in PUBLIC_RESULT_SECTIONS
                or str(publication.get("market") or "").strip().lower() in PUBLIC_RESULT_MARKETS
            )
            and (
                allowed_categories is None
                or _result_publication_category(publication) in allowed_categories
            )
        ]
        if not publications:
            continue
        # The authenticated feed already detached these authorized Results
        # before settlement. A final category recheck must still filter every
        # publication but need not deep-copy all nested historical data again.
        if already_detached:
            out.append({**row, "market_publications": publications})
        else:
            out.append(deepcopy({**row, "market_publications": publications}))
    return out




def _result_contract_identity(row: dict, publication: dict) -> str:
    """Identify one issued contract; same match/selection can have distinct O/U lines."""
    event = str(row.get("event_id") or row.get("match_id") or row.get("id") or "").strip().lower()
    betting = row.get("betting") if isinstance(row.get("betting"), dict) else {}
    market = str(
        publication.get("market") or publication.get("projection_metric")
        or row.get("market") or betting.get("market") or "match_winner"
    ).strip().lower()
    if market in {"top", "daily", "prime", "value", "top200"}:
        market = "match_winner"
    selection = str(
        publication.get("selection_id") or betting.get("selection_id")
        or row.get("selection_id") or publication.get("winner_id")
        or row.get("winner_id") or publication.get("pick_id")
        or row.get("pick_id") or publication.get("selection")
        or publication.get("pick") or row.get("selection")
        or row.get("pick") or row.get("prediction") or ""
    ).strip().lower()
    if not event or not selection:
        return ""
    contract = str(publication.get("price_contract") or "").strip().lower()
    if contract == "player_total_ou":
        line = str(publication.get("market_line") or "").strip()
        side = str(publication.get("ou_side") or "").strip().lower()
        if not line or side not in {"over", "under"}:
            return ""
        return "|".join((event, market, selection, contract, side, line))
    return "|".join((event, market, selection))


def filter_results_for_member_limits(
    rows: list, manifest: dict, access: dict, *, authorized_feed: dict | None = None,
    already_detached: bool = False,
) -> list:
    """Apply current Admin category/position grants to Results for every member.

    Do not mutate settlement or stored ledger. The per-account authorized current
    offer is preferred over a reconstructed historical cohort. Older days can
    only be evaluated as access *models* when no durable issued allocation exists:
    never claim they are a record of an individual user's actual bets.
    """
    plan = str(manifest.get("plan") or "").lower()
    if plan not in MEMBERSHIP_LEVELS:
        # A feed handler may pass a freshly detached Results list. Avoid
        # cloning the complete audit ledger again without changing access.
        return rows if already_detached else deepcopy(rows)
    sections = manifest.get("sections") or {}
    categories = set(manifest.get("result_categories") or [])
    groups: dict[tuple[str, str], dict[str, dict]] = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        scheduled = _result_timestamp(row)
        # Only the feed pipeline supplies already_detached=True, after
        # _filter_result_history independently copies public Results rows.
        # Direct helper callers retain the original defensive deep copies.
        publications = (_public_result_publication_refs(row) if already_detached
                        else _public_result_publications(row))
        for publication in publications:
            category = _result_publication_category(publication)
            if category not in categories:
                continue
            # Display-only ESÁ -> VIAC ES leader hints were never issued picks.
            if (category == "ace_winner" and
                    (publication.get("ace_winner_issued") is False
                     or str(publication.get("price_status") or "").lower() == "projection_only")):
                continue
            tab = "daily" if category == "top_daily" else category
            ent = sections.get(tab) or {}
            if not ent.get("enabled") or ent.get("display_state") != "active":
                continue
            contract = _result_contract_identity(row, publication)
            stamp = scheduled or _parse_datetime(publication.get("issued_at"))
            day = str(publication.get("betting_day") or "").strip()
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
                day = blinq_access_day(stamp) if stamp is not None else ""
            if not day or not contract:
                continue  # Unknown issuance/identity must not grant a position.
            raw_position = publication.get("offer_position", row.get("offer_position"))
            try:
                position = int(raw_position) if raw_position is not None else None
            except (ValueError, TypeError):
                position = None
            if position is not None and position < 1:
                position = None
            # Duplicates from lifecycle/result overlays cannot consume two slots.
            bucket = groups.setdefault((day, tab), {})
            current = bucket.get(contract)
            candidate = {
                "contract": contract, "publication": publication, "position": position,
                "issued": str(publication.get("issued_at") or ""),
            }
            if current is None or (current["position"] is None and position is not None):
                bucket[contract] = candidate

    # For the current betting day, actual per-account offer allocations win
    # over any inferred historical order, including FREE/PRO stable_random.
    today = blinq_access_day()
    offered: dict[str, set[str]] = {}
    if isinstance(authorized_feed, dict):
        for tab in ("daily", "prime", "value", "doubles", "ace", "ace_winner",
                    "double_faults", "games", "sets"):
            feed_rows = _source_rows_for_section(authorized_feed, tab)
            keys = set()
            for row in feed_rows:
                market = str(row.get("market") or
                             ("aces" if tab == "ace" else
                              "most_aces" if tab == "ace_winner" else
                              "match_winner")).lower()
                publications = row.get("market_publications") or []
                if isinstance(publications, list) and publications:
                    for pub in publications:
                        if isinstance(pub, dict) and _result_publication_category(pub) in (
                            {"top_daily"} if tab == "daily" else {tab}
                        ):
                            ident = _result_contract_identity(row, pub)
                            if ident:
                                keys.add(ident)
                else:
                    selection = (row.get("selection_id") or row.get("winner_id")
                                 or row.get("pick_id") or
                                 (row.get("betting") or {}).get("selection_id")
                                 or row.get("pick") or row.get("selection"))
                    as_publication = {"market": market, "selection_id": selection,
                                      "price_contract": row.get("price_contract"),
                                      "ou_side": row.get("ou_side"),
                                      "market_line": row.get("market_line")}
                    ident = _result_contract_identity(row, as_publication)
                    if ident:
                        keys.add(ident)
            if feed_rows:
                offered[tab] = keys

    allowed: set[tuple[str, str, str]] = set()
    for (day, tab), bucket in groups.items():
        ent = sections.get(tab) or {}
        visible = ent.get("visible_picks", 0)
        all_visible = str(visible).upper() == "ALL"
        try:
            limit = max(0, int(visible)) if not all_visible else len(bucket)
        except (ValueError, TypeError):
            limit = 0
        # Explicit published positions preserve the slots of unsettled picks.
        # Without them, use deterministic pre-outcome issuance order.
        ordered = sorted(bucket.values(), key=lambda item: (
            item["position"] if item["position"] is not None else 10**9,
            item["issued"], item["contract"],
        ))
        overrides = ent.get("row_overrides") or {}
        if not isinstance(overrides, dict):
            overrides = {}
        random_slots: set[int] | None = None
        if ent.get("selection_mode") == "stable_random" and not all_visible:
            sample = ordered[:10]
            seed = _access_identity(access) + "|" + day + "|" + tab
            random_slots = {
                item["position"] or index
                for index, item in sorted(enumerate(sample, 1), key=lambda pair:
                    hashlib.sha256(
                        f"{seed}|{pair[1]['contract']}".encode("utf-8")
                    ).hexdigest()
                )[:limit]
            }
        for index, item in enumerate(ordered, 1):
            position = item["position"] or index
            override = str(overrides.get(str(position)) or "").lower()
            if override in {"hidden", "blurred"}:
                continue
            if day == today and tab in offered:
                # The server has already applied this user's persisted daily
                # allocation. NEVER replace it with a newly sampled cohort.
                if item["contract"] not in offered[tab]:
                    continue
            elif not (override == "active" or all_visible or
                      (position in random_slots if random_slots is not None
                       else position <= limit)):
                continue
            allowed.add((day, tab, item["contract"]))

    filtered = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        scheduled = _result_timestamp(row)
        kept = []
        publications = (_public_result_publication_refs(row) if already_detached
                        else _public_result_publications(row))
        for pub in publications:
            category = _result_publication_category(pub)
            tab = "daily" if category == "top_daily" else category
            ent = sections.get(tab) or {}
            bridge_only = category == "ace_winner" and (
                pub.get("ace_winner_issued") is False
                or str(pub.get("price_status") or "").lower() == "projection_only"
            )
            if bridge_only:
                continue
            # FULL access must preserve historical issued publications even
            # when a legacy receipt lacks an optional identity/position field.
            # This is especially important for LEGEND and GOAT. A limited
            # tier still requires a verifiable contract and authorized slot.
            full_access = (
                category in categories and ent.get("enabled") is True
                and ent.get("display_state") == "active"
                and str(ent.get("visible_picks")).upper() == "ALL"
                and not ent.get("row_overrides")
            )
            if full_access:
                kept.append(pub)
                continue
            stamp = scheduled or _parse_datetime(pub.get("issued_at"))
            day = str(pub.get("betting_day") or "").strip()
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
                day = blinq_access_day(stamp) if stamp is not None else ""
            if (day, tab, _result_contract_identity(row, pub)) in allowed:
                kept.append(pub)
        if kept:
            # The first Results gate already separated the entire row from
            # the canonical issued ledger. Only rebuild its publication list.
            copy = dict(row) if already_detached else deepcopy(row)
            copy["market_publications"] = kept
            filtered.append(copy)
    return filtered


_NOV2_ISSUED_DAY = "2026-11-02"
_NOV2_ISSUED_FILE = Path(__file__).resolve().parents[2] / "data/confirmed_daily_offer_20261102.json"


@lru_cache(maxsize=1)
def _nov2_issued_contracts() -> dict[tuple[str, str, str, str], dict]:
    """Frozen sent morning + superseding O/U receipts; no model re-picks."""
    try:
        snapshot = json.loads(_NOV2_ISSUED_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != 1
            or snapshot.get("betting_day") != _NOV2_ISSUED_DAY
            or not isinstance(snapshot.get("issued_picks"), list)):
        return {}
    indexed = {}
    for item in snapshot["issued_picks"]:
        if not isinstance(item, dict):
            return {}
        key = tuple(str(item.get(field) or "").strip().lower()
                    for field in ("event_id", "section", "market", "selection_id"))
        if not all(key) or key in indexed:
            return {}  # Ambiguous evidence must not grant additional Results.
        indexed[key] = item
    # The complete 2 Nov Telegram issuance: 3 TOP, 1 VALUE, 5 player Aces O/U.
    if len(indexed) != 9 or sum(bool(x.get("free")) for x in indexed.values()) != 1:
        return {}
    return indexed


def _authorized_nov2_bets(feed: dict) -> set[tuple[str, str, str, str]]:
    """Account-filtered morning bets. A tier quota is not a bet identity.

    In particular, FREE and PRO may have per-account, durable randomized
    allocations and independently enabled projection markets. Read only rows
    already authorized by the normal server entitlement path. Do not infer
    extra rights from the public Telegram FREE receipt or plan name.
    """
    section_markets = (
        ("daily_picks", "top_daily", "match_winner"),
        ("top_daily_picks", "top_daily", "match_winner"),
        ("prime_picks", "prime", "match_winner"),
        ("value_picks", "value", "match_winner"),
        ("doubles_picks", "doubles", "match_winner"),
        ("ace_picks", "ace", "aces"),
        ("sg_picks", "games", "games"),
    )
    allowed = set()
    for array_name, default_section, default_market in section_markets:
        for row in feed.get(array_name) or []:
            if not isinstance(row, dict):
                continue
            scheduled = _result_timestamp(row)
            if (scheduled is None
                    or scheduled.astimezone(ZoneInfo("Europe/Bratislava")).date().isoformat()
                        != _NOV2_ISSUED_DAY
                    or blinq_access_day(scheduled) != _NOV2_ISSUED_DAY):
                continue
            event = str(row.get("event_id") or row.get("id") or "").strip().lower()
            betting = row.get("betting") if isinstance(row.get("betting"), dict) else {}
            selection = str(
                betting.get("selection_id") or row.get("selection_id")
                or row.get("pick_id") or row.get("winner_id") or ""
            ).strip().lower()
            if not event or not selection:
                continue
            pubs = [pub for pub in (row.get("market_publications") or [])
                    if isinstance(pub, dict) and
                    str(pub.get("publication_status") or "published").lower() == "published"]
            if not pubs:
                pubs = [row]
            for pub in pubs:
                market = str(pub.get("market") or row.get("market") or default_market).lower()
                category = _result_publication_category(pub) if pub is not row else default_section
                if pub is row and array_name == "sg_picks":
                    category = str(row.get("market") or "games").lower()
                if pub is row and array_name == "ace_picks":
                    category = "double_faults" if market == "double_faults" else "ace"
                pub_selection = str(
                    pub.get("selection_id") or pub.get("pick_id")
                    or pub.get("winner_id") or selection
                ).strip().lower()
                allowed.add((event, category, market, pub_selection))
    return allowed


def filter_results_for_issued_day(
    rows: list, manifest: dict, *, authorized_feed: dict | None = None,
    already_detached: bool = False,
) -> list:
    """For 2 Nov only, return the exact sent offer, never merely category matches.

    LEGEND / GOAT / admin retain their full Results universe. Lower tiers can
    view only issued contracts from the immutable morning/superseding receipts,
    further narrowed by their current server-side category and slot entitlements.
    Historical dates are untouched; no raw source or stored result is rewritten.
    """
    plan = str((manifest or {}).get("plan") or "").lower()
    if plan not in {"rookie", "pro", "elite"}:
        # Full-history tiers do not undergo this date-specific narrowing.
        # Only trusted callers with independently copied rows may opt out.
        return rows if already_detached else deepcopy(rows)
    issued = _nov2_issued_contracts()
    categories = set((manifest or {}).get("result_categories") or [])
    sections = (manifest or {}).get("sections") or {}
    indices = {}
    for offer in issued.values():
        cat = str(offer["section"]).lower()
        indices.setdefault(cat, []).append(offer)
    # Explicitly supplied account feed is authoritative. An empty selection
    # denies 2 Nov results; never fall back to a Telegram-global FREE pick.
    authorized_keys = (
        _authorized_nov2_bets(authorized_feed)
        if isinstance(authorized_feed, dict) else None
    )

    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        scheduled = _result_timestamp(row)
        if (scheduled is None
                or scheduled.astimezone(ZoneInfo("Europe/Bratislava")).date().isoformat()
                    != _NOV2_ISSUED_DAY
                or blinq_access_day(scheduled) != _NOV2_ISSUED_DAY):
            # Non-2-Nov rows are unchanged; do not clone an already
            # detached row a fourth time during this final entitlement gate.
            out.append(row if already_detached else deepcopy(row))
            continue
        event = str(row.get("event_id") or row.get("id") or "").strip().lower()
        kept = []
        for publication in row.get("market_publications") or []:
            if not isinstance(publication, dict):
                continue
            category = _result_publication_category(publication)
            if category not in categories:
                continue
            market = str(publication.get("market") or "match_winner").lower()
            selection = str(
                publication.get("selection_id") or publication.get("winner_id")
                or publication.get("pick_id") or ""
            ).strip().lower()
            key = (event, category, market, selection)
            offer = issued.get(key)
            if not offer or (authorized_keys is not None and key not in authorized_keys):
                continue
            # A later quote must not silently replace the odds actually sent
            # with this 2 Nov bet. Rounding to two decimals is tolerated.
            seen_odds = _number(publication.get("odds"))
            if seen_odds is not None and not (
                abs(seen_odds - float(offer["odds"])) <= 0.011
            ):
                continue
            if market == "aces":
                # Reject the superseded player-superiority card and altered line.
                if (str(publication.get("price_contract") or "").lower() != "player_total_ou"
                        or str(publication.get("publication_key") or "") != offer["publication_key"]
                        or str(publication.get("ou_side") or "").lower() != offer["ou_side"]
                        or _number(publication.get("market_line")) != offer["market_line"]):
                    continue
            elif market != "match_winner":
                continue
            # Legacy direct callers without an authenticated feed retain the
            # prior conservative fixture behavior. Production always passes
            # authorized_feed, so FREE/PRO respect actual member allocations
            # and independently enabled Aces instead of a hardcoded quota.
            if authorized_keys is None:
                if plan == "rookie" and not offer.get("free"):
                    continue
                if plan == "pro" and market != "match_winner":
                    continue
            ent_key = "daily" if category == "top_daily" else category
            ent = sections.get(ent_key) or {}
            if not ent.get("enabled") or ent.get("display_state") != "active":
                continue
            rank = next((i for i, item in enumerate(indices.get(category, []), 1)
                         if item is offer), None)
            if rank is None:
                continue
            overrides = ent.get("row_overrides") or {}
            override = str(overrides.get(str(rank)) or "").lower()
            if override and override != "active":
                continue
            if authorized_keys is None and plan != "rookie" and override != "active":
                visible = ent.get("visible_picks", 0)
                if str(visible).upper() != "ALL":
                    try:
                        if rank > int(visible):
                            continue
                    except (ValueError, TypeError):
                        continue
            kept.append(publication if already_detached else deepcopy(publication))
        if kept:
            copy = dict(row) if already_detached else deepcopy(row)
            copy["market_publications"] = kept
            out.append(copy)
    return out


def filter_results_for_categories(
    rows: list, categories: list[str] | set[str], *, already_detached: bool = False,
) -> list:
    """Recheck runtime settlement overlays before the feed leaves the API.

    The first pass runs before the status overlay. This pass prevents a
    multi-market publication nested in an authorized daily pick from widening
    a member's Results access during response-time settlement. Only the feed
    may opt into borrowing already-detached authorized nested values.
    """
    return _filter_result_history(
        rows, None, allowed_categories=set(categories), already_detached=already_detached,
    )


def effective_plan(access: dict) -> str:
    if bool(access.get("is_admin")) or str(access.get("role") or "").lower() == "admin":
        return "admin"
    status = str(access.get("status") or "").lower()
    plan = str(access.get("plan") or "").lower()
    if status == "suspended":
        return "suspended"
    if status == "trial":
        return "rookie"
    if status in {"active", "lifetime"} and plan in {"rookie", "pro", "elite", "legend", "goat"}:
        return plan
    return "expired"


MEMBERSHIP_LEVELS = ("rookie", "pro", "elite", "legend", "goat")
_MATCH_DETAIL_DEFAULT_PLANS = {
    "trial": True, "expired": False, "rookie": True, "pro": True,
    "elite": True, "legend": True, "goat": True,
}
_MATCH_DETAIL_DEFAULT_SECTIONS = {
    "overview": "rookie", "statistics": "pro", "radar": "elite", "history": "legend",
}


def _membership_at_least(plan: str, minimum: str) -> bool:
    if plan == "admin":
        return True
    try:
        return MEMBERSHIP_LEVELS.index(plan) >= MEMBERSHIP_LEVELS.index(minimum)
    except ValueError:
        return False


def match_detail_entitlements(access: dict, ui_config: dict | None = None) -> dict:
    """Resolve server-side match-detail access from the same runtime config as the UI.

    The browser may render locks, but this manifest is the authorization boundary
    used by the match-intelligence endpoint. Suspended/expired accounts fail
    closed; admins retain operational access.
    """
    plan = effective_plan(access)
    if plan == "admin":
        return {
            "plan": plan, "allowed": True,
            "sections": {key: True for key in _MATCH_DETAIL_DEFAULT_SECTIONS},
            "minimums": dict(_MATCH_DETAIL_DEFAULT_SECTIONS),
        }
    if plan in {"expired", "suspended"}:
        return {
            "plan": plan, "allowed": False,
            "sections": {key: False for key in _MATCH_DETAIL_DEFAULT_SECTIONS},
            "minimums": dict(_MATCH_DETAIL_DEFAULT_SECTIONS),
        }

    detail = (((ui_config or {}).get("dashboard") or {}).get("match_detail") or {}) if isinstance(ui_config, dict) else {}
    configured_plans = detail.get("plans") if isinstance(detail.get("plans"), dict) else {}
    configured_sections = detail.get("sections") if isinstance(detail.get("sections"), dict) else {}
    plans = dict(_MATCH_DETAIL_DEFAULT_PLANS)
    for key, value in configured_plans.items():
        if key in plans and isinstance(value, bool):
            plans[key] = value
    minimums = dict(_MATCH_DETAIL_DEFAULT_SECTIONS)
    for key, value in configured_sections.items():
        normalized = str(value or "").strip().lower()
        if key in minimums and normalized in MEMBERSHIP_LEVELS:
            minimums[key] = normalized

    allowed = bool(plans.get(plan, False))
    return {
        "plan": plan,
        "allowed": allowed,
        "sections": {key: bool(allowed and _membership_at_least(plan, minimum)) for key, minimum in minimums.items()},
        "minimums": minimums,
    }


def _match_row_player_ids(row: dict) -> tuple[str, str]:
    p1 = row.get("player1") if isinstance(row.get("player1"), dict) else {}
    p2 = row.get("player2") if isinstance(row.get("player2"), dict) else {}
    return str(p1.get("id") or row.get("player1_id") or ""), str(p2.get("id") or row.get("player2_id") or "")


def match_intelligence_row_authorized(
    filtered_feed: dict, player1_id: str, player2_id: str, *, event_id: str = "", custom_id: str = ""
) -> bool:
    """Return whether the requested match is present in an authorized pick array.

    This prevents a member from calling the enrichment endpoint for arbitrary
    provider player IDs that were never part of their server-filtered offer.
    """
    if not isinstance(filtered_feed, dict):
        return False
    p1, p2 = str(player1_id or ""), str(player2_id or "")
    event_id, custom_id = str(event_id or ""), str(custom_id or "")
    keys = (
        "daily_picks", "top200_picks", "prime_picks", "top_daily_picks", "value_picks",
        "doubles_picks", "ace_picks", "sg_picks", "board_upcoming",
    )
    for key in keys:
        rows = filtered_feed.get(key) if isinstance(filtered_feed.get(key), list) else []
        for row in rows:
            if not isinstance(row, dict):
                continue
            rp1, rp2 = _match_row_player_ids(row)
            if {rp1, rp2} != {p1, p2}:
                continue
            row_event = str(row.get("event_id") or row.get("id") or "")
            row_custom = str(row.get("custom_id") or row.get("customId") or "")
            if event_id and row_event != event_id:
                continue
            if custom_id and row_custom and row_custom != custom_id:
                continue
            return True
    return False


_CLV_INTERNAL_FIELDS = frozenset({'clv_native_identity', 'clv_confirmation_witness'})


def scrub_clv_internal_fields(value):
    """Remove only internal CLV witnesses from a consumer response; copy on write."""
    out = None
    if isinstance(value, dict):
        for key, item in value.items():
            if key in _CLV_INTERNAL_FIELDS:
                if out is None: out = dict(value)
                out.pop(key)
                continue
            clean = scrub_clv_internal_fields(item)
            if clean is not item:
                if out is None: out = dict(value)
                out[key] = clean
    elif isinstance(value, list):
        for i, item in enumerate(value):
            clean = scrub_clv_internal_fields(item)
            if clean is not item:
                if out is None: out = list(value)
                out[i] = clean
    return value if out is None else out


def redact_match_intelligence(payload: dict, detail_access: dict) -> dict:
    """Redact live enrichment fields that belong to locked detail sections.

    The provider/cache payload may be shared internally, but every response is
    filtered for the caller. This makes cache hits obey the same membership
    rules as fresh provider responses.
    """
    out = deepcopy(payload) if isinstance(payload, dict) else {}
    sections = detail_access.get("sections") if isinstance(detail_access, dict) else {}
    statistics_allowed = bool((sections or {}).get("statistics"))
    history_allowed = bool((sections or {}).get("history"))

    statistic_keys = {
        "recent_form", "surface_form", "history_matches", "surface_history_matches",
        "serve_win_pct", "return_win_pct", "serve_quality", "return_quality",
        "aces_per_match", "ace_rate",
    }
    history_keys = {"h2h_wins", "h2h_losses", "h2h_matches"}
    for label in ("player1", "player2"):
        player = out.get(label)
        if not isinstance(player, dict):
            continue
        presentation = player.get("presentation")
        if isinstance(presentation, dict):
            if not statistics_allowed:
                for key in statistic_keys:
                    presentation.pop(key, None)
            if not history_allowed:
                for key in history_keys:
                    presentation.pop(key, None)
    if not history_allowed:
        out.pop("h2h", None)
    return scrub_clv_internal_fields(out)


def _row_id(row: dict) -> tuple[str, str]:
    return (str(row.get("event_id") or row.get("id") or ""), str(row.get("pick") or row.get("selection") or row.get("prediction") or ""))


def _row_probability(row: dict) -> float:
    for key in ("blinq_probability", "probability", "win_probability", "model_probability", "confidence_probability"):
        try:
            value = float(row.get(key))
            return value / 100 if value > 1 else value
        except (TypeError, ValueError):
            continue
    players = [row.get("player1") or {}, row.get("player2") or {}]
    vals=[]
    for player in players:
        try: vals.append(float(player.get("probability")))
        except (TypeError, ValueError): pass
    return max(vals) if vals else 0.0


def _row_odds(row: dict) -> float | None:
    candidates = [row.get("odds"), (row.get("betting") or {}).get("odds")]
    for candidate in candidates:
        try:
            value=float(candidate)
            if value > 1: return value
        except (TypeError, ValueError):
            pass
    return None


def _cap_morning(rows: list[dict], limit: int) -> list[dict]:
    """Cap the morning board only; intraday appends (owner switch) follow it."""
    morning=[row for row in rows if row.get("publication_source")!="intraday"]
    return morning[:limit]+[row for row in rows if row.get("publication_source")=="intraday"]


def _daily_rows(payload: dict) -> list[dict]:
    """Build the public TOP board.

    VALUE has priority over TOP, so any row already qualifying for VALUE is
    removed from the TOP board. PRIME is intentionally *not* merged into TOP. It is published separately as
    the Short Odds category while the same raw pool remains available to the
    internal Comeback LIVE Radar.

    Fallback rows below the core TOP probability floor are public only while the
    board has fewer than the configured minimum number of core picks. Once the
    core board is full, already-published fallback rows stay in the immutable
    publication/result history but are no longer shown in TOP.
    """
    value_ids={_row_id(row) for row in payload.get("value_picks", []) if isinstance(row, dict)}
    out=[]; seen=set()
    rows = payload.get("top_daily_picks", []) if isinstance(payload.get("top_daily_picks"), list) else []
    for row in rows:
        if not isinstance(row, dict):
            continue
        ident=_row_id(row)
        if ident in seen or ident in value_ids:
            continue
        odds=_row_odds(row)
        if odds is None or odds < 1.50:
            continue
        # A published row remains immutable in the ledger and Results, but a
        # newly discovered extreme price/probability inversion must not remain
        # an actionable TOP recommendation in the serving board or Telegram.
        if extreme_winner_price_inversion(_row_probability(row), odds):
            continue
        if post_start_winner_quote(row):
            continue
        if unsubstantiated_high_confidence_winner(row):
            continue
        seen.add(ident)
        out.append(row)

    rule=(payload.get("market_selection") or {}).get("top_daily_rule") or {}
    if rule.get("policy") == "priority_tours_top_v19":
        from .market_selection import _market_card
        from .top_policy import rejection_reasons
        out = [row for row in out if (card := _market_card(row)) is not None
               and not rejection_reasons(card, min_probability=.70,
                   min_depth=max(.80, float(rule.get("min_data_depth", .80))),
                   min_surface=max(5, int(rule.get("min_surface_matches_each", 5))),
                   min_odds=max(1.50, float(rule.get("min_odds", 1.50))))]
        # Preserve the selector's competition/tier order. Old publications and
        # settled results are not mutated by this active-board filter.
        return out
    if rule.get("policy") == "sports_tiered_top5_60_v26":
        # Forward-only 60% TOP rule. Old v25 publications retain 65%.
        return _cap_morning([row for row in out if _row_probability(row) + 1e-12 >= .60], 5)
    if rule.get("policy") == "sports_tiered_top5_65_v25":
        # The serving/member view must preserve the selector's ranked TOP
        # competition order and the owner's new >=65% floor. A legacy
        # three-core fallback would silently hide legitimate TOP picks.
        return _cap_morning([row for row in out if _row_probability(row) + 1e-12 >= .65], 5)
    if rule.get("policy") in {"sports_tiered_top5_60_v23", "sports_tiered_top5_60_v24"}:
        # Historical immutable v23/v24 publications retain the original floor.
        return _cap_morning([row for row in out if _row_probability(row) >= .60], 5)
    if rule.get("policy") == "sports_top3_60_v22":
        return sorted((row for row in out if _row_probability(row) >= .60),
                      key=lambda row: (-_row_probability(row), str(row.get("event_id") or "")))[:3]
    if rule.get("policy") == "evidence_unlimited_top_v21":
        # The selector already proved eligibility for ALL published >=65% rows.
        # The legacy three-core threshold below would silently discard valid
        # 65–68% TOP picks whenever three higher scores exist, even with
        # TOP_LIMIT=None. Keep every validated, distinct, priced item and the
        # published competition-first order; member visibility is capped later
        # by independent server authorization.
        return out
    try:
        core_floor=float(rule.get("core_min_probability",0.68))
        core_floor=core_floor/100 if core_floor>1 else core_floor
        core_minimum=max(1,int(rule.get("fallback_only_if_core_count_below",3)))
    except (TypeError,ValueError):
        core_floor,core_minimum=0.68,3

    core=[row for row in out if _row_probability(row)+1e-12>=core_floor]
    if len(core)>=core_minimum:
        out=core

    out.sort(key=lambda row: (-_row_probability(row), str(row.get("scheduled_at") or row.get("date") or "")))
    return out


def _admin_hub_rule(ui_config: dict | None, tab: str, plan: str) -> tuple[object, bool, bool, bool, str, dict, str] | None:
    """Return the published UI rule while keeping the API as the security boundary.

    `display_state` is ACTIVE / BLURRED / HIDDEN for the whole panel.  A
    blurred panel deliberately returns no sensitive rows; the browser only gets
    a redacted placeholder. `row_overrides` applies to numbered positions in
    the selected daily list and follows the same rule.
    """
    # ADMIN is an operational role, not a membership tier. It must never
    # inherit ROOKIE rules just because the UI config has no `admin` entry.
    if str(plan or "").strip().lower() == "admin": return None
    if not isinstance(ui_config, dict): return None
    hub=((ui_config.get("dashboard") or {}).get("daily_hub") or {})
    if hub.get("enabled") is False: return (0, True, False, False, "first", {}, "hidden")
    cfg=((hub.get("tabs") or {}).get(tab) or {})
    if cfg.get("enabled") is False: return (0, True, False, False, "first", {}, "hidden")
    plans=cfg.get("plans") or {}
    row=plans.get(plan) or plans.get("rookie")
    if not isinstance(row, dict): return None
    display=str(row.get("display_state") or ("active" if row.get("tab_enabled") is not False else "hidden")).lower()
    if display not in {"active", "blurred", "hidden"}: display="active"
    if row.get("tab_enabled") is False or display == "hidden":
        return (0, True, False, False, "first", {}, "hidden")
    visible=row.get("visible_rows", "ALL")
    blur=bool(row.get("blur_remaining", True))
    see_all=bool(row.get("see_all", False))
    selection=str(row.get("selection_mode") or "first").lower()
    if selection not in {"first", "stable_random"}: selection="first"
    # r33 product rule: ROOKIE Short Odds is a stable random daily sample.
    # Older admin-published runtime configs used "first"; migrate those once
    # until the r33 config is published, without changing post-r33 admin choices.
    patch_text=str(ui_config.get("ui_patch") or "")
    patch_match=re.search(r"r(\d+)$", patch_text)
    patch_number=int(patch_match.group(1)) if patch_match else 0
    if tab=="prime" and plan=="rookie" and patch_number<33:
        selection="stable_random"
    overrides=row.get("row_overrides") if isinstance(row.get("row_overrides"), dict) else {}
    overrides={str(k):str(v).lower() for k,v in overrides.items() if str(v).lower() in {"active","blurred","hidden"}}
    if display == "blurred":
        return (0, True, False, True, selection, overrides, display)
    return visible, blur, see_all, True, selection, overrides, display


def _narrow_limit(hard: object, runtime: object) -> object:
    if runtime is None: return hard
    if str(hard).upper()=="ALL": return runtime
    if str(runtime).upper()=="ALL": return hard
    try: return min(max(0,int(hard)), max(0,int(runtime)))
    except (TypeError, ValueError): return hard


def _limit_rows(rows: list, limit: object) -> list:
    if str(limit).upper()=="ALL": return deepcopy(rows)
    try: n=max(0,int(limit))
    except (TypeError, ValueError): n=0
    return deepcopy(rows[:n])


def _access_identity(access: dict) -> str:
    return str(access.get("id") or access.get("user_id") or access.get("uid") or access.get("email") or "anonymous")


def blinq_access_day(now: datetime | None = None, *, start_hour: int = 6) -> str:
    """Return the product betting-day key (Europe/Bratislava, 06:00 boundary)."""
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        raise ValueError("blinq_access_day requires timezone-aware now")
    local = moment.astimezone(ZoneInfo("Europe/Bratislava"))
    boundary = local.replace(hour=int(start_hour), minute=0, second=0, microsecond=0)
    if local < boundary:
        boundary -= timedelta(days=1)
    return boundary.date().isoformat()


def _row_access_key(row: dict) -> str:
    """Stable, non-sensitive identity for one public prediction row."""
    if not isinstance(row, dict):
        return ""
    betting = row.get("betting") if isinstance(row.get("betting"), dict) else {}
    p1 = row.get("player1") if isinstance(row.get("player1"), dict) else {}
    p2 = row.get("player2") if isinstance(row.get("player2"), dict) else {}
    parts = [
        row.get("event_id") or row.get("id") or row.get("match_id") or row.get("custom_id"),
        row.get("market") or row.get("projection_metric") or betting.get("market") or "match_winner",
        row.get("selection_id") or row.get("pick_id") or betting.get("selection_id") or row.get("pick") or row.get("selection") or row.get("prediction"),
        row.get("betting_day") or betting.get("betting_day"),
        p1.get("id") or row.get("player1_id"),
        p2.get("id") or row.get("player2_id"),
        row.get("scheduled_at") or row.get("date") or row.get("start_time") or row.get("start_at"),
    ]
    raw = "|".join(str(value or "").strip() for value in parts)
    if not raw.strip("|"):
        return ""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _stable_order(rows: list, *, access: dict, section: str, day: str | None = None) -> list:
    """Deterministic identity-based fallback order. Durable state is preferred."""
    stamp=day or blinq_access_day()
    seed=f"{_access_identity(access)}|{stamp}|{section}"
    def score(row):
        ident=_row_access_key(row if isinstance(row,dict) else {})
        return hashlib.sha256(f"{seed}|{ident}".encode("utf-8")).hexdigest()
    return sorted(list(rows or []), key=score)


def _stable_random_pool(rows: list, *, access: dict, section: str) -> list:
    """Return the entitlement sampling window for one section.

    ROOKIE/FREE PRIME sampling is constrained to the displayed top five.
    Other stable-random surfaces keep the existing top-10 preview window.
    """
    canonical = "daily" if section == "top_daily" else str(section or "")
    plan = effective_plan(access or {})
    limit = 5 if plan == "rookie" and canonical == "prime" else 10
    source = list(rows or [])
    return source[:min(len(source), limit)]


def _section_allocation(access: dict, section: str):
    allocations=access.get("_daily_allocations") if isinstance(access,dict) else None
    if not isinstance(allocations,dict):
        return None
    key="daily" if section=="top_daily" else str(section or "")
    if key not in allocations:
        return None
    value=allocations.get(key)
    if not isinstance(value,list):
        return []
    return [str(item) for item in value if str(item)]


def _select_authorized_rows(
    rows: list,
    limit: object,
    *,
    access: dict,
    section: str,
    selection_mode: str = "first",
    row_overrides: dict | None = None,
    blur_remaining: bool = False,
) -> tuple[list, list[str]]:
    """Return only authorized rows plus a non-sensitive state for every source slot.

    This is intentionally different from CSS-only blur.  Rows marked BLURRED or
    HIDDEN never enter the response payload.  `slot_states` contains only
    active/blurred/hidden markers so the browser can render locked placeholders.

    Overrides apply to the complete ordered offer, not merely to the default
    visible prefix.  An admin can therefore explicitly SHOW row 7 even when a
    ROOKIE rule normally unlocks only two rows, or BLUR/HIDE any individual row.
    """
    source=list(rows or [])

    all_visible=str(limit).upper() == "ALL"
    if all_visible:
        visible_count=len(source)
    else:
        try: visible_count=max(0,int(limit))
        except (TypeError, ValueError): visible_count=0

    # `stable_random` means random *unlocked positions*, not "shuffle the rows
    # and show the selected rows at the top".  Keep the public offer order and
    # choose deterministic positions per account/day.  Locked rows never enter
    # the payload; only their non-sensitive slot state does.  Restrict the
    # selection pool to the Daily Hub preview (10 rows) so every daily sample is
    # actually visible without requiring SEE ALL.
    random_positions=None
    allocated_keys=None
    if selection_mode == "stable_random" and not all_visible:
        allocated=_section_allocation(access, section)
        if allocated is not None:
            # Durable allocation remains authoritative except when the product
            # rule explicitly narrows ROOKIE PRIME to the ranked top five.
            allocated_keys=set(allocated[:visible_count])
            pool=_stable_random_pool(source,access=access,section=section)
            if effective_plan(access or {}) == "rookie" and str(section or "") == "prime":
                pool_keys={_row_access_key(row) for row in pool}
                allocated_keys={key for key in allocated_keys if key in pool_keys}
                if visible_count > 0 and not allocated_keys and pool:
                    ordered=_stable_order(pool,access=access,section=section)
                    allocated_keys={_row_access_key(row) for row in ordered[:min(visible_count,len(pool))]}
        elif bool(access.get("_daily_allocations_fail_closed")):
            if str(access.get("plan") or "").lower() in {"rookie", "trial"} and visible_count > 0 and source:
                # Keep the FREE sample visible during a metadata read outage.
                # Existing known allocations above always take precedence.
                # Identical account/day/section and offer yield the same row.
                pool=_stable_random_pool(source,access=access,section=section)
                ordered=_stable_order(pool,access=access,section=section)
                allocated_keys={_row_access_key(row) for row in ordered[:min(visible_count,len(pool))]}
            else:
                # Do not invent additional paid-plan allocations while storage
                # is unavailable and their prior assignments are unknown.
                allocated_keys=set()
        elif visible_count > 0 and source:
            # Pure-function fallback for tests/legacy callers. Production feed
            # requests persist the allocation in account metadata first.
            pool=_stable_random_pool(source,access=access,section=section)
            ordered=_stable_order(pool,access=access,section=section)
            allocated_keys={_row_access_key(row) for row in ordered[:min(visible_count,len(pool))]}

    overrides=row_overrides if isinstance(row_overrides,dict) else {}
    allowed=[]; slot_states=[]
    for index,row in enumerate(source, start=1):
        if all_visible:
            base_state="active"
        elif allocated_keys is not None:
            base_state="active" if _row_access_key(row) in allocated_keys else ("blurred" if blur_remaining else "hidden")
        elif random_positions is not None:
            base_state="active" if (index-1) in random_positions else ("blurred" if blur_remaining else "hidden")
        else:
            base_state="active" if index <= visible_count else ("blurred" if blur_remaining else "hidden")
        state=str(overrides.get(str(index),base_state)).lower()
        if state not in {"active","blurred","hidden"}: state=base_state
        slot_states.append(state)
        if state == "active":
            copy=deepcopy(row)
            if isinstance(copy,dict):
                copy["_access_slot"]=index-1
                copy["_access_section"]="daily" if section=="top_daily" else section
            allowed.append(copy)
    return allowed, slot_states


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number


def _board_probability(row: dict) -> float:
    for value in (
        row.get("blinq_probability"),
        (row.get("betting") or {}).get("blinq_probability") if isinstance(row.get("betting"), dict) else None,
        row.get("confidence"),
        row.get("raw_model_confidence"),
    ):
        number = _number(value)
        if number is not None:
            return number / 100.0 if number > 1 else number
    values = []
    for key in ("player1", "player2"):
        player = row.get(key) if isinstance(row.get(key), dict) else {}
        number = _number(player.get("probability"))
        if number is not None:
            values.append(number / 100.0 if number > 1 else number)
    return max(values, default=0.0)


def _board_surface_samples(row: dict) -> tuple[int, int]:
    quality = row.get("quality") if isinstance(row.get("quality"), dict) else {}
    counts = []
    for key in ("player1", "player2"):
        player = quality.get(key) if isinstance(quality.get(key), dict) else {}
        number = _number(player.get("surface_matches"))
        counts.append(max(0, int(number or 0)))
    return counts[0], counts[1]


def _board_row_eligible(row: dict) -> bool:
    if not isinstance(row, dict):
        return False
    surface = str(row.get("surface") or row.get("court_surface") or "").strip().lower()
    if not surface or surface == "unknown":
        return False
    depth = _number(row.get("data_depth"))
    if depth is None:
        depth = _number(row.get("probability_reliability"))
    p1_surface, p2_surface = _board_surface_samples(row)
    return (
        _board_probability(row) >= BOARD_MIN_PROBABILITY
        and (depth or 0.0) >= BOARD_MIN_DATA_DEPTH
        and p1_surface >= BOARD_MIN_SURFACE_MATCHES
        and p2_surface >= BOARD_MIN_SURFACE_MATCHES
    )


def _board_rows(payload: dict, key: str) -> list[dict]:
    rows = payload.get(key) if isinstance(payload.get(key), list) else []
    eligible = [row for row in rows if _board_row_eligible(row)]
    return sorted(
        eligible,
        key=lambda row: (-_board_probability(row), str(row.get("scheduled_at") or row.get("date") or "")),
    )


def _source_rows_for_section(payload: dict, section: str) -> list[dict]:
    section=str(section or "")
    if section in {"daily","top_daily"}:
        return _daily_rows(payload)
    if section=="top200":
        rows=payload.get("top200_picks")
    elif section=="prime":
        rows=payload.get("prime_picks")
    elif section=="value":
        rows=payload.get("value_picks")
    elif section=="doubles":
        rows=payload.get("doubles_picks")
    elif section in {"ace","ace_winner","double_faults"}:
        rows=payload.get("ace_picks")
        market="aces" if section=="ace" else "most_aces" if section=="ace_winner" else "double_faults"
        return [row for row in (rows if isinstance(rows,list) else []) if isinstance(row,dict) and str(row.get("market") or "").strip().lower()==market]
    elif section in {"games","sets"}:
        rows=payload.get("sg_picks")
        return [row for row in (rows if isinstance(rows,list) else []) if isinstance(row,dict) and str(row.get("market") or "").strip().lower()==section]
    elif section=="sg":
        rows=payload.get("sg_picks")
    else:
        rows=[]
    return [row for row in (rows if isinstance(rows,list) else []) if isinstance(row,dict)]


def _member_visible_daily_pick_count(payload: dict) -> int:
    """Count distinct currently authorized offer tips, never global event count.

    This is an offer-side denominator for Results; the immutable result ledger
    remains the only source for settled WIN/LOSS/VOID and ROI.
    """
    seen = set()
    for tab in ("daily", "prime", "value", "doubles", "ace", "ace_winner",
                "double_faults", "games", "sets"):
        for row in _source_rows_for_section(payload, tab):
            if (row.get("ace_winner_issued") is False or
                    row.get("ace_winner_source") == "issued_aces_signal_only" or
                    (tab == "ace_winner" and
                     str(row.get("price_status") or "").lower() == "projection_only")):
                continue
            betting = row.get("betting") if isinstance(row.get("betting"), dict) else {}
            as_publication = {
                "market": row.get("market") or "match_winner",
                "selection_id": row.get("selection_id") or row.get("winner_id")
                or row.get("pick_id") or betting.get("selection_id"),
                "price_contract": row.get("price_contract"),
                "ou_side": row.get("ou_side"),
                "market_line": row.get("market_line"),
            }
            key = _result_contract_identity(row, as_publication)
            if key:
                seen.add(key)
    return len(seen)


def _published_daily_pick_count(payload: dict) -> int:
    """Count actual published picks in all eight markets, without SEE ALL.

    SEE ALL re-lists the same bets and TOP has a legacy duplicate feed key.
    A match can legitimately have different bets (e.g. winner and sets), so
    deduplicate by event + market + selection, not by event alone. Compute this
    from the private serving feed before per-membership row redaction so the
    dashboard count does not change for ROOKIE / PRO accounts.
    """
    seen: set[tuple[str, str, str]] = set()
    for section in (
        "daily", "top200", "prime", "value", "ace", "double_faults",
        "doubles", "games", "sets", "ace_winner",
    ):
        for index, row in enumerate(_source_rows_for_section(payload, section)):
            # An ESÁ leader bridge is only a UI signal backed by an existing
            # issued O/U card. It is NOT a second issued market prediction.
            if row.get("ace_winner_source") == "issued_aces_signal_only":
                continue
            surface = str(row.get("surface") or row.get("court_surface") or "").strip().lower()
            if not surface or surface == "unknown":
                continue  # The dashboard does not publish rows with unknown surface.
            betting = row.get("betting") if isinstance(row.get("betting"), dict) else {}
            event = str(row.get("event_id") or row.get("id") or row.get("match_id") or "").strip()
            market = str(
                row.get("market") or row.get("projection_metric") or betting.get("market")
                or ("match_winner" if section in {"daily", "top200", "prime", "value"} else section)
            ).strip().lower()
            # Distinguish market types on one event while unifying duplicate
            # match-winner offers displayed in TOP and SHORT ODDS / VALUE.
            if market in {"top200", "top", "prime", "value", "daily"}:
                market = "match_winner"
            selection = str(
                row.get("winner_id") or row.get("pick_id") or row.get("selection_id")
                or betting.get("selection_id") or row.get("pick") or row.get("selection")
                or row.get("prediction") or ""
            ).strip().lower()
            key = (event, market, selection) if event else (section, str(index), selection)
            seen.add(key)
    return len(seen)


def entitlement_manifest(access: dict, payload: dict | None = None, ui_config: dict | None = None) -> dict:
    plan = effective_plan(access)
    if plan == "suspended":
        return {"plan": plan, "sections": {}, "results": False, "performance": False, "results_history_hours": 0}
    policy = _POLICY.get(plan, _POLICY["expired"])
    payload = payload or {}
    sections = {}
    canonical_daily = _daily_rows(payload)
    source_map={"daily":canonical_daily, **{section:(payload.get(feed_key) if isinstance(payload.get(feed_key),list) else []) for section,feed_key in SECTION_TO_FEED_KEY.items()}}
    # `top_daily_picks` is a legacy representation of the same public TOP offer.
    # Authorize it from the exact same canonical rows so one daily limit cannot
    # yield two different unlocked TOP picks in a single API response.
    source_map["top_daily"] = canonical_daily
    tab_map={"daily":"daily","top200":"top200","prime":"prime","top_daily":"daily","value":"value","doubles":"doubles","ace":"ace","sg":"games"}
    for section, rows in source_map.items():
        default_limit, hard_see_all = policy.get(section, (0,False))
        runtime_rule=_admin_hub_rule(ui_config, tab_map[section], plan) if section in tab_map else None
        if runtime_rule:
            runtime_limit=runtime_rule[0]
            hard_cap="ALL" if plan in {"elite","legend","goat","admin"} else _RUNTIME_PICK_CAP
            limit=_narrow_limit(hard_cap,runtime_limit)
        else:
            limit=default_limit
        selection_mode=runtime_rule[4] if runtime_rule else ("stable_random" if plan=="rookie" and section in {"daily","prime","top_daily"} else "first")
        row_overrides=runtime_rule[5] if runtime_rule else {}
        display_state=runtime_rule[6] if runtime_rule else "active"
        configured_slots=len(rows) if str(limit).upper()=="ALL" else min(len(rows),max(0,int(limit)))
        blur=runtime_rule[1] if runtime_rule else (str(limit).upper()!="ALL" and configured_slots<len(rows))
        if display_state=="active":
            preview, slot_states=_select_authorized_rows(
                rows, limit, access=access, section=("daily" if section == "top_daily" else section), selection_mode=selection_mode,
                row_overrides=row_overrides, blur_remaining=bool(blur),
            )
        elif display_state=="blurred":
            preview=[]
            slot_states=["blurred"] * len(rows)
        else:
            preview=[]
            slot_states=["hidden"] * len(rows)
        returned=len(preview)
        see_all=(runtime_rule[2] if runtime_rule else hard_see_all) and hard_see_all
        enabled=(runtime_rule[3] if runtime_rule else True)
        sections[section]={"visible_picks":limit,"see_all":bool(see_all),"blur_remaining":bool(blur),"enabled":bool(enabled),"total":len(rows),"returned":returned,"locked_count":max(0,len(rows)-returned),"selection_mode":selection_mode,"display_state":display_state,"slot_states":slot_states,"row_overrides":deepcopy(row_overrides)}
    # ACES and DOUBLE FAULTS share one provider array (`ace_picks`) but are
    # independent public panels. This prevents DF rows from being authorized or
    # counted as ESA merely because they use the same backward-compatible feed.
    ace_source=payload.get(SECTION_TO_FEED_KEY["ace"]) if isinstance(payload.get(SECTION_TO_FEED_KEY["ace"]),list) else []
    for section_name, market_name in (("ace", "aces"), ("ace_winner", "most_aces"), ("double_faults", "double_faults")):
        market_rows=[row for row in ace_source if isinstance(row,dict) and str(row.get("market") or "").strip().lower()==market_name]
        default_limit, hard_see_all=policy.get(section_name, policy.get("ace", (0,False)))
        runtime_rule=_admin_hub_rule(ui_config, section_name, plan)
        # Saved configs before this split have no DOUBLE FAULTS rule. Inherit
        # the ESA rule until Admin publishes a dedicated setting.
        if runtime_rule is None and section_name=="double_faults":
            runtime_rule=_admin_hub_rule(ui_config, "ace", plan)
        if runtime_rule:
            hard_cap="ALL" if plan in {"elite","legend","goat","admin"} else _RUNTIME_PICK_CAP
            limit=_narrow_limit(hard_cap,runtime_rule[0])
        else:
            limit=default_limit
        selection_mode=runtime_rule[4] if runtime_rule else "first"
        row_overrides=runtime_rule[5] if runtime_rule else {}
        display_state=runtime_rule[6] if runtime_rule else "active"
        configured_slots=len(market_rows) if str(limit).upper()=="ALL" else min(len(market_rows),max(0,int(limit)))
        blur=runtime_rule[1] if runtime_rule else (str(limit).upper()!="ALL" and configured_slots<len(market_rows))
        if display_state=="active":
            preview, slot_states=_select_authorized_rows(
                market_rows, limit, access=access, section=section_name, selection_mode=selection_mode,
                row_overrides=row_overrides, blur_remaining=bool(blur),
            )
        elif display_state=="blurred":
            preview=[]; slot_states=["blurred"] * len(market_rows)
        else:
            preview=[]; slot_states=["hidden"] * len(market_rows)
        returned=len(preview)
        see_all=(runtime_rule[2] if runtime_rule else hard_see_all) and hard_see_all
        enabled=(runtime_rule[3] if runtime_rule else True)
        sections[section_name]={
            "visible_picks":limit,"see_all":bool(see_all),"blur_remaining":bool(blur),
            "enabled":bool(enabled),"total":len(market_rows),"returned":returned,
            "locked_count":max(0,len(market_rows)-returned),"selection_mode":selection_mode,
            "display_state":display_state,"slot_states":slot_states,"row_overrides":deepcopy(row_overrides),
        }

    # GAMES and SETS share one provider array (`sg_picks`) but are separate
    # public panels.  Build independent entitlements so Admin can SHOW / BLUR /
    # HIDE and override rows for each panel without leaking the other market.
    sg_source=payload.get(SECTION_TO_FEED_KEY["sg"]) if isinstance(payload.get(SECTION_TO_FEED_KEY["sg"]),list) else []
    for market_name in ("games", "sets"):
        market_rows=[row for row in sg_source if isinstance(row,dict) and str(row.get("market") or "").strip().lower()==market_name]
        default_limit, hard_see_all=policy.get("sg", (0,False))
        runtime_rule=_admin_hub_rule(ui_config, market_name, plan)
        # Old saved configs pre-v7.3.5 have no SETS rule.  Until an admin
        # publishes a dedicated one, inherit the GAMES rule safely.
        if runtime_rule is None and market_name=="sets":
            runtime_rule=_admin_hub_rule(ui_config, "games", plan)
        if runtime_rule:
            hard_cap="ALL" if plan in {"elite","legend","goat","admin"} else _RUNTIME_PICK_CAP
            limit=_narrow_limit(hard_cap,runtime_rule[0])
        else:
            limit=default_limit
        selection_mode=runtime_rule[4] if runtime_rule else "first"
        row_overrides=runtime_rule[5] if runtime_rule else {}
        display_state=runtime_rule[6] if runtime_rule else "active"
        configured_slots=len(market_rows) if str(limit).upper()=="ALL" else min(len(market_rows),max(0,int(limit)))
        blur=runtime_rule[1] if runtime_rule else (str(limit).upper()!="ALL" and configured_slots<len(market_rows))
        if display_state=="active":
            preview, slot_states=_select_authorized_rows(
                market_rows, limit, access=access, section=market_name, selection_mode=selection_mode,
                row_overrides=row_overrides, blur_remaining=bool(blur),
            )
        elif display_state=="blurred":
            preview=[]; slot_states=["blurred"] * len(market_rows)
        else:
            preview=[]; slot_states=["hidden"] * len(market_rows)
        returned=len(preview)
        see_all=(runtime_rule[2] if runtime_rule else hard_see_all) and hard_see_all
        enabled=(runtime_rule[3] if runtime_rule else True)
        sections[market_name]={
            "visible_picks":limit,"see_all":bool(see_all),"blur_remaining":bool(blur),
            "enabled":bool(enabled),"total":len(market_rows),"returned":returned,
            "locked_count":max(0,len(market_rows)-returned),"selection_mode":selection_mode,
            "display_state":display_state,"slot_states":slot_states,"row_overrides":deepcopy(row_overrides),
        }

    board_rows = _board_rows(payload, "upcoming")
    board_enabled = plan in BOARD_PLANS
    runtime_board = None if plan == "admin" else _admin_hub_rule(ui_config, "board", plan)
    if runtime_board is not None:
        board_enabled = board_enabled and bool(runtime_board[3])
    sections["board"] = {
        "visible_picks": "ALL" if board_enabled else 0,
        "see_all": bool(board_enabled),
        "blur_remaining": False,
        "enabled": bool(board_enabled),
        "total": len(board_rows) if board_enabled else 0,
        "returned": len(board_rows) if board_enabled else 0,
        "locked_count": 0,
        "min_probability": BOARD_MIN_PROBABILITY,
        "min_data_depth": BOARD_MIN_DATA_DEPTH,
        "min_surface_matches_each": BOARD_MIN_SURFACE_MATCHES,
        "official_prediction": False,
    }
    results_allowed = _results_access_allowed(ui_config, plan)
    history_hours = _results_history_hours(ui_config, plan) if results_allowed else 0
    result_categories = _allowed_result_categories({"plan": plan, "sections": sections}) if history_hours != 0 else []
    return {
        "plan": plan,
        "daily_pick_count": _published_daily_pick_count(payload),
        "sections": sections,
        "results": bool(results_allowed and history_hours != 0),
        "performance": bool(results_allowed and history_hours is None),
        "results_history_hours": history_hours,
        "result_categories": result_categories,
    }


def build_daily_access_state(
    access: dict,
    payload: dict,
    ui_config: dict | None = None,
    *,
    existing_day: str = "",
    existing_allocations: dict | None = None,
    now: datetime | None = None,
) -> tuple[dict, bool]:
    """Resolve durable stable-random allocations for the current betting day.

    Same-day allocations are monotonic: already selected rows never change, while
    newly published rows may fill still-empty entitlement slots. This keeps a
    ROOKIE/PRO sample stable without permanently locking a user to zero/one picks
    merely because they opened BlinQ before the daily offer finished filling.
    """
    day=blinq_access_day(now)
    same_day=str(existing_day or "")==day and isinstance(existing_allocations,dict)
    sections={}
    if same_day:
        for name,items in existing_allocations.items():
            if isinstance(items,list):
                sections[str(name)] = [str(item) for item in items if str(item)][:20]

    # Compute the published section rules without depending on any prior random
    # allocation. We only use its metadata (mode/limit/display state).
    clean_access={key:value for key,value in (access or {}).items() if not str(key).startswith("_daily_")}
    manifest=entitlement_manifest(clean_access,payload,ui_config)
    changed=False

    for section,meta in (manifest.get("sections") or {}).items():
        canonical="daily" if section=="top_daily" else str(section)
        if not isinstance(meta,dict) or str(meta.get("selection_mode") or "")!="stable_random":
            continue
        if not meta.get("enabled") or str(meta.get("display_state") or "active")!="active":
            continue
        raw_limit=meta.get("visible_picks",0)
        if str(raw_limit).upper()=="ALL":
            continue
        try:
            limit=max(0,int(raw_limit))
        except (TypeError,ValueError):
            limit=0

        rows=_source_rows_for_section(payload,canonical)
        pool=_stable_random_pool(rows, access=access, section=canonical)
        selected=list(sections.get(canonical) or [])
        if effective_plan(access or {}) == "rookie" and canonical == "prime":
            pool_keys={_row_access_key(row) for row in pool}
            migrated=[key for key in selected if key in pool_keys]
            if migrated != selected:
                selected=migrated
                sections[canonical]=list(selected)
                changed=True
        if len(selected)>=limit:
            continue
        seed=f"{_access_identity(access)}|{day}|{canonical}"
        scored=[]
        selected_set=set(selected)
        for row in pool:
            key=_row_access_key(row)
            if not key or key in selected_set:
                continue
            score=hashlib.sha256(f"{seed}|{key}".encode("utf-8")).hexdigest()
            scored.append((score,key))

        before=list(selected)
        for _,key in sorted(scored):
            if key not in selected_set:
                selected.append(key)
                selected_set.add(key)
            if len(selected)>=limit:
                break

        # Persist the section even when still empty so account state remains
        # explicit, but allow future refreshes to fill any remaining slots.
        if canonical not in sections or selected != before:
            sections[canonical]=selected
            changed=True

    state={"day":day,"sections":sections}
    return state,changed


def filter_feed_for_access(payload: dict, access: dict, ui_config: dict | None = None) -> tuple[dict, dict]:
    if not isinstance(payload, dict): raise ValueError("Invalid serving feed root")
    manifest=entitlement_manifest(access,payload,ui_config)
    if manifest["plan"]=="suspended": raise PermissionError("account_suspended")
    # Avoid a second deep copy of the entire serving snapshot on every reload.
    # Results and selected picks are independently copied by the access gates
    # below; keep the unfiltered upcoming list detached for full-access tiers.
    result=dict(payload)
    if manifest["plan"]!="admin":
        result.pop("acca_triple",None)
    if manifest["plan"] in {"elite", "legend", "goat", "admin"}:
        result["upcoming"] = deepcopy(payload.get("upcoming", []))

    # Results are a separate entitlement boundary. Low tiers never receive the
    # full historical array and therefore cannot recover it from the browser.
    history_hours = manifest.get("results_history_hours")
    source_results = payload.get("results") if isinstance(payload.get("results"), list) else []
    result["results"] = _filter_result_history(
        source_results, history_hours,
        allowed_categories=set(manifest.get("result_categories") or []),
    )
    restricted_categories = (
        manifest["plan"] != "admin"
        and set(manifest.get("result_categories") or []) != set(RESULT_CATEGORY_ORDER)
    )
    if history_hours is not None or restricted_categories:
        # Raw performance aggregates contain every historical category.
        # Never leak totals for disabled markets through this alternate API
        # surface; member-facing Results/KPIs use the authorized ledger.
        if "performance" in result:
            result["performance"] = {}
        if "betting_performance" in result:
            result["betting_performance"] = {}
        if "performance_windows" in result:
            result["performance_windows"] = {}
        if "performance_window_summary" in result:
            result["performance_window_summary"] = {}
        if "performance_subgroups" in result:
            result["performance_subgroups"] = {}

    board_enabled = bool(manifest.get("sections", {}).get("board", {}).get("enabled"))
    result["board_upcoming"] = _board_rows(payload, "upcoming") if board_enabled else []
    result["board_results"] = _board_rows(payload, "results") if board_enabled else []
    result["board_meta"] = {
        "official_prediction": False,
        "min_probability": BOARD_MIN_PROBABILITY,
        "min_data_depth": BOARD_MIN_DATA_DEPTH,
        "min_surface_matches_each": BOARD_MIN_SURFACE_MATCHES,
    } if board_enabled else {"official_prediction": False, "locked": True}

    daily_all=_daily_rows(payload)
    daily_ent=manifest["sections"]["daily"]
    daily_allowed,_=_select_authorized_rows(daily_all,daily_ent["visible_picks"],access=access,section="daily",selection_mode=daily_ent.get("selection_mode","first"),row_overrides=daily_ent.get("row_overrides"),blur_remaining=bool(daily_ent.get("blur_remaining"))) if daily_ent.get("display_state")=="active" and daily_ent.get("enabled") else ([],[])
    result["daily_picks"]=daily_allowed
    # Legacy section arrays remain server-filtered by their original hard policy
    # for backward-compatible detail routes. Short Odds (PRIME) is now a public,
    # independently authorized category and is never merged into TOP.
    prime_rows=payload.get(SECTION_TO_FEED_KEY["prime"]) if isinstance(payload.get(SECTION_TO_FEED_KEY["prime"]),list) else []
    prime_ent=manifest["sections"]["prime"]
    result[SECTION_TO_FEED_KEY["prime"]]=_select_authorized_rows(prime_rows,prime_ent["visible_picks"],access=access,section="prime",selection_mode=prime_ent.get("selection_mode","first"),row_overrides=prime_ent.get("row_overrides"),blur_remaining=bool(prime_ent.get("blur_remaining")))[0] if prime_ent.get("display_state")=="active" and prime_ent.get("enabled") else []
    # Legacy `top_daily_picks` must be an alias of the already-authorized TOP
    # selection, never a second independently sampled entitlement surface.
    result[SECTION_TO_FEED_KEY["top_daily"]] = deepcopy(daily_allowed)

    for section,feed_key in SECTION_TO_FEED_KEY.items():
        if section in {"prime","top_daily","ace","sg"}: continue
        rows=payload.get(feed_key)
        if not isinstance(rows,list): continue
        ent=manifest["sections"][section]
        if not ent.get("enabled") or ent.get("display_state")!="active":
            result[feed_key]=[]
            continue
        result[feed_key]=_select_authorized_rows(rows,ent["visible_picks"],access=access,section=section,selection_mode=ent.get("selection_mode","first"),row_overrides=ent.get("row_overrides"),blur_remaining=bool(ent.get("blur_remaining")))[0]

    ace_rows=payload.get(SECTION_TO_FEED_KEY["ace"]) if isinstance(payload.get(SECTION_TO_FEED_KEY["ace"]),list) else []
    authorized_ace=[]
    for section_name, market_name in (("ace", "aces"), ("ace_winner", "most_aces"), ("double_faults", "double_faults")):
        market_rows=[row for row in ace_rows if isinstance(row,dict) and str(row.get("market") or "").strip().lower()==market_name]
        ent=manifest["sections"].get(section_name) or {}
        if not ent.get("enabled") or ent.get("display_state")!="active":
            continue
        selected,_=_select_authorized_rows(
            market_rows,ent.get("visible_picks",0),access=access,section=section_name,
            selection_mode=ent.get("selection_mode","first"),row_overrides=ent.get("row_overrides"),
            blur_remaining=bool(ent.get("blur_remaining")),
        )
        authorized_ace.extend(selected)
    # Preserve old projection rows without a market tag under the legacy ESA
    # permission only; never leak them through the new Double Faults panel.
    unknown_ace=[row for row in ace_rows if isinstance(row,dict) and str(row.get("market") or "").strip().lower() not in {"aces","most_aces","double_faults"}]
    if unknown_ace:
        ent=manifest["sections"].get("ace") or {}
        if ent.get("enabled") and ent.get("display_state")=="active":
            selected,_=_select_authorized_rows(
                unknown_ace,ent.get("visible_picks",0),access=access,section="ace",
                selection_mode=ent.get("selection_mode","first"),row_overrides=ent.get("row_overrides"),
                blur_remaining=bool(ent.get("blur_remaining")),
            )
            authorized_ace.extend(selected)
    result[SECTION_TO_FEED_KEY["ace"]]=authorized_ace

    sg_rows=payload.get(SECTION_TO_FEED_KEY["sg"]) if isinstance(payload.get(SECTION_TO_FEED_KEY["sg"]),list) else []
    authorized_sg=[]
    for market_name in ("games", "sets"):
        market_rows=[row for row in sg_rows if isinstance(row,dict) and str(row.get("market") or "").strip().lower()==market_name]
        ent=manifest["sections"].get(market_name) or {}
        if not ent.get("enabled") or ent.get("display_state")!="active":
            continue
        selected,_=_select_authorized_rows(
            market_rows,ent.get("visible_picks",0),access=access,section=market_name,
            selection_mode=ent.get("selection_mode","first"),row_overrides=ent.get("row_overrides"),
            blur_remaining=bool(ent.get("blur_remaining")),
        )
        authorized_sg.extend(selected)
    # Backward compatibility for older SG rows without an explicit market tag.
    # They remain governed by the legacy SG/GAMES rule and are never exposed
    # merely because the UI cannot classify them.
    unknown_sg=[row for row in sg_rows if isinstance(row,dict) and str(row.get("market") or "").strip().lower() not in {"games","sets"}]
    if unknown_sg:
        ent=manifest["sections"].get("sg") or {}
        if ent.get("enabled") and ent.get("display_state")=="active":
            selected,_=_select_authorized_rows(
                unknown_sg,ent.get("visible_picks",0),access=access,section="sg",
                selection_mode=ent.get("selection_mode","first"),row_overrides=ent.get("row_overrides"),
                blur_remaining=bool(ent.get("blur_remaining")),
            )
            authorized_sg.extend(selected)
    result[SECTION_TO_FEED_KEY["sg"]]=authorized_sg

    if manifest["plan"] not in {"elite","legend","goat","admin"}:
        permitted_ids={str(row.get("event_id") or "") for feed_key in ["daily_picks","top200_picks","prime_picks","top_daily_picks","value_picks","doubles_picks","ace_picks","sg_picks"] for row in result.get(feed_key,[]) if isinstance(row,dict)}
        safe=[]
        for row in payload.get("upcoming",[]):
            if not isinstance(row,dict) or str(row.get("event_id") or "") not in permitted_ids: continue
            copy=deepcopy(row)
            for key in ("winner_id","signals","quality","betting","model_version","winner_wave"): copy.pop(key,None)
            for player_key in ("player1","player2"):
                player=copy.get(player_key)
                if isinstance(player,dict): player.pop("probability",None)
            safe.append(copy)
        result["upcoming"]=safe
    # Results apply exactly the Admin category, limit, per-row override and
    # current per-account selection rules, not just the broad category gate.
    result["results"] = filter_results_for_member_limits(
        result["results"], manifest, access, authorized_feed=result,
        already_detached=True,
    )
    manifest["member_daily_pick_count"] = _member_visible_daily_pick_count(result)
    # Apply the exact issued-day Results gate only after all market arrays have
    # been redacted for this specific account and durable allocations loaded.
    result["results"] = filter_results_for_issued_day(
        result["results"], manifest, authorized_feed=result,
        already_detached=True,
    )
    return result,manifest
