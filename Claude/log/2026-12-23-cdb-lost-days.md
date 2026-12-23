# 2026-12-23: the night fill finds and collects lost recent days

**Why:** the CDB holds 0 matches of 23 to 26 November 2026 and 22, 1, 14 and 25 of 21, 22, 27 and 28 November. An ordinary day there has 150 to 400. The bet365 archive has about 730 finished ITF, Challenger and tour matches of the last 30 days that the CDB lacks, most of 25 to 27 November. The night re-read of 23 December met 4,573 unknown provider events in the newest 80 days against about 1,000 in the older blocks, so the provider has them, but that pass never adds a match.
**Change:** before its other work the night block looks for days since 4 October 2026, at least three days old, never collected and with fewer than 100 stored matches. It collects the longest such run through the existing native importer and records the days, so each is read once. Against the CDB of 23 December this gives 21 to 29 November first, then four quiet weekend days.
**Guards:** unchanged: writer lock, shared budget, night limits, legacy twin filter, merge by exact provider event, one release write per block, readback. About six calls a day.
**Unchanged:** crons, quotas, model, offer. New matches enter the statistics queue of the next runs.
**Not verified:** why the days were lost, and the exact number the provider returns.
**Tests:** `tests/test_history_backfill.py`; no provider calls or CDB writes. **Rollback:** revert; added matches stay.
