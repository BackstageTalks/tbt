# 2026-12-23: the new BlinQ logo everywhere

- **Why:** owner's request: the logo with the iQ string pattern (#2629) in every place that shows it.
- **Change:** `web/assets/blinq_logo.svg` is now the same vector as the startup logo (88 kB to 11 kB). Its address stays, so the header, logo menu, sign-in, password page, footer and watermarks follow. The e-mail logo (`web` and `api` copies) is redrawn from it at double resolution.
- **Unchanged:** sizes, positions, app icon, favicon. Older screenshots in `docs/` stay as records.
- **Evidence:** before/after screenshots at 390, 820 and 1440 px; `tests/test_web_logo_asset_contract.py`. Not verified on real devices or in a delivered e-mail.
- **Note:** browsers may keep the previous file for an hour, at most about a day.
- **Rollback:** revert the PR.
