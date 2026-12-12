"""Budget, freshness and source reporting for new morning winner quotes."""
from datetime import timedelta
from decimal import Decimal
from enum import Enum

from tbt.errors import ProviderError
from tbt.services.match_winner_quote import MAX_PRICE_AGE, aware_time


def reserved_for_winners(limit):
    return min(400, max(0, limit // 3))


def stale(quote, now):
    stamp = aware_time(quote.get("odds_price_at"))
    return stamp is None or not timedelta(0) <= now - stamp <= MAX_PRICE_AGE


def operationally_stale(quote, now):
    # Preserve the existing refresh schedule independently of source-time diagnostics.
    stamp = aware_time(quote.get("odds_price_at")) or aware_time(quote.get("captured_at"))
    return stamp is None or not timedelta(0) <= now - stamp <= MAX_PRICE_AGE


class OddsSourceStatus(str, Enum):
    OK = "ok"
    CONFLICT = "conflict"
    STALE = "stale"
    MISSING = "missing"
    DISABLED = "propline_skipped_disabled"
    CAP = "propline_skipped_event_cap"
    BUDGET = "propline_skipped_budget"
    OUTAGE = "propline_skipped_outage"


def odds_source_status(row, reference, now, skip=None):
    bet = row.get("betting") or {}
    price = bet.get("odds")
    if (bet.get("market") != "match_winner" or bet.get("provider_id") not in (1, 2)
            or not isinstance(price, (int, float)) or not 1 < price < float("inf")):
        return skip or OddsSourceStatus.MISSING
    if stale(bet, now):
        return OddsSourceStatus.STALE
    if bet["provider_id"] == 1 and reference and not stale({"odds_price_at": reference.get("odds_price_at")}, now):
        other = reference["by_player_id"].get(str(bet.get("selection_id")))
        if isinstance(other, (int, float)) and 1 < other < float("inf"):
            if abs(Decimal(str(price)) - Decimal(str(other))) > Decimal("0.10"):
                return OddsSourceStatus.CONFLICT
    return OddsSourceStatus.OK


def winner_status_counts(rows, references, day, now, skips, default_skip, pre_refresh_priced):
    from tbt.services.market_selection import _belongs_to_public_offer_day
    candidates = {str(r["event_id"]): r for r in rows if r.get("event_id")
                  and (not day or _belongs_to_public_offer_day(r, day))}
    counts = dict.fromkeys((status.value for status in OddsSourceStatus), 0)
    for event, row in candidates.items():
        skip = skips.get(event, default_skip)
        fallback = OddsSourceStatus("propline_skipped_" + skip) if skip else None
        if event in pre_refresh_priced and not row.get("betting"):
            fallback = OddsSourceStatus.STALE
        status = odds_source_status(row, references.get(event), now, fallback)
        counts[status.value] += 1
    return counts


def source_summary(rows, primary_report, top, references):
    day = (primary_report or {}).get("betting_day")
    from tbt.services.market_selection import _belongs_to_public_offer_day
    candidates = {r["event_id"]: r for r in rows if r.get("event_id")
                  and (not day or _belongs_to_public_offer_day(r, day))}
    counts = dict(primary=0, propline_median=0, none=0)
    warnings = []
    for row in candidates.values():
        bet = row.get("betting") or {}
        if bet.get("market") == "match_winner" and bet.get("provider_id") == 1:
            counts["primary"] += 1
        elif bet.get("market") == "match_winner" and bet.get("provider_id") == 2 and bet.get("odds_market_median"):
            counts["propline_median"] += 1
        else:
            counts["none"] += 1
    priced = counts["primary"] + counts["propline_median"]
    if not candidates or counts["primary"] < .2 * len(candidates):
        warnings.append("primary coverage below 20%")
    if priced and counts["propline_median"] > .8 * priced:
        warnings.append("PropLine above 80% of priced events")
    if not top:
        warnings.append("zero TOP picks")
    comparable = 0
    for row in top:
        ref = references.get(str(row.get("event_id"))) or {}
        price = (row.get("betting") or {}).get("odds")
        selected = (row.get("betting") or {}).get("selection_id")
        median = (ref.get("by_player_id") or {}).get(str(selected))
        if isinstance(price, (int, float)) and isinstance(median, (int, float)) and median > 1:
            comparable += 1
            if abs(price / median - 1) > .20 + 1e-12 and "TOP differs from market median by over 20%" not in warnings:
                warnings.append("TOP differs from market median by over 20%")
    if top and comparable < len(top):
        warnings.append("TOP market median coverage incomplete")
    return {"events": len(candidates), **counts, "top": len(top), "top_compared": comparable, "alerts": warnings}

def refresh_stale_primary(provider, rows, ledger, prior_feed, now, *, clock, reject_counts=None, totals=None):
    from tbt.services.match_winner_quote import frozen_winner_events
    from tbt.services.market_selection import attach_match_winner_market, extract_match_winner_odds
    frozen = frozen_winner_events(ledger, prior_feed)
    out = []
    if totals is None:
        totals = {}
    totals.update(attempts=0, withheld=0, call_errors=0)
    original_limit = provider.request_limit
    before = provider.request_count
    provider.request_limit = min(original_limit, before + 150)
    try:
        for row in rows:
            bet = row.get("betting") or {}
            event = str(row.get("event_id") or "")
            if event in frozen or bet.get("provider_id") != 1 or not operationally_stale(bet, now):
                out.append(row)
                continue
            clean = dict(row)
            clean.pop("betting", None)
            clean.pop("match_winner_market", None)
            start = aware_time(row.get("scheduled_at"))
            if start and start > clock() and provider.request_count < provider.request_limit:
                try:
                    totals["attempts"] += 1
                    try:
                        payload = provider.event_odds(event, provider_id=1)
                    except (ProviderError, RuntimeError, OSError, ValueError):
                        totals["call_errors"] += 1
                        raise
                    reasons = set()
                    market = extract_match_winner_odds(
                        payload, row["player1"]["name"], row["player2"]["name"], reject_reasons=reasons
                    )
                    captured = clock()
                    if market and captured < start and not operationally_stale(dict(market, captured_at=captured.isoformat()), captured):
                        clean = attach_match_winner_market(clean, market, captured_at=captured, provider_id=1,
                                                           betting_day=bet.get("betting_day"))
                    elif reject_counts is not None:
                        codes = {reason.value for reason in reasons}
                        if captured >= start:
                            codes.add("collected_after_start")
                        elif market:
                            codes.add("source_stale")
                        for code in codes:
                            reject_counts[code] = reject_counts.get(code, 0) + 1
                except (ProviderError, RuntimeError, OSError, ValueError):
                    pass
            if not clean.get("betting"):
                totals["withheld"] += 1
            out.append(clean)
    finally:
        provider.request_limit = original_limit
    return out


def public_counts(report, keys):
    if not isinstance(report, dict):
        return {}
    return {key: report[key] for key in keys
            if type(report.get(key)) is int and report[key] >= 0}


def public_odds_report(report):
    from tbt.providers.native_winner import WinnerRejectReason

    report = report or {}
    counts = public_counts(report, ("candidates", "eligible_candidates", "odds_requested",
                                    "odds_available", "odds_unavailable", "errors",
                                    "provider_call_attempts", "cache_hits", "skipped_budget"))
    counts["primary_winner_reject_reasons"] = public_counts(
        report.get("primary_winner_reject_reasons"), [reason.value for reason in WinnerRejectReason])
    return counts


def public_refresh_report(report):
    counts = public_counts(report, ("requests", "upcoming", "top200", "daily", "prime",
                                    "value", "ace", "sg", "doubles", "settled"))
    counts["odds"] = public_odds_report(report.get("odds"))
    counts["ace_winner"] = public_counts(report.get("ace_winner"), (
        "selected", "presented", "fresh_published", "ledger_quarantined"))
    counts["row_quarantine"] = public_counts(report.get("row_quarantine"), ("count",))
    doubles = report.get("doubles_model") or {}
    if doubles.get("model") and doubles.get("selection"):
        model, selection = doubles["model"], doubles["selection"]
        counts["doubles_filters"] = {
            **public_counts(model, ("upcoming_seen", "prediction_candidates")),
            "model_rejected": public_counts(model.get("rejected"), ("history_gate", "identity", "members", "history", "depth")),
            "selection_rejected": public_counts(selection.get("rejected"), ("no_match_winner_odds", "invalid_price", "probability", "odds")),
            **public_counts(selection, ("selected",)),
        }
    fortuna = report.get("fortuna_aces_attachment")
    if isinstance(fortuna, dict):
        status = fortuna.get("source_status")
        summary = {"source_status": status if isinstance(status, str) and status in (
            "loaded", "not_checked_no_candidates", "no_evening_snapshot",
            "invalid_source", "invalid_directory", "invalid_latest_snapshot",
        ) else "unavailable"}
        if summary["source_status"] == "loaded":
            summary.update(public_counts(fortuna, ("eligible_events", "eligible_exact_pairs",
                                                    "matched_aces")))
        counts["fortuna_aces_attachment"] = summary
    return counts
