# 2026-12-23: TT winner predictions, empty cards hidden

**Change:** new TT card VÍŤAZ with up to ten of the surest winner predictions a day, at any price. Odds are information only; no units, ROI or notice. TOP keeps the picks at odds from 1.40. A day without a TOP pick opens on VÍŤAZ. Cards without published predictions (SETY, BODY, HANDICAP and their first set variants) are off the web and stay in Admin. The empty page says the first predictions arrive at 10:00.
**Results:** `#resultstt` shows one category at a time, so predictions never mix into the record, ROI or units of the picks. TT KPIs still count settled picks only; today's count includes both, each match once.
**Server:** `/api/v1/tt-board` accepts optional `winners` by betting day and cuts them to the member's rule. Until Admin sets the card, it follows the TOP rule of the level, so nothing opens to more members.
**Order:** merge and deploy this first, then the TTBT pull request. The old API refuses the new field.
**Tests:** `tests/test_tt_winners.py`, `tests/browser_tt_page.py` (320 to 1440 px). **Rollback:** revert the TTBT pull request first, then this one.
