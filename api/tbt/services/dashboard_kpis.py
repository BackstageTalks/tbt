"""Admin-selected public dashboard scalars, without exposing private result windows.

These four global marketing cards are configured by an admin. Only the values
of the selected cards are sent to lower access tiers; raw historical windows,
result rows and alternative KPI values remain subject to existing entitlements.
The live current-day bet count and current accessible TOP odds stay per account
and are calculated from that user's authorized feed on the frontend.
"""
from __future__ import annotations

import math
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any

from .ace_market_price import ace_without_market_odds
from .local_ace_results import local_ace_result_odds

WINDOW_DAYS = (3, 7, 14, 30, 180, 365)
DEFAULT_CARDS = (
    {"metric": "today_picks", "period": "today"},
    {"metric": "model_success", "period": "auto"},
    {"metric": "avg_odds", "period": "today"},
    {"metric": "results_roi", "period": "30"},
)
ALLOWED_PERIODS = {
    "today_picks": {"today"},
    "model_success": {"auto", *(str(day) for day in WINDOW_DAYS)},
    "avg_odds": {"today", "auto", *(str(day) for day in WINDOW_DAYS)},
    "winner_avg_odds": {"auto", *(str(day) for day in WINDOW_DAYS)},
    "auto_success": {"auto"},
    "auto_avg_odds": {"auto"},
    "auto_roi": {"auto"},
    "auto_yield_units": {"auto"},
    "roi": {"auto", *(str(day) for day in WINDOW_DAYS)},
    "yield_units": {"auto", *(str(day) for day in WINDOW_DAYS)},
    "winner_roi": {"auto", *(str(day) for day in WINDOW_DAYS)},
    "winner_yield_units": {"auto", *(str(day) for day in WINDOW_DAYS)},
    "results_roi": {"auto", "all", *(str(day) for day in WINDOW_DAYS)},
    "results_yield_units": {"auto", "all", *(str(day) for day in WINDOW_DAYS)},
    "results_success": {"auto", "all", *(str(day) for day in WINDOW_DAYS)},
    "results_top_success": {"auto", "all", *(str(day) for day in WINDOW_DAYS)},
    "results_avg_odds": {"auto", "all", *(str(day) for day in WINDOW_DAYS)},
}


def normalize_cards(ui_config: dict | None) -> list[dict[str, str]]:
    """Tolerate absent legacy runtime config; never trust unrecognized metrics."""
    dashboard = ui_config.get("dashboard") if isinstance(ui_config, dict) else None
    supplied = dashboard.get("kpi_cards") if isinstance(dashboard, dict) else None
    # Published Azure settings may still contain the historical three slots.
    # Preserve those choices and append the fourth default without resetting UI.
    if not isinstance(supplied, list) or len(supplied) not in (3, 4):
        return [dict(card) for card in DEFAULT_CARDS]
    result = []
    for slot in range(len(DEFAULT_CARDS)):
        raw = supplied[slot] if slot < len(supplied) else None
        metric = raw.get("metric") if isinstance(raw, dict) else None
        period = str(raw.get("period") or "") if isinstance(raw, dict) else ""
        if not isinstance(metric, str) or metric not in ALLOWED_PERIODS or period not in ALLOWED_PERIODS[metric]:
            result.append(dict(DEFAULT_CARDS[slot]))
        else:
            result.append({"metric": metric, "period": period})
    return result


