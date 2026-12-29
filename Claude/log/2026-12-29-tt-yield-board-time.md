# TT LOCKS YIELD receipt time

- The reader accepts a pre-match receipt only if it was observed by the time the board was generated. Upload delays cannot make a newer quote valid. The existing time window at issue, first subsequent price, bookmaker match and kickoff rules still apply.
- The delayed-upload regression fails on `8081aaaa`. The updated reader passed 104 focused Python tests and 5 Node tests. Coverage includes equivalent offsets, one microsecond after generation and a receipt at kickoff on a later board.
- A nonconforming receipt rejects the incoming board. TTBT2 `ca1d964d` already omits such receipts while retaining the winner. Existing cached boards, selections and model settings are unchanged.
- Revert this reader change to restore prior validation. No stored records require rewriting.
