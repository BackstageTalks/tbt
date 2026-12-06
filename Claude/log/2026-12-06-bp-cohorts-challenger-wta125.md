# C-051: historical BP cohorts for Challenger and WTA 125

- Evidence: run 47682649544 `historical_statistics_exit: no_ready_historical_cohort`, 0 calls; serve cohorts check ratio fields that are already filled, ATP/WTA BP cohorts were exhausted or cooling down. The 2026 audit shows BP missing in 74 % of Challenger and 85 % of WTA 125 matches, which the selector never targeted.
- Change: `bp:challenger:<year>` and `bp:wta125:<year>` cohorts (2016–2026). They start as ordinary 100-call pilots, share the existing 500 BP cap per run, and cool down for 7 days below 1 verified value per call. ITF stays excluded.
- Unchanged: budget, reserve, cutoffs, writer lock, NULL-only verification, readback, cron.
- Rollback: revert this commit; cohort state entries for the new keys are then ignored.
