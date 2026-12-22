# 2026-12-22: notices for every added TT match, "Profil a nastavenia"

**Change:** a new explicit push channel `tt`. After TTBT publishes a verified board, each match with `added` that has not started gets one notice per opted-in device (`tt_push.py`). Claims are written before sending, so republishing or a retry never repeats a notice. The lock screen shows the match and start time, not the pick. Recipients are rechecked (verified e-mail, active membership). Matches added before the opt-in are not announced.
**Web:** the account item and dialog are now "Profil a nastavenia" with a TT switch above the match reminders. While it is on for this device, a TT icon with the number of new matches appears in the header on desktop and mobile and opens the TT tab. It polls the board every five minutes while the page is visible.
**Board:** the daily bound is 100 rows (was 10) and the publish body limit 3 MB, because TTBT now adds every match that passes its filters.
**Tests:** `tests/test_tt_push.py`, `tests/browser_tt_notify.py` (390 and 1440 px), related push, reminder and TT tests. `browser_mobile_header.py` fails at 320 px on main as well.
**Not verified:** a real device delivery. **Rollback:** revert; stored `tt` subscriptions stay unused.
