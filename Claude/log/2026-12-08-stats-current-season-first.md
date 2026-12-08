# Statistics cohorts: current season first

Owner priority: within each existing tier (serve ATP/WTA, then break points ATP/WTA, then lower levels) the statistics cohort chooser now selects the current season before older ones. Older seasons keep the previous yield-then-recency order. Quotas, batch limits, cooldowns and readback gates are unchanged.

Test: `tests/test_historical_statistics_cohorts.py::test_current_season_precedes_higher_yield_older_season`. Risk: older high-yield seasons wait until the current-season cohort is empty or cooling down. Rollback: revert this PR.
