# Matchstat archive pagination

Restore scans release pages in order and validates older ZIP entries against
the selected raw metadata. In build, duplicate release IDs, a changed first page or
exhaustion of the page bound stop the scan. The individual download budget
guard remains in force.

Before the collect fallback, 12 focused tests passed locally, including overlapping pages, head movement
and recovery from a second ZIP with a stale duplicate. No production write.
Additional GitHub reads and larger pairing inputs can increase runtime.
Verify with a build from existing captures and a fresh dry run before import.
Rollback by reverting this change.

Collect alone falls back to verified ZIP entries on insufficient headroom
or inventory movement. The warning counts missing files in the observed
inventory only. Unseen releases cannot be counted. Build stays strict.
Collect still stops when not a single file can be verified.
All 19 focused tests pass. A read-only run on the real archive with a simulated
low allowance restored 2,700 files in collect and stopped in build.
