# Scheduled paid statistics: skip native ITF in the primary phase

- Night run 47577358709 (first after the 22:09 UTC reset) spent 100 paid calls on native ITF statistics: 100 empty responses, 0 new CDB values. Owner: no paid ITF statistics in the scheduled collection.
- `paid_statistics_scope()`: the hourly/night primary phase uses `match_is_250_plus`; ITF only with `BLINQ_PAID_STATS_INCLUDE_ITF=true`. The historical-cohort phase (ATP/WTA 250+, Challenger, WTA 125) and fallback are unchanged. ITF fixtures, results, morning offer and the separate ITF staging path are unchanged. Budget, night cap 5000 and reserve unchanged.
- Tests: test_paid_statistics_scope (2); full suite 7435 passed (3 local-only r61 import failures).
- Rollback: set BLINQ_PAID_STATS_INCLUDE_ITF=true or revert.

## Addendum — Codex review P2
- The narrower scope now applies only to `mode == "statistics"`. The hourly extras rotation (also phase `primary`) keeps its previous scope, ITF ordering and 1 500 ITF cap. Test added.
