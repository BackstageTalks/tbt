# 2026-12-28: the ACCA ticket works with its own switch

**Why:** `TBT_ACCA_TRIPLE` alone issued nothing. It needed `TBT_BLEND_TWO_WAVE`, which also changes the TOP and LOCKS selection for members.
**Change:** the ticket reads the named bookmaker pairs of the same run itself. The pairs never reach TOP, LOCKS or VALUE.
The publishing job now gets the switch too; without it a shown ticket would never be confirmed or settled.
**Tests:** a ticket is issued with the waves off and the predictions stay untouched.
**Risk:** low, off by default and visible to Admin only. No provider call.
**Rollback:** remove the variable `TBT_ACCA_TRIPLE` or revert.
