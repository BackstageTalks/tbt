# 2026-12-23: Admin top panel, preview for each level

**Change:** Admin → Horný panel has the level switch from Zobrazenie. It shows a live preview of the phone header for the chosen level and edits that level only. The preview uses the unpublished draft and the access rules of the real header: LIVE and INFO without membership, padlock without access, no Upgrade on the top level, handball while it is off. Below it is the reason why an icon is missing.
**Unchanged:** the saved format, server checks, publishing and the real header.
**Tests:** `tests/browser_tt_notify.py` (390 and 1440 px), `tests/browser_admin_split.py`, `tests/test_mobile_panel.py`.
**Risk:** Admin display only. **Rollback:** revert this pull request.
