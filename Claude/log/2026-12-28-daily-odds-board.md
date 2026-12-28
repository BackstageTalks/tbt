# API PRO: winner odds of a whole day in one call

Owner request: stop asking for the odds of every match one by one.

**Measured on 12 to 28 December 2026**
- 64 of 64 primary prices of published predictions equal the daily board captured within 30 minutes.
- The half-hourly job made 9,310 single-match requests. They stored one new winner pair and no set, game or tie-break market.
- On 15 December the predictions job made 1,944 single-match requests and the half-hourly job 687, together with 940 schedule requests.

**Change**
- Predictions read the board of the needed dates first, two or three calls a run, and pass it on as the existing payload cache. All price checks stay. A failed, empty or foreign board, and a match on a date without a board, are still asked one by one.
- The board holds winners only. ATP and WTA matches keep one single request for games, sets and aces, lower tiers had none.
- The half-hourly job asks no single matches except the timed closing prices of published picks. It reads the schedule 48 hours ahead every six hours, otherwise the dates of the next 12 hours.

**Expected:** about 4,800 calls a day in season fall to about 2,000, to be confirmed by the usage archive.
**Not covered:** doubles keep their single requests, because their place on the board is not proven. The board, like the single request, is one unnamed source without Slovak bookmakers.

**Tests:** new `tests/test_bulk_winner_odds.py`, the snapshot and timed suites, and the full suite. No live run was started.
**Risk:** prices 24 to 48 hours ahead are stored four times a day instead of 48. A market that only a single request has is no longer found, seen once in 9,310. **Rollback:** revert.
