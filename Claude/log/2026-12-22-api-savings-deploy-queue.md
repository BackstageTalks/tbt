# 2026-12-22: fewer GitHub reads, no false deploy alarm

**Why:** the shared data token has 5,000 REST requests an hour. It ran out on 21 December 08:15 and 22 December 08:15 UTC inside the prediction refresh, and the CLV report got HTTP 403 at 16:01. The production watchdog opened eight "not current" incidents since 20 December while a deploy was only waiting for the production lock.

**Change:**
- `propline-clv-pilot.yml`: the hourly report re-read three days of archives, 80 to 100 requests, for one log line that nothing uses. It now runs only with `report=true`. Collection is unchanged.
- `propline_movement.py`: the 53 to 69 snapshot files behind the odds chart come in one Git fetch instead of one request each. REST stays as fallback.
- Watchdog: an intact older release whose exact successor waits in CI gives a notice. The limit is 90 minutes from the oldest commit missing in production; a failed or finished CI run is still an incident.
- `closing_receipts.py`: waits up to four minutes while a publication is being swapped in. A swap that never ends still fails.
- Idle entrypoints and dead code removed, listed in `.github/WORKFLOW_LIFECYCLE.md`.

**Unchanged:** model, pick rules, offer, CDB, providers, archives, crons.
**Evidence:** offline tests; the Git fetch read 63 live files in 1.4 s. Production proof is still needed after merge.
**Risk:** low. If Git is unavailable in a deploy, the old REST path is used. **Rollback:** revert the PR.