def _finite(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None



# Mirror the public Results table rather than the winner-model ledger or the
# financial-only betting window. Results counts graded projection-only Aces,
# DF, Sets and Games in its W/L record even when they have no genuine odds.
_RESULTS_SECTIONS = { "top_daily", "prime", "value", "doubles", "ace", "ace_winner", "double_faults", "sets", "games"}
_PROJECTION_MARKETS = {"aces", "most_aces", "double_faults", "sets", "games"}
_VOID_STATUSES = {
    "void", "push", "cancelled", "canceled", "postponed", "walkover",
    "walk over", "w/o", "retired", "ret", "abandoned", "interrupted",
    "suspended", "no_action",
}


def _result_datetime(raw: Any) -> datetime | None:
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def _result_identity(row: dict, publication: dict, index: int) -> str:
    """Match canonicalResultPublicationKey in the public Results browser."""
    event = str(row.get("event_id") or row.get("id") or row.get("match_id") or "").strip()
    market = str(publication.get("market") or "match_winner").strip().lower()
    scope = str(publication.get("projection_scope") or "").strip().lower()
    metric = str(publication.get("projection_metric") or "").strip().lower()
    selection = str(publication.get("selection_id") or publication.get("selection") or "").strip().lower()
    contract = ""
    if str(publication.get("price_contract") or "").lower() == "player_total_ou":
        side = str(publication.get("ou_side") or "").lower()
        line = str(publication.get("market_line") or "")
        contract = f"::{side}::{line}"
    if event and selection:
        return f"{event}::{market}::{scope}::{metric}::{selection}{contract}"
    def normalize_name(value: Any) -> str:
        folded = unicodedata.normalize("NFKD", str(value or ""))
        return re.sub(r"[^a-zA-Z0-9]+", " ", "".join(ch for ch in folded if not unicodedata.combining(ch))).strip().lower()
    p1, p2 = row.get("player1") or {}, row.get("player2") or {}
    players = "::".join(sorted(filter(None, (
        normalize_name(p1.get("id") or p1.get("name")),
        normalize_name(p2.get("id") or p2.get("name")),
    ))))
    scheduled = str(row.get("scheduled_at") or "").strip()
    if (scheduled or players) and selection:
        return f"{scheduled}::{players}::{market}::{scope}::{metric}::{selection}{contract}"
    return str(publication.get("selection_key") or publication.get("publication_key") or f"{scheduled}::{players}::{publication.get('section') or ''}::{selection or index}")


def _result_outcome(publication: dict) -> str:
    result = publication.get("result") or {}
    raw = str(
        result.get("status") or result.get("outcome") or result.get("settlement")
        or result.get("result") or ""
    ).strip().lower()
    if result.get("void") is True or result.get("is_void") is True or raw in _VOID_STATUSES:
        return "void"
    if result.get("correct") is True:
        return "win"
    if result.get("correct") is False:
        return "loss"
    return "pending"


def published_results_metrics(feed: dict, period: str, category: str = "all",
                              *, now: datetime | None = None,
                              _scan_cache: dict | None = None) -> dict:
    """Use exactly the available public Results rows, including the 1000-row cap.

    Category=all covers all eight actual published product sections and
    statistical projections; TOP selects only top_daily before deduplication.
    Returned hit rate and average quote mirror localResultMetrics in the UI.
    """
    if period != "all" and period not in {str(day) for day in WINDOW_DAYS}:
        raise ValueError("Unsupported Results dashboard period")
    if category not in {"all", "top_daily", "winners"}:
        raise ValueError("Unsupported Results dashboard category")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("Results dashboard clock must have a timezone")
    cutoff = None if period == "all" else now.astimezone(timezone.utc) - timedelta(days=int(period))
    # Request-local memoization: automatic KPI comparisons scan the same
    # authorized ledger over several windows, but its rows cannot change
    # during this calculation. No global cache or account state is retained.
    memo = _scan_cache if _scan_cache is not None else {}
    dates = memo.setdefault("row_dates", {})
    issued_dates = memo.setdefault("issued_dates", {})
    identities = memo.setdefault("identities", {})
    outcomes = memo.setdefault("outcomes", {})
    unique: dict[str, dict] = {}
    for row in feed.get("results") or []:
        if not isinstance(row, dict):
            continue
        row_id = id(row)
        if row_id not in dates:
            dates[row_id] = _result_datetime(row.get("scheduled_at"))
        scheduled = dates[row_id]
        if cutoff is not None and (scheduled is None or scheduled < cutoff):
            continue
        for index, p in enumerate(row.get("market_publications") or []):
            if not isinstance(p, dict) or not isinstance(p.get("result"), dict) or p.get("excluded_reason"):
                continue
            if not p.get("issued_at") and p["result"].get("runtime_source") != "match_status_snapshot":
                continue
            section = str(p.get("section") or "").strip().lower()
            market = str(p.get("market") or "").strip().lower()
            if section not in _RESULTS_SECTIONS and market not in {"aces", "double_faults"}:
                continue
            if category == "top_daily" and section != "top_daily":
                continue
            if category == "winners" and (market != "match_winner" or section == "doubles"
                                            or str(row.get("prediction_family") or "").lower() == "doubles"):
                continue
            pub_id = id(p)
            if pub_id not in outcomes:
                outcomes[pub_id] = _result_outcome(p)
            outcome = outcomes[pub_id]
            if outcome == "pending":
                continue
            identity_id = (row_id, index)
            if identity_id not in identities:
                identities[identity_id] = _result_identity(row, p, index)
            key = identities[identity_id]
            prior = unique.get(key)
            if pub_id not in issued_dates:
                issued_dates[pub_id] = _result_datetime(p.get("issued_at"))
            issued = issued_dates[pub_id]
            if prior is None or (
                issued is not None and
                (prior["_issued"] is None or issued < prior["_issued"])
            ):
                unique[key] = {"publication": p, "row": row, "_issued": issued, "_outcome": outcome}
    wins = losses = odds_count = 0
    odds_sum = 0.0
    staked = profit = 0.0
    stake_count = 0
    for entry in unique.values():
        p = entry["publication"]
        outcome = entry["_outcome"]
        if outcome == "void":
            continue
        if outcome == "win":
            wins += 1
        elif outcome == "loss":
            losses += 1
        else:
            continue
        if ace_without_market_odds(p):
            continue  # counted in the hit rate above, never priced
        local = local_ace_result_odds(entry["row"], p)
        status = str(p.get("price_status") or "").strip().lower()
        market = str(p.get("market") or "").strip().lower()
        priced = status == "priced_projection" if market in _PROJECTION_MARKETS else status in {"", "priced", "priced_projection"}
        quote = local if local is not None else _finite(p.get("odds"))
        if (priced or local is not None) and quote is not None and quote > 1:
            odds_sum += quote
            odds_count += 1
            if str(p.get("section") or "").strip().lower() == "prime":
                continue
            if local is not None:
                staked += 1
                profit += local - 1 if outcome == "win" else -1
                stake_count += 1
                continue
            result = p.get("result") or {}
            stake, gain = _finite(result.get("staked_units")), _finite(result.get("profit_units"))
            if stake is not None and stake > 0 and gain is not None:
                staked += stake
                profit += gain
                stake_count += 1
    total = wins + losses
    return {
        "wins": wins, "losses": losses, "sample": total,
        "hit_rate": wins / total if total else None,
        "avg_odds": odds_sum / odds_count if odds_count else None,
        "odds_sample": odds_count,
        "staked_units": staked, "profit_units": profit,
        "roi": profit / staked if staked > 0 else None,
        "stake_count": stake_count,
    }


# Keep the original financial categories for backward-compatible saved admin
# configs. The new Results finance metrics use precisely the same capped,
# deduplicated ledger rows as the public Results table.
RESULTS_METRICS = {
    "results_success": ("all", "hit_rate"),
    "results_top_success": ("top_daily", "hit_rate"),
    "results_avg_odds": ("all", "avg_odds"),
    "winner_avg_odds": ("winners", "avg_odds"),
    "results_roi": ("all", "roi"),
    "results_yield_units": ("all", "profit_units"),
    "winner_roi": ("winners", "roi"),
    "winner_yield_units": ("winners", "profit_units"),
}
# Auto compares both independent source calculations (and all their periods).
AUTO_COMPARISONS = {
    "auto_success": ("model_success", "results_success"),
    "auto_avg_odds": ("winner_avg_odds", "results_avg_odds"),
    "auto_roi": ("winner_roi", "results_roi"),
    "auto_yield_units": ("winner_yield_units", "results_yield_units"),
}
AUTO_DAYS = WINDOW_DAYS


def _metric_window_value(feed: dict, metric: str, period: str,
                         cache: dict, *, now: datetime | None = None) -> tuple[float | None, int]:
    if feed.get("test_result_exclusions_active") and metric in {"avg_odds", "roi", "yield_units"}:
        # Frozen betting windows include admin-marked test bets. Recalculate
        # only the requested public metric from already-filtered Results;
        # retain model_success, which has a separate winner-model population.
        category = "top_daily" if metric == "avg_odds" else "all"
        key = (period, category)
        if key not in cache:
            # Share only parsed metadata within this one KPI invocation.
            scan_cache = cache.setdefault(("_request", "result_scan"), {})
            cache[key] = published_results_metrics(
                feed, period, category, now=now, _scan_cache=scan_cache,
            )
        stats = cache[key]
        field = {"avg_odds": "avg_odds", "roi": "roi", "yield_units": "profit_units"}[metric]
        sample = stats["odds_sample"] if metric == "avg_odds" else stats["stake_count"]
        return (_finite(stats[field]) if sample > 0 else None), sample
    if metric in RESULTS_METRICS:
        category, field = RESULTS_METRICS[metric]
        key = (period, category)
        if key not in cache:
            # Share only parsed metadata within this one KPI invocation.
            scan_cache = cache.setdefault(("_request", "result_scan"), {})
            cache[key] = published_results_metrics(
                feed, period, category, now=now, _scan_cache=scan_cache,
            )
        stats = cache[key]
        # A zero-profit portfolio is valid if it contains settled real stakes.
        size = stats["stake_count"] if field in {"roi", "profit_units"} else (
            stats["odds_sample"] if field == "avg_odds" else stats["sample"]
        )
        return (_finite(stats[field]) if size > 0 else None), size
    window = (feed.get("performance_windows") or {}).get(period) or {}
    model = window.get("model") or {}
    betting = window.get("betting") or {}
    if metric == "model_success":
        n = int(model.get("n") or 0)
        return (_finite(model.get("accuracy")) if n > 0 else None), n
    if metric == "avg_odds":
        top = (betting.get("sections") or {}).get("top_daily") or {}
        n = int(top.get("n") or 0)
        return (_finite(top.get("avg_odds")) if n > 0 else None), n
    if metric in {"roi", "yield_units"}:
        overall = betting.get("overall") or {}
        stake = _finite(overall.get("staked_units")) or 0.0
        field = "roi" if metric == "roi" else "profit_units"
        return (_finite(overall.get(field)) if stake > 0 else None), int(overall.get("n") or 0)
    return None, 0


def _auto_best(feed: dict, metric: str, cache: dict,
               *, now: datetime | None = None) -> tuple[float | None, str | None, int]:
    periods = [str(d) for d in AUTO_DAYS]
    if metric in RESULTS_METRICS:
        periods.append("all")
    eligible = []
    for period in periods:
        value, sample = _metric_window_value(feed, metric, period, cache, now=now)
        if value is not None and sample > 0:
            eligible.append((value, sample, period))
    if eligible:
        # Maximize the actual KPI, not the category; deterministic ties prefer
        # more observations, then longer periods, then ALL. Do not promote empty
        # or fabricated 0%/0u samples to a winning candidate.
        value, n, period = max(eligible, key=lambda row: (row[0], row[1],
            9999 if row[2] == "all" else int(row[2])))
        return value, period, n
    return None, None, 0


def _auto_across_sources(feed: dict, metric: str, cache: dict,
                         *, now: datetime | None = None) -> tuple[float | None, str | None, str | None, int]:
    """Choose maximum KPI value across the winner and Results sources and horizons."""
    if metric not in AUTO_COMPARISONS:
        return None, None, None, 0
    candidates = []
    for source in AUTO_COMPARISONS[metric]:
        periods = [str(day) for day in AUTO_DAYS]
        if source in RESULTS_METRICS and RESULTS_METRICS[source][0] == "all":
            periods.append("all")
        for period in periods:
            value, sample = _metric_window_value(feed, source, period, cache, now=now)
            if value is not None and sample > 0:
                duration = 9999 if period == "all" else int(period)
                candidates.append((value, sample, duration, source, period))
    if not candidates:
        return None, None, None, 0
    value, sample, _, source, period = max(candidates)
    return value, source, period, sample


# Eight independent publication sources; 'see_all' is an aggregate UI view
# rather than a separate market. Legacy configs lacking the switch opt in.
_STATS_TAB_TO_SECTION = {
    "daily": "top_daily",
    "prime": "prime",
    "value": "value",
    "ace": "ace",
    "double_faults": "double_faults",
    "doubles": "doubles",
    "games": "games",
    "sets": "sets",
}
_STATS_MARKET_FALLBACK = {
    "aces": "ace",
    "double_faults": "double_faults",
    "sets": "sets",
    "games": "games",
}


def _excluded_stats_sections(ui_config: dict | None) -> set[str]:
    dashboard = ui_config.get("dashboard") if isinstance(ui_config, dict) else None
    hub = dashboard.get("daily_hub") if isinstance(dashboard, dict) else None
    tabs = hub.get("tabs") if isinstance(hub, dict) else None
    if not isinstance(tabs, dict):
        return set()
    return {
        section for tab_id, section in _STATS_TAB_TO_SECTION.items()
        if isinstance(tabs.get(tab_id), dict)
        and (
            tabs[tab_id].get("enabled") is False
            or tabs[tab_id].get("exclude_from_stats") is True
        )
    }


def admin_dashboard_kpi_config(ui_config: dict | None) -> dict:
    """Bind the saved Admin configuration to the scalars served in this feed.

    Include presentation switches so edits in the editor cannot accidentally
    consume a stale publication; keep this metadata out of member responses.
    """
    raw = ui_config.get("dashboard") if isinstance(ui_config, dict) else None
    dashboard = raw if isinstance(raw, dict) else {}
    cards = normalize_cards(ui_config)
    captions = dashboard.get("kpi_period_visibility")
    if not isinstance(captions, list) or len(captions) != len(cards) or not all(
        type(item) is bool for item in captions
    ):
        captions = [
            dashboard.get("show_roi_period") is not False
            and (index == 3 or card["metric"] in {"roi", "winner_roi", "results_roi", "auto_roi"})
            for index, card in enumerate(cards)
        ]
    # Mirror the editor's effective switches, including the independent Viac
    # es tab. The actual KPI selection/settlement formula remains untouched.
    excluded = _excluded_stats_sections(ui_config)
    hub = dashboard.get("daily_hub")
    tabs = hub.get("tabs") if isinstance(hub, dict) else None
    ace_winner = tabs.get("ace_winner") if isinstance(tabs, dict) else None
    if isinstance(ace_winner, dict) and (
        ace_winner.get("enabled") is False or ace_winner.get("exclude_from_stats") is True
    ):
        excluded.add("ace_winner")
    return {
        "cards": cards,
        "fourth_card_enabled": dashboard.get("fourth_card_enabled") is not False,
        "captions": captions,
        "shared_home_kpis": dashboard.get("shared_home_kpis") is True,
        "excluded_sections": sorted(excluded),
    }


def selected_dashboard_cards(feed: dict, ui_config: dict | None, *, now: datetime | None = None) -> list[dict]:
    """Return four configured scalar values (including legacy 3-slot settings).

    Each market's independent STATS exclusion (or global OFF) gates its
    publications *before* cross-market deduplication. This changes only the
    computed sample; Results history and other published markets stay intact.
    """
    excluded = _excluded_stats_sections(ui_config)
    if excluded:
        rows = []
        for row in feed.get("results") or []:
            if not isinstance(row, dict) or not isinstance(row.get("market_publications"), list):
                rows.append(row)
                continue
            original = row["market_publications"]
            retained = [
                p for p in original
                if not (
                    isinstance(p, dict)
                    and (
                        str(p.get("section") or "").strip().lower()
                        or _STATS_MARKET_FALLBACK.get(str(p.get("market") or "").strip().lower(), "")
                    ) in excluded
                )
            ]
            rows.append({**row, "market_publications": retained} if len(retained) != len(original) else row)
        feed = {**feed, "results": rows}
    output = []
    cache: dict[tuple[str, str], dict] = {}
    best = feed.get("dashboard_model_success") or {}
    dashboard = ui_config.get("dashboard") if isinstance(ui_config, dict) else None
    fourth_enabled = dashboard.get("fourth_card_enabled") is not False if isinstance(dashboard, dict) else True
    cards = normalize_cards(ui_config)
    for card in (cards if fourth_enabled else cards[:3]):
        metric, period = card["metric"], card["period"]
        value = None
        selected_period = None
        sample = 0
        selected_source = None
        if metric == "today_picks" or metric == "avg_odds" and period == "today":
            # Always calculated from the authorized current offer on the client.
            pass
        elif metric in AUTO_COMPARISONS:
            value, selected_source, selected_period, sample = _auto_across_sources(
                feed, metric, cache, now=now
            )
        elif period == "auto":
            value, selected_period, sample = _auto_best(feed, metric, cache, now=now)
            # Compatibility with old feeds where the aggregate auto sample is
            # available but individual windows have not yet been rebuilt.
            if metric == "model_success" and value is None:
                value = _finite(best.get("accuracy") if isinstance(best, dict) else None)
        else:
            value, sample = _metric_window_value(feed, metric, period, cache, now=now)
        output.append({**card, "value": value, **({"selected_period": selected_period,
            "sample": sample, **({"selected_source": selected_source} if selected_source else {})}
            if period == "auto" else {})})
    return output
