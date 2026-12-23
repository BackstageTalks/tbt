# 2026-12-23: Notices respect the row limit, added matches are not lost

**Why:** a check of #2641 found two faults. A member limited to the first rows of a card also got notices for the locked ones, with the teams and the start. When a handball match stood in more cards and only a later card marked it as added, the notice was lost.
**Change:** every notice is checked against the same rule as the API: level access, card switch and row count. Table tennis had the same row limit fault and is fixed too. Handball keeps the row of each card; the durable claim still allows one notice per match and device.
**Unchanged:** wording, consent, channel names, stored claims, page and Admin.
**Tests:** `tests/test_notice_access.py`, `tests/test_tt_push.py`, `tests/test_handball_board.py`. No real device delivery was tested.
**Rollback:** revert.
