# 2026-12-27 — Morning health: observe the optional point-shadow consumer (#2222)

**State: PREPARED (draft only).** Base `511f69d79b54c2174f07f3a5243115020a6a7ee3`. Existing health check
accepted the job inventory, but did not inspect it. The data workflow has
job-level `continue-on-error: true`, so a successful run or job alone is
not proof that its point-shadow script succeeded.

- Detect a failed/cancelled/timed-out consumer, muted failed step, and an
  expected but missing/skipped consumer after a valid producer handoff
  marker and successful non-superseded deploy. The marker is before
  upload; an explicit subsequent producer warning or documented skip
  cancels that expectation. The base point handoff is independent of SG
  counts, so zero qualified SG remains valid.
- Read status and step conclusion only. No new workflow, cron, provider,
  credential, storage, issue delivery, offer threshold, or model change.
  Keep per-run detection within the same parent recovery group, preserve
  verified offer log even when job metadata is unavailable.

Offline evidence against exact base source:
- 15/15 focused regression methods passed; the base fails 9 subcases.
- 13 pre-existing pure test cases passed before/after using the local
  standard-library runner (pytest was not installed); 512 differential
  cases preserved existing offer confirmation/zero and warning semantics.
- 12 other existing functions are AST-identical. The shape of the
  naturally successful 27 Dec consumer in run 52049575111 produces no new
  finding. This is diagnostic code, not a production failure claim.

Risk: if the documented handoff/supersession log contract changes, an
expected missing consumer may become unconfirmed; the patch does not
infer a successful upload from counts alone. Unknown core-step evidence
is explicitly unconfirmed, not measured success. Rollback: revert this
three-file patch. Full CI, exact review, owner decision and subsequent
natural production verification remain required. Do not merge or deploy
from this draft.
