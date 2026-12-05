# Apply paid-yield guard to direct extras publication

Run 47561776551 verified direct extras publication with very low positive yield; the paid-yield guard was previously restricted to the fallback phase. Apply the same existing probe and rotation logic to direct scheduled and manual extras publication. Negative/cached markers are not credited as paid positive gain. Shared limits, locks, candidate priorities, cutoff and readback are unchanged.

117 focused offline tests passed. A synthetic sparse sample rotates once and stops at 200 calls while a productive sample continues. This is not a replay of provider payloads or a promise of production savings. No paid calls, CDB writes, dispatch or production change during testing.

Rollback: revert this PR; do not touch stored data or scheduler settings.
