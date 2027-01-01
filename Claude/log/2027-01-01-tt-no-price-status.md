# TT results: a prediction without odds is void

- **Why:** owner's request. LOCKS that never got a bookmaker price counted in the record and hit rate although nobody could use them.
- **Change:** such a row shows "kurz iba live" (owner's wording; the data only say that no price was seen before the start), the purple VOID with its score, and "—" units. It counts as void on Results and in the KPI cards, won or lost alike.
- **Effect on 23 December - 1 January:** 16 of 88 settled LOCKS leave (13 won, 3 lost); the hit rate goes from 87.5 % to 88.9 %.
- **Unchanged:** stored data, issued picks, prices, ROI and YIELD; TOP and handball always have a price. A late price still turns the pick into a counted one.
- **Test evidence:** `tests/test_sport_verified_yield.cjs`, `tests/browser_tt_page.py`, `tests/browser_sport_verified_yield.py`.
- **Risk:** low, display and counting in the browser only.
- **Rollback:** revert the PR.
