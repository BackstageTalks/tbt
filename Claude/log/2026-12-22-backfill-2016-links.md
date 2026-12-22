# 2026-12-22: calendar backfill from 2016, statistics already paid for, fewer GitHub writes

**Why:** the owner asked to fill every gap with a benefit. The first block proved provider coverage: 40 days in 2022 gave 6,682 matches for 226 calls. A read-only comparison of the private ITF staging files with the CDB found about 34,400 matches of 2018 to 2024 whose statistics were already paid for but never imported, because the link rested on surnames only.
**Change:**
- The backfill period starts on 1 January 2016 instead of 2021. A run takes up to 80 days and keeps 600 calls for them, so a long statistics queue cannot starve the calendar.
- A native match proven to be a legacy row (names, winner, week, or event name outside that week) leaves a link `legacy_event_links` in the private progress file when that row has no statistics. A later guarded import can use it without buying the statistics again.
- Legacy rows are dated on the first day of the event, so qualifying and second weeks now match by event name. Undecided pairs stay in `backfill_review` and are not stored.
- The daily event list also carries set durations, raw set and tie-break scores, seeds, first server, status code, end time, court label and tournament points. They were dropped. `_tbt_match_facts` now keeps them in provider home/away order, for historical and daily collection alike. No model reads them yet; they may only feed features of later matches.
- A block is written to the release once instead of every seven days. Each write costs dozens of GitHub requests; the shared token ran out at 18:33 UTC.
**Unchanged:** quotas, night limits, 4,500 calls kept for the day, crons, model, offer.
**Field evidence:** seeds and set durations come from the shapes already verified in `docs/TENNISAPI_PREDICTION_RESEARCH_2026-11-07.md`; the other fields are optional and stored only when valid.
**Evidence:** offline tests; replay on real 2016, 2022 and 2024 to 2026 partitions, for example 2022: 4,660 twins and 15 for review among 64,920 native rows. No provider calls or CDB writes. Coverage of 2016 to 2020 is not verified.
**Risk:** an interrupted block is collected again (about 450 calls). **Rollback:** revert the PR; added matches stay.
