# Matchstat writer contention (#2160)

The 50808783523 write exhausted its 20-minute lock wait while 50808891127 was active. Only Matchstat writes now wait read-only for up to 40 minutes with 90-second polling before the original atomic acquisition. A changed owner is rechecked, a confirmed abandoned lock blocks, and any unverifiable state fails closed. The existing dry-run proof, canonical snapshot and year pins remain mandatory. No retries of collection, provider requests, lock deletion or schedule changes.

31 offline tests passed on c052fac5 plus this patch, including a simulated 30-minute writer, timeout, invalid ownership and workflow ordering. A longer wait uses runner minutes and the snapshot may change during it. A changed year pin still requires a fresh build. Revert this commit to remove the preflight. No live dispatch or import.
