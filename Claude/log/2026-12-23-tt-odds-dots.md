# 2026-12-23: bookmaker dots stay beside the odds on phone cards

- **Why:** an average price ("~1.49") with two or three dots did not fit the 58 px odds column; the dots dropped below it and covered Detail.
- **Change:** the odds column of the mobile offer card is 64 px and its value never wraps. The match column gives up 6 px.
- **Unchanged:** desktop table, tablet cards, prices and dot colours. Tennis and table tennis share the card.
- **Evidence:** `tests/browser_tt_page.py`, `tests/browser_sk_marks.py`, before/after at 320-1440 px.
- **Rollback:** revert the PR.
