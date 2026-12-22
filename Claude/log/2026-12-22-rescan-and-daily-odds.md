# 2026-12-22: re-read collected days for missing scores and facts; daily odds kept privately

**Why:** about 105,000 native matches of 2022 to 2026 have no set scores in the CDB, and no match has set durations or seeds. The daily event list carries them. Match odds are missing for most of 2021 to February 2024, while one call returns the whole day.
**Change:**
- The night block first re-reads days since 1 January 2025, then collects new days, then re-reads the older ones, 80 days a run. It matches by the exact provider event, same players, start and winner. Only empty scores and facts are filled. A match that already has any set value keeps its score as it is, and no match is added.
- `bulk-odds-backfill-readonly.yml` was disabled because its results went to a public artifact. It now stores each run in the private immutable release `tennisapi-daily-odds-v1-<run ID>-<attempt>` and reads it back. Prices from this store are marked research-only with an unknown quote time. The guarded odds import also reads that store. A pull request still replays only the pinned archive.
**Unchanged:** quotas, night limits, crons, model, offer. The odds import still writes only after a dry run and an approved request file.
**Evidence:** offline tests. No provider calls or CDB writes. Odds coverage before 27 February 2024 is not verified.
**Risk:** the odds have no quote time: use them to compare the model with the market, not as a pre-match input. **Rollback:** revert the PR; filled values and stored odds stay.
