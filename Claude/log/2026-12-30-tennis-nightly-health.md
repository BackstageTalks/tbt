# Tennis Nightly: keys and receipts checked before the import

- **Change (Codex, reviewed by Claude):** the nightly harvest stops before any work when the ATP or WTA key is missing or both are the same, compares its report with the saved reservation before the import may start, and raises one annotation per day and reason.
- **Why:** the runs of 26 to 30 December failed on refused or missing keys and nobody was told.
- **Unchanged:** daily limits, one harvest a day, no repeated provider call, no repeated import, CDB rules, model and picks.
- **Test evidence:** full suite on the merge with main, 9,772 passed; no provider call was made.
- **Risk:** a receipt that cannot be read back blocks that day's import until the next day; the collected archive stays.
- **Rollback:** revert this PR.
