# 2026-12-23: Test tips of TT and handball in Admin

**Change:** Admin has „TT testovacie tipy" in the TT group and „Hádzaná testovacie tipy" in the handball group. They are the tennis page of manual exclusions with its filters, selection, exclude and restore. An excluded tip leaves the sport's Results and KPIs for every level.
**Server:** `/api/v1/admin/results-test-exclusions?sport=tt|hb`, own partitions `tt-test-exclusions-v1` and `hb-test-exclusions-v1` in the UI table. The filter runs when Results are read. The stored boards, TTBT, HBT, today's offer and tennis exclusions do not change. If the exclusions cannot be read, Results of the sport answer 503, as tennis hides them.
**Note:** the same match in two cards is two tips.
**Tests:** `tests/test_sport_exclusions.py`, `tests/browser_admin_test_results.py`, `tests/browser_admin_split.py`.
**Risk:** one more small table read for each Results request. **Rollback:** revert this pull request; stored exclusions are then ignored.
