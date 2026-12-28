# API PRO: daytime runs continue with history days when statistics run out

Owner request: the hourly CDB fill ends after about six minutes with thousands of calls unused.

- Cause: 23,963 matches lack statistics, but the provider already answered empty for their event days. A run asks five more and stops. That stop is right, asking on would buy empty answers. All 147 matches released by #2764 were empty too.
- 1,729 match days from 2016 to September 2020 were never collected. At night an idle run loads 80 of them: about 350 calls brought 4,214 and 5,583 new matches, and their statistics then filled 467,361 values in one run.
- By day this was allowed only after 21:30. Now it is allowed in the whole daytime window, with the same cap of 600 calls and the same conditions: morning offer published, statistics exhausted without gain, shared budget valid. The 3,000 calls kept for predictions until 22:00 stay.
- No block starts within 30 minutes before a tennis refresh (8:15, 10:15, 12:15, 15:15, 18:15 Bratislava), because the refresh waits at most 20 minutes for the CDB lock.

The new rows go through the existing importer and its readback, nothing existing is replaced. No workflow, cron, budget or key change. Rollback: revert.

**Tests:** `pytest tests/test_cdb_fill*.py tests/test_empty_event_order.py` and the users of `api_hourly_evening`: 133 passed. They run the real handover block of the downloader with a mocked provider at 11:10 and 14:10 (a block starts), 12:10 and 18:10 (refresh, no block), in summer time, and after the cutoff. `pytest tests`: 9,499 passed, 1 skipped. No live daytime block was run.

**Risk:** a block holds the CDB lock for about 15 minutes more in hours that used to end early. If it lasted over 45 minutes, a refresh could wait too long for the lock and fail. The refresh clearance and the cap of 600 calls bound this, the first daytime runs should be checked for their duration.
