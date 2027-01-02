"""Owner-requested TEN player Aces O/U quote policy, default OFF.

Preserve the real, exact native API price; use a verified Slovak quote
as fallback only when a qualifying native API quote is missing. No new prediction model, API request, local synthetic price,
retroactive issue or change to other markets. Existing issuance guards remain.
"""
from datetime import datetime, timedelta
import os

from ace_working_odds import verified_ace_odds
from tbt.services.projection_odds import _is_dfs_book


def enabled(env=None):
    source = os.environ if env is None else env
    return str(source.get("TBT_ACES_API_PRICE_PRIORITY", "")).strip().lower() == "true"


def _ace(row):
    return str(row.get("market") or "").strip().lower() == "aces"


def _stamp(raw):
    try:
        d = datetime.fromisoformat(str(raw or "").replace("Z", "+00:00"))
        return d if d.tzinfo is not None else None
    except (ValueError, TypeError):
        return None


def _valid_quote(row, now, allowed):
    source = str(row.get("odds_source") or "").lower()
    if (source not in allowed or _is_dfs_book(row.get("odds_bookmaker"))
            or row.get("price_contract") != "player_total_ou"
            or verified_ace_odds(row) is None):
        return False
    captured, scheduled = _stamp(row.get("captured_at")), _stamp(row.get("scheduled_at"))
    selection = str(row.get("selection_id") or "")
    ids = [str((row.get(side) or {}).get("id") or "") for side in ("player1", "player2")]
    if not (captured and scheduled and captured <= now < scheduled and captured < scheduled
            and row.get("event_id") and all(ids) and ids[0] != ids[1] and selection in ids):
        return False
    if source in ("pulse_sk", "fortuna_sk"):
        provider_start = _stamp(row.get("odds_scheduled_at"))
        return bool(provider_start and captured < provider_start and now < provider_start
                    and abs(provider_start-scheduled) <= timedelta(minutes=30))
    return True


def _valid_api_quote(row, now):
    return _valid_quote(row, now, ("rapidapi", "propline"))


def _valid_sk_quote(row, now):
    return _valid_quote(row, now, ("pulse_sk", "fortuna_sk"))

def filter_new_aces(rows, issued_event_ids, now):
    """Only new Aces are subject to the new quote rule, never old ledger rows."""
    issued = {str(event_id) for event_id in issued_event_ids}
    out = []
    report = dict(api_qualified=0, sk_fallback_qualified=0, no_verified_real_price=0, prior_issued_retained=0)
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
        elif _valid_sk_quote(row, now):
            report["sk_fallback_qualified"] += 1
            out.append(row)
        else:
            report["no_verified_real_price"] += 1
    return out, report


def apply_sk_without_ace_replacement(apply, rows, links, predictions, select, now, *, api_priority=False):
    """Protect genuine API Aces, admit existing qualified SK fallback elsewhere."""
    if not api_priority:
        return apply(rows, links, predictions, select, now)
    protected = {str(row.get("event_id") or "") for row in rows if _ace(row)
                 and (row.get("issued_at") or row.get("publication_status") == "published"
                      or _valid_api_quote(row, now))}
    def protected_ace(row):
        return _ace(row) and str(row.get("event_id") or "") in protected
    ace_rows = [row for row in rows if protected_ace(row)]
    others = [row for row in rows if not protected_ace(row)]
    # Existing SK selector may introduce a newly priced card. Allow this for
    # unpriced fixtures, never for a protected real API or issued fixture.
    priced, report = apply(others, links, predictions,
                           lambda source: [row for row in select(source) if not protected_ace(row)], now)
    if any(protected_ace(row) for row in priced):
        raise ValueError("unexpected SK replacement of protected Aces")
    return ace_rows + priced, {**report, "aces_api_priority": True,
                                "ace_api_or_issued_candidates_preserved": len(ace_rows)}
