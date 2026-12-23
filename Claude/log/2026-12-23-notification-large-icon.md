# 2026-12-23: sharper large icon in notifications

- **Why:** the large iQ icon in notifications was scaled up from the 64 px favicon.
- **Change:** `web/blinq-sw.js` uses the 192 px app icon for it.
- **Unchanged:** the small round badge (its new shape is still being chosen by the owner), texts, links and timing.
- **Evidence:** service worker tests in CI. Not verified on a phone.
- **Rollback:** revert the PR.
