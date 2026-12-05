# Bounded CDB writer waiting

The existing atomic, cross-repository owner lock and the private mirror did not change. All 46 public lock-acquiring workflows now ask to wait; six audited private writers already wait. Main CDB collection can wait up to one hour, but not within five minutes of its existing cutoff or across the provider rollover. The runner rechecks the start deadline after acquiring the lock; the API client receives the hard stop. Drive waits before loading a canonical snapshot and keeps the existing private defer and manifest CAS; one-off historical restore waits 20 minutes instead of failing instantly.

88 offline tests passed, including a busy writer releasing, expired cutoffs, rollover and no write without ownership. No live dispatch or state changes. Rollback: revert this scheduling PR only; never remove a foreign or unverified lock.
