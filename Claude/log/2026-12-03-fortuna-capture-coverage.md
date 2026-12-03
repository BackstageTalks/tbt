# Fortuna capture coverage

The collector recognizes the rendered finished-match state and separately
counts loaded offers with labeled non-ace markets and no declared start.
Unknown details, conflicting status or time, and an ace market without a
verifiable start still fail coverage. The public workflow logs aggregate
failure reasons. Raw evidence stays in the existing immutable private archive.

The 3 December morning archive was independently read back and all 34 stored
event records replayed exactly. It contained no player-ace markets. A separate
anonymous rendering of the five rejected URLs showed one finished detail, two
loaded non-ace offers without a time, and two details without market cards.
The last two remain failures. Targeted offline verification passed 197 tests
and 131 subtests. A network-isolated Chromium run read a synthetic exact pair
alongside the two newly handled detail types.

The browser and navigation budgets and quote validation still gate use of
Fortuna prices. Revert this PR to restore the previous collector behavior.
