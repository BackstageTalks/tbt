# 2026-12-23: the 06:30 alarm only when the offer did not come out

**Why:** the alarm failed on 23 December with a fresh feed on the site: 21 LOCKS and 6 ace picks, TOP 0, VALUE 0.
**Change:** zero TOP and VALUE is no longer an alarm. It still fails for a missing, old or not ready feed, missing
counts, a feed without a single match, an unreachable site, and visible TOP/VALUE without confirmed issue.
A good run prints the counts per section. When every section is empty it prints a warning, without failing.
**Unchanged:** time, permissions, no messages sent, offer and recovery logic. **Evidence:** offline tests.
**Rollback:** revert.
