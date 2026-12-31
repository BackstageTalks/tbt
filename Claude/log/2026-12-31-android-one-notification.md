# Android: several BlinQ notifications become one

- **Why:** owner's request. With two or more notifications Android groups them and shows generic squares instead of the iQ icon, because the app 1.0.2 has no one-colour icon. The signing key for a new app version has not been found.
- **Change:** on Android a new notification takes over the ones still open: the heading they share, or `BlinQ`, without a count; one line each, newest first, at most six lines. A tap opens their common page, or the predictions when they differ. Dismissed and expired ones do not return.
- **Unchanged:** a single notification, computers and iPhone, what is sent and to whom, the app file.
- **Test evidence:** `tests/test_android_one_notification.cjs` and the existing service worker tests. Not verified on a phone.
- **Risk:** low to medium; with several open notifications the tap no longer leads to each one separately.
- **Rollback:** revert the PR.
