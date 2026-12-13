# Time primary quotes to confirmed match starts

Depends on the detail failure isolation PR #2297. Reallocate existing provider 1
detail slots to confirmed match winners with matching event, start and both
player IDs. Never expand the 40-call limit. Wait without a CDB lock and
persist real receipt times in private immutable files. Reconcile T-10 and T-2
again in the final pass for late archive arrivals. Keep all other markets
and incompatible sources on their existing fallback path.

Offline simulation verifies both checkpoints inside the same call ceiling,
including rejection of late or cached timestamps. Tradeoff: fewer rotating
details and longer runner occupancy, up to 38 minutes. No provider requests
made in testing. Confirm actual fresh coverage after deployment. Revert to
restore untimed rotation.
