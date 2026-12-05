"""Provider-1 documented marketId contract, no inference from unrelated markets."""
from enum import Enum

from .odds_quality import odds_unavailable


class WinnerRejectReason(str, Enum):
    EMPTY_RESPONSE = "empty_response"
    NO_WINNER_MARKET = "no_winner_market"
    UNAVAILABLE = "suspended_or_live"
    MISSING_PRICE = "missing_price"
    INVALID_PRICE = "invalid_price"
    INCOMPLETE_PAIR = "incomplete_pair"
    SOURCE_MISSING_ONE_SIDE = "source_missing_one_side"
    SOURCE_CONFLICT = "source_conflict"
    MULTIPLE_PAIRS = "multiple_valid_pairs"
    SIDE_MISMATCH = "side_mismatch"
    INVALID_MARKET_SHAPE = "invalid_market_shape"
    EVENT_MISMATCH = "event_identity_mismatch"
    INVALID_IMPLIED_TOTAL = "invalid_implied_total"
    OTHER = "unclassified"


def _note(reasons, reason: WinnerRejectReason) -> None:
    if reasons is not None:
        reasons.add(reason)


def winner_markets(payload, *, reasons: set[WinnerRejectReason] | None = None):
    """None = legacy envelope; list = authoritative native envelope (may be empty)."""
    if not isinstance(payload, dict) or not isinstance(payload.get('markets'), list):
        return None
    markets = payload['markets']
    if not any(isinstance(m,dict) and 'marketId' in m for m in markets):
        return None
    if odds_unavailable(payload) or payload.get('isLive', False) is not False:
        _note(reasons, WinnerRejectReason.UNAVAILABLE)
        return []
    result = []
    seen_winner_market = False
    for market in markets:
        if not isinstance(market,dict) or str(market.get('marketId')) != '1':
            continue
        seen_winner_market = True
        if odds_unavailable(market) or market.get('isLive',False) is not False:
            _note(reasons, WinnerRejectReason.UNAVAILABLE)
            continue
        choices=market.get('choices')
        if not isinstance(choices,list):
            _note(reasons, WinnerRejectReason.INVALID_MARKET_SHAPE)
            continue
        if len(choices)!=2:
            _note(reasons, WinnerRejectReason.INCOMPLETE_PAIR if len(choices)<2
                  else WinnerRejectReason.INVALID_MARKET_SHAPE)
            continue
        if any(not isinstance(c,dict) or odds_unavailable(c) for c in choices):
            _note(reasons, WinnerRejectReason.INVALID_MARKET_SHAPE
                  if any(not isinstance(c,dict) for c in choices) else WinnerRejectReason.UNAVAILABLE)
            continue
        if {str(c.get('name','')).strip() for c in choices} != {'1','2'}:
            _note(reasons, WinnerRejectReason.SIDE_MISMATCH)
            continue
        # Keep the two choices together, including source/price/time metadata.
        # An explicit marketId=1 defines this market; marketPeriod is not used.
        # The documented native selector is name=1/2, not an optional label.
        # Refuse a contradictory explicit numeric selector rather than invert sides.
        if any(str(c.get(k, '')).strip() in {'1','2'}
               and str(c[k]).strip() != str(c['name']).strip()
               for c in choices for k in ('choiceName','choiceCode','outcomeCode')):
            _note(reasons, WinnerRejectReason.SIDE_MISMATCH)
            continue
        normalized = [dict(c, choiceName=str(c['name']).strip()) for c in choices]
        entry = {'marketName':'Match Winner','choices':normalized}
        # Keep the market container's provenance: each choice's own sourceId
        # is a selection id and differs per side (one book, one pair).
        for key in ('sourceId', 'fid'):
            if market.get(key) not in (None, ''):
                entry[key] = market[key]
        result.append(entry)
    if not seen_winner_market:
        _note(reasons, WinnerRejectReason.NO_WINNER_MARKET)
    return result
