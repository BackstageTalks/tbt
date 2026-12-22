# 2026-12-22: notices for every added TT match, "Profil a nastavenia"

**Change:** a new explicit push channel `tt`. After TTBT publishes a verified board, each match with `added` that has not started gets one notice per opted-in device (`tt_push.py`). Claims are written before sending, so republishing or a retry never repeats a notice. The lock screen shows the match and start time, not the pick. Recipients are rechecked (verified e-mail, active membership). Matches added before the opt-in are not announced.
**Web:** the account item and dialog are now "Profil a nastavenia" with a TT switch above the match reminders. The TT icon stands right after the tennis predictions in the header (an action icon on phones) and opens the TT tab. While notices are on for this device it shows the number of new matches; the board is polled every five minutes while the page is visible.
**Quick panel:** checkboxes in the settings choose the header icons, stored per device (`blinq.panel.hidden`). It only hides icons: access rules are unchanged and the logo menu, which now also lists table tennis, keeps every item.
**Board:** the daily bound is 100 rows (was 10) and the publish body limit 5 MB, because TTBT now adds every match that passes its filters.
**Tests:** `tests/test_tt_push.py`, `tests/browser_tt_notify.py` (390 and 1440 px), related push, reminder and TT tests. `browser_mobile_header.py` fails at 320 px on main as well.
**Not verified:** a real device delivery. **Rollback:** revert; stored `tt` subscriptions stay unused.
**Narrow phones:** below 360 px the TT header icon shows only after another icon is hidden, so every control keeps 44 px.
