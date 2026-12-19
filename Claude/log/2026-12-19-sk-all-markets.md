# 2026-12-19: picks on Slovak lines for all count markets

**Change:** the stored PulseScore offer now also carries double faults, sets, games and the three-way "most aces" market. The model keeps its existing rules per market and takes the best Slovak price at 1.50 or more. No extra provider call, one key.
**Sets and games:** paused since 24 November; now published only when priced on a real Slovak line (default `sk` of `TBT_GAMES_SUSPENDED` / `TBT_SETS_SUSPENDED`). A switch saved in Admin → Ponuka still wins. The value gate is unchanged.
**Most aces:** the draw is sold separately, so equal ace counts lose this bet (two-way and BlinQ-priced picks stay void). If the real price is under 1.50 the pick is dropped instead of showing BlinQ's own price.
**Web:** Slovak prices carry a small SK mark with the bookmaker in its tooltip.
**Evidence:** tests and the stored real response of 19 December (sets and games in all four books; aces markets were not open that day). **Rollback:** revert PR.
