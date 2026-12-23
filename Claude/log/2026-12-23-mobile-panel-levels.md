# 2026-12-23: phone header icons set by Admin for each level

- **Why:** owner's decision: desktop always shows every header icon; on phones Admin chooses the icons.
- **Change:** new Admin section "Horný panel" with order, visibility and a lock for each level, including expired accounts (`dashboard.mobile_panel`, validated by the API on publish). It covers the four phone header icons: Live radar, Upgrade, TT, notifications.
- **Users:** the level default applies until the user changes the icons in the profile. A locked icon always follows Admin. The settings card is shown only up to 900 px. Upgrade stays visible on Bronze, trial and expired accounts.
- **Unchanged:** without a published setting every icon shows in the present order. Access rules, the logo menu and the bottom bar are not affected.
- **Evidence:** `tests/browser_tt_notify.py`, `tests/browser_admin_split.py`, `tests/browser_admin_console_hierarchy.py`, `tests/test_mobile_panel.py`. Not verified on a real device; publishing from live Admin not tested.
- **Risk:** low, display only. **Rollback:** revert the PR; a stored `mobile_panel` is then ignored.
