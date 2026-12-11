# Matchstat bulk collect – phase 1 (#2160)

- New manual workflow `matchstat-bulk-collect.yml` + `scripts/matchstat_bulk_collect.py`: free Matchstat API (50/day), calendar → completed editions newest-first → `draws?includeAll=true`. Raw JSON and collector state only in private tbt-data releases; public summary is aggregate counts.
- Guards: shared budget reservation per call, mandatory provider remaining header, stop on 401/403/429, run cap ≤50, 1 req/s, no re-fetch of captured editions, single concurrency group.
- No CDB write. Pairing → `matchstat_draws_v1` batch → existing guarded import is phase 2.
- Tests: 4 mocked unit tests. Rollback: delete the workflow.

## Phase 2 – build mode (same day)
- First real collect run 48682750448: 48 calls → 43 editions, 1 788 singles with both-side stats. State upload failed (immutable releases); state now travels inside each raw release.
- `mode=build` (0 API calls): pairs raw draws with the current CDB (unique tour+name-pair within ±3 days, winner and games must match, counts must conserve), NULL-only; any disagreement with an existing value quarantines the whole match. Publishes an immutable private `blinq-matchstat-draws-<run>` batch for the existing guarded `cdb-staged-stats-import.yml` (dry-run → write).
- Offline replay on the 2026-12-11 CDB snapshot: 1 014 paired, 132 quarantined (value disagreement), 30 score conflicts, 531 unmatched; 854 matches / 7 129 new values pass `cdb_matchstat_batch.py` preflight.
