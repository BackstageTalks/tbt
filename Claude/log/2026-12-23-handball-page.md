# 2026-12-23: Handball page like TT, transparent Telegram panel, KPI without the record

**Why:** owner's requests from 23 December 2026: handball exactly like TT, with its own page, icon, results, Admin cards, switch and access.
**Page:** `#handball` and `#resultshandball` use the TT layout. Cards VÍŤAZ, TOP and GÓLY; TOP and GÓLY appear only when HBT publishes them. A draw in regulation time loses a winner prediction. Teams carry initials, not player photos. The icon from the owner's drawing stands right after TT on desktop, on phones and in the logo menu.
**Off by default:** until Admin → Hádzaná karty → "Hádzaná na webe" is published, members see no icon, page or results, and the API returns nothing. The admin sees the page.
**Admin:** group Hádzaná (karty, KPI), access, results and history per level in Zobrazenie, icon in Horný panel. A panel order saved earlier stays valid.
**Server:** `/api/v1/handball-board`, private blob `hbt/board-v1.json`, settings in `dashboard.handball_hub`. Only the workflow `display.yml` on main of BackstageTalks/hbt may write. Notices use a new push channel `hb`; the TT notice code is shared.
**TT:** KPI cards show only the period, without the win–loss record and units, the same as tennis.
**Telegram panel:** transparent; the second, scaled copy of the wallpaper is gone.
**Phones:** below 375 px the handball icon shows once another icon is hidden, below 360 px it stays in the logo menu.
**Tests:** `tests/test_handball_board.py`, `tests/browser_handball_page.py` (320 to 1440 px), all TT and Admin browser tests, full Python suite. `browser_mobile_header.py` fails at 320 px on main as well.
**Not verified:** production, a real device, publishing from HBT (its workflow does not exist yet).
**Rollback:** remove `dashboard.handball_hub` from the published settings and the icon `hb` from Horný panel, then revert; the older API refuses both.
