
# Matchstat build mode – phase 2 (#2160)
- First real collect run 48682750448: 48 calls → 43 editions, 1 788 singles with both-side stats. State upload failed (immutable releases); state now travels inside each raw release.
- `mode=build` (0 API calls): pairs raw draws with the current CDB (unique tour+name-pair within ±3 days, winner and games must match, counts must conserve), NULL-only; any disagreement with an existing value quarantines the whole match. Publishes an immutable private `blinq-matchstat-draws-<run>` batch for the existing guarded `cdb-staged-stats-import.yml` (dry-run → write).
- Offline replay on the 2026-12-11 CDB snapshot: 1 014 paired, 132 quarantined (value disagreement), 30 score conflicts, 531 unmatched; 854 matches / 7 129 new values pass `cdb_matchstat_batch.py` preflight.
- Rollback: remove the build job; nothing is written to CDB by this PR.
