# 2026-12-22: TennisRaptor, TDA, PropLine night stats and The Odds API retired

**Why (owner decision):** measured value from 18 to 22 December.
- TennisRaptor: 328 calls, 4 CDB values in one match; its import run took 40 minutes.
- TDA: 17 calls, no candidate.
- PropLine night statistics: 40 calls on 22 December without a new cell, 2,400 without one on 14-15 December.
- The Odds API: research only, never read by the model; no events in December.

**Change:** their four workflows, collectors, tests, key references, hourly and publication dispatches and Admin quota cards are removed. The daily API report no longer expects them and skips their rows in older private state. The harvest and the manual workflow now collect API.SH only, with the same caps, claims and guarded import. The guarded writer rejects TennisRaptor batches. The report label of `odds-t24-capture.yml` is now "Kurzy T-24", because it reads TennisAPI and not The Odds API.
**Unchanged:** archives in tbt-data, CDB values already written, TennisAPI, Matchstat, API.SH, Pulse, PropLine odds, snapshots and nightly closeout, model, offer. The `RAPIDAPI_KEY_*` and `PROPL_*` secrets stay, other jobs use them.
**Owner steps:** switch off the crons "BlinQ – TDA CDB Audit" and "PRPL CDB gapfill (Night)" before the merge; otherwise they get HTTP 404. "Tennis Stats Harvest" stays on. The unused `accounts` input remains so that this cron keeps working whatever body it sends.
**Evidence:** offline tests only, no provider call, dispatch or CDB write. **Risk:** an Admin audit archived before the merge and still undelivered would be rejected once, because it names retired cards.
**Rollback:** revert the PR.
