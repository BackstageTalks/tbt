# 2026-12-22: refresh survives a busy CDB and a failed evidence upload (#2038, #2205)

**Why:** 12 failed `data.yml` runs from 20 to 22 December were read. Seven stopped at
"CDB global writer busy". Run 51054955178 met a 42 minute Matchstat write and
waited only 20. The other six fell in two series after runs 50758336494 and
51008548847 failed to release their lock on a GitHub rate limit; #2530 covers that.
Separately, run 51008548847 logged `challenger_capture_failed` / `RuntimeError`
during that rate limit and dropped the candidate predictions. The log does not
name the failing call; the evidence upload is the remaining GitHub call in that block.

**Change:**
- New `writer_wait` job: a refresh waits up to 30 minutes, read-only, outside the
  `tbt-production-deploy` queue. The pipeline then acquires the lock as before
  (20 minutes), so up to 50 minutes in total. One read a minute.
- A failed upload of the candidate shadow ledger is reported and no longer
  discards finished candidate predictions. Any failure in prediction, identity
  or ledger checks still discards them.

**Unchanged:** lock ownership and release, model, pick rules, offer, CDB data, provider calls, crons.
**Evidence:** offline tests only. Production proof needs a natural refresh after merge.
**Risk:** each `data.yml` run gets one short extra job. **Rollback:** revert the PR.
