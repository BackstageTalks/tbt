# 2026-12-24: aces carry odds, units and ROI only from a sportsbook price

**Problem:** settled ace picks were counted in ROI with prices nobody offered: "More aces" used BlinQ's own 1.50-1.70 band, player totals a price hashed from the match ID (1.60-1.80) or a DFS pick'em multiplier (2.00). The totals of all Results were inflated too.
**Change:** `ace_market_price.py` (server) and `aceWithoutMarketOdds` (web) decide it in one place each. Such picks stay in the offer and in the hit rate, with no odds, units or ROI. The Most Aces accounting check still verifies their ledger rows, but does not report ROI from them.
**Not changed:** draw in More aces stays refunded, stored ledger rows, selection, model, publication, Telegram code. Double faults keep their own legacy price logic.
**Evidence (read-only, 23 December):** 137 issued picks with real ace prices of both players: hit 83.2 %, market 81.7 %, fair price about 1.18, BlinQ price 1.63.
**Tests:** updated to the new rule. **Rollback:** revert; no data to restore.
