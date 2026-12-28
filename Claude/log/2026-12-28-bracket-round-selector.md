# 2026-12-28: the bracket opens at the round of 16 and has a round selector

**Change (#2270):** a small chevron beside the match count of every round opens "Zobraziť od kola". A draw opens at the round of 16, or at its first main round when that one is missing, and the main draw opens before the qualifying draw. The choice is kept per draw in the session. Hidden rounds are not rendered, so height, lines and navigation are calculated from the visible ones. Group stages, qualification lists and repeated round names stay whole.
**Evidence:** `tests/browser_bracket_rounds.py` at 1440, 390 and 360 px: 8/4/2/1 by default, 16/8/4/2/1 for the full draw, 4/2/1, 2/1 and 1, no overlap, no line to a hidden round, focus kept, no extra request, same prediction summary. A physical phone was not checked.
**Risk:** presentation only. Predictions, results and access are unchanged. **Rollback:** revert.
