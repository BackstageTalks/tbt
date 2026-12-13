# Morning alarm on first use

Fix the failure in run 49074504716. A successful gh label list search can
return zero bytes for an absent alarm label. Treat blank output as an empty
list and keep command errors and malformed non-empty responses visible.
The existing issue comment path and all prediction rules stay unchanged.

26 tests passed. A read-only replay on 2026-12-13 returned zero bytes for
the label lookup and reached label creation followed by issue creation with
both writes stubbed. No test notification was sent. Verify the next scheduled
health run after merge. Rollback by reverting this PR.
