# 2026-12-22: evening board in the snapshots, idle workflows retired

**Why (owner approved):** no job reads the PropLine nightly closeout, and four compared nights had every one of its matches and 68 to 78 % of its quotes in the snapshots already. It only added handicaps, player games, tiebreaks and break points.
**Change:**
- The first snapshot from 22:15 UTC asks for those four markets in the same request and stores them once under `evening`. No extra call; the hourly series and the odds chart are unchanged. At most two attempts a night.
- `nightly-data-maintenance.yml` and `cdb-drive-inbox-after-training.yml` removed. `telegram-offer.yml` stays for the Admin button and only loses its idle schedule.
- Watchdog (Codex finding on #2570): a CI run marked `[audit-only]` never deploys, so it no longer counts as a waiting deploy.
**Not yet:** the closeout keeps running until one night shows that the evening board has all markets the closeout had.
**Unchanged:** model, picks, CDB, archives. **Evidence:** offline tests. **Rollback:** revert the PR.
