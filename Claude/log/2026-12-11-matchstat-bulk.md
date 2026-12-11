# Matchstat bulk collect – phase 1 (#2160)

- New manual workflow `matchstat-bulk-collect.yml` + `scripts/matchstat_bulk_collect.py`: free Matchstat API (50/day), calendar → completed editions newest-first → `draws?includeAll=true`. Raw JSON and collector state only in private tbt-data releases; public summary is aggregate counts.
- Guards: shared budget reservation per call, mandatory provider remaining header, stop on 401/403/429, run cap ≤50, 1 req/s, no re-fetch of captured editions, single concurrency group.
- No CDB write. Pairing → `matchstat_draws_v1` batch → existing guarded import is phase 2.
- Tests: 4 mocked unit tests. Rollback: delete the workflow.
