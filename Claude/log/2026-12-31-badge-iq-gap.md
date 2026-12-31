# Notification icon: a clear gap between the "i" and the racket

- **Why:** owner's request; at status bar size the "i" and the racket ran together.
- **Change:** in the small one-colour Android icon the "i" moves left and the racket right. Shapes stay; both are about 7 % smaller so the icon still fits its width. The image address gets `v=2`, so phones do not keep the old copy.
- **Unchanged:** app icon, logo, notification text and delivery.
- **Test evidence:** `tests/test_notification_badge.py`, rendered at 24, 48 and 72 px. Not verified on a phone.
- **Risk:** low, one image and its address.
- **Rollback:** revert the PR.
