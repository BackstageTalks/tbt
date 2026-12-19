# 2026-12-19: daily CDB yield per API and alerts

**Added:** `api-yield-daily.yml` reports yesterday's verified CDB gain per API from evidence the writers already archive, and stores it in private tbt-data `research/cdb-yield/`. It ends red only for problems that are new since the day before: a job that did not run or never succeeded, mostly failing predictions, or a stopped key. Monday's run repeats all open ones. No provider calls, no CDB access, no Telegram.
**Evidence:** run locally on the real evidence of 17-19 December. Gain is counted after write readback; Raptor, API.SH and TDA show 0 because they only archive.
**Not verified:** the first scheduled run on GitHub, including the archive write. **Rollback:** revert PR.
