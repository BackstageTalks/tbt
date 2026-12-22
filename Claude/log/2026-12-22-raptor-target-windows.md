# Raptor listing and detail selection

The owner requested a separate follow-up to #2546. ATP Challenger and WTA 125 only. A window requires a CDB ace or double fault gap with usable names, distinct player IDs, a winner and both game totals. Rank by available set evidence, distinct cards and missing fields using the existing pairing interval. Details with more missing counts go first. Skip contrary circuit, level, round, status and supplied set evidence. Exclude derived and conflicting details from candidate totals. Keep the existing per-account ceilings, reservation, archive, retry and pagination logic. No CDB writer or provider dispatch.

## Evidence

Verified 176 private Git blobs from 18–21 Dec 2026. Used tbt-data-v1 history 2024–26, manifest 9053f6dda42ee4572d6d49ec8995359ec18f0da4c6d9d48581fa43cebee72ad9. Reproduce with PYTHONPATH=api:scripts python scripts/raptor_replay.py --pages DIR --history DIR --as-of 2026-12-21.

| Measure | ATP Challenger | WTA 125 |
|---|---:|---:|
| Raw CDB gaps in cards | 82 | 53 |
| Cards meeting necessary join conditions | 6 | 14 |
| Archived list pages | 105 | 62 |
| Pages in eligible months | 76 | 17 |
| Archived detail responses | 9 | 8 |
| Gap fields on retained listings | 0 | 22 |
| Fields after detail request checks | 0 | 10 |
| Strict new fields | 0 | 0 |

This is a fixed-snapshot filter over previous pages. It estimates avoidable pages, without predicting newly reached months, actual billed usage or production gain. The twelve excluded WTA fields had unresolved round differences. Missing player and edition mappings still block strict verification. Listings may be collected for audit with incomplete evidence. No write permission follows from a listing or detail. Actual spend may fall below cap when no viable gaps remain.

79 local tests passed across tennis_jobs, raptor_replay, apish_priority, apish_budget_replay, apish_replay, apish_cdb_batch and apish_cdb_pilot. Roll back by reverting this PR. No new persistent state schema.
