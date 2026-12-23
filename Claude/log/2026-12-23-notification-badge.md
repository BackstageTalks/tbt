# 2026-12-23: iQ badge in Android notifications

- **Why:** the small round notification icon was a dark square. Android uses only its transparency, and we sent the filled app icon.
- **Change:** a white iQ silhouette on a transparent background (`web/assets/blinq-badge-96.png`) is the badge. The large icon on the right is the 192 px app icon instead of the 64 px favicon.
- **Unchanged:** text, links, timing and permissions of notifications.
- **Evidence:** `tests/test_notification_badge.py`. Not verified on a phone.
- **Rollback:** revert the PR.
