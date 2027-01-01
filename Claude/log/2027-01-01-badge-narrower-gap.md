# Notification icon: a slightly narrower gap

- **Why:** owner's choice from two previews, so the small Android icon looks larger.
- **Change:** the gap between the "i" and the racket is half of what was added on 31 December; both shapes are about 5 % larger. The image address gets `v=3`.
- **Unchanged:** shapes, app icon, logo, notification text and delivery.
- **Test evidence:** `tests/test_notification_badge.py` and the service worker tests. Not verified on a phone.
- **Risk:** low, one image and its address.
- **Rollback:** revert the PR.
