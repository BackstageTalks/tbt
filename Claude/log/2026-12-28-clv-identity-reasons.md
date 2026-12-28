# Pulse closing identity and prospective diagnostics

Keep exact unordered player pairs. Winner quotes follow the chosen player in
the bookmaker's order. A different opponent, book, market or line still fails.
BLINQ_CLV_IDENTITY_REASONS=1 adds fixed rejection counts to the existing
confirmation summary. Default off preserves the summary and sidecar bytes.
No change to issuance, prior evidence, clock requirements or reporting KPIs.

Offline tests on the previous PR head found four regressions. All 24 tests
and 10 subtests now pass, including the reversed totals and winner cases,
a substituted opponent, diagnostic opt-in and byte-for-byte sidecar parity.

Private read-only name comparison for 22–28 December found a spelling
difference in 5 of 5 issued bookmaker-event pairs and 46 of 46 distinct
candidate pairs (69 observations). All five frozen Pulse snapshots also lack
player names. No alias is promoted to proof. Strict historical Pulse CLV
remains unmeasured. Disable diagnostics for rollback.
