# 2026-12-23: round-racket iQ icon and full-logo startup

- **Why:** #2601 brought back the older oval-racket icon (#2495); the owner wants the round one from #2500, on phone and PC, and the full BlinQ logo before the loader.
- **Change:** all manifest icons use the round-racket artwork of #2500 with a new query string. The page's startup screen shows the full logo for about one second without any text, then the existing flying-ball loader with its caption.
- **Unchanged:** favicon and notification icon (already round), loader files, boot logic. The startup never waits for the sequence: once data is ready the app opens.
- **Limit:** the system startup screen on Android takes the app icon, so it stays iQ. Installed apps may need reinstalling to change the icon.
- **Evidence:** `tests/browser_startup_sequence.py`, `tests/browser_android_install.py`. Not verified on real devices.
- **Rollback:** revert the PR.
