# Two observations of the winner market (B1)

**Change:** default-off `TBT_BLEND_TWO_WAVE`. A complete directly observed API bookmaker pair is the first choice, otherwise a complete current Pulse pair; no cross-book median. A later stored Pulse pair updates only the presentation, using the original model input. New issuance binds the first percentage and price; legacy issued cards without frozen wave evidence are not retrospectively relabelled. Existing VALUE selection is independently preserved.

**Evidence:** approved Oct 16–Dec 27 frozen operational replay (not the historical holdout), 67 mornings / 6,050 rows; 620 strict first-wave observations (10.25%), 558 settled. First-wave model/blend/market log loss .50077/.46316/.47228; model/blend Brier .16454/.15063 and accuracy 77.06%/78.67%. Only 19 strict later refinements, paired LL delta +.00140, bootstrap CI [-.02642,+.03942], NOT_PROVEN. Model 7.2.3 subset: 12 refinements worsen LL .23624 to .25387. No strict Pulse-only addition observed. The code candidate passed 138 isolated tests, including two new immutability regressions; original Codex logs reported 393 core and 50 smoke before the final two added tests.

**Risk:** natural runtime and real UI are NOT_MEASURED. Do not activate from this report. Historical holdout closed, no fitting/provider calls, no ledger or DB writes. Rollback: leave switch off; revert if needed.
