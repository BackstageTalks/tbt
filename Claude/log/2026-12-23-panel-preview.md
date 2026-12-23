# 2026-12-23: Admin top panel preview, same layout and lit icon for the sport pages

**Change:** Admin → Horný panel has the level switch from Zobrazenie. It shows a live preview of the phone header for the chosen level and edits that level only. The preview uses the unpublished draft and the access rules of the real header: LIVE and INFO without membership, padlock without access, no Upgrade on the top level, handball while it is off. Below it is the reason why an icon is missing.
**Sport pages:** tennis, table tennis and handball have the same boxes in the same places: four KPI cards everywhere (handball showed three until Admin turned the fourth on), a reserved line for the period, and the results link in the card row on desktop, below the list on phones. The icon of the open page is lit on desktop and phones. The first icon, the phone tab and the logo menu say Tenis instead of Predikcie.
**Unchanged:** the saved format, server checks, publishing and the real header.
**Tests:** `tests/browser_handball_page.py` compares box positions of the three pages at 320 to 1440 px; `tests/browser_tt_notify.py` (390 and 1440 px), `tests/browser_admin_split.py`, `tests/test_mobile_panel.py`.
**Risk:** display only. A published `fourth_card: false` for handball still hides the fourth card. **Rollback:** revert this pull request.
