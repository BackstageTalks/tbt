# Odds snapshot: lost captures, wasted details, coverage by tier

Builds on and supersedes #2325 (its diagnostics are included; its longer lock wait is replaced).

**Measured (captures 13-15 Dec, CDB finished matches 14 Dec 00:00 to 15 Dec 01:42 Bratislava-day window, 284 matches):**
116 had a RapidAPI winner pair before start (41 %). Challenger 36/37, WTA 6/6, W35 8/8, W50 16/17, M25 15/37, M15 19/98, W15 16/81. First observed price: median 12.5 h before start. The 48 h board share is therefore not a quality measure on its own (12 % on 13 Dec, up to 80 % on 15 Dec).

**Changes**
- Archive files are written create-only without the global CDB writer lock. Each has a unique path and GitHub refuses to replace an existing one; canonical CDB releases are not touched. PropLine and usage archives in the same repository already commit without that lock. 409/5xx is retried up to 6 times. On 15 Dec most failed slots failed waiting for the lock, usually at the reservation, which #2325 kept at 180 s. Closing receipts and timed captures use the same writer.
- Details: about 1,300 calls for events missing from the bulk board recovered 1 pair. Now 2 probes per run; the rest goes to covered events (first set, total games, tie-break), which were never reached before. Same 40-call cap.
- One retry for a transient schedule failure (the 18:00 UTC run on 15 Dec lost its whole capture).
- Private report: coverage by ITF tier/category and by hours to start.

**Unchanged:** request caps, shared budget, morning pause, providers, offer selection, model, canonical CDB and its lock.
**Risk:** a concurrent commit by another writer may see a 409, as already possible with the other lock-free archives. Yield of the extra markets is unverified until a live run.
**Rollback:** revert PR.
