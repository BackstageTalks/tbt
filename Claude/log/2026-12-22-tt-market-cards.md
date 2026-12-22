# 2026-12-22: TT cards follow the table tennis markets

**Change:** the TT page and Admin → Stolný tenis list TOP, SETY, BODY, BODY 1. SET, HANDICAP and HANDICAP 1. SET instead of the tennis cards. Only TOP has priced picks; the others say that odds are missing. Card settings saved under the tennis names are dropped in the admin draft, so publishing keeps working. The API accepts only the new card names.
The outcome button is no longer cut off in windows between 901 and 1439 px.
A price of several bookmakers reads `~1.68`; the words average odds are gone.
The board accepts the source "Tipsport" (blue dot), which TTBT starts to send.
**Tests:** `tests/browser_tt_page.py`, `tests/test_tt_cards.py`. **Rollback:** revert.
