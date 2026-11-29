"""Provider-1 documented marketId contract, no inference from unrelated markets."""
from .odds_quality import odds_unavailable


def winner_markets(payload):
    """None = legacy envelope; list = authoritative native envelope (may be empty)."""
    if not isinstance(payload, dict) or not isinstance(payload.get('markets'), list):
        return None
    markets = payload['markets']
    if not any(isinstance(m,dict) and 'marketId' in m for m in markets):
        return None
    if odds_unavailable(payload) or payload.get('isLive', False) is not False:
        return []
    result = []
    for market in markets:
        if not isinstance(market,dict) or odds_unavailable(market):
            continue
        if str(market.get('marketId')) != '1' or market.get('isLive',False) is not False:
            continue
        choices=market.get('choices')
        if not isinstance(choices,list) or len(choices)!=2:
            continue
        if any(not isinstance(c,dict) or odds_unavailable(c) for c in choices):
            continue
        if {str(c.get('name','')).strip() for c in choices} != {'1','2'}:
            continue
        # Keep the two choices together, including source/price/time metadata.
        # An explicit marketId=1 defines this market; marketPeriod is not used.
        # The documented native selector is name=1/2, not an optional label.
        # Refuse a contradictory explicit numeric selector rather than invert sides.
        if any(str(c.get(k, '')).strip() in {'1','2'}
               and str(c[k]).strip() != str(c['name']).strip()
               for c in choices for k in ('choiceName','choiceCode','outcomeCode')):
            continue
        normalized = [dict(c, choiceName=str(c['name']).strip()) for c in choices]
        result.append({'marketName':'Match Winner','choices':normalized})
    return result
