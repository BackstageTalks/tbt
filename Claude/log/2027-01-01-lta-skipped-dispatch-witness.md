# LTA pilot: a run that never started does not consume the month

- Run 53111481246 (2027-01-01) was skipped by the job condition before any step; `LTA_GAP_ENABLED` was not yet `on`. It made no provider call, but the monthly witness would count it until February.
- The witness now disregards an earlier run only if it is a completed, skipped first attempt and the Actions API shows exactly one job, skipped, with no steps and no runner. Failed, cancelled, running, re-run or unverifiable runs still consume the month.
- Unchanged: 8-call cap, Free-plan and monthly headroom checks, approval phrase, exact SHA, read-only access, no CDB writes.
- Evidence: offline unit tests, plus a read-only check of the real run record. No provider calls.
- Risk: low; fail-closed on any missing or unexpected field. Rollback: revert this PR.
