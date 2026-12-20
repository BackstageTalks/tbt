# Sign-in progress inside the button

- **Change:** the red "Pracujem…" line is gone. The submit button shows a ring and the real stage (signing in, then loading predictions); the form no longer moves and the masked password stays until loading ends. Sent-email confirmations are green, errors stay red.
- **Locales:** SK, CZ, EN, DE, PL, HU.
- **Not changed:** authentication, session and feed logic.
- **Tests:** new `tests/browser_auth_progress.py` (six languages, 390 and 1280 px, wrong password and rejected feed) plus the existing suite.
- **Risk:** visual only; cached CSS/JS is replaced through a new query key.
- **Rollback:** revert the PR.
