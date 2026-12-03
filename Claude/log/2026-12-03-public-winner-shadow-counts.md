Aggregate the public match-winner guard log into three fixed counters. Distinguish late acquisition, missing source timestamp, and stale price on failed refreshes. Risk: log consumers must handle aggregate counters. Revert this commit to restore the prior diagnostic format.
Offline verification: 47 tests passed in test_match_winner_quote.py and test_primary_winner_reject_reasons.py. Historical attribution remains open.
Primary refresh now counts the parser's typed rejection reasons, including one-sided and conflicting sources. The three focused suites passed 52 tests.
