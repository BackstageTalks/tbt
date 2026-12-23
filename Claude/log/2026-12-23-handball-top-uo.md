# 2026-12-23: Handball has two cards, TOP and U/O

**Change:** the owner wants only TOP and U/O (total goals), each pick with a Slovak price. The WINNER card is gone from the page, Results, notices list and Admin, GOALS is named U/O (O/U in English), and the KPI cards describe TOP. Both cards always show, also on an empty day.
**Server:** unchanged. It still accepts the old `winner` card, so a saved Admin configuration stays valid; HBT no longer sends it.
**Tests:** `tests/browser_handball_page.py` on seven widths, `tests/test_handball_board.py`, `tests/test_notice_access.py`, `tests/browser_admin_test_results.py`.
**Risk:** low, the page is off for members. **Rollback:** revert this pull request.
