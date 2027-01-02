"""Owner-requested TEN player Aces O/U quote policy, default OFF.

Preserve the real, exact native API price and use Pulse only as display
confirmation. No new prediction model, API request, local synthetic price,
retroactive issue or change to other markets. Existing issuance guards remain.
"""
from datetime import datetime
import os

from ace_working_odds import verified_ace_odds
from tbt.services.projection_odds import _is_dfs_book


def enabled(env=None):
    source = os.environ if env is None else env
    return str(source.get("TBT_ACES_API_PRICE_ONLY", "")).strip().lower() == "true"


def _ace(row):
    return str(row.get("market") or "").strip().lower() == "aces"


def _stamp(raw):
    try:
        d = datetime.fromisoformat(str(raw or "").replace("Z", "+00:00"))
        return d if d.tzinfo is not None else None
    except (ValueError, TypeError):
        return None


def _valid_api_quote(row, now):
    if (str(row.get("odds_source") or "").lower() not in ("rapidapi", "propline")
            or _is_dfs_book(row.get("odds_bookmaker"))
            or row.get("price_contract") != "player_total_ou"
            or verified_ace_odds(row) is None):
        return False
    captured, scheduled = _stamp(row.get("captured_at")), _stamp(row.get("scheduled_at"))
    selection = str(row.get("selection_id") or "")
    ids = [str((row.get(side) or {}).get("id") or "") for side in ("player1", "player2")]
    # Existing provider attachment proves market/line and source. Recheck the
    # published contract's scope and timestamps; don't invent missing identity.
    return bool(captured and scheduled and captured <= now < scheduled
                and captured < scheduled and row.get("event_id")
                and all(ids) and ids[0] != ids[1] and selection in ids)


def filter_new_aces(rows, issued_event_ids, now):
    """Only new Aces are subject to the new quote rule, never old ledger rows."""
    issued = {str(event_id) for event_id in issued_event_ids}
    out = []
    report = dict(api_qualified=0, no_verified_api_price=0, prior_issued_retained=0)
    for row in rows or []:
        if not _ace(row):
            out.append(row)
        elif str(row.get("event_id") or "") in issued:
            # Existing freeze/ledger path restores the original issued contract.
            report["prior_issued_retained"] += 1
            out.append(row)
        elif _valid_api_quote(row, now):
            report["api_qualified"] += 1
            out.append(row)
        else:
            report["no_verified_api_price"] += 1
    return out, report


def apply_sk_without_ace_replacement(apply, rows, links, predictions, select, now, *, confirmation_only=False):
    """Preserve Aces before SK pricing; keep all other markets' old selection."""
    if not confirmation_only:
        return apply(rows, links, predictions, select, now)
    ace_rows = [row for row in rows if _ace(row)]
    others = [row for row in rows if not _ace(row)]
    # `apply_offer` can introduce new cards from this selector, not merely
    # reprice existing rows. Filter that output too so SK cannot add/reselect Aces.
    priced, report = apply(others, links, predictions,
                           lambda source: [row for row in select(source) if not _ace(row)], now)
    if any(_ace(row) for row in priced):
        raise ValueError("unexpected SK Aces in confirmation-only mode")
    return ace_rows + priced, {**report, "aces_confirmation_only": True,
                                "ace_candidates_preserved": len(ace_rows)}
