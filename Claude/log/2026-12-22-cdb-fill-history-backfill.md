# 2026-12-22: CDB fill continues with missing match days when its queue is empty

**Why:** the automatic fill finished its backlog. Eligible matches fell from 37,602 (19 Dec) to 12,812 (21 Dec), 3,926, 963 and 0 (22 Dec 17:05 UTC, run 51118019935). It then used no calls with 5,980 of 14,500 left. Quota, lock and provider were healthy.
**Gap found (read-only CDB copy):** 504 days from 1 January 2021 to 19 May 2022 were never collected. January to mid-May 2022 has no Challenger rows and 45 native ITF rows. Missing ITF qualifying in 2025 is not targeted: the September rescan of 2026 returned none before March either.
**Change:** at night, after the statistics queue ends without a quota or provider stop, the same run collects up to 40 missing days, newest first, through the existing native importer. New matches enter the statistics queue of the next runs. The report adds `eligible_queue_empty` and `backfill_*`.
**Guards:** same lock, request cap, shared budget and night limits. A native match is skipped when the CDB holds the same tour, week and pair as a legacy `hist-js` row, or the same event in another year. Ten days without a new match end the run's backfill; a provider error leaves the day open.
**Unchanged:** quotas, keys, crons, daytime runs, model, offer.
**Evidence:** offline tests for night, day, empty calendar, quota stop and provider error. No provider calls or CDB writes. Provider coverage of the missing days is not verified; the first night run shows it.
**Risk:** more older matches enter player history. Skipped legacy twins stay without statistics. The night run holds the lock a few minutes longer. **Rollback:** revert the PR; added matches stay.
