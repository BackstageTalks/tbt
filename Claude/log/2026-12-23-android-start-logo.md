# 2026-12-23: one startup look: Android system screen and loading

- **Why:** owner's request: the system screen before the app should match the loading screen, not show the iQ icon.
- **Change:** Android gets its own manifest. Only its 512 px image differs: the BlinQ logo with the ball imprint, as at the start of the loading animation. `blinq-install.js` links it.
- **Loading:** the ball starts at once, lands after two seconds, rests, and repeats every seven seconds. The app is shown only after the first landing (a recorded desktop start took 3.4 s, so normally this adds nothing; at most 2 s). The picture behind fades in from the plain colour of the system screen, and the installed phone app uses the same logo width.
- **Notifications:** the small Android icon is the owner's one-colour iQ on a transparent background; the filled icon was drawn as a dark square.
- **Unchanged:** the computer manifest, launcher icon (iQ), app identity and start page.
- **Risk:** Chrome picks images by size, not by an explicit startup field; a launcher could still take the large one. Existing installs change after Chrome refreshes them or after reinstalling.
- **Evidence:** `tests/browser_android_install.py`, `tests/browser_startup_sequence.py`, `tests/test_notification_badge.py`. Not verified on a phone.
- **Rollback:** revert the PR.
