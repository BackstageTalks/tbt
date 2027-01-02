# 2 January 2027: player aces only at a real Slovak line

**Change (owner, 2 January):** new player-ace picks need a verified Slovak line and price (Pulse or Fortuna); an API-only match waits and may be added during the day by the existing intraday append. Probability is recomputed for the offered line, minimum 55 %, no fixed 1.5-ace cushion. Claude review added: OVER only, the surest qualifying line at 1.50 or more, then the best book on it. One switch `TBT_ACES_SK_RULE=true`, default OFF. Issued picks, More aces, double faults, other sports, the player shortlist, daily limits and cutoffs are unchanged. No new provider calls.

**Evidence:** completed matches July to November 2026, history frozen at the start of each month, player projected at least 0.85 aces above the opponent, synthetic half lines around the projection, model band 55-60 %: ATP best of 3 (806 matches) OVER 62.9 %, UNDER 44.9 %; WTA (640) 57.3 % and 50.7 %; ATP best of 5 (74) 96.3 % and 12.5 %. The projection is below the real mean (7.02 v 8.67, 3.57 v 4.31, 8.46 v 15.18), which is why UNDER fails.
**Limit:** synthetic lines are not bookmaker lines. On archived Superbet RO "N+" prices this rule gives only 12 matches with a loss, far too few to conclude. Review after 50 settled public picks. No profit is claimed.
**Rollback:** set the variable to anything but `true`; no history is rewritten.
