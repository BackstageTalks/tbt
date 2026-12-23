# 2026-12-23: BlinQ logo on the Android system startup screen

- **Why:** owner's request: the system screen before the app should match the loading screen, not show the iQ icon.
- **Change:** Android gets its own manifest. Only its 512 px image differs: the BlinQ logo with the ball imprint, as at the start of the loading animation. `blinq-install.js` links it.
- **Unchanged:** computers, launcher icon (iQ), app identity and start page.
- **Risk:** Chrome picks images by size, not by an explicit startup field; a launcher could still take the large one. Existing installs change after Chrome refreshes them or after reinstalling.
- **Evidence:** `tests/browser_android_install.py`. Not verified on a phone.
- **Rollback:** revert the PR.
