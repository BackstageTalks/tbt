# C-038.2 — Daily aggregate scorecard

- Issue: #2089. Base: 145cb9574aab6200916475b49b3c9688f8c7c60f. Reuse C-031 (#2069) manifest-bound computation; add separate TOP/VALUE/LOCKS 7d, 30d and all-time aggregate metrics (no change to approved 90-day gates).
- After the existing morning pipeline settles and writes the local ledger, the scorecard and artifact upload are non-blocking; explicit warning on failure. No RapidAPI calls. Only aggregate values and criterion statuses in the artifact; no publication-level data.
- Tests: synthetic windows, unit stake ROI, Wilson, category mapping, void/pending/conflicts, manifest mismatch, summary/privacy and workflow ordering. Local clone unavailable (DNS); exact-head full CI and native change-note checker required before review/merge. No execution result claimed yet.
- Risk: incomplete or incompatible ledger yields NOT_MEASURED or visible warning, never fabricated values. Rollback: revert this PR; no production data/model change.

- Initial CI run 47430070503: 4 new scorecard tests passed, overall 7006 passed / 1 failed / 3 skipped (existing baseline main run 47421045484: 7003 passed / 3 skipped). Failure was exact pinned action count: new scorecard artifact required explicit audited increment. Keep strict pin/count; independent monitor additions audited via implementation + specific step ID. Add optional C-039.D aggregate hook, no dependency. New exact-head CI pending.
