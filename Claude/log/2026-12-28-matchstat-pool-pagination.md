# Matchstat archive pagination

Restore scans release pages in order and validates older ZIP entries against
the selected raw metadata. Duplicate release IDs, a changed first page or
exhaustion of the page bound stop the scan. The individual download budget
guard remains in force.

12 focused tests passed locally, including overlapping pages, head movement
and recovery from a second ZIP with a stale duplicate. No production write.
Additional GitHub reads and larger pairing inputs can increase runtime.
Verify with a build from existing captures and a fresh dry run before import.
Rollback by reverting this change.
