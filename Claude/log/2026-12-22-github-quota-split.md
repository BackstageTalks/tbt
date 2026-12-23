# 2026-12-22: GitHub limit split, full CDB reads cost half

**Why:** GitHub counts 5,000 requests an hour per user, and 70 workflows share one personal
token. It ran out on 22 December at 08:15 and about 18:33 UTC. The second time it stopped
a prediction refresh (51133509888), a CDB fill and a deploy.

**Change**
- A full CDB read fetches files by asset ID. By name, every file also cost a release lookup:
  about 280 requests for 138 files, now about 145. Reads by ID get the same bounded retry and
  rate-limit wait as reads by name.
- `closing-receipts`, `odds-snapshot`, `propline-clv-pilot`, `frozen-721-settlement` and
  `model-calibration-monitor` use the existing GitHub App, which has its own limit. If the
  App token cannot be made, the personal token stays.
- The calibration monitor reads the CDB through the retrying reader (51133487095 failed when a
  write swapped files mid-read) and no longer runs on every edit of `data.yml`.
- `release_store.py` prints how many GitHub requests a program made, to stderr.

**Unchanged:** predictions, model, pick rules, CDB data and checksums, provider calls, crons.
**Not moved:** the prediction pipeline and other runs that can exceed one hour, the App token lifetime.
**Evidence:** offline tests only. The effect needs natural runs after merge.
**Rollback:** revert the PR.
