# 2026-12-18: crons decide when collection jobs run

**Change (owner decision, morning run excepted):**
- CDB fill: the hourly staircase and the block until 11:00 are gone. It may run as soon as the morning publication is confirmed. One flat rule remains: daytime collection stops at 11,500 of 14,500 so that 3,000 requests stay for the day's predictions and results; released at 22:00.
- PropLine closeout: any time except 23:55-06:30 UTC (quota reset, quota for the morning run).
- ITF staged import: dropped the 16:55-17:15 UTC pause, a leftover of the old quota reset time.
**Kept:** morning protection 04:00 to publication, quota rollover pause, night cap 10,000, all daily limits.
**Needs an API deploy:** the shared budget service enforces the ceiling. **Tests:** test_daytime_collection_ceiling, test_shared_api_budget, test_itf_staging_auto, test_propline_nightly_closeout. **Risk:** crons can use the daytime share before noon. **Rollback:** revert PR and deploy.
