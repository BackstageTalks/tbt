# TT LOCKS: YIELD from the first Slovak price before kickoff

- **Change:** the reader of LOCKS accepts one verified price per pick that was known at issue (at most ten minutes old, as before) or is the first Slovak price seen after issue and before kickoff. At kickoff or later it is refused. Requested by the owner on 29 December 2026.
- **Why:** of 49 issued LOCKS only 9 had a fresh Slovak price at issue; 29 more got the first one before kickoff, which is also when members are told that the price was added.
- **Unchanged:** Admin switches, TOP, handball, tennis, picks, results, and one unit per pick. Wins and losses count alike. Picks without a Slovak price stay without units.
- **Order:** this reader goes live before the TTBT2 publisher sends such prices, because the old reader refuses the whole board.
- **Test evidence:** the yield tests (Python and Node), the real-page browser test at 390 and 1440 and the full suite pass; on the real board the publisher gives 38 of 49 LOCKS a price and this reader accepts the whole board.
- **Risk:** past LOCKS get units retroactively from prices that were saved before kickoff at that time.
- **Rollback:** revert the TTBT2 publisher first, then this PR.
