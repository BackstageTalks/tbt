# 2026-12-22: TT cards follow the table tennis markets

**Change:** the TT page and Admin → Stolný tenis list TOP, SETY, BODY, BODY 1. SET, HANDICAP and HANDICAP 1. SET instead of the tennis cards. Only TOP has priced picks; the others say that odds are missing. Card settings saved under the tennis names are dropped in the admin draft, so publishing keeps working. The API accepts only the new card names.
The outcome button is no longer cut off in windows between 901 and 1439 px.
A price of several bookmakers reads `~1.68`; the words average odds are gone.
The offer shows no units; the Detail button is green or red and the bubble holds the coloured score and units, without the capture time.
The board accepts the source "Tipsport" (blue dot), which TTBT starts to send.
**Results filters, tennis and TT:** the Betting day switch and the 24 hours period are gone. Every period counts betting days from 06:00 to 06:00, so Today always means the current one. TT results have the same filters: category, competition, period, custom range and membership.
**TT day:** the offer, results, access windows and added-match notices use the same 06:00 day. TT history is kept for a year instead of 90 days.
**Admin → Stolný tenis:** period of the TT KPIs (3 to 365 days or all), default 30 days as before.
**Tests:** `tests/browser_results_betting_day.py`, `tests/browser_tt_page.py`, `tests/test_tt_cards.py`. **Rollback:** revert.
