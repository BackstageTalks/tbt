# 2026-12-19: comparison of Slovak prices and lines

**Change:** each stored PulseScore collection now also holds a comparison per section (aces, double faults, sets, games, winner): the same bet at two or more bookmakers with the best price, and matches where their main line differs. No extra provider call, no change to the model or the offer. The public log shows counts only.
**Matching:** both players in the same order, start within 3 hours, equal Betradar ID when both books send it; ambiguous or swapped pairs are left out.
**Evidence:** tests and the stored real response of 19 December. **Rollback:** revert PR.
